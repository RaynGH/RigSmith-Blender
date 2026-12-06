"""Run with Blender, headless:

    blender --background --factory-startup --python tests/run_tests.py

Exits with code 1 if anything fails.
"""
import math
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import rigs  # noqa: E402
import rigsmith  # noqa: E402
from rigsmith.core import REQUIRED, map_skeleton  # noqa: E402

failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


def test_conventions():
    print(f"\n{'Convention':<14}{'Detected as':<30}{'Core':>7}{'All roles':>12}  Wrong")
    for label, fn in rigs.CONVENTIONS.items():
        bones, expected = fn()
        res = map_skeleton(bones)
        wrong = [f"{r}: got {res.roles.get(r)!r}, want {b!r}"
                 for r, b in expected.items() if res.roles.get(r) not in (b, None)]
        wrong += [f"{r}: got {b!r}, want nothing"
                  for r, b in res.roles.items() if b and r != "body_root" and r not in expected]
        missed = [r for r in expected if not res.roles.get(r)]
        core = sum(bool(res.roles.get(r)) for r in REQUIRED)
        hit = len(expected) - len(missed)
        print(f"{label:<14}{res.convention:<30}{core:>4}/{len(REQUIRED)}{hit:>6}/{len(expected):<5}  {len(wrong)}")
        for w in wrong:
            print("    WRONG", w)
        if label != "Unnamed":
            for m in missed:
                print("    missed", m)
            check(not missed, f"{label}: missed {missed}")
        for w in res.warnings:
            print("    warn:", w)
        check(not wrong, f"{label}: wrong mappings {wrong}")


