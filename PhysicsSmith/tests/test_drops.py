"""Drips and splashes: they fall, land on whatever is there, ride along, slide, let go, and cost nothing when off."""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

import physicssmith
from goo_scene import balls, slide, stick
from helpers import check
from physicssmith import drops, goo
from test_goo import _fresh, _play, _set, _verts

RINGS, SIDES = 11, 8  # what one drop is drawn with


def _mesh(ob):
    return ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data


def _loose(ob):
    """The loose drops now: {name: one value per drop}, with `co` their drawn points."""
    me = _mesh(ob)
    if "since" not in me.attributes:
        return {"co": np.zeros((0, RINGS * SIDES, 3)), "on": np.zeros(0, int), "seed": np.zeros(0),
                "since": np.zeros(0)}
    out = {}
    for name in ("size", "seed", "since", "on"):
        out[name] = np.empty(len(me.vertices), np.float32 if name != "on" else np.int32)
        me.attributes[name].data.foreach_get("value", out[name])
    mine = out["size"] > 0
    out = {k: v[mine].reshape(-1, RINGS * SIDES)[:, 0] for k, v in out.items()}
    out["co"] = _verts(ob)[mine].reshape(-1, RINGS * SIDES, 3)
    return out


def _on(d, name):
    """Which of the drops `d` lie on this object."""
    names = [o.name for o in drops.lands_on(bpy.context, goo.is_goo)]
    return np.array([o >= 0 and names[o] == name for o in d["on"]], bool)


def _middles(d):
    return d["co"].mean(axis=1)


def _floor(z=-1.0, size=20.0):
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, z))
    return bpy.context.object


def _dripping(end=80, prepare=lambda: None):
    """Two balls that part and tear the goo, with Drips up."""
    scene = _fresh(end)
    a, b = balls()
    slide(b, ((1, 0.5), (3, 0.5), (12, 4.0)))
    extra = prepare()
    scene.frame_set(2)
    ob = stick(a, b)
    _set(ob, "Drips", 1.0)
    return scene, a, b, ob, extra


def test_drips():
    """They fall off torn strands and lie on the floor, not in it or through it."""
    physicssmith.register()
    try:
        scene, a, b, ob, floor = _dripping(prepare=_floor)
        check(not [w.message for w in goo.modifier(ob).node_warnings], "the node group has warnings")
        most, low, speeds, last = 0, 0.0, [], {}
        for f in range(1, 81):
            scene.frame_set(f)
            d = _loose(ob)
            check(np.isfinite(d["co"]).all(), f"frame {f}: broken points")
            if len(d["on"]):
                most = max(most, len(d["on"]))
                low = min(low, _middles(d)[:, 2].min())
                now = {s: (z, o) for s, z, o in zip(d["seed"].tolist(), d["co"][..., 2].mean(axis=1), d["on"])}
                speeds += [(last[s][0] - now[s][0]) * 24 for s in now if s in last and now[s][1] < 0 and last[s][1] < 0]
                last = now
        check(most > 20, f"only {most} drops")
        on_floor = _on(d, floor.name)
        check(on_floor.sum() > 10, f"only {on_floor.sum()} landed on the floor")
        check(low > -1.01, f"a drop went through the floor: {low:.3f}")
        lying = d["co"][on_floor & (d["since"] > 0.3)]
        high = lying[..., 2].max(axis=1) + 1.0
        check(high.min() > 0 and high.max() < 0.03, f"drops don't lie flat on the floor: {high.min():.4f}..{high.max():.4f}")
        check(3 < max(speeds) < 7, f"they fall at {max(speeds):.1f} m/s, want about 5 after 1.4 m")
        check(goo.modifier(ob)[goo.input_id(goo.modifier(ob), "Gravity")] > 9.8, "wrong gravity")
    finally:
        physicssmith.unregister()


