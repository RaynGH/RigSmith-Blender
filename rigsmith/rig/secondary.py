"""Hair, tail and breasts.

Per bone, top to bottom:  region MCH -> control (hidden "detail") -> dyn bone -> next segment.
  * A few region controls (hair: front/left/right/back/top; tail: one master; breasts: one each) are what
    the animator normally uses. Each strand segment's region MCH copies its region control's rotation,
    divided by the strand length, so a strand curls along its length.
  * Per-bone controls stay available in the hidden "Detail" collection for fine tweaks.
  * Dyn bones are what baked dynamics rotate, so the animator's keys are never touched.
Hubs (a bone 2+ strands hang from, like "hair base") get a plain control that moves them all.
"""
from __future__ import annotations

from mathutils import Vector

from .common import Drive, Region


def _regions(b, group, strands):
    """Which region control each strand belongs to, and that region's outward direction."""
    up, fwd = b.up, b.fwd
    left = up.cross(fwd)  # character's left
    if group == "breast":  # one control per breast, pointing the way the breast does
        out, dirs = [], {}
        for s in strands:
            side = (b.eb(s[-1]).tail - b.eb(s[0]).head).dot(left) + b.eb(s[0]).head.dot(left)
            region = "left" if side > 1e-6 else "right" if side < -1e-6 else "mid"
            d = b.eb(s[-1]).tail - b.eb(s[0]).head
            d = d.normalized() if d.length > 1e-6 else fwd
            dirs[region] = (dirs[region] + d).normalized() if region in dirs else d
            out.append(region)
        return out, dirs
    if group != "hair":
        d = sum((b.eb(s[-1]).tail - b.eb(s[0]).head for s in strands), Vector())
        d = d.normalized() if d.length > 1e-6 else -fwd
        return ["master"] * len(strands), {"master": d}
    center = sum((b.eb(s[0]).head for s in strands), Vector()) / len(strands)
    dirs = {"front": fwd, "back": -fwd, "left": left, "right": -left, "top": up}
    out = []
    for s in strands:
        d = sum((b.eb(n).tail for n in s), Vector()) / len(s) - center
        f, side, u = d.dot(fwd), d.dot(left), d.dot(up)
        if u > 1.2 * max(abs(f), abs(side)):
            out.append("top")
        elif abs(f) >= abs(side):
            out.append("front" if f > 0 else "back")
        else:
            out.append("left" if side > 0 else "right")
    return out, dirs


def build(b, groups: dict[str, list[str]]):
    H = b.H

    def depth(n):
        d, p = 0, b.eb(n).parent
        while p is not None:
            d, p = d + 1, p.parent
        return d

    for group, members in groups.items():
        members = sorted((m for m in members if m in b.arm.edit_bones and m not in b.d2c), key=depth)
        if not members:
            continue
        s = set(members)
        parent_of, kids = {}, {}
        for n in members:
            p = b.eb(n).parent
            while p is not None and p.name not in s:
                p = p.parent
            parent_of[n] = p.name if p else None
            if p:
                kids[p.name] = kids.get(p.name, 0) + 1
        hubs = {n for n in members if kids.get(n, 0) >= 2}

        # Strands: runs of non-hub bones; a new strand starts below a hub or outside the group.
        strands, strand_of = [], {}
        for n in members:
            if n in hubs:
                continue
            hp = parent_of[n]
            if hp is None or hp in hubs or hp not in strand_of:
                strands.append([n])
                strand_of[n] = len(strands) - 1
            else:
                strand_of[n] = strand_of[hp]
                strands[strand_of[n]].append(n)

        # Region controls, parented where the group hangs from (head for hair, hips for a tail).
        region_parent = b.ctrl_parent(members[0], "RS_torso")
        region_of, dirs = _regions(b, group, strands) if strands else ([], {})
        region_ctrl = {}
        for region in sorted(set(region_of)):
            idx = [i for i, r in enumerate(region_of) if r == region]
            d = dirs[region]
            if group == "hair":
                center = sum((b.eb(strands[i][0]).head for i in idx), Vector()) / len(idx)
                reach = max((b.eb(n).tail - center).dot(d) for i in idx for n in strands[i])
                pos = center + d * (max(reach, 0.0) + 0.04 * H)
            elif group == "breast":  # just in front of the tip, so it doesn't hide inside the mesh
                pos = sum((b.eb(strands[i][-1]).tail for i in idx), Vector()) / len(idx) + d * 0.03 * H
            else:
                pos = b.eb(strands[idx[0]][0]).head.copy()
            name = f"RS_{group}_{region}"
            b.oriented(name, pos, d, 0.05 * H, region_parent)
            b.show(name, "circle" if group == "hair" else "circle_mid", 0.035 * H, group, group)
            region_ctrl[region] = (name, d)

        for i, n in enumerate(members, 1):
            hp = parent_of[n]
            parent = b.d2c[hp] if hp else b.ctrl_parent(n, "RS_torso")
            ctrl = f"RS_{group}_{i:03d}"
            if n in hubs:
                b.copy(ctrl, n, parent)
                b.show(ctrl, "circle_mid", 0.03 * H, group, group)
                b.drive.append(Drive(n, ctrl))
                b.d2c[n] = ctrl
                continue
            strand = strands[strand_of[n]]
            rname, d = region_ctrl[region_of[strand_of[n]]]
            reg = f"RS_MCH_{group}_reg_{i:03d}"
            b.oriented(reg, b.eb(n).head.copy(), d, max(b.eb(n).length, 1e-3), parent)
            b.mch.append(reg)
            b.regions.append(Region(reg, rname, 1.0 / len(strand)))

            b.copy(ctrl, n, reg)
            b.show(ctrl, "circle_mid", 0.018 * H, group, f"{group}_detail")
            dyn = f"RS_MCH_{group}_dyn_{i:03d}"
            b.copy(dyn, n, ctrl)
            b.mch.append(dyn)
            b.drive.append(Drive(n, dyn))
            b.d2c[n] = dyn
            b.dynamics.append((group, dyn, ctrl))
