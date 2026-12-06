"""Hair and tail: chains, region controls, face dots, baked dynamics, wind and idle sway."""
import math  # noqa: F401
import traceback  # noqa: F401

import bpy  # noqa: F401
from mathutils import Matrix, Vector  # noqa: F401

import rigs  # noqa: F401
import rigsmith  # noqa: F401
from rigsmith.core import REQUIRED, map_skeleton  # noqa: F401
from helpers import _drift, _reset, check, failures, make_armature  # noqa: F401


def test_dynamics():
    from mathutils import Quaternion
    from rigsmith import dynamics, rig
    from rigsmith.core import find_secondary
    bones, _ = rigs.xps_game_rip()
    found = find_secondary(bones, set())
    want_hair = {"head hair 1", "hair base", "gdu hair front l1", "gdu hair front l2", "gdu hair front l3",
                 "gdu hair back low1", "gdu hair back low2", "gdu hair side l"}
    check(set(found.get("hair", [])) == want_hair, f"hair detection: {found.get('hair')}")
    check(found.get("tail") == ["tail 1", "tail 2", "tail 3", "tail 4"], f"tail detection: {found.get('tail')}")

    rigsmith.register()
    try:
        ob = make_armature("Dyn", bones)
        bpy.ops.rigsmith.detect_skeleton()
        st = ob.data.rigsmith
        check(st.item("head").bone == "head neck upper", f"game-rip head is {st.item('head').bone!r}")
        check(sum(it.role == "hair" for it in st.secondary) == 8, "detect didn't store hair chains")
        bpy.ops.rigsmith.rig_character()
        P = ob.pose.bones
        state = rig.state_of(ob)
        dyn = {d: c for g, d, c in state["dynamics"]}
        check(len(dyn) == 7 + 4, f"dyn bones: {len(dyn)}")  # 7 hair bones (the hub gets none) + 4 tail
        hub = next(c for c in (f"RS_hair_{i:03d}" for i in range(1, 20)) if c in P and P[c].parent.name == "RS_head")
        check(bool(hub), "hair hub control should hang from the head control")

        # Rotating the head carries the head mesh bone, face and hair.
        upd = bpy.context.view_layer.update
        P["RS_head"].rotation_mode = 'XYZ'
        P["RS_head"].rotation_euler = (0.6, 0, 0)
        upd()
        for n in ("unused gd head def", "head jaw", "gdu hair front l3"):
            turned = P[n].matrix.to_quaternion().rotation_difference(
                ob.data.bones[n].matrix_local.to_quaternion()).angle
            check(abs(turned - 0.6) < 1e-3, f"head control turned {n} by {turned:.3f}, want 0.6")
        P["RS_head"].rotation_euler = (0, 0, 0)
        upd()

        # Region controls: one per area of hair that has strands, plus a tail master.
        regions = sorted(b.name for b in ob.data.bones if b.name.startswith(("RS_hair_", "RS_tail_"))
                         and not b.name[-1].isdigit())
        check(regions == ["RS_hair_back", "RS_hair_front", "RS_hair_left", "RS_tail_master"],
              f"region controls: {regions}")
        check(not ob.data.collections_all["RS Hair Detail"].is_visible, "per-bone hair controls should start hidden")
        check(ob.data.collections_all["RS Hair"].is_visible, "hair region controls should be visible")

        def moved(n):
            return (P[n].tail - ob.data.bones[n].tail_local).length

        for ctrl, should, shouldnt in (("RS_hair_front", "gdu hair front l3", "gdu hair back low2"),
                                       ("RS_hair_back", "gdu hair back low2", "gdu hair front l3"),
                                       ("RS_hair_left", "gdu hair side l", "gdu hair front l3"),
                                       ("RS_tail_master", "tail 4", "gdu hair side l")):
            P[ctrl].rotation_mode = 'XYZ'
            P[ctrl].rotation_euler = (0.5, 0, 0)
            upd()
            check(moved(should) > 0.01, f"{ctrl} didn't move {should} ({moved(should):.4f})")
            check(moved(shouldnt) < 1e-5, f"{ctrl} moved {shouldnt}")
            # A 3-bone strand curls: every segment turns a little, not just the root.
            if ctrl == "RS_hair_front":
                for seg in ("gdu hair front l1", "gdu hair front l2", "gdu hair front l3"):
                    a = P[seg].matrix.to_quaternion().rotation_difference(
                        ob.data.bones[seg].matrix_local.to_quaternion()).angle
                    check(a > 0.1, f"front strand segment {seg} barely turned ({a:.3f})")
            P[ctrl].rotation_euler = (0, 0, 0)
            upd()

        # Face: one dot per face feature; helpers, pupils and the head-mesh bone get none.
        B_ = ob.data.bones
        def face_dot(pb):
            for c in pb.constraints:
                if c.name == "RS Copy" and c.subtarget in P:
                    t = P[c.subtarget]
                    t = t.parent if t.name.startswith("RS_MCH_off_face") else t
                    if t.name.startswith("RS_face_"):
                        return t.name
            return None
        face_bones = sorted(pb.name for pb in P if not pb.name.startswith("RS_") and face_dot(pb))
        check(face_bones == sorted(["head eyebrow left", "head eyelid upper left", "head lip lower", "head lip upper",
                                    "head lip upper left 3", "head lip upper right 3", "head lip lower left 3",
                                    "head lip lower right 3", "head eyelid lower left", "head eyebrow right",
                                    "head cheek left", "head teeth upper", "head teeth lower"]),
              f"face dots on: {face_bones}")
        lip = face_dot(P["head lip lower"])
        m = P[lip].bone.matrix_local  # armature space
        y, z = m.col[1].xyz, m.col[2].xyz
        check(y.dot(Vector((0, -1, 0))) > 0.99 and z.dot(Vector((0, 0, 1))) > 0.99,
              f"face dot isn't aligned with the face: y={tuple(round(v, 2) for v in y)} "
              f"z={tuple(round(v, 2) for v in z)}")
        check(P[lip].parent.parent.name == "RS_jaw",
              f"lower lip dot hangs from {P[lip].parent.parent.name}, want RS_jaw (through its expr bone)")
        P[lip].location = (0.0, 0.01, 0.0)
        upd()
        check((P["head lip lower"].head - B_["head lip lower"].head_local).length > 0.009, "lip dot doesn't move the lip")
        P[lip].location = (0, 0, 0)
        P["RS_jaw"].rotation_mode = 'XYZ'
        P["RS_jaw"].rotation_euler = (0.4, 0, 0)
        upd()
        check((P["head lip lower"].head - B_["head lip lower"].head_local).length > 0.005, "jaw doesn't carry the lip")
        P["RS_jaw"].rotation_euler = (0, 0, 0)
        upd()

        # The animator's own key on a hair control must survive baking.
        strand = dyn[next(d for d in dyn if "hair" in d)]
        P[strand].rotation_mode = 'QUATERNION'
        P[strand].rotation_quaternion = Quaternion((0, 0, 1), 0.2)
        P[strand].keyframe_insert("rotation_quaternion", frame=1)

        # Head whips round frames 1-8, then holds: hair should lag, overshoot, then settle.
        scene = bpy.context.scene
        P["RS_torso"].keyframe_insert("location", frame=1)
        P["RS_torso"].location = (0.4, 0, 0)
        P["RS_torso"].keyframe_insert("location", frame=8)
        n = dynamics.bake(ob, 1, 60, st.dyn_stiffness, st.dyn_damping, st.dyn_gravity)
        check(n == len(dyn), f"baked {n} of {len(dyn)}")

        def swing(f, d):
            scene.frame_set(f)
            return P[d].rotation_quaternion.angle

        tail_end = max((d for d, c in dyn.items() if "tail" in d), key=lambda d: d)
        a1, a10, a60 = swing(1, tail_end), swing(10, tail_end), swing(60, tail_end)
        print(f"  tail tip swing: frame1={math.degrees(a1):.2f}°, frame10={math.degrees(a10):.2f}°, "
              f"frame60={math.degrees(a60):.2f}°")
        check(a1 < 1e-3, f"dynamics not at rest on the first frame ({a1})")
        check(a10 > math.radians(2), f"tail doesn't lag behind the body ({math.degrees(a10):.2f}°)")
        check(a60 < math.radians(1), f"tail doesn't settle ({math.degrees(a60):.2f}° at 60)")
        scene.frame_set(1)
        check(abs(P[strand].rotation_quaternion.angle - 0.2) < 1e-4, "animator's hair key was lost")
        check(dynamics.has_bake(ob), "has_bake false after baking")

        dynamics.clear(ob)
        check(not dynamics.has_bake(ob), "clear left dynamics keys")
        scene.frame_set(1)
        check(abs(P[strand].rotation_quaternion.angle - 0.2) < 1e-4, "clear removed the animator's key")
        rig.remove(ob)
        check(not [b.name for b in ob.data.bones if b.name.startswith("RS_")], "remove left bones")
    finally:
        rigsmith.unregister()