def test_off():
    """Both sliders at 0, as goo starts out: only strands, and nothing is asked of any mesh."""
    physicssmith.register()
    try:
        scene, a, b, ob, _ = _dripping()
        md = goo.modifier(ob)
        check(md[goo.input_id(md, "Splash")] == 0, "new goo should start without a splash")
        _play(scene, 60)
        check(len(_loose(ob)["on"]) > 5, "no drips with the slider up")
        _set(ob, "Drips", 0.0)
        goo.restart(bpy.context, ob)
        for f in range(1, 61):
            scene.frame_set(f)
            check(len(_verts(ob)) in (0, 48 * 10 * SIDES), f"frame {f}: loose drops with both sliders at 0")
    finally:
        physicssmith.unregister()


def _slab():
    """A thin tilted plate right under the goo, on a bone, that turns and travels."""
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, -0.6))
    ob = bpy.context.object
    ob.scale = (1.4, 1.4, 0.01)
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=True)
    arm = bpy.data.objects.new("Arm", bpy.data.armatures.new("Arm"))
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones.new("Bone")
    eb.head, eb.tail = (0, 0, -0.6), (0, 0.5, -0.6)
    bpy.ops.object.mode_set(mode='OBJECT')
    ob.vertex_groups.new(name="Bone").add(list(range(8)), 1.0, 'REPLACE')
    ob.modifiers.new("Arm", 'ARMATURE').object = arm
    return ob, arm


def test_ride_along():
    """A landed drop keeps its place on a surface that deforms, turns and travels fast; and a thin plate stops it."""
    physicssmith.register()
    try:
        scene, a, b, ob, (slab, arm) = _dripping(70, _slab)
        pb = arm.pose.bones["Bone"]
        pb.rotation_mode = 'XYZ'
        for f, turn, x in ((1, 0, 0), (45, 0, 0), (58, 1.2, 2.0), (70, -0.4, -1.0)):
            pb.rotation_euler, pb.location = (0, turn, 0), (x, 0, 0)
            pb.keyframe_insert("rotation_euler", frame=f)
            pb.keyframe_insert("location", frame=f)
        goo.restart(bpy.context, ob)
        spots = {}
        far = moved = 0.0
        for f in range(1, 71):
            scene.frame_set(f)
            d = _loose(ob)
            if f <= 45:  # while it lies still, nothing gets below it
                at = _middles(d)
                under = (np.abs(at[:, :2]) < 0.65).all(axis=1) & (at[:, 2] < -0.62)
                check(not under.any(), f"frame {f}: {under.sum()} drops passed through the plate")
            turn = arm.matrix_world @ pb.matrix @ arm.data.bones["Bone"].matrix_local.inverted()
            inv = np.array(turn.inverted())
            for seed, co, on in zip(d["seed"].tolist(), d["co"], _on(d, slab.name)):
                if not on:
                    spots.pop(seed, None)
                    continue
                c = inv[:3, :3] @ co.mean(axis=0) + inv[:3, 3]
                if f >= 46:
                    far = max(far, abs(abs(c[2] + 0.6) - 0.005))
                    if seed in spots:
                        moved = max(moved, np.linalg.norm(c - spots[seed]))
                spots[seed] = c
        check(len(spots) > 5, f"only {len(spots)} drops on the plate")
        check(far < 0.02, f"a drop left the moving plate by {far:.4f}")
        check(moved < 0.02, f"a drop slipped {moved:.4f} in one frame on the moving plate")
    finally:
        physicssmith.unregister()


def _ball():
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.3, location=(0.17, 0, -0.35), segments=32, ring_count=16)
    ball = bpy.context.object
    ball.data.flip_normals()  # as in many downloaded models: it must still be the outside they stick to
    _floor(-1.5)
    return ball


