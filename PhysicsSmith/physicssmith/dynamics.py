"""Baked follow-through for hair, tails and breasts.

Each chain bone's tail is a point mass on a spring: it carries its own momentum, is pulled
back toward where the animated pose puts it (stiffness, firmer near a strand's root), loses energy
(damping), and can droop (gravity). The result is keyed on the hidden "dyn" bones as rotations relative to the
animator's controls, so the animator's own keys are never touched and Clear removes only this.

Breasts use the same spring with their own settings (firmer, bouncier), a swing limit, and a
jiggle amount that scales the result; wind and tail sway leave them alone. Only the root bone of each
breast swings: the rest of the chain rides along, since a breast moves as one piece (a short tip
bone simulated on its own keeps flicking long after the body has stopped).

Built for speed: each frame is evaluated once, with the dyn bones at rest and the meshes hidden. From there on it is
plain matrix math: a swinging bone carries everything below it along rigidly. The keys are written in one go at the end.
"""
from __future__ import annotations

import math

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector, noise

from .collision import Contacts, bodies
from .focus import geometry_off, mark
from .rig import state_of

KEY_GROUP = "PS Dynamics"
LINEAR = 1  # Keyframe.interpolation as a number; there is a key on every frame anyway
WINDLESS = {"breast"}  # groups wind doesn't push
COLLIDES = {"hair", "breast"}  # groups the body pushes out of the way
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
    mark(ob)
    for d in dyns:
        pb = ob.pose.bones[d]
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = (1, 0, 0, 0)


def _in_bone(m, swing):
    """A swing in armature space as the rotation of the bone posed as `m`."""
    rot = m.to_quaternion()
    return rot.inverted() @ swing @ rot


def _seed(name: str) -> float:
    return (sum(ord(c) * (i + 1) for i, c in enumerate(name)) % 997) * 0.731


def bake(ob, frame_start: int, frame_end: int, stiffness: float, damping: float, gravity: float,
         groups=None, **forces) -> int:
    """Simulate and key the dyn bones over the frame range. Returns the number of bones baked. `forces`: see _sim."""
    return bake_many([(ob, dict(stiffness=stiffness, damping=damping, gravity=gravity, groups=groups, **forces))],
                     frame_start, frame_end)


def bake_many(jobs, frame_start: int, frame_end: int, progress=None) -> int:
    """Bake several armatures, [(object, settings for _sim)], in a single run through the frames."""
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    everyone = bodies([ob for ob, _ in jobs]) if any(settings.get("collide") for _, settings in jobs) else []
    sims = [s for s in (_sim(ob, everyone=everyone, **settings) for ob, settings in jobs) if s]
    if not sims:
        return 0
    keep = scene.frame_current
    try:
        with geometry_off(bpy.context):  # only the bones matter from here on
            scene.frame_set(frame_start)
            for body in everyone:
                body.pose()
            warmup = int(2 * fps)
            for step, _, _, idle in sims:
                if idle:
                    for i in range(warmup):
                        step((frame_start - warmup + i) / fps, False)
            for f in range(frame_start, frame_end + 1):
                scene.frame_set(f)
                for body in everyone:
                    body.pose()
                for step, *_ in sims:
                    step(f / fps, True)
                if progress:
                    progress(f)
        for _, write, *_ in sims:
            write(frame_start)
    finally:
        scene.frame_set(keep)
    return sum(n for _, _, n, _ in sims)


