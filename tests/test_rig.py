"""The control rig on every convention: rest, FK/IK, roll, auto-hide, snap, reset, update, remove."""
import math  # noqa: F401
import traceback  # noqa: F401

import bpy  # noqa: F401
from mathutils import Matrix, Vector  # noqa: F401

import rigs  # noqa: F401
import rigsmith  # noqa: F401
from rigsmith.core import REQUIRED, map_skeleton  # noqa: F401
from helpers import _drift, _reset, check, failures, make_armature  # noqa: F401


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


