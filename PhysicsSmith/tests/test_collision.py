"""Body Collision: shapes fitted to the skin; hair and breasts stay out of them, calmly."""
import bpy
import numpy as np
from mathutils import Matrix, Vector

import body_scene
import physicssmith
from helpers import check, make_armature
from physicssmith import collision, dynamics

HAIR = [f"hair back {i}" for i in range(1, 5)]
BREASTS = ["breast left", "breast right"]


def _character():
    ob = make_armature("A", body_scene.bones())
    body_scene.skin(ob)
    bpy.ops.physicssmith.detect()
    bpy.ops.physicssmith.build()
    bpy.ops.object.mode_set(mode='OBJECT')
    return ob


def _baked(ob, collide, names, last=60):
    """Bake, then per frame: (how deep each bone is in a shape, its place), both in cm."""
    st, P, scene = ob.data.physicssmith, ob.pose.bones, bpy.context.scene
    st.collide = collide
    dynamics.bake_many([(ob, st.bake_settings())], 1, last)
    dyn = {pb.name: c.subtarget for pb in P for c in pb.constraints if c.name == "PS Copy"}
    everyone = collision.bodies([ob])
    contacts = collision.Contacts(ob, everyone, 1.0, dynamics._items(ob, ["hair", "breast"]))
    deep, places = [], []
    for f in range(1, last + 1):
        scene.frame_set(f)
        for body in everyone:
            body.pose()
        contacts.follow()
        now = [contacts._depths(dyn[n], np.array(P[dyn[n]].matrix), Matrix().to_quaternion()) for n in names]
        deep.append([d[1].max() * 100 for d in now])
        places.append([(np.array(P[dyn[n]].matrix.translation) + d[0][0]) * 100 for n, d in zip(names, now)])
    return np.array(deep), np.array(places)


def _jumps(places):
    return np.linalg.norm(np.diff(places, 2, axis=0), axis=2)


def _apart(a, b):
    return np.linalg.norm(a - b, axis=2)


def _sweep(ob, target, back=45):
    """The left hand goes to `target` by frame 20, stays until 30, and leaves."""
    body_scene.aim(ob, "arm left upper", (0.35, -0.30, 1.32), 1)
    away = (0.60, -0.45, 1.30)
    for f, t in ((1, away), (20, target), (30, target), (back, away)):
        body_scene.aim(ob, "arm left lower", t, f)


def test_shapes():
    """Every body part gets a shape of about its own size; hair and meshes put aside get none."""
    physicssmith.register()
    try:
        ob = _character()
        body = collision.Body(ob)
        got = {s.bone: s for s in body.shapes}
        want = {n for n in body_scene.SKIN if not n.startswith("hair")}
        check(set(got) == want, f"shapes for {sorted(got)}")
        check(set(body.strands) == set(HAIR), f"strands: {sorted(body.strands)}")
        for n, s in got.items():
            center, radii = body_scene.SKIN[n]
            off = (Vector(s.frame[:3, 3]) - Vector(center)).length
            long, wide = s.half + s.radii[0], sorted(s.radii[1:])
            real = sorted(radii)
            check(off < 0.01 and 0.8 < long / real[2] < 1.15 and all(0.8 < a / b < 1.1 for a, b in zip(wide, real)),
                  f"{n}: {off:.3f} off, {long:.3f} long, {wide} wide, but really {real}")

        copy = body_scene.skin(ob)
        copy.location.x += 5
        bpy.context.view_layer.update()
        check(abs(collision.Body(ob).size - body.size) < 1e-6, "a copy of the mesh put aside changed the shapes")
    finally:
        physicssmith.unregister()


def test_breasts_touched():
    physicssmith.register()
    try:
        ob = _character()
        deep, _ = _baked(ob, True, BREASTS + HAIR, 20)
        turned = max(abs(k.co[1]) for fc in dynamics._fcurves(ob) if fc.array_index for k in fc.keyframe_points)
        check(turned < 1e-6, f"collision moves a character that stands still ({turned})")

        for label, target, up in (("below", (-0.10, -0.12, 1.20), 1), ("above", (-0.10, -0.12, 1.34), -1)):
            ob = _character()
            _sweep(ob, target, back=36)
            free, without = _baked(ob, False, BREASTS)
            deep, places = _baked(ob, True, BREASTS)
            check(free.max() > 0.5, f"the test's hand from {label} misses")
            check(deep.max() < 0.75 * free.max(), f"hand from {label}: {free.max():.1f} cm deep, {deep.max():.1f} with")
            rise = (places - without)[25, 0, 2] * up
            check(rise > 0.4, f"a hand from {label} moves the breast {rise:.2f} cm away from it")
            check(_jumps(places)[23:28].max() < 0.05, f"restless under a still hand: {_jumps(places)[23:28].max():.2f}")
            check(_apart(places, without)[-1].max() < 0.3, "the breast doesn't come back")
            swing = (places - without)[33:50, 0, 2] * up
            check(swing.min() < -0.05, f"no spring back after the hand from {label}: {swing.min():.2f}")

        # An arm right through both: no jumps, and back to normal after.
        ob = _character()
        _sweep(ob, (-0.10, -0.08, 1.27))
        _, places = _baked(ob, True, BREASTS)
        check(_jumps(places).max() < 2.5 and _jumps(places)[23:28].max() < 0.05,
              f"jumps {_jumps(places).max():.1f} cm with an arm going through")

        # A run: no hands near, so the bounce is the same as without.
        ob = _character()
        root = ob.pose.bones["root"]
        for f, y in ((1, 0), (8, .25), (16, 0), (24, .25), (32, 0)):
            root.location.y = y
            root.keyframe_insert("location", frame=f)
        _, without = _baked(ob, False, BREASTS)
        _, places = _baked(ob, True, BREASTS)
        check(_apart(places, without).max() < 1e-3, f"collision changes the bounce: {_apart(places, without).max():.2f}")
    finally:
        physicssmith.unregister()