def make_armature(name, bones, matrix=Matrix()):
    arm = bpy.data.armatures.new(name)
    ob = bpy.data.objects.new(name, arm)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    inv = matrix.inverted()
    bpy.ops.object.mode_set(mode='EDIT')
    for b in bones:
        eb = arm.edit_bones.new(b.name)
        eb.head = inv @ __import__("mathutils").Vector(b.head)
        eb.tail = inv @ __import__("mathutils").Vector(b.tail)
        eb.use_deform = b.deform
    for b in bones:
        if b.parent:
            arm.edit_bones[b.name].parent = arm.edit_bones[b.parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    ob.matrix_world = matrix
    return ob


def test_in_blender():
    rigsmith.register()
    try:
        # An FBX-style import: Y-up bones inside an object rotated 90° on X.
        bones, expected = rigs.mixamo()
        rot = Matrix.Rotation(math.radians(90), 4, 'X')
        ob = make_armature("FBXImport", bones, rot)
        res = bpy.ops.rigsmith.detect_skeleton()
        check(res == {'FINISHED'}, f"detect_skeleton returned {res}")
        st = ob.data.rigsmith
        got = {it.role: it.bone for it in st.mapping}
        bad = {r: (got.get(r), b) for r, b in expected.items() if got.get(r) != b}
        check(not bad, f"rotated armature mapping differs: {bad}")
        check(not [w.text for w in st.warnings], f"unexpected warnings: {[w.text for w in st.warnings]}")
        check(st.convention == "Mixamo", f"convention {st.convention}")

        bpy.ops.rigsmith.select_bone(bone="mixamorig:LeftForeArm")
        check(ob.mode == 'POSE' and ob.data.bones.active.name == "mixamorig:LeftForeArm", "select_bone")
        bpy.ops.rigsmith.select_mapped()
        sel = {b.name for b in ob.data.bones if b.select}
        check(sel == {b for b in got.values() if b}, "select_mapped selects exactly the mapped bones")
        bpy.ops.object.mode_set(mode='OBJECT')

        # A model facing +Y (left bones on -X) should be flagged.
        ob2 = make_armature("Backwards", rigs.vroid()[0])
        ob2.matrix_world = Matrix.Rotation(math.radians(180), 4, 'Z')
        bpy.context.view_layer.update()
        bpy.ops.rigsmith.detect_skeleton()
        check(any("+Y" in w.text for w in ob2.data.rigsmith.warnings), "facing +Y warning missing")
        print("\nBlender integration: operators ran, notes:", [n.text for n in st.notes])
    finally:
        rigsmith.unregister()
    check(not hasattr(bpy.types.Armature, "rigsmith"), "unregister left the property behind")


def _reset(ob):
    from rigsmith import rig
    for pb in ob.pose.bones:
        pb.matrix_basis = Matrix()
    root = ob.pose.bones.get(rig.ROOT)
    if root:
        for k in list(root.keys()):
            if k.startswith("ik_"):
                root[k] = 0.0
    bpy.context.view_layer.update()


def _drift(ob, names):
    """Largest distance between a bone's posed and rest position (head and tail)."""
    worst = 0.0
    for n in names:
        pb, b = ob.pose.bones[n], ob.data.bones[n]
        worst = max(worst, (pb.head - b.head_local).length, (pb.tail - b.tail_local).length)
    return worst


def check_rig(label, ob, up, fwd):
    from rigsmith import rig
    upd = bpy.context.view_layer.update
    P = ob.pose.bones
    R = rig.mapping_of(ob)
    originals = [b.name for b in ob.data.bones if not b.get(rig.TAG)]
    n_before = len(originals)
    H = max((ob.data.bones[n].head_local.dot(up) for n in originals)) - min(
        (ob.data.bones[n].head_local.dot(up) for n in originals))
    tol = 1e-4 * H

    # A pre-existing constraint on a mapped bone (like MMD's knee IK) must be muted, then restored.
    pre = P[R["shin.L"]].constraints.new('COPY_ROTATION')
    pre.name = "Model's own"
    rig.generate(ob)
    check(pre.mute, f"{label}: existing constraint not muted")

    # Nothing moves at rest, in FK or IK.
    for ik in (0.0, 1.0):
        _reset(ob)
        for k in [k for k in P[rig.ROOT].keys() if k.startswith("ik_")]:
            P[rig.ROOT][k] = ik
        upd()
        d = _drift(ob, originals)
        check(d < tol, f"{label}: bones drift {d:.6f} at rest with IK={ik}")

    # FK: rotating the FK upper arm moves the hand; original matches the control.
    _reset(ob)
    fk = P["RS_fk_upper_arm.L"]
    fk.rotation_mode = 'XYZ'
    fk.rotation_euler = (0.5, 0.3, 0.2)
    upd()
    hand = P[R["hand.L"]]
    check((hand.head - ob.data.bones[R["hand.L"]].head_local).length > 0.02 * H, f"{label}: FK arm didn't move hand")
    same = all(abs(a - b) < 1e-4 for ra, rb in zip(P[R["upper_arm.L"]].matrix, fk.matrix) for a, b in zip(ra, rb))
    check(same, f"{label}: original upper arm doesn't match FK control")

    # IK arm: hand reaches the control; elbow bends toward the pole (backwards).
    _reset(ob)
    P[rig.ROOT]["ik_arm.L"] = 1.0
    ctrl = P["RS_ik_hand.L"]
    sh = ob.data.bones[R["upper_arm.L"]].head_local
    delta = (sh - ctrl.head) * 0.35
    ctrl.matrix = Matrix.Translation(delta) @ ctrl.matrix
    upd()
    check((hand.head - ctrl.head).length < 1e-3 * H, f"{label}: IK hand off target by {(hand.head - ctrl.head).length:.4f}")
    elbow = P[R["forearm.L"]].head - ob.data.bones[R["forearm.L"]].head_local
    check(elbow.dot(-fwd) > 0.01 * H, f"{label}: elbow didn't bend backwards ({elbow.dot(-fwd):.4f})")

    # IK leg: lifting the foot bends the knee forward.
    _reset(ob)
    P[rig.ROOT]["ik_leg.L"] = 1.0
    foot = P["RS_ik_foot.L"]
    foot.matrix = Matrix.Translation(up * 0.15 * H) @ foot.matrix
    upd()
    knee = P[R["shin.L"]].head - ob.data.bones[R["shin.L"]].head_local
    check(knee.dot(fwd) > 0.01 * H, f"{label}: knee didn't bend forward ({knee.dot(fwd):.4f})")
    check((P[R["foot.L"]].head - foot.head).length < 1e-3 * H, f"{label}: IK foot off target")

    # Torso carries everything above the legs, including unmapped bones.
    _reset(ob)
    P["RS_torso"].matrix = Matrix.Translation(up * 0.1 * H) @ P["RS_torso"].matrix
    upd()
    for n in (R["head"], "test_hair"):
        moved = (P[n].head - ob.data.bones[n].head_local).dot(up)
        check(abs(moved - 0.1 * H) < tol * 10, f"{label}: torso moved {n} by {moved:.4f}, want {0.1 * H:.4f}")

    # Snapping keeps the pose.
    for limb, r_mid, r_end in (("arm", "forearm", "hand"), ("leg", "shin", "foot")):
        _reset(ob)
        a = P[f"RS_fk_{'upper_arm' if limb == 'arm' else 'thigh'}.L"]
        b = P[f"RS_fk_{r_mid}.L"]
        a.rotation_mode = b.rotation_mode = 'XYZ'
        a.rotation_euler = (0.4, 0.2, 0.3)
        b.rotation_euler = (0.9, 0.0, 0.0)
        upd()
        before = [P[R[f"{r}.L"]].head.copy() for r in (r_mid, r_end)] + [P[R[f"{r_end}.L"]].tail.copy()]
        for to in ("IK", "FK", "IK"):
            rig.snap(ob, limb, "L", to)
            after = [P[R[f"{r}.L"]].head for r in (r_mid, r_end)] + [P[R[f"{r_end}.L"]].tail]
            err = max((x - y).length for x, y in zip(before, after))
            check(err < 2e-3 * H, f"{label}: {limb} snap to {to} moved the limb by {err:.4f}")

    # IK controls show only in IK, FK controls only in FK.
    def hidden(n):
        return ob.data.bones[n].hide
    for ik, want_fk_hidden in ((0.0, False), (1.0, True)):
        _reset(ob)
        P[rig.ROOT]["ik_arm.L"] = ik
        P[rig.ROOT]["ik_leg.L"] = ik
        rig.refresh(ob)
        for fk_b, ik_b in (("RS_fk_upper_arm.L", "RS_ik_hand.L"), ("RS_fk_thigh.L", "RS_foot_roll.L")):
            check(hidden(fk_b) == want_fk_hidden and hidden(ik_b) != want_fk_hidden,
                  f"{label}: IK={ik}: {fk_b} hidden={hidden(fk_b)}, {ik_b} hidden={hidden(ik_b)}")

    # Foot roll: forward lifts the heel around the ball with the toe planted; backward lifts the toes.
    _reset(ob)
    P[rig.ROOT]["ik_leg.L"] = 1.0
    roll = P["RS_foot_roll.L"]
    ankle0 = ob.data.bones[R["foot.L"]].head_local
    toe0 = ob.data.bones[R["toe.L"]].tail_local if "toe.L" in R else None
    roll.rotation_euler = (-0.5, 0, 0)
    upd()
    rise = (P[R["foot.L"]].head - ankle0).dot(up)
    check(rise > 0.01 * H, f"{label}: rolling onto the ball didn't lift the heel ({rise:.4f})")
    if toe0 is not None:
        drift_t = abs((P[R["toe.L"]].tail - toe0).dot(up))
        check(drift_t < 0.005 * H, f"{label}: toe tip left the ground on ball roll ({drift_t:.4f})")
    roll.rotation_euler = (0.5, 0, 0)
    upd()
    if toe0 is not None:
        lift = (P[R["toe.L"]].tail - toe0).dot(up)
        check(lift > 0.01 * H, f"{label}: rocking back didn't lift the toes ({lift:.4f})")
    roll.rotation_euler = (0, 0, 0)

    # Reset Pose puts every control back.
    P["RS_torso"].location = (0.1, 0.2, 0.3)
    P["RS_fk_upper_arm.L"].rotation_euler = (0.4, 0.4, 0.4)
    P["RS_ik_foot.L"].location = (0.1, 0, 0)
    rig.reset_pose(ob)
    P[rig.ROOT]["ik_leg.L"] = 1.0
    upd()
    d = _drift(ob, originals)
    check(d < tol, f"{label}: reset pose left drift {d:.5f}")

    # Update Rig keeps the pose on screen: keyed and unkeyed controls, with no frame change needed.
    bpy.context.scene.frame_set(1)
    P["RS_torso"].location = (0, 0, 0.05)
    P["RS_torso"].keyframe_insert("location", frame=1)
    arm = P["RS_fk_upper_arm.L"]
    arm.rotation_mode = 'XYZ'
    arm.rotation_euler = (0.3, 0.2, 0.1)  # not keyed
    P["RS_ik_foot.L"].location = (0.0, 0.0, 0.03)  # not keyed
    P[rig.ROOT]["ik_leg.L"] = 1.0
    upd()
    before = {n: (P[n].head.copy(), P[n].tail.copy()) for n in originals}
    rig.update(ob)
    P = ob.pose.bones
    check(rig.has_rig(ob) and abs(P["RS_torso"].location.z - 0.05) < 1e-6,
          f"{label}: update lost the torso key ({P['RS_torso'].location.z if 'RS_torso' in P else 'no torso'})")
    check(tuple(round(v, 6) for v in P["RS_fk_upper_arm.L"].rotation_euler) == (0.3, 0.2, 0.1),
          f"{label}: update lost an unkeyed pose")
    moved = max(max((P[n].head - h).length, (P[n].tail - t).length) for n, (h, t) in before.items())
    check(moved < tol * 10, f"{label}: the character changed pose through Update Rig (moved {moved:.5f})")
    check(pre.mute, f"{label}: update unmuted the model's own constraint")
    if ob.animation_data and ob.animation_data.action:
        ob.animation_data.action = None
    _reset(ob)

    # Remove restores the armature.
    _reset(ob)
    rig.remove(ob)
    left = [b.name for b in ob.data.bones if b.name.startswith("RS_")]
    check(not left and len(ob.data.bones) == n_before, f"{label}: remove left bones {left[:5]}")
    rs_cons = [(pb.name, c.name) for pb in P for c in pb.constraints if c.name.startswith("RS ")]
    check(not rs_cons, f"{label}: remove left constraints {rs_cons[:3]}")
    check(not (ob.animation_data and len(ob.animation_data.drivers)), f"{label}: remove left drivers")
    check(not pre.mute, f"{label}: model's own constraint not restored")
    check(not any(b.hide for b in ob.data.bones), f"{label}: bones left hidden")
    check(not [c.name for c in ob.data.collections_all if c.name.startswith("RS ")], f"{label}: collections left")
    pre_owner = P[R["shin.L"]]
    pre_owner.constraints.remove(pre)


def test_rig():
    rigsmith.register()
    try:
        cases = [(label, fn, Matrix()) for label, fn in rigs.CONVENTIONS.items() if label != "Unnamed"]
        cases.append(("Mixamo FBX-rotated", rigs.mixamo, Matrix.Rotation(math.radians(90), 4, 'X')))
        for label, fn, mw in cases:
            bones, expected = fn()
            bones.append(type(bones[0])("test_hair", expected["head"], (0, 0.05, 1.8), (0, 0.1, 1.65), True))
            ob = make_armature("Rig_" + label, bones, mw)
            bpy.ops.rigsmith.detect_skeleton()
            inv = mw.inverted().to_3x3()
            up = (inv @ Vector((0, 0, 1))).normalized()
            fwd = (inv @ Vector((0, -1, 0))).normalized()
            n_fail = len(failures)
            try:
                check_rig(label, ob, up, fwd)
            except Exception:
                failures.append(f"{label}: crashed\n{traceback.format_exc()}")
            if ob.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            print(f"  rig {label:<20} {'ok' if len(failures) == n_fail else 'FAILED'}")
    finally:
        rigsmith.unregister()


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


def test_face_board():
    from rigsmith import face_board as fb, rig
    bones, _ = rigs.xps_game_rip()
    rigsmith.register()
    try:
        ob = make_armature("Board", bones)
        # A mesh with shape keys, bound to the armature, like a model with expressions.
        me = bpy.data.meshes.new("Face")
        me.from_pydata([(0, -0.1, 1.6), (0.01, -0.1, 1.6), (0, -0.1, 1.61)], [], [(0, 1, 2)])
        mob = bpy.data.objects.new("Face", me)
        bpy.context.scene.collection.objects.link(mob)
        mod = mob.modifiers.new("Armature", 'ARMATURE')
        mod.object = ob
        for k in ("Basis", "Blink_L", "eyeBlinkRight", "smile", "あ", "瞳小", "random thing"):
            mob.shape_key_add(name=k)

        bpy.context.view_layer.objects.active = ob
        bpy.ops.rigsmith.rig_character()
        P, B = ob.pose.bones, ob.data.bones
        upd = lambda: rig.refresh(ob)
        state = rig.state_of(ob)
        knobs = state["knobs"]
        check(len(knobs) == 11 and all(B[f].hide_select for f in state["frames"]), f"board knobs: {sorted(knobs)}")
        check(state.get("pupils") == ["head pupil left"], f"pupil bones: {state.get('pupils')}")
        # Every frame carries its name, drawn as text above the box.
        for f in state["frames"]:
            shape = P[f].custom_shape
            check(shape is not None and shape.name.startswith("WGT-RS_text:") and len(shape.data.vertices) > 30,
                  f"{f} has no label ({shape.name if shape else None})")
        check(P["RS_board_frame_jaw"].custom_shape.name.endswith(":JAW"), "jaw frame label")
        # Labels must read left-to-right from the FRONT (camera at -Y looking +Y: viewer's right = +X).
        for f in ("RS_board_frame_jaw", "RS_board_frame_brow.L", "RS_board_frame_teeth.lower"):
            rot = B[f].matrix_local.to_3x3()
            text = [rot @ v.co for v in P[f].custom_shape.data.vertices if v.co.z > 1.1]
            q = max(len(text) // 4, 1)
            first = sum(v.x for v in text[:q]) / q
            last = sum(v.x for v in text[-q:]) / q
            check(first < last, f"{f}: label reads right-to-left from the front ({first:.3f} vs {last:.3f})")
        linked = sorted((k, c) for _, k, c in state["shape_links"])
        check(linked == [("Blink_L", "eyeBlink_L"), ("eyeBlinkRight", "eyeBlink_R"),
                         ("smile", "mouthSmile_L+mouthSmile_R"), ("あ", "jawOpen"), ("瞳小", "pupilShrink")],
              f"shape key links: {linked}")

        deps = bpy.context.evaluated_depsgraph_get

        def chan(ch):
            return ob.evaluated_get(deps()).pose.bones[fb.BOARD][ch]

        def key(name):
            return me.shape_keys.evaluated_get(deps()).key_blocks[name].value

        def moved(n):
            return P[n].head - B[n].head_local

        def knob(name, x=0.0, z=0.0):
            for k in knobs:
                P[k].location = (0, 0, 0)
            if name:
                P[f"RS_board_{name}"].location = (x, 0, z)
            upd()

        r = knobs["RS_board_corner.L"][1]
        left, up = Vector((1, 0, 0)), Vector((0, 0, 1))
        knob("corner.L", z=10 * r)  # past the limit
        check(abs(chan("mouthSmile_L") - 1) < 1e-6 and chan("mouthFrown_L") == 0,
              f"smile knob -> channel: smile={chan('mouthSmile_L')} frown={chan('mouthFrown_L')} "
              f"knob z={P['RS_board_corner.L'].location.z} r={r} "
              f"invalid drivers={[fc.data_path for fc in ob.animation_data.drivers if not fc.driver.is_valid][:4]}")
        c = moved("head lip upper left 3")
        check(c.dot(up) > 0.002 and c.dot(left) > 0, f"smile L didn't lift the left corner up/out ({c})")
        check(moved("head lip upper right 3").length < 1e-6, "smile L moved the right corner")
        check(abs(key("smile") - 0.5) < 1e-4, f"'smile' key should be half (one side): {key('smile')}")

        knob("corner.L", x=-r)  # outward for the left corner = toward the character's left
        check(chan("mouthStretch_L") > 0.99, "corner outward should be stretch")
        knob("jaw", z=-r)
        check(moved("head lip lower").dot(up) < -0.003, "jaw knob down didn't open the jaw")
        check(abs(key("あ") - 1) < 1e-4, "'あ' should follow jawOpen")
        knob("jaw", x=-r)
        check(moved("head lip lower").dot(left) > 0.001, "jawLeft should swing the jaw to the character's left")

        up_lid, low_lid = "head eyelid upper left", "head eyelid lower left"
        gap0 = (B[up_lid].head_local - B[low_lid].head_local).length
        knob("blink.L", z=-r)
        gap = (P[up_lid].head - P[low_lid].head).length
        check(gap < 0.2 * gap0, f"blink L left the lids {gap / gap0:.0%} open")
        check(abs(key("Blink_L") - 1) < 1e-4 and key("eyeBlinkRight") < 1e-6,
              f"blink shape keys: Blink_L={key('Blink_L')} eyeBlinkRight={key('eyeBlinkRight')}")
        def pupil_scale():
            return P["head pupil left"].matrix.to_scale().x / B["head pupil left"].matrix_local.to_scale().x
        for z, want in ((-r, 0.5), (0.0, 1.0), (r, 1.5), (-0.5 * r, 0.75)):
            knob("pupils", z=z)
            check(abs(pupil_scale() - want) < 1e-3, f"PUPILS at {z / r:+.1f}: pupil scale {pupil_scale():.3f}, want {want}")
        knob("pupils", z=-r)
        check(abs(key("瞳小") - 1) < 1e-4, "'瞳小' should follow the PUPILS slider down")
        knob("teeth.upper", z=r)
        check(moved("head teeth upper").dot(up) > 0.001 and moved("head teeth lower").length < 1e-6,
              "TEETH UP knob should move only the upper teeth")
        knob("teeth.lower", x=-r)
        check(moved("head teeth lower").dot(left) > 0.0005, "TEETH LOW knob sideways")
        knob("brow.R", z=r)
        check(moved("head eyebrow right").dot(up) > 0.002 and moved("head eyebrow left").length < 1e-6,
              "brow R up")
        knob(None)
        d = max(moved(n).length for n in B.keys() if not n.startswith("RS_"))
        check(d < 1e-5, f"face moved with the board at rest ({d})")

        # Record: pose a dot, save it as mouthUp, and the mouth knob reproduces it.
        lip_dot = next(dot for o, (dot, e) in state["face"].items() if o == "head lip upper")
        P[lip_dot].location = (0, 0, 0.01)  # local Z = up
        upd()
        fb.record(ob, rig.state_of(ob), "mouthUp")
        upd()
        check(P[lip_dot].location.length < 1e-9 and moved("head lip upper").length < 1e-6, "record didn't reset")
        knob("mouth", z=r)
        check(abs(moved("head lip upper").dot(up) - 0.01) < 1e-5, "recorded mouthUp not reproduced")
        check(moved("head lip upper left 3").length < 1e-6, "recorded expression should replace the automatic one")
        rig.update(ob)
        P = ob.pose.bones
        knob("mouth", z=r)
        check(abs(moved("head lip upper").dot(up) - 0.01) < 1e-5, "update lost the recorded expression")
        fb.reset(ob, rig.state_of(ob), "mouthUp")
        upd()
        check(moved("head lip upper left 3").dot(up) > 0.0005, "reset didn't restore the automatic mouthUp")
        knob(None)

        rig.remove(ob)
        check(not (me.shape_keys.animation_data and len(me.shape_keys.animation_data.drivers)),
              "remove left shape-key drivers")
        check(not (ob.animation_data and len(ob.animation_data.drivers)), "remove left object drivers")
    finally:
        rigsmith.unregister()


for t in (test_conventions, test_in_blender, test_rig, test_dynamics, test_idle_motion, test_face_board):
    try:
        t()
    except Exception:
        failures.append(f"{t.__name__} crashed:\n{traceback.format_exc()}")

print()
if failures:
    print(f"FAILED ({len(failures)})")
    for f in failures:
        print(" -", f)
    sys.exit(1)
print("ALL TESTS PASSED")
sys.exit(0)
