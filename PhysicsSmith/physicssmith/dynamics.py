"""Baked follow-through for hair, tails and breasts.

Each chain bone's tail is a point mass on a spring: it carries its own momentum, is pulled
back toward where the animated pose puts it (stiffness, firmer near a strand's root), loses energy
(damping), and can droop (gravity). The result is keyed on the hidden "dyn" bones as rotations relative to the
animator's controls, so the animator's own keys are never touched and Clear removes only this.

Breasts use the same spring with their own settings (firmer, bouncier), a swing limit, and a
jiggle amount that scales the result; wind and tail sway leave them alone. Only the root bone of each
breast swings: the rest of the chain rides along, since a breast moves as one piece (a short tip
bone simulated on its own keeps flicking long after the body has stopped).
"""
from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Quaternion, Vector, noise

from .rig import state_of

KEY_GROUP = "PS Dynamics"
WINDLESS = {"breast"}  # groups wind doesn't push
MAX_LEAN = math.radians(80)  # strands ease toward this lean from their pose, so a fast move never folds them over


def _fcurves(ob):
    ad = ob.animation_data
    if ad is None or ad.action is None:
        return None
    try:  # Blender 4.4+: layered actions
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
        return cb.fcurves if cb is not None else None
    except (ImportError, AttributeError):
        return ad.action.fcurves


def _items(ob, groups=None):
    return [(g, dyn, ctrl) for g, dyn, ctrl in state_of(ob).get("dynamics", [])
            if (groups is None or g in groups) and dyn in ob.pose.bones and ctrl in ob.pose.bones]


def has_bake(ob) -> bool:
    fcs = _fcurves(ob)
    if not fcs:
        return False
    dyns = {d for _, d, _ in _items(ob)}
    return any(fc.data_path.startswith('pose.bones["') and fc.data_path.split('"')[1] in dyns for fc in fcs)


def moved(ob, groups=None) -> bool:
    """Whether the bake has any motion in it. It has none when nothing was keyed to move the body."""
    dyns = {d for _, d, _ in _items(ob, groups)}
    return any(fc.array_index > 0 and any(abs(k.co[1]) > 1e-4 for k in fc.keyframe_points)
               for fc in _fcurves(ob) or []
               if fc.data_path.startswith('pose.bones["') and fc.data_path.split('"')[1] in dyns)


def clear(ob, groups=None):
    items = _items(ob, groups)
    dyns = {d for _, d, _ in items}
    fcs = _fcurves(ob)
    if fcs:
        for fc in [fc for fc in fcs if fc.data_path.startswith('pose.bones["')
                   and fc.data_path.split('"')[1] in dyns]:
            fcs.remove(fc)
    for d in dyns:
        pb = ob.pose.bones[d]
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = (1, 0, 0, 0)


def _seed(name: str) -> float:
    return (sum(ord(c) * (i + 1) for i, c in enumerate(name)) % 997) * 0.731