def _nod(ob):
    head, root = ob.pose.bones["head"], ob.pose.bones["root"]
    head.rotation_mode = 'XYZ'
    for f, a in ((1, 0), (10, .5), (20, .5), (32, -.3), (44, 0)):
        head.rotation_euler = (-a, 0, 0)
        head.keyframe_insert("rotation_euler", frame=f)
    for f, z in ((1, 0), (12, -.35), (24, .25), (36, 0)):
        root.location = (0, 0, z)
        root.keyframe_insert("location", frame=f)


def test_hair_on_body():
    physicssmith.register()
    try:
        for scale in (1.0, 0.01):  # 0.01: a model imported in centimeters
            ob = _character()
            ob.matrix_world = Matrix.Scale(scale, 4)
            ob.parent = None
            for o in bpy.context.scene.objects:
                if o.type == 'MESH':
                    o.matrix_world = ob.matrix_world
            _nod(ob)
            free, without = _baked(ob, False, HAIR)
            deep, places = _baked(ob, True, HAIR)
            check(free.max() > 5, "the test's ponytail doesn't reach the back")
            check(deep.max() < 0.5, f"the ponytail sinks {deep.max():.1f} cm into the body ({free.max():.1f} without)")
            check(_jumps(places).max() < 1.6 * _jumps(without).max(),
                  f"the ponytail jumps: {_jumps(places).max():.1f} cm, {_jumps(without).max():.1f} without")
            check(_apart(places, without)[-1].max() < 0.3, "the ponytail doesn't settle in its place")

        # Smaller shapes let it further in.
        ob.data.physicssmith.collide_size = 0.5
        thin, _ = _baked(ob, True, HAIR)
        check(deep.max() + 1 < thin.max() < free.max(), f"size does nothing: {thin.max():.1f} cm")
    finally:
        physicssmith.unregister()


def test_someone_else():
    """Another character's hand, of another size and somewhere else, pushes the hair; not when it's hidden."""
    physicssmith.register()
    try:
        ob = _character()
        other = make_other(ob)
        free, without = _baked(ob, False, HAIR)
        deep, places = _baked(ob, True, HAIR)
        check(free.max() > 2, f"the test's other hand misses ({free.max():.1f})")
        check(deep.max() < 0.35 * free.max(), f"someone's hand: {free.max():.1f} cm deep, {deep.max():.1f} with")
        check(_jumps(places).max() < 6, f"hair jumps {_jumps(places).max():.1f} cm at someone's hand")
        other.hide_set(True)
        _, places = _baked(ob, True, HAIR)
        check(_apart(places, without).max() < 1e-3, "a hidden character still pushes")
    finally:
        physicssmith.unregister()


def make_other(ob):
    other = bpy.data.objects.new("B", bpy.data.armatures.new("B"))
    bpy.context.scene.collection.objects.link(other)
    bpy.context.view_layer.objects.active = other
    bpy.ops.object.mode_set(mode='EDIT')
    for n, parent, head, tail in body_scene.BONES:
        eb = other.data.edit_bones.new(n)
        eb.head, eb.tail = head, tail
        if parent:
            eb.parent = other.data.edit_bones[parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    other.matrix_world = Matrix.Translation((0, 0.62, -0.25)) @ Matrix.Scale(1.2, 4)
    body_scene.skin(other)
    bpy.context.view_layer.update()
    bpy.context.view_layer.objects.active = ob
    inv = other.matrix_world.inverted()
    body_scene.aim(other, "arm left upper", inv @ Vector((0.42, 0.34, 1.35)), 1)
    for f, t in ((1, (0.75, 0.25, 1.35)), (20, (-0.30, -0.02, 1.33)), (35, (0.75, 0.25, 1.35))):
        body_scene.aim(other, "arm left lower", inv @ Vector(t), f)
    return other


def test_odd_bodies():
    """No skin, hair without skin, and a bone scaled to nothing: it bakes, and the keys are numbers."""
    physicssmith.register()
    try:
        for kind in ("no skin", "bald", "shrunk"):
            ob = _character()
            if kind != "shrunk":
                bpy.data.objects.remove(next(o for o in bpy.context.scene.objects if o.type == 'MESH'))
            if kind == "bald":
                body_scene.skin(ob, {n for n in body_scene.SKIN if not n.startswith("hair")})
            if kind == "shrunk":
                ob.pose.bones["spine upper"].scale = (0, 0, 0)
                ob.pose.bones["spine upper"].keyframe_insert("scale", frame=20)
                ob.pose.bones["spine upper"].scale = (1, 1, 1)
                ob.pose.bones["spine upper"].keyframe_insert("scale", frame=1)
            _nod(ob)
            st = ob.data.physicssmith
            free = max(_baked(ob, False, HAIR)[0].max(), 0) if kind == "bald" else 0
            st.collide = True
            dynamics.bake_many([(ob, st.bake_settings())], 1, 40)
            values = [k.co[1] for fc in dynamics._fcurves(ob) for k in fc.keyframe_points]
            check(np.isfinite(values).all() and max(map(abs, values)) < 10, f"{kind}: broken keys")
            if kind == "bald":
                deep = _baked(ob, True, HAIR)[0].max()
                check(free > 3 and deep < 0.5, f"hair without skin sinks in {deep:.1f} cm ({free:.1f} without)")
    finally:
        physicssmith.unregister()
