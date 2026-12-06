"""Arms and legs: FK chain, IK chain with pole, IK/FK blend and auto-hide, foot roll, fingers, toes."""
from __future__ import annotations

import math

from .common import FINGERS, IK, LIMBS, ROOT, Drive, Roll, Visibility, ik_prop, pole_angle


def build(b, limb: str, s: str):
    R, H = b.R, b.H
    upper, mid, end = (R.get(f"{r}.{s}") for r in LIMBS[limb])
    if not (upper and mid and end):
        return
    size = 0.035 * H if limb == "arm" else 0.05 * H
    fk_coll, ik_coll = f"{limb}_fk", f"{limb}_ik"
    prop = ik_prop(limb, s)

    base = b.ctrl_parent(upper, "RS_torso")
    if limb == "arm" and f"shoulder.{s}" in R:
        base = b.control(f"shoulder.{s}", f"RS_shoulder.{s}", b.ctrl_parent(R[f"shoulder.{s}"], base),
                         "circle_mid", 0.04 * H, "torso", side=s)

    # FK chain: copies of the originals.
    r_up, r_mid, r_end = LIMBS[limb]
    fk = [f"RS_fk_{r}.{s}" for r in LIMBS[limb]]
    b.copy(fk[0], upper, base)
    b.copy(fk[1], mid, fk[0])
    b.copy(fk[2], end, fk[1])
    for name in fk:
        b.show(name, "circle_mid", size, s, fk_coll)

    # Bend direction: the plane the limb already bends in; straight limbs bend elbows back, knees forward.
    e_up, e_mid, e_end = b.eb(upper), b.eb(mid), b.eb(end)
    a, j, w = e_up.head.copy(), e_mid.head.copy(), e_end.head.copy()
    axis = (w - a).normalized()
    off = j - (a + axis * (j - a).dot(axis))
    straight = off.length < 0.01 * (j - a).length
    if not straight:
        bend = off.normalized()
    else:
        d = -b.fwd if limb == "arm" else b.fwd
        bend = (d - axis * d.dot(axis)).normalized()

    # IK chain: joint to joint, so the end effector lands exactly on the wrist/ankle.
    # Blender's IK can't bend a perfectly straight chain, so a straight limb gets a tiny
    # pre-bend here; the originals follow through offset bones, so nothing moves at rest.
    j_ik = j + bend * 0.002 * (j - a).length if straight else j
    ik_up, ik_mid = f"RS_MCH_ik_{r_up}.{s}", f"RS_MCH_ik_{r_mid}.{s}"
    b.new(ik_up, a, j_ik, e_up.roll, base)
    b.new(ik_mid, j_ik, w, e_mid.roll, ik_up)
    b.mch += [ik_up, ik_mid]
    ik_ctrl = f"RS_ik_{r_end}.{s}"
    b.copy(ik_ctrl, end, ROOT)
    b.show(ik_ctrl, "box", 1.3 * size, s, ik_coll, False)
    ik_target = ik_ctrl

    pole_pos = j + bend * (j - a).length
    pole = f"RS_pole_{limb}.{s}"
    b.new(pole, pole_pos, pole_pos + b.up * 0.03 * H, parent=ROOT)
    b.show(pole, "sphere", 0.02 * H, s, ik_coll, False)
    ik_shown = [ik_ctrl, pole]

    toe = R.get(f"toe.{s}") if limb == "leg" else None
    heel_b = None
    if limb == "leg":
        # Foot roll: rotate RS_foot_roll on X. Forward rolls onto the ball (heel lifts, toes stay
        # planted); backward rocks onto the heel (toes lift).
        up, fwd = b.up, b.fwd
        heel = w - up * (w.dot(up) - b.floor) - fwd * 0.01 * H
        ball = b.eb(toe).head.copy() if toe else e_end.tail.copy()
        heel_b, ball_b = f"RS_MCH_heel.{s}", f"RS_MCH_ball.{s}"
        b.oriented(heel_b, heel, fwd, 0.04 * H, ik_ctrl)
        b.oriented(ball_b, ball, fwd, 0.04 * H, heel_b)
        roll = f"RS_foot_roll.{s}"
        b.oriented(roll, heel - fwd * 0.06 * H, fwd, 0.05 * H, ik_ctrl)
        b.show(roll, "circle_mid", 0.025 * H, s, ik_coll)
        b.roll_ctrls.append(roll)
        b.rolls += [Roll(heel_b, roll, 0.0, math.pi / 2), Roll(ball_b, roll, -math.pi / 2, 0.0)]
        ik_target = f"RS_MCH_ik_target.{s}"
        b.copy(ik_target, end, ball_b)
        b.mch += [heel_b, ball_b, ik_target]
        ik_shown.append(roll)
    b.iks.append(IK(ik_mid, ik_target, pole, pole_angle(b.eb(ik_up), b.eb(ik_mid), pole_pos)))
    b.visibility += [Visibility(n, prop, "fk") for n in fk] + [Visibility(n, prop, "ik") for n in ik_shown]

    # Originals: FK first, IK blended over it by the slider.
    b.drive += [
        Drive(upper, fk[0], "RS FK"), Drive(upper, b.follow(upper, ik_up, f"ik_{r_up}.{s}"), "RS IK", prop),
        Drive(mid, fk[1], "RS FK"), Drive(mid, b.follow(mid, ik_mid, f"ik_{r_mid}.{s}"), "RS IK", prop),
        Drive(end, fk[2], "RS FK"), Drive(end, ik_target, "RS IK", prop),
    ]

    # Hand/foot "follow" bone: tracks the final hand/foot, so fingers and toes work in IK and FK.
    follow = f"RS_MCH_{r_end}_follow.{s}"
    b.copy(follow, end, ROOT)
    b.mch.append(follow)
    b.copies.append(Drive(follow, end))
    b.d2c[end] = follow

    if toe:
        # The toe hangs from the foot in FK, but from the heel pivot in IK, so it stays planted
        # when the foot rolls onto the ball.
        t_fk, t_ik, t_par = f"RS_MCH_toe_fk.{s}", f"RS_MCH_toe_ik.{s}", f"RS_MCH_toe_parent.{s}"
        b.copy(t_fk, toe, follow)
        b.copy(t_ik, toe, heel_b)
        b.copy(t_par, toe, ROOT)
        b.mch += [t_fk, t_ik, t_par]
        b.drive += [Drive(t_par, t_fk, "RS FK"), Drive(t_par, t_ik, "RS IK", prop)]
        b.control(f"toe.{s}", f"RS_toe.{s}", t_par, "circle_mid", 0.04 * H, "leg_fk", side=s)

    if limb == "arm":
        for f in FINGERS:
            parent = follow
            for i in (1, 2, 3):
                role = f"{f}_{i:02d}.{s}"
                if role in R:
                    parent = b.control(role, f"RS_{f}_{i:02d}.{s}", parent, "circle_mid", 0.01 * H,
                                       "fingers", side=s)