def bake(ob, frame_start: int, frame_end: int, stiffness: float, damping: float, gravity: float,
         groups=None, wind: float = 0.0, wind_dir: float = 0.0, turbulence: float = 0.5,
         sway: float = 0.0, sway_speed: float = 0.5, group_params: dict | None = None) -> int:
    """Simulate and key the dyn bones over the frame range. Returns the number of bones baked.

    Forces besides the spring: gravity; wind (shared slow gusts plus per-bone flutter, so strands
    don't move as one block); and tail sway, a side-to-side swish that travels down the tail.
    With wind or sway on, 2 seconds are simulated before the first frame (holding its pose), so
    the motion is already going when the animation starts.

    group_params overrides settings per group: {"breast": {"stiffness", "damping", "gravity",
    "limit" (max swing, radians), "amount" (scales the swing), "roots_only" (only each chain's first
    bone swings)}}.
    """
    items = _items(ob, groups)
    if not items:
        return 0
    clear(ob, groups)
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    P = ob.pose.bones
    inv = ob.matrix_world.inverted().to_3x3()
    down = (inv @ Vector((0, 0, -1))).normalized()
    st = state_of(ob)
    up = Vector(st["up"]) if "up" in st else -down
    fwd = Vector(st["fwd"]) if "fwd" in st else (inv @ Vector((0, -1, 0))).normalized()
    left = up.cross(fwd).normalized()
    # 0° blows into the face (toward the back), turning toward the character's left as the angle grows.
    blow = (Matrix.Rotation(wind_dir, 3, up) @ -fwd).normalized()
    across = up.cross(blow).normalized()
    group_of = {d: g for g, d, _ in items}
    base = {"stiffness": stiffness, "damping": damping, "gravity": gravity, "limit": 0.0, "amount": 1.0,
            "roots_only": False}
    params = {g: {**base, **(group_params or {}).get(g, {})} for g in set(group_of.values())}
    dyn_set = {d for _, d, _ in items}

    # Bones are solved parent-first, one hierarchy level at a time, so each strand segment
    # springs relative to where the segment above it ended up this frame.
    def level(d):
        n, p = 0, P[d].parent
        while p is not None:
            n += p.name in dyn_set
            p = p.parent
        return n
    def in_chain(d):  # how many bones of its own group are above it
        n, p = 0, P[d].parent
        while p is not None:
            n += group_of.get(p.name) == group_of[d]
            p = p.parent
        return n
    levels: dict[int, list[tuple[str, str]]] = {}
    for _, d, c in items:
        if params[group_of[d]]["roots_only"] and in_chain(d) > 0:
            continue  # rides along with its root (clear() left it at rest)
        levels.setdefault(level(d), []).append((d, c))

    def force(d, lv, t):
        g = group_of[d]
        f = down * params[g]["gravity"]
        if wind > 0 and g not in WINDLESS:
            gust = 0.7 + 0.3 * noise.noise(Vector((t * 0.35, 11.3, 0.0)))  # shared, slow
            s = _seed(d)
            flutter = Vector((noise.noise(Vector((t * 1.9, s, 3.1))),
                              noise.noise(Vector((t * 1.9, s, 7.7))),
                              noise.noise(Vector((t * 1.1, s, 13.9)))))
            direction = blow + across * (turbulence * 0.7 * flutter.x) + up * (turbulence * 0.35 * flutter.y)
            f += direction * (wind * (gust if turbulence > 0 else 1.0) * (1.0 + turbulence * 0.5 * flutter.z))
        if sway > 0 and group_of[d] == "tail":
            ph = 2 * math.pi * sway_speed * t - 0.7 * lv  # the swish travels down the tail
            f += left * (sway * 0.3 * math.sin(ph)) + up * (sway * 0.12 * math.sin(0.5 * ph + 1.3))
        # Pushes build up along a strand (reach), so it bends over its length instead of shifting sideways.
        return f * (0.1 * reach[d] * stiff[d] / params[g]["stiffness"])

    # Every point springs to its own animated position, loosest at the strand's tip and firmer toward the
    # root. (Springing to wherever the swinging segment above points, as a first version did, makes the
    # swing grow down a long strand and hardly ever settle.)
    simulated = {d for pairs in levels.values() for d, _ in pairs}
    above: dict[str, str | None] = {}  # the simulated bone each one hangs from
    along: dict[str, float] = {}       # distance from the strand's root to this bone's tip
    reach: dict[str, float] = {}
    nth: dict[str, int] = {}
    for lv in sorted(levels):
        for d, _ in levels[lv]:
            p = P[d].parent
            while p is not None and p.name not in simulated:
                p = p.parent
            a = above[d] = p.name if p is not None else None
            L = P[d].bone.length
            nth[d] = nth[a] + 1 if a else 1
            along[d] = (along[a] if a else 0.0) + L
            reach[d] = (reach[a] if a else 0.0) + nth[d] * L
    total = dict(along)  # length of the whole strand (its longest branch)
    for lv in sorted(levels, reverse=True):
        for d, _ in levels[lv]:
            if above[d]:
                total[above[d]] = max(total[above[d]], total[d])
    stiff = {d: 1.0 - (1.0 - min(params[group_of[d]]["stiffness"], 0.999)) ** (total[d] / max(along[d], 1e-9))
             for d in simulated}

    sim: dict[str, tuple[Vector, Vector]] = {}

    def step(t, frame=None):
        posed: dict[str, Matrix] = {}  # each bone as the animator posed it, with no simulation above it
        for lv in sorted(levels):
            for d, c in levels[lv]:
                ctrl = P[c]
                h, tip = ctrl.head.copy(), ctrl.tail.copy()
                L = (tip - h).length
                if L < 1e-9:
                    continue
                prm = params[group_of[d]]
                a = above[d]
                posed[d] = posed[a] @ P[a].matrix.inverted() @ ctrl.matrix if a else ctrl.matrix.copy()
                goal = posed[d] @ Vector((0, ctrl.bone.length, 0))
                if d not in sim:
                    p, prev = goal, goal
                else:
                    p, prev = sim[d]
                    vel = (p - prev) * (1.0 - prm["damping"])
                    prev = p
                    push = force(d, lv, t)
                    axis = (goal - posed[d].translation).normalized()
                    push -= axis * push.dot(axis)  # only sideways pushes bend a strand
                    p = p + vel + (goal - p) * stiff[d] + push
                off = p - h
                off = off.normalized() if off.length > 1e-9 else (tip - h).normalized()
                if prm["limit"] <= 0:
                    rest = (posed[d].to_3x3() @ Vector((0, 1, 0))).normalized()
                    lean = rest.rotation_difference(off)
                    if lean.angle > 1e-6:
                        off = Quaternion(lean.axis, MAX_LEAN * math.tanh(lean.angle / MAX_LEAN)) @ rest
                p = h + off * L
                swing = (tip - h).normalized().rotation_difference((p - h).normalized())
                if prm["limit"] > 0 and swing.angle > prm["limit"]:  # stop at the limit, losing the speed
                    swing = Quaternion(swing.axis, prm["limit"])
                    p = h + (swing @ (tip - h).normalized()) * L
                    prev = p
                sim[d] = (p, prev)
                if prm["amount"] != 1.0 and swing.angle > 1e-9:
                    swing = Quaternion(swing.axis, swing.angle * prm["amount"])

                rot = ctrl.matrix.to_quaternion()
                dyn = P[d]
                dyn.rotation_mode = 'QUATERNION'
                dyn.rotation_quaternion = rot.inverted() @ swing @ rot
                if frame is not None:
                    dyn.keyframe_insert("rotation_quaternion", frame=frame, group=KEY_GROUP)
            bpy.context.view_layer.update()

    keep = scene.frame_current
    try:
        scene.frame_set(frame_start)
        if wind > 0 or sway > 0:
            warmup = int(2 * fps)
            for i in range(warmup):
                step((frame_start - warmup + i) / fps)
        for f in range(frame_start, frame_end + 1):
            scene.frame_set(f)
            step(f / fps, f)
    finally:
        scene.frame_set(keep)
    return len(items)