def test_slide():
    """On a slope they creep down and draw out a tail; under an overhang they let go and fall on."""
    physicssmith.register()
    try:
        scene, a, b, ob, ball = _dripping(150, _ball)
        track = {}
        for f in range(1, 151):
            scene.frame_set(f)
            d = _loose(ob)
            for seed, co, on, since in zip(d["seed"].tolist(), d["co"], _on(d, ball.name), d["since"]):
                if on:
                    c = co.mean(axis=0) - np.array(ball.location)
                    r = np.linalg.norm(co - np.array(ball.location), axis=1)
                    check(since < 0.3 or (r.max() > 0.298 and np.linalg.norm(c) < 0.33), f"frame {f}: not on the ball")
                    track.setdefault(seed, []).append(c[2])
        on_floor = _on(d, "Plane").sum()
        down = [t[0] - t[-1] for t in track.values() if len(t) > 24]
        check(down and max(down) > 0.05, f"they don't slide down the ball: {max(down, default=0):.3f}")
        check(min(down) > -0.01, f"one crept uphill by {-min(down):.3f}")
        check(max(max(-np.diff(t)) for t in track.values() if len(t) > 2) * 24 < 0.5, "they slide too fast")
        check(on_floor > 0, "none let go of the ball and fell to the floor")
    finally:
        physicssmith.unregister()


def _smack(keys, end=40, splash=1.0, size=1.0):
    scene = _fresh(end)
    a, b = balls()
    slide(b, keys)
    for fc in b.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = 'LINEAR'
    touch = next(f for f, x in keys if x == 0.5)
    scene.frame_set(touch)
    ob = stick(a, b)
    _set(ob, "Splash", splash)
    counts = []
    for f in range(1, end + 1):
        scene.frame_set(f)
        counts.append(len(_loose(ob)["on"]))
    return ob, np.array(counts)


def test_splash():
    """Only a smack splashes, and again the next time they hit. The slider sets how much."""
    physicssmith.register()
    try:
        ob, hard = _smack(((1, 3.0), (9, 0.5), (15, 0.5), (22, 2.5), (29, 0.5), (40, 0.5)))
        check(hard[:8].max() == 0 and hard[10] > 0, f"the splash is not at the hit (frame 9): {np.nonzero(hard)[0][:1] + 1}")
        check((np.diff(hard[11:27]) <= 0).all(), "drops keep appearing without a hit")
        check(hard[31] > hard[27] + 20, f"the second hit gave {hard[31] - hard[27]} drops")
        check(hard.max() <= drops.MOST + 300, f"{hard.max()} drops at a time")
        half = _smack(((1, 3.0), (9, 0.5), (40, 0.5)), end=14, splash=0.4)[1]
        check(0 < half.max() < 0.7 * hard[10], f"the slider does too little: {half.max()} and {hard[10]}")
    finally:
        physicssmith.unregister()


def test_splash_strength():
    """The harder they hit, the more it throws, down to nothing for a slow touch."""
    physicssmith.register()
    try:
        slow, some, hard = (_smack(((1, 0.5 + x), (9, 0.5), (12, 0.5)), end=12)[1].max() for x in (0.05, 0.5, 2.5))
        check(slow == 0 and 0 < some < 0.8 * hard, f"slow {slow}, faster {some}, hard {hard} drops")
    finally:
        physicssmith.unregister()


def test_drops_bake():
    """A bake holds the drops too: scrubbing gives the same, and they are looked for in the scene as it is now."""
    physicssmith.register()
    try:
        scene, a, b, ob, _ = _dripping(50)
        floor = _floor()  # added after the goo: found when baking
        hidden = _floor(-0.5)
        hidden.hide_render = True
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        bpy.ops.physicssmith.goo_bake()
        ids = [o.name for o in drops.lands_on(bpy.context, goo.is_goo)]
        check(floor.name in ids and hidden.name not in ids and ob.name not in ids, f"lands on {ids}")
        scene.frame_set(50)
        d, co = _loose(ob), _verts(ob).copy()
        check(_on(d, floor.name).sum() > 3, "the baked drops did not land on the floor")
        check(_middles(d)[:, 2].min() > -1.01, "the baked drops fell through the floor")
        for f in (3, 44, 12, 50):
            scene.frame_set(f)
        check(np.abs(_verts(ob) - co).max() < 1e-5, "scrubbing a baked goo changes the drops")
        check(len(goo.modifier(ob).bakes) == 2, f"{len(goo.modifier(ob).bakes)} bakes, want strands and drops")
        bpy.ops.physicssmith.goo_clear()
        bpy.data.objects.remove(floor)
        goo.restart(bpy.context, ob)
        check("Plane" not in [o.name for o in drops.lands_on(bpy.context, goo.is_goo)], "a deleted floor is still there")
    finally:
        physicssmith.unregister()