def test_idle_motion():
    """Still character: wind moves the hair, sway moves the tail, nothing moves without them."""
    from rigsmith import dynamics, rig
    bones, _ = rigs.xps_game_rip()
    rigsmith.register()
    try:
        ob = make_armature("Idle", bones)
        bpy.ops.rigsmith.detect_skeleton()
        bpy.ops.rigsmith.rig_character()
        P, B = ob.pose.bones, ob.data.bones
        scene = bpy.context.scene
        fwd, left, up = Vector((0, -1, 0)), Vector((1, 0, 0)), Vector((0, 0, 1))
        bake = lambda **kw: dynamics.bake(ob, 1, 72, 0.25, 0.5, 0.0, **kw)

        def offset(n, f):
            scene.frame_set(f)
            return P[n].tail - B[n].tail_local

        bake()
        still = max(offset(n, f).length for f in (1, 36, 72) for n in ("gdu hair front l3", "tail 4"))
        check(still < 1e-6, f"no wind/sway but things moved ({still:.6f})")

        # Wind from the front (0°) blows the bangs back; from behind (180°) blows them forward.
        bake(wind=1.0, wind_dir=0.0, turbulence=0.5)
        frames = range(1, 73)
        back = [offset("gdu hair front l3", f).dot(-fwd) for f in frames]
        print(f"  wind 0°: bangs pushed back {min(back) * 100:.1f}-{max(back) * 100:.1f} cm")
        check(min(back) > 0.002, "wind from the front didn't push the bangs back on every frame")
        check(max(back) - min(back) > 0.003, "wind is perfectly steady: no gusts/flutter")
        check(abs(back[1] - back[0]) < 0.01, "pop at the start: warm-up didn't run")
        a = [offset("gdu hair front l3", f).length for f in frames]
        b = [offset("gdu hair back low2", f).length for f in frames]
        corr = sum((x - sum(a) / len(a)) * (y - sum(b) / len(b)) for x, y in zip(a, b))
        check(any(abs(x / max(a) - y / max(b)) > 0.05 for x, y in zip(a, b)) or corr < 0,
              "all strands move in lockstep")
        tail_wind = max(offset("tail 4", f).length for f in frames)
        check(tail_wind > 0.01, "wind should move the tail too")

        bake(wind=1.0, wind_dir=math.pi, turbulence=0.0)
        fw = offset("gdu hair front l3", 36).dot(fwd)
        check(fw > 0.002, f"wind from behind didn't push the bangs forward ({fw:.4f})")

        # Tail sway alone: the tail swishes side to side, the hair stays still.
        bake(sway=1.0, sway_speed=0.5)
        side = [offset("tail 4", f).dot(left) for f in frames]
        print(f"  sway: tail tip side-to-side {min(side) * 100:.1f} to {max(side) * 100:.1f} cm")
        check(min(side) < -0.02 and max(side) > 0.02, "tail doesn't swish both ways")
        hair = max(offset("gdu hair front l3", f).length for f in frames)
        check(hair < 1e-6, f"tail sway moved the hair ({hair:.6f})")
        rig.remove(ob)
    finally:
        rigsmith.unregister()