def _sim(ob, stiffness: float, damping: float, gravity: float, groups=None, wind: float = 0.0, wind_dir: float = 0.0,
         turbulence: float = 0.5, sway: float = 0.0, sway_speed: float = 0.5, group_params: dict | None = None,
         collide: bool = False, collide_size: float = 1.0, everyone=()):
    """The simulation of one armature: (step(time, record), write(first frame), number of bones, moves when idle).
    None when it has nothing to simulate. Clears its old bake.

    Forces besides the spring: gravity; wind (shared slow gusts plus per-bone flutter, so strands
    don't move as one block); and tail sway, a side-to-side swish that travels down the tail.
    With wind or sway on, 2 seconds are simulated before the first frame (holding its pose), so
    the motion is already going when the animation starts.

    group_params overrides settings per group: {"breast": {"stiffness", "damping", "gravity",
    "limit" (max swing, radians), "amount" (scales the swing), "roots_only" (only each chain's first
    bone swings)}}.

    collide: hair and breasts stay out of the shapes in `everyone` (see collision.py), made `collide_size` bigger.
    """
    items = _items(ob, groups)
    if not items:
        return None
    clear(ob, groups)  # also leaves the dyn bones at rest, which step() relies on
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

    order = [(lv, d, c) for lv in sorted(levels) for d, c in levels[lv]]
    touching = [(g, d, c) for g, d, c in items if g in COLLIDES and d in simulated]
    contacts = Contacts(ob, everyone, collide_size, touching) if collide and touching else None
    sim: dict[str, tuple[Vector, Vector]] = {}
    keys: dict[str, list[Quaternion]] = {d: [] for d in simulated}

    def step(t, record):
        posed = {d: P[c].matrix.copy() for _, d, c in order}  # as the animator posed it, with no simulation above it
        rest = {d: P[d].matrix.copy() for d in posed}
        moved_by: dict[str, Matrix] = {}  # what each swing does to everything hanging from that bone
        held = {}  # breasts, worked out together at the end
        if contacts:
            contacts.follow()
        for lv in sorted(levels):  # bones on one level don't hang from each other: asked about together
            free = {}
            for d, c in levels[lv]:
                a = above[d]
                carried = moved_by[a] if a else Matrix()
                m = carried @ posed[d]
                length = P[c].bone.length
                h, tip = m.translation, m @ Vector((0, length, 0))
                L = (tip - h).length
                if L < 1e-9 or abs(rest[d].determinant()) < 1e-15:  # shrunk to nothing: rests until it's back
                    moved_by[d] = carried
                    sim.pop(d, None)
                    if record:
                        keys[d].append(Quaternion())
                    continue
                prm = params[group_of[d]]
                goal = posed[d] @ Vector((0, length, 0))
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
                aim = (tip - h).normalized()
                off = p - h
                off = off.normalized() if off.length > 1e-9 else aim
                if prm["limit"] <= 0:
                    straight = (posed[d].to_3x3() @ Vector((0, 1, 0))).normalized()
                    lean = straight.rotation_difference(off)
                    if lean.angle > 1e-6:
                        off = Quaternion(lean.axis, MAX_LEAN * math.tanh(lean.angle / MAX_LEAN)) @ straight
                p = h + off * L
                swing = aim.rotation_difference(off)
                if prm["limit"] > 0 and swing.angle > prm["limit"]:  # stop at the limit, losing the speed
                    swing = Quaternion(swing.axis, prm["limit"])
                    p = h + (swing @ aim) * L
                    prev = p
                if prm["amount"] != 1.0 and swing.angle > 1e-9:
                    swing = Quaternion(swing.axis, swing.angle * prm["amount"])
                if contacts and d in contacts.balls and prm["roots_only"]:
                    held[d] = m, swing
                    sim[d] = (p, prev)
                    continue
                free[d] = m, swing, p, prev, aim, L, carried
            touched = contacts.touching({d: now[:2] for d, now in free.items()}) if contacts and free else ()
            for d, (m, swing, p, prev, aim, L, carried) in free.items():
                pushed = contacts.push(d, m, swing) if d in touched else None
                if pushed:
                    swing, ride = pushed
                    was, p = p, m.translation + (swing @ aim) * L
                    # It gives way without bouncing off: it rides along, and only slides over the surface.
                    away, slide = (p - was).normalized(), p - prev - ride if d in sim else Vector()
                    prev = p - ride - (slide - away * slide.dot(away))
                sim[d] = (p, prev)
                turn = _in_bone(m, swing)
                moved_by[d] = carried @ rest[d] @ turn.to_matrix().to_4x4() @ rest[d].inverted()
                if record:
                    keys[d].append(turn)
        for d, (swing, state) in contacts.give_way(held).items() if held else ():
            m = held[d][0]
            if state == 'LET_GO':  # springs back from there
                prm = params[group_of[d]]
                arm = m.to_3x3() @ Vector((0, P[d].bone.length, 0))
                swing = Quaternion(swing.axis, swing.angle * (1.0 - stiff[d]))
                start = m.translation + Quaternion(swing.axis, swing.angle / max(prm["amount"], 0.1)) @ arm
                sim[d] = (start, start)
            if record:
                keys[d].append(_in_bone(m, swing))

    def write(first):
        path = {d: P[d].path_from_id("rotation_quaternion") for d in keys}
        for d in keys:  # Blender makes the curves, in the right action and group; then fill them all at once
            P[d].keyframe_insert("rotation_quaternion", frame=first, group=KEY_GROUP)
        curves = {(fc.data_path, fc.array_index): fc for fc in _fcurves(ob)}
        for d, turns in keys.items():
            values = np.array([q[:] for q in turns], np.float32)
            frames = np.arange(first, first + len(turns), dtype=np.float32)
            for i in range(4):
                points = curves[path[d], i].keyframe_points
                points.add(len(turns) - 1)
                points.foreach_set("co", np.stack([frames, values[:, i]], axis=1).ravel())
                points.foreach_set("interpolation", np.full(len(turns), LINEAR, np.int32))
                curves[path[d], i].update()

    return step, write, len(items), wind > 0 or sway > 0
