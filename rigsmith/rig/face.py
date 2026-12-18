"""Face dots (one small ring per face bone), pupils, and where the face board goes."""
from __future__ import annotations

from mathutils import Vector

from .. import face_board
from ..core import parse_name
from .common import PHYSICS_TAG, TAG, Drive

# Leaf helpers and rig-internal bones that never get a face control.
_FACE_SKIP = {"end", "nub", "tip", "ik", "target", "pole", "ctrl", "mch", "wgt", "pupil", "pupils", "iris", "hitomi"}


def _pick(b, head, H, skip: set[str]) -> list[str]:
    """Face bones that get a dot.

    Skipped: body/eye/jaw bones (they have controls), anything in or under hair/tail, the pupils
    (they follow the eyes), helper hubs with 3+ children (moving one would drag a whole area), the
    child of a bone that already got a dot (game rips pair each face bone with a weighted helper
    child at the same spot; it follows its parent), and helpers sitting exactly on a mapped bone."""
    blocked = set(b.R.values()) | set(b.d2c) | skip
    for k in ("eye.L", "eye.R"):
        if k in b.R:
            blocked |= {c.name for c in b.eb(b.R[k]).children_recursive}
    for n in skip:
        if n in b.arm.edit_bones:
            blocked |= {c.name for c in b.eb(n).children_recursive}

    picked, chosen = [], set()
    for eb in sorted(b.eb(head).children_recursive, key=lambda x: len(x.parent_recursive)):
        n = eb.name
        if n in blocked or eb.get(TAG) or eb.get(PHYSICS_TAG):  # PhysicsSmith's own bones too
            continue
        if set(parse_name(n).words) & _FACE_SKIP or len(eb.children) >= 3:
            continue
        if eb.parent is not None and eb.parent.name in chosen:
            continue
        if eb.parent is not None and eb.parent.name in b.R.values() \
                and (eb.head - eb.parent.head).length < 1e-4 * H:
            continue
        chosen.add(n)
        picked.append(n)
    return picked


def build(b, skip: set[str]):
    head = b.R.get("head")
    if not head:
        return
    H, up, fwd = b.H, b.up, b.fwd
    left = up.cross(fwd)
    center = b.eb(head).head.copy()
    picked = _pick(b, head, H, skip)

    heads = {n: b.eb(n).head.copy() for n in picked}
    for i, n in enumerate(picked, 1):
        name = f"RS_face_{i:03d}"
        pos = heads[n]
        # Flat ring facing forward, axes aligned with the face (up/down, left/right, in/out).
        # Board expressions move the hidden expr bone; the animator's dot rides on top of it,
        # and the original follows through an offset bone, so nothing moves at rest.
        expr = f"RS_MCH_expr_{i:03d}"
        b.oriented(expr, pos, fwd, 0.02 * H, b.ctrl_parent(n, "RS_head"))
        b.mch.append(expr)
        b.oriented(name, pos, fwd, 0.02 * H, expr)
        b.face_info[n] = [name, expr]
        # Sized to its neighbours so packed areas (lips, lids) don't overlap.
        nearest = min(((heads[m] - pos).length for m in picked if m != n), default=0.01 * H)
        size = min(max(0.4 * nearest, 0.0015 * H), 0.004 * H)
        side_off = (pos - center).dot(left)
        side = "L" if side_off > 0.004 * H else "R" if side_off < -0.004 * H else None
        b.show(name, "circle", size, side, "face", False)
        b.drive.append(Drive(n, b.follow(n, name, f"face_{i:03d}")))
        b.d2c[n] = name
    b.face = picked

    # Pupil bones (separate from the eyeball) get scaled by the board's PUPILS slider.
    b.pupils = [c.name for k in ("eye.L", "eye.R") if k in b.R
                for c in b.eb(b.R[k]).children_recursive
                if set(parse_name(c.name).words) & face_board.PUPIL_WORDS]

    # Face board beside the head (built even with no face bones: it can drive shape keys).
    lats = [(p - center).dot(left) for p in heads.values()]
    if lats:
        mid = (max(lats) + min(lats)) / 2
        half = max((max(lats) - min(lats)) / 2, 0.03 * H)
        face_c = sum(heads.values(), Vector()) / len(heads) + left * (mid - (sum(lats) / len(lats)))
    else:
        eyes = [b.eb(b.R[k]).head for k in ("eye.L", "eye.R") if k in b.R]
        face_c = sum(eyes, Vector()) / len(eyes) if eyes else center + up * 0.04 * H
        half = 0.05 * H
    has_teeth = any(face_board.category(n)[0] == "teeth" for n in picked)
    face_board.build(b, face_c, half, has_teeth)