def old_nodes():
    """The node group as it was before 0.5: without the loose drops."""
    t = goo.node_group().copy()
    t.name = "PS Goo Strands v1"
    for it in list(t.interface.items_tree):
        if it.item_type == 'SOCKET' and it.name in ("Drips", "Splash", "Gravity"):
            t.interface.remove(it)
    return t


def test_update():
    """Older goo gets the two sliders by a button and keeps its settings, their keyframes and its strands."""
    physicssmith.register()
    try:
        scene, a, b, ob, _ = _dripping(40)
        md = goo.modifier(ob)
        md.node_group = old_nodes()
        check(goo.input_id(md, "Drips") is None, "the old goo should not have the slider")
        goo.set_input(md, "Sag", 2.2)
        key = f'modifiers["{md.name}"]["{goo.input_id(md, "Thickness")}"]'
        for f, v in ((1, 0.01), (30, 0.03)):
            goo.set_input(md, "Thickness", v)
            ob.keyframe_insert(key, frame=f)
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        bpy.ops.physicssmith.goo_update()
        md = goo.modifier(ob)
        check(abs(md[goo.input_id(md, "Sag")] - 2.2) < 1e-6, "a setting was lost")
        check(md[goo.input_id(md, "Surface B")] == b, "the surface was lost")
        check(md[goo.input_id(md, "Drips")] == 0 and md[goo.input_id(md, "Splash")] == 0, "the new sliders don't start at 0")
        scene.frame_set(30)
        check(abs(md[goo.input_id(md, "Thickness")] - 0.03) < 1e-4, "the keyframes were lost")
        check("PS Goo Strands v1" not in bpy.data.node_groups, "the old node group is left behind")
        _set(ob, "Drips", 1.0)
        _play(scene, 40)
        check(len(_loose(ob)["on"]) > 3, "the updated goo doesn't drip")
        bpy.ops.physicssmith.goo_reset()
        check(md[goo.input_id(md, "Drips")] == 0 and md[goo.input_id(md, "Gravity")] > 9.8, "reset is wrong")
    finally:
        physicssmith.unregister()


def test_drop_size():
    """The same scene twenty times as big, with a character to tell: the same motion, twenty times as big."""
    physicssmith.register()
    try:
        found = []
        for big in (1.0, 20.0):
            scene = _fresh(40)
            a, b = balls()
            arm = bpy.data.objects.new("Arm", bpy.data.armatures.new("Arm"))
            scene.collection.objects.link(arm)
            bpy.context.view_layer.objects.active = arm
            bpy.ops.object.mode_set(mode='EDIT')
            eb = arm.data.edit_bones.new("Bone")
            eb.head, eb.tail = (0, 0, 0), (0, 0, 1.7)
            bpy.ops.object.mode_set(mode='OBJECT')
            a.modifiers.new("Arm", 'ARMATURE').object = arm
            for o in (a, b, arm, _floor()):
                o.matrix_world = Matrix.Scale(big, 4) @ o.matrix_world
            slide(b, ((1, 0.5 * big), (3, 0.5 * big), (12, 4.0 * big)))
            scene.frame_set(2)
            ob = stick(a, b)
            _set(ob, "Drips", 1.0)
            _play(scene, 40)
            d = _loose(ob)
            found.append((len(d["on"]), (d["on"] >= 0).sum(), _middles(d)[:, 2].min() / big))
        (n, down, low), (n2, down2, low2) = found
        check(n > 5 and abs(n - n2) <= 0.3 * n and abs(down - down2) <= 0.4 * n, f"{found}")
        check(abs(low - low2) < 0.05, f"{found}")
        check(math.isclose(goo.modifier(ob)[goo.input_id(goo.modifier(ob), "Gravity")], 196.2, rel_tol=1e-3), "gravity")
    finally:
        physicssmith.unregister()
