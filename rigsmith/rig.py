"""Control rig generation, in place on the model's own armature.

How it works
------------
* New control bones (RS_*) and mechanism bones (RS_MCH_*) are added to the armature.
* Each mapped original bone gets a "Copy Transforms" constraint to its control, so the
  mesh, its weights and any unmapped bones (hair, breasts, face, twist) are untouched
  and simply follow.
* Arms and legs have an FK chain and an IK chain. The original bone copies FK ("RS FK"),
  then IK ("RS IK") with an influence driven by the IK/FK slider on RS_root.
* When a control can't share the original bone's exact rest transform (IK chain bones go
  joint to joint; torso is upright), the original copies an offset child of it instead, so
  nothing moves at rest.
* Everything added is tagged; remove() takes it all back out and restores the original state.
"""
from __future__ import annotations

import json
import math

import bpy
from mathutils import Matrix, Vector

from . import face_board, widgets
from .core import REQUIRED, parse_name

JAW_EXPR = "RS_MCH_jaw_expr"

# Leaf helpers and rig-internal bones that never get a face control.
_FACE_SKIP = {"end", "nub", "tip", "ik", "target", "pole", "ctrl", "mch", "wgt", "pupil", "pupils", "iris", "hitomi"}

ROOT = "RS_root"
STATE_KEY = "rigsmith_state"
TAG = "rigsmith"
FINGERS = ("thumb", "index", "middle", "ring", "pinky")
LIMBS = {
    "arm": ("upper_arm", "forearm", "hand"),
    "leg": ("thigh", "shin", "foot"),
}
DEFAULT_IK = {"arm": 0.0, "leg": 1.0}

# Bone collections, in panel order. (name, visible)
COLLECTIONS = {
    "root": ("RS Root", True),
    "torso": ("RS Torso", True),
    "face": ("RS Face", True),
    "arm_fk": ("RS Arms FK", True),
    "arm_ik": ("RS Arms IK", True),
    "fingers": ("RS Fingers", True),
    "leg_fk": ("RS Legs FK", True),
    "leg_ik": ("RS Legs IK", True),
    "face_board": ("RS Face Board", True),
    "hair": ("RS Hair", True),
    "hair_detail": ("RS Hair Detail", False),
    "tail": ("RS Tail", True),
    "tail_detail": ("RS Tail Detail", False),
    "mch": ("RS Mechanism", False),
}
# Sides: blue, red, yellow. Secondary chains: violet hair, pink tail.
_PALETTE = {"L": 'THEME04', "R": 'THEME01', None: 'THEME09', "hair": 'THEME06', "tail": 'THEME05',
            "board": 'THEME13'}


def ik_prop(limb: str, side: str) -> str:
    return f"ik_{limb}.{side}"


def has_rig(ob) -> bool:
    return ob is not None and ob.type == 'ARMATURE' and ROOT in ob.data.bones


def mapping_of(ob) -> dict[str, str]:
    bones = ob.data.bones
    return {it.role: it.bone for it in ob.data.rigsmith.mapping if it.bone and it.bone in bones}


def secondary_of(ob) -> dict[str, list[str]]:
    """group -> bones, excluding anything also mapped as a body bone."""
    bones = ob.data.bones
    mapped = set(mapping_of(ob).values())
    out: dict[str, list[str]] = {}
    for it in ob.data.rigsmith.secondary:
        if it.bone in bones and it.bone not in mapped and it.bone not in out.get(it.role, []):
            out.setdefault(it.role, []).append(it.bone)
    return out


def state_of(ob) -> dict:
    return json.loads(ob.get(STATE_KEY, "{}"))


def _same_rest(a, b, eps=1e-5) -> bool:
    return (a.head - b.head).length < eps and (a.tail - b.tail).length < eps and abs(a.roll - b.roll) < eps


def _pole_angle(base, ik, pole: Vector) -> float:
    """Pole angle that keeps the IK chain at its rest pose (base/ik are edit bones)."""
    axis = (base.tail - base.head).normalized()
    normal = (ik.tail - base.head).cross(pole - base.head)
    projected = normal.cross(axis)
    x = base.x_axis
    # Signed angle from the bone's X axis to the pole direction, around the bone axis.
    return -math.atan2(x.cross(projected).dot(axis), x.dot(projected))


class _Builder:
    def __init__(self, ob, roles: dict[str, str]):
        self.ob, self.arm, self.R = ob, ob.data, roles
        self.d2c: dict[str, str] = {}  # original bone -> bone its children's controls should hang from
        self.drive: list[tuple[str, str, str, str | None]] = []  # (original, source, constraint name, ik prop)
        self.ctrls: list[tuple[str, str, float, str | None, str, bool]] = []  # bone, shape, size, side, coll, lock_loc
        self.mch: list[str] = []
        self.copies: list[tuple[str, str]] = []  # (owner, target): MCH follow bones copying originals
        self.iks: list[tuple[str, str, str, float]] = []  # (owner, target, pole, pole_angle)
        self.tracks: list[tuple[str, str]] = []  # (owner, target) damped track
        self.top_level: list[str] = []
        self.dynamics: list[tuple[str, str, str]] = []  # (group, dyn bone, its control), parents first
        self.region_links: list[tuple[str, str, float]] = []  # (region MCH, region control, influence)
        self.face: list[str] = []  # original face bones that got a dot control
        self.face_info: dict[str, list[str]] = {}  # original face bone -> [dot control, expr bone]
        self.knobs: dict[str, list] = {}  # board knob -> [kind "1d"/"2d", range]
        self.frames: list[str] = []  # board frames (drawn, not selectable)
        self.pupils: list[str] = []  # original pupil bones under the eyes
        self.visibility: list[tuple[str, str, str]] = []  # (control, ik prop, "fk"/"ik"): shown in that mode only
        self.transforms: list[tuple[str, str, float, float]] = []  # foot roll: (pivot, roll ctrl, min, max)
        self.roll_ctrls: list[str] = []

    # --- edit-mode helpers ----------------------------------------------------
    def eb(self, name):
        return self.arm.edit_bones[name]

    def new(self, name, head, tail, roll=0.0, parent=None):
        b = self.arm.edit_bones.new(name)
        b.head, b.tail, b.roll = head, tail, roll
        b.use_deform = False
        b.use_connect = False
        if parent:
            b.parent = self.eb(parent)
        b[TAG] = True
        return b

    def copy(self, name, src, parent=None):
        s = self.eb(src)
        return self.new(name, s.head.copy(), s.tail.copy(), s.roll, parent)

    def follow(self, original: str, source: str, tag: str) -> str:
        """Bone the original should copy: source itself when the rest matches, else an offset child."""
        if _same_rest(self.eb(original), self.eb(source)):
            return source
        off = f"RS_MCH_off_{tag}"
        self.copy(off, original, parent=source)
        self.mch.append(off)
        return off

    def ctrl_parent(self, original: str, default: str) -> str:
        p = self.eb(original).parent
        while p is not None:
            if p.name in self.d2c:
                return self.d2c[p.name]
            p = p.parent
        return default

    def control(self, role, name, parent, shape, size, coll, lock_loc=True, side=None):
        """FK-style control: exact copy of the original, original copies it."""
        orig = self.R[role]
        self.copy(name, orig, parent)
        self.drive.append((orig, name, "RS Copy", None))
        self.d2c[orig] = name
        self.ctrls.append((name, shape, size, side, coll, lock_loc))
        return name

    # --- build ----------------------------------------------------------------
    def build(self):
        R, ob = self.R, self.ob
        inv = ob.matrix_world.inverted().to_3x3()
        up = (inv @ Vector((0, 0, 1))).normalized()

        pts = [p for r, n in R.items() for p in (self.eb(n).head, self.eb(n).tail)]
        floor = min(p.dot(up) for p in pts)
        H = max(p.dot(up) for p in pts) - floor or 1.0
        self.H = H
        self.floor = floor

        # Forward = direction the feet point (falls back to -Y).
        fwd = Vector()
        for s in "LR":
            foot, toe = R.get(f"foot.{s}"), R.get(f"toe.{s}")
            if foot:
                tip = self.eb(toe).head if toe else self.eb(foot).tail
                fwd += tip - self.eb(foot).head
        fwd -= up * fwd.dot(up)
        fwd = fwd.normalized() if fwd.length > 1e-6 else (inv @ Vector((0, -1, 0))).normalized()
        self.up, self.fwd = up, fwd

        self.top_level = [b.name for b in self.arm.edit_bones if b.parent is None]

        hips = R["hips"]
        hips_head = self.eb(hips).head.copy()
        ground = hips_head - up * (hips_head.dot(up) - floor)
        self.new(ROOT, ground, ground + up * 0.1 * H)
        self.ctrls.append((ROOT, "root", 0.35 * H, None, "root", False))
        for name in self.top_level:
            self.eb(name).parent = self.eb(ROOT)

        # Torso: upright pivot at the hips; moves the whole body.
        self.new("RS_torso", hips_head, hips_head + up * 0.1 * H, parent=ROOT)
        self.ctrls.append(("RS_torso", "circle", 0.2 * H, None, "torso", False))
        body = R.get("body_root")
        if body and body != hips:
            self.drive.append((body, self.follow(body, "RS_torso", "body_root"), "RS Copy", None))
            self.d2c[body] = "RS_torso"
        self.control("hips", "RS_hips", "RS_torso", "circle", 0.15 * H, "torso")

        prev = "RS_torso"
        for role in sorted(r for r in R if r.startswith("spine_")):
            prev = self.control(role, f"RS_{role}", prev, "circle_mid", 0.13 * H, "torso")
        for role in sorted(r for r in R if r.startswith("neck_")):
            prev = self.control(role, f"RS_{role}", prev, "circle_mid", 0.06 * H, "torso")
        self.control("head", "RS_head", prev, "circle_mid", 0.1 * H, "torso")
        if "jaw" in R:
            # The face board opens/slides the jaw through this pivot (X = character's right, Z = up),
            # underneath the animator's own jaw control.
            self._oriented(JAW_EXPR, self.eb(R["jaw"]).head.copy(), self.fwd, 0.03 * H, "RS_head")
            self.mch.append(JAW_EXPR)
            self.control("jaw", "RS_jaw", JAW_EXPR, "circle_mid", 0.03 * H, "face")
        self.build_eyes()

        for s in "LR":
            self.build_limb("arm", s)
            self.build_limb("leg", s)

    def _oriented(self, name, head, direction, length, parent):
        """Bone along `direction` with a roll that depends only on the direction, so two bones built
        with the same direction share their rest orientation (and so their rotation axes)."""
        b = self.new(name, head, head + direction * length, 0.0, parent)
        b.align_roll(self.up if abs(direction.dot(self.up)) < 0.9 else -self.fwd)
        return b

    def _regions(self, group, strands):
        """Which region control each strand belongs to, and that region's outward direction."""
        up, fwd = self.up, self.fwd
        left = up.cross(fwd)  # character's left
        if group != "hair":
            d = sum((self.eb(s[-1]).tail - self.eb(s[0]).head for s in strands), Vector())
            d = d.normalized() if d.length > 1e-6 else -fwd
            return ["master"] * len(strands), {"master": d}
        center = sum((self.eb(s[0]).head for s in strands), Vector()) / len(strands)
        dirs = {"front": fwd, "back": -fwd, "left": left, "right": -left, "top": up}
        out = []
        for s in strands:
            d = sum((self.eb(n).tail for n in s), Vector()) / len(s) - center
            f, side, u = d.dot(fwd), d.dot(left), d.dot(up)
            if u > 1.2 * max(abs(f), abs(side)):
                out.append("top")
            elif abs(f) >= abs(side):
                out.append("front" if f > 0 else "back")
            else:
                out.append("left" if side > 0 else "right")
        return out, dirs

    def build_secondary(self, groups: dict[str, list[str]]):
        """Hair/tail.

        Per bone, top to bottom:  region MCH -> control (hidden "detail") -> dyn bone -> next segment.
          * A few region controls (hair: front/left/right/back/top; tail: one master) are what the
            animator normally uses. Each strand segment's region MCH copies its region control's
            rotation, divided by the strand length, so a strand curls along its length.
          * Per-bone controls stay available in the hidden "Detail" collection for fine tweaks.
          * Dyn bones are what baked dynamics rotate, so the animator's keys are never touched.
        Hubs (a bone 2+ strands hang from, like "hair base") get a plain control that moves them all.
        """
        H = self.H

        def depth(n):
            d, p = 0, self.eb(n).parent
            while p is not None:
                d, p = d + 1, p.parent
            return d

        for group, members in groups.items():
            members = sorted((m for m in members if m in self.arm.edit_bones and m not in self.d2c), key=depth)
            if not members:
                continue
            s = set(members)
            parent_of, kids = {}, {}
            for n in members:
                p = self.eb(n).parent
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
            region_parent = self.ctrl_parent(members[0], "RS_torso")
            region_of, dirs = self._regions(group, strands) if strands else ([], {})
            region_ctrl = {}
            for region in sorted(set(region_of)):
                idx = [i for i, r in enumerate(region_of) if r == region]
                d = dirs[region]
                if group == "hair":
                    center = sum((self.eb(strands[i][0]).head for i in idx), Vector()) / len(idx)
                    reach = max((self.eb(n).tail - center).dot(d) for i in idx for n in strands[i])
                    pos = center + d * (max(reach, 0.0) + 0.04 * H)
                else:
                    pos = self.eb(strands[idx[0]][0]).head.copy()
                name = f"RS_{group}_{region}"
                self._oriented(name, pos, d, 0.05 * H, region_parent)
                self.ctrls.append((name, "circle" if group == "hair" else "circle_mid",
                                   0.035 * H, group, group, True))
                region_ctrl[region] = (name, d)

            for i, n in enumerate(members, 1):
                hp = parent_of[n]
                parent = self.d2c[hp] if hp else self.ctrl_parent(n, "RS_torso")
                ctrl = f"RS_{group}_{i:03d}"
                if n in hubs:
                    self.copy(ctrl, n, parent)
                    self.ctrls.append((ctrl, "circle_mid", 0.03 * H, group, group, True))
                    self.drive.append((n, ctrl, "RS Copy", None))
                    self.d2c[n] = ctrl
                    continue
                strand = strands[strand_of[n]]
                rname, d = region_ctrl[region_of[strand_of[n]]]
                reg = f"RS_MCH_{group}_reg_{i:03d}"
                self._oriented(reg, self.eb(n).head.copy(), d, max(self.eb(n).length, 1e-3), parent)
                self.mch.append(reg)
                self.region_links.append((reg, rname, 1.0 / len(strand)))

                self.copy(ctrl, n, reg)
                self.ctrls.append((ctrl, "circle_mid", 0.018 * H, group, f"{group}_detail", True))
                dyn = f"RS_MCH_{group}_dyn_{i:03d}"
                self.copy(dyn, n, ctrl)
                self.mch.append(dyn)
                self.drive.append((n, dyn, "RS Copy", None))
                self.d2c[n] = dyn
                self.dynamics.append((group, dyn, ctrl))

    def build_face(self, secondary: set[str]):
        """A small dot control per face bone (brows, lids, lips, cheeks, nose...) under the head.

        Skipped: body/eye/jaw bones (they have controls), anything in or under hair/tail, the
        pupils (they follow the eyes), helper hubs with 3+ children (moving one would drag a whole
        area), and the child of a bone that already got a dot (game rips pair each face bone with
        a weighted helper child at the same spot; it follows its parent)."""
        head = self.R.get("head")
        if not head:
            return
        H, up, fwd = self.H, self.up, self.fwd
        left = up.cross(fwd)
        center = self.eb(head).head.copy()
        blocked = set(self.R.values()) | set(self.d2c) | secondary
        for k in ("eye.L", "eye.R"):
            if k in self.R:
                blocked |= {c.name for c in self.eb(self.R[k]).children_recursive}
        under_secondary = set()
        for n in secondary:
            if n in self.arm.edit_bones:
                under_secondary |= {c.name for c in self.eb(n).children_recursive}

        picked: list[str] = []
        chosen = set()
        for eb in sorted(self.eb(head).children_recursive, key=lambda b: len(b.parent_recursive)):
            n = eb.name
            if n in blocked or n in under_secondary or n.startswith("RS_") or eb.get(TAG):
                continue
            if set(parse_name(n).words) & _FACE_SKIP or len(eb.children) >= 3:
                continue
            if eb.parent is not None and eb.parent.name in chosen:
                continue
            # A helper sitting exactly on a mapped bone (e.g. the bone carrying the head mesh) is
            # part of that bone, not a face feature.
            if eb.parent is not None and eb.parent.name in self.R.values() \
                    and (eb.head - eb.parent.head).length < 1e-4 * H:
                continue
            chosen.add(n)
            picked.append(n)

        heads = {n: self.eb(n).head.copy() for n in picked}
        for i, n in enumerate(picked, 1):
            name = f"RS_face_{i:03d}"
            pos = heads[n]
            # Flat ring facing forward, axes aligned with the face (up/down, left/right, in/out);
            # the original follows through an offset bone, so nothing moves at rest.
            # Board expressions move the hidden expr bone; the animator's dot rides on top of it.
            expr = f"RS_MCH_expr_{i:03d}"
            self._oriented(expr, pos, fwd, 0.02 * H, self.ctrl_parent(n, "RS_head"))
            self.mch.append(expr)
            self._oriented(name, pos, fwd, 0.02 * H, expr)
            self.face_info[n] = [name, expr]
            # Sized to its neighbours so packed areas (lips, lids) don't overlap.
            nearest = min(((heads[m] - pos).length for m in picked if m != n), default=0.01 * H)
            size = min(max(0.4 * nearest, 0.0015 * H), 0.004 * H)
            side_off = (pos - center).dot(left)
            side = "L" if side_off > 0.004 * H else "R" if side_off < -0.004 * H else None
            self.ctrls.append((name, "circle", size, side, "face", False))
            self.drive.append((n, self.follow(n, name, f"face_{i:03d}"), "RS Copy", None))
            self.d2c[n] = name
        self.face = picked

        # Face board beside the head (built even with no face bones: it can drive shape keys).
        lats = [(p - center).dot(left) for p in heads.values()]
        if lats:
            mid = (max(lats) + min(lats)) / 2
            half = max((max(lats) - min(lats)) / 2, 0.03 * H)
            face_c = sum(heads.values(), Vector()) / len(heads) + left * (mid - (sum(lats) / len(lats)))
        else:
            eyes = [self.eb(self.R[k]).head for k in ("eye.L", "eye.R") if k in self.R]
            face_c = sum(eyes, Vector()) / len(eyes) if eyes else center + up * 0.04 * H
            half = 0.05 * H
        # Pupil bones (separate from the eyeball) get scaled by the board's PUPILS slider.
        self.pupils = [c.name for k in ("eye.L", "eye.R") if k in self.R
                       for c in self.eb(self.R[k]).children_recursive
                       if set(parse_name(c.name).words) & face_board.PUPIL_WORDS]
        has_teeth = any(face_board._category(n)[0] == "teeth" for n in picked)
        face_board.build(self, face_c, half, has_teeth)

    def build_eyes(self):
        R, H, fwd = self.R, self.H, self.fwd
        eyes = [s for s in "LR" if f"eye.{s}" in R]
        if not eyes:
            return
        dist = 0.25 * H
        centers = [self.eb(R[f"eye.{s}"]).head.copy() for s in eyes]
        mid = sum(centers, Vector()) / len(centers)
        self.new("RS_eyes", mid + fwd * dist, mid + fwd * (dist + 0.04 * H), parent="RS_head")
        self.ctrls.append(("RS_eyes", "circle", 0.05 * H, None, "face", False))
        for s, c in zip(eyes, centers):
            target = f"RS_eye_target.{s}"
            self.new(target, c + fwd * dist, c + fwd * (dist + 0.02 * H), parent="RS_eyes")
            self.ctrls.append((target, "circle", 0.015 * H, s, "face", False))
            aim = f"RS_MCH_eye_aim.{s}"
            self.new(aim, c, c + fwd * 0.05 * H, parent="RS_head")
            self.mch.append(aim)
            self.tracks.append((aim, target))
            # Animators can still rotate the eye itself on top of the aim.
            self.control(f"eye.{s}", f"RS_eye.{s}", aim, "circle_mid", 0.012 * H, "face", side=s)

    def build_limb(self, limb: str, s: str):
        R, H = self.R, self.H
        upper, mid, end = (R.get(f"{r}.{s}") for r in LIMBS[limb])
        if not (upper and mid and end):
            return
        size = 0.035 * H if limb == "arm" else 0.05 * H
        fk_coll, ik_coll = f"{limb}_fk", f"{limb}_ik"
        prop = ik_prop(limb, s)

        base = self.ctrl_parent(upper, "RS_torso")
        if limb == "arm" and f"shoulder.{s}" in R:
            base = self.control(f"shoulder.{s}", f"RS_shoulder.{s}", self.ctrl_parent(R[f"shoulder.{s}"], base),
                                "circle_mid", 0.04 * H, "torso", side=s)

        # FK chain: copies of the originals.
        r_up, r_mid, r_end = LIMBS[limb]
        fk = [f"RS_fk_{r}.{s}" for r in LIMBS[limb]]
        self.copy(fk[0], upper, base)
        self.copy(fk[1], mid, fk[0])
        self.copy(fk[2], end, fk[1])
        for b in fk:
            self.ctrls.append((b, "circle_mid", size, s, fk_coll, True))

        # Bend direction: the plane the limb already bends in; straight limbs bend elbows back, knees forward.
        e_up, e_mid, e_end = self.eb(upper), self.eb(mid), self.eb(end)
        a, j, w = e_up.head.copy(), e_mid.head.copy(), e_end.head.copy()
        axis = (w - a).normalized()
        off = j - (a + axis * (j - a).dot(axis))
        straight = off.length < 0.01 * (j - a).length
        if not straight:
            bend = off.normalized()
        else:
            d = -self.fwd if limb == "arm" else self.fwd
            bend = (d - axis * d.dot(axis)).normalized()

        # IK chain: joint to joint, so the end effector lands exactly on the wrist/ankle.
        # Blender's IK can't bend a perfectly straight chain, so a straight limb gets a tiny
        # pre-bend here; the originals follow through offset bones, so nothing moves at rest.
        j_ik = j + bend * 0.002 * (j - a).length if straight else j
        ik_up, ik_mid = f"RS_MCH_ik_{r_up}.{s}", f"RS_MCH_ik_{r_mid}.{s}"
        self.new(ik_up, a, j_ik, e_up.roll, base)
        self.new(ik_mid, j_ik, w, e_mid.roll, ik_up)
        self.mch += [ik_up, ik_mid]
        ik_ctrl = f"RS_ik_{r_end}.{s}"
        self.copy(ik_ctrl, end, ROOT)
        self.ctrls.append((ik_ctrl, "box", 1.3 * size, s, ik_coll, False))
        ik_target = ik_ctrl

        pole_pos = j + bend * (j - a).length
        pole = f"RS_pole_{limb}.{s}"
        self.new(pole, pole_pos, pole_pos + self.up * 0.03 * H, parent=ROOT)
        self.ctrls.append((pole, "sphere", 0.02 * H, s, ik_coll, False))
        ik_shown = [ik_ctrl, pole]

        toe = R.get(f"toe.{s}") if limb == "leg" else None
        heel_b = None
        if limb == "leg":
            # Foot roll: rotate RS_foot_roll on X. Forward rolls onto the ball (heel lifts, toes stay
            # planted); backward rocks onto the heel (toes lift).
            up, fwd = self.up, self.fwd
            heel = w - up * (w.dot(up) - self.floor) - fwd * 0.01 * H
            ball = self.eb(toe).head.copy() if toe else e_end.tail.copy()
            heel_b, ball_b = f"RS_MCH_heel.{s}", f"RS_MCH_ball.{s}"
            self._oriented(heel_b, heel, fwd, 0.04 * H, ik_ctrl)
            self._oriented(ball_b, ball, fwd, 0.04 * H, heel_b)
            roll = f"RS_foot_roll.{s}"
            self._oriented(roll, heel - fwd * 0.06 * H, fwd, 0.05 * H, ik_ctrl)
            self.ctrls.append((roll, "circle_mid", 0.025 * H, s, ik_coll, True))
            self.roll_ctrls.append(roll)
            self.transforms += [(heel_b, roll, 0.0, math.pi / 2), (ball_b, roll, -math.pi / 2, 0.0)]
            ik_target = f"RS_MCH_ik_target.{s}"
            self.copy(ik_target, end, ball_b)
            self.mch += [heel_b, ball_b, ik_target]
            ik_shown.append(roll)
        self.iks.append((ik_mid, ik_target, pole, _pole_angle(self.eb(ik_up), self.eb(ik_mid), pole_pos)))
        self.visibility += [(b, prop, "fk") for b in fk] + [(b, prop, "ik") for b in ik_shown]

        # Originals: FK first, IK blended over it by the slider.
        self.drive += [
            (upper, fk[0], "RS FK", None), (upper, self.follow(upper, ik_up, f"ik_{r_up}.{s}"), "RS IK", prop),
            (mid, fk[1], "RS FK", None), (mid, self.follow(mid, ik_mid, f"ik_{r_mid}.{s}"), "RS IK", prop),
            (end, fk[2], "RS FK", None), (end, ik_target, "RS IK", prop),
        ]

        # Hand/foot "follow" bone: tracks the final hand/foot, so fingers and toes work in IK and FK.
        follow = f"RS_MCH_{r_end}_follow.{s}"
        self.copy(follow, end, ROOT)
        self.mch.append(follow)
        self.copies.append((follow, end))
        self.d2c[end] = follow

        if toe:
            # The toe hangs from the foot in FK, but from the heel pivot in IK, so it stays planted
            # when the foot rolls onto the ball.
            t_fk, t_ik, t_par = f"RS_MCH_toe_fk.{s}", f"RS_MCH_toe_ik.{s}", f"RS_MCH_toe_parent.{s}"
            self.copy(t_fk, toe, follow)
            self.copy(t_ik, toe, heel_b)
            self.copy(t_par, toe, ROOT)
            self.mch += [t_fk, t_ik, t_par]
            self.drive += [(t_par, t_fk, "RS FK", None), (t_par, t_ik, "RS IK", prop)]
            self.control(f"toe.{s}", f"RS_toe.{s}", t_par, "circle_mid", 0.04 * H, "leg_fk", side=s)

        if limb == "arm":
            for f in FINGERS:
                parent = follow
                for i in (1, 2, 3):
                    role = f"{f}_{i:02d}.{s}"
                    if role in R:
                        parent = self.control(role, f"RS_{f}_{i:02d}.{s}", parent, "circle_mid", 0.01 * H,
                                              "fingers", side=s)


def _collection(arm, key):
    name, visible = COLLECTIONS[key]
    coll = arm.collections_all.get(name)
    if coll is None:
        coll = arm.collections.new(name)
        coll.is_visible = visible
    return coll


def _add_copy(pb, ob, target, name="RS Copy"):
    c = pb.constraints.new('COPY_TRANSFORMS')
    c.name, c.target, c.subtarget = name, ob, target
    return c


def generate(ob) -> list[str]:
    """Build the control rig on ob. Returns warnings."""
    R = mapping_of(ob)
    missing = [r for r in REQUIRED if r not in R]
    if missing:
        raise ValueError("Map these bones first: " + ", ".join(missing))
    if has_rig(ob):
        raise ValueError("This armature already has a Rigsmith rig. Remove it first.")
    warnings = []
    secondary = secondary_of(ob)

    state = {"muted": [], "hidden": [], "show_in_front": ob.show_in_front}
    mapped = set(R.values()) | {n for names in secondary.values() for n in names}
    # Pose on the originals is replaced by the controls; their own constraints (MMD IK etc.) would fight them.
    for name in mapped:
        pb = ob.pose.bones[name]
        pb.matrix_basis = Matrix()
        for c in pb.constraints:
            if not c.mute:
                c.mute = True
                state["muted"].append([name, c.name])

    prev_mode = ob.mode
    bpy.ops.object.mode_set(mode='EDIT')
    b = _Builder(ob, R)
    try:
        b.build()
        b.build_secondary(secondary)
        b.build_face({n for names in secondary.values() for n in names})
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    # Face bones were found during the build: give them the same treatment as the mapped bones.
    for name in b.face:
        pb = ob.pose.bones[name]
        pb.matrix_basis = Matrix()
        for c in pb.constraints:
            if not c.mute:
                c.mute = True
                state["muted"].append([name, c.name])
        mapped.add(name)
    state["top_level"] = b.top_level
    state["dynamics"] = [list(d) for d in b.dynamics]
    state["up"], state["fwd"] = list(b.up), list(b.fwd)  # armature space; used for wind direction

    pose = ob.pose.bones
    # Constraints on the originals.
    for orig, src, cname, prop in b.drive:
        c = _add_copy(pose[orig], ob, src, cname)
        if prop:
            fc = c.driver_add("influence")
            drv = fc.driver
            drv.type = 'AVERAGE'
            var = drv.variables.new()
            var.type = 'SINGLE_PROP'
            var.targets[0].id_type = 'OBJECT'
            var.targets[0].id = ob
            var.targets[0].data_path = f'pose.bones["{ROOT}"]["{prop}"]'
    for owner, target in b.copies:
        _add_copy(pose[owner], ob, target)
    for owner, target, pole, angle in b.iks:
        c = pose[owner].constraints.new('IK')
        c.name = "RS IK Solver"
        c.target, c.subtarget = ob, target
        c.pole_target, c.pole_subtarget = ob, pole
        c.pole_angle = angle
        c.chain_count = 2
    for owner, target in b.tracks:
        c = pose[owner].constraints.new('DAMPED_TRACK')
        c.name = "RS Aim"
        c.target, c.subtarget = ob, target
    for owner, target, lo, hi in b.transforms:
        c = pose[owner].constraints.new('TRANSFORM')
        c.name = "RS Roll"
        c.target, c.subtarget = ob, target
        c.owner_space = c.target_space = 'LOCAL'
        c.map_from = c.map_to = 'ROTATION'
        c.from_min_x_rot, c.from_max_x_rot = lo, hi
        c.to_min_x_rot, c.to_max_x_rot = lo, hi
    for name in b.roll_ctrls:
        pb = pose[name]
        pb.rotation_mode = 'XYZ'
        pb.lock_rotation = (False, True, True)
    # IK controls show only in IK, FK controls only in FK (driven by the slider, so it follows keys too).
    for name, prop, mode in b.visibility:
        fc = ob.data.driver_add(f'bones["{name}"].hide')
        drv = fc.driver
        drv.type = 'SCRIPTED'
        drv.expression = "ik < 0.5" if mode == "ik" else "ik > 0.5"
        var = drv.variables.new()
        var.name, var.type = "ik", 'SINGLE_PROP'
        var.targets[0].id_type = 'OBJECT'
        var.targets[0].id = ob
        var.targets[0].data_path = f'pose.bones["{ROOT}"]["{prop}"]'
    for owner, target, influence in b.region_links:
        c = pose[owner].constraints.new('COPY_ROTATION')
        c.name = "RS Region"
        c.target, c.subtarget = ob, target
        c.owner_space = c.target_space = 'LOCAL'
        c.influence = influence

    # IK/FK switches live on the root control: keyable, and saved in the action.
    rootpb = pose[ROOT]
    for limb in LIMBS:
        for s in "LR":
            p = ik_prop(limb, s)
            if any(d[3] == p for d in b.drive):
                rootpb[p] = DEFAULT_IK[limb]
                rootpb.id_properties_ui(p).update(min=0.0, max=1.0, soft_min=0.0, soft_max=1.0,
                                                  description=f"0 = FK, 1 = IK ({'left' if s == 'L' else 'right'} {limb})")

    # Shapes, colors, collections, locks.
    bones = ob.data.bones
    for name, shape, size, side, coll, lock in b.ctrls:
        pb = pose[name]
        pb.custom_shape = widgets.get(shape)
        pb.use_custom_shape_bone_size = True
        s = size / max(bones[name].length, 1e-6)
        pb.custom_shape_scale_xyz = (s, s, s) if shape in ("sphere", "root") else (s, 1.0, s)
        pb.color.palette = _PALETTE.get(side, 'THEME09')
        bones[name].show_wire = True
        if lock:
            pb.lock_location = (True, True, True)
        _collection(ob.data, coll).assign(bones[name])
    mch = _collection(ob.data, "mch")
    for name in b.mch:
        mch.assign(bones[name])

    for name in mapped:
        if not bones[name].hide:
            bones[name].hide = True
            state["hidden"].append(name)
    ob.show_in_front = True
    state["face"] = b.face_info
    state["jaw_expr"] = JAW_EXPR if JAW_EXPR in bones else None
    state["knobs"], state["frames"] = b.knobs, b.frames
    state["pupils"] = b.pupils
    ob[STATE_KEY] = json.dumps(state)
    face_board.setup(ob, state)
    ob[STATE_KEY] = json.dumps(state)
    if prev_mode != 'EDIT':
        bpy.ops.object.mode_set(mode='POSE')
    return warnings


def remove(ob):
    state = state_of(ob)
    from . import dynamics
    dynamics.clear(ob)
    face_board.unlink_shape_keys(ob, state)
    if ob.animation_data:
        for fc in list(ob.animation_data.drivers):
            # Constraint influences on the originals, and everything on Rigsmith's own bones.
            if '.constraints["RS ' in fc.data_path or fc.data_path.startswith('pose.bones["RS_'):
                ob.animation_data.drivers.remove(fc)
    if ob.data.animation_data:
        for fc in list(ob.data.animation_data.drivers):
            if fc.data_path.startswith('bones["RS_'):
                ob.data.animation_data.drivers.remove(fc)
    for pb in ob.pose.bones:
        for c in list(pb.constraints):
            if c.name.startswith("RS "):
                pb.constraints.remove(c)
    for bone, cname in state.get("muted", []):
        pb = ob.pose.bones.get(bone)
        if pb and cname in pb.constraints:
            pb.constraints[cname].mute = False
    for bone in state.get("hidden", []):
        if bone in ob.data.bones:
            ob.data.bones[bone].hide = False
    ob.show_in_front = state.get("show_in_front", ob.show_in_front)

    prev_mode = ob.mode
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = ob.data.edit_bones
    for eb in [eb for eb in ebs if eb.get(TAG)]:
        ebs.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')
    for key in COLLECTIONS:
        coll = ob.data.collections_all.get(COLLECTIONS[key][0])
        if coll is not None:
            ob.data.collections.remove(coll)
    if STATE_KEY in ob:
        del ob[STATE_KEY]
    if prev_mode == 'POSE':
        bpy.ops.object.mode_set(mode='POSE')


def update(ob) -> bool:
    """Rebuild the rig in place (after updating Rigsmith or editing the mapping).

    The character looks the same before and after: keys on controls survive (Blender stores them by
    bone name and the rebuilt controls have the same names), the current frame is re-evaluated so
    they show at once, and then every control's pose as it was on screen is put back, including
    unkeyed tweaks. IK/FK slider values and Show toggles are carried over too.
    Returns True if dynamics were baked, so the caller can re-bake."""
    from . import dynamics
    root = ob.pose.bones[ROOT]
    props = {k: root[k] for k in root.keys() if k.startswith("ik_")}
    pose = {pb.name: (pb.rotation_mode, pb.location.copy(), pb.rotation_quaternion.copy(),
                      pb.rotation_euler.copy(), tuple(pb.rotation_axis_angle), pb.scale.copy())
            for pb in ob.pose.bones if pb.name.startswith("RS_") and not pb.name.startswith("RS_MCH")}
    shown = {c.name: c.is_visible for c in ob.data.collections_all if c.name.startswith("RS ")}
    baked = dynamics.has_bake(ob)
    mode = ob.mode
    remove(ob)
    # Refresh detection messages with the current rules, without touching the (possibly hand-edited) mapping.
    from .core import map_skeleton
    from .operators import armature_bones
    result = map_skeleton(armature_bones(ob))
    st = ob.data.rigsmith
    st.warnings.clear()
    for w in result.warnings:
        st.warnings.add().text = w
    st.notes.clear()
    for n in result.notes:
        st.notes.add().text = n
    generate(ob)
    root = ob.pose.bones[ROOT]
    for k, v in props.items():
        if k in root:
            root[k] = v
    for c in ob.data.collections_all:
        if c.name in shown:
            c.is_visible = shown[c.name]
    # Keyed channels: evaluate the current frame so the new controls pick up the animation now,
    # not only after the next frame change. Then restore exactly what was on screen.
    scene = bpy.context.scene
    scene.frame_set(scene.frame_current)
    P = ob.pose.bones
    for name, (rmode, loc, quat, euler, axis_angle, scale) in pose.items():
        pb = P.get(name)
        if pb is None:
            continue
        pb.rotation_mode = rmode
        pb.location = loc
        pb.rotation_quaternion = quat
        pb.rotation_euler = euler
        pb.rotation_axis_angle = axis_angle
        pb.scale = scale
    _update(ob)
    if mode == 'OBJECT' and ob.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    return baked


def reset_pose(ob, selected_only=False):
    """Put controls back to their rest pose. Mechanism and dyn bones (baked motion) are left alone."""
    for pb in ob.pose.bones:
        if not pb.name.startswith("RS_") or pb.name.startswith("RS_MCH"):
            continue
        if selected_only and not pb.bone.select:
            continue
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)
        pb.rotation_axis_angle = (0, 0, 1, 0)
        pb.scale = (1, 1, 1)


# --- IK/FK snapping ------------------------------------------------------------

def _update(ob=None):
    if ob is not None:
        # A property set from Python doesn't tag anything; without this the armature-level
        # drivers (IK/FK control visibility) keep their old value.
        ob.update_tag()
        ob.data.update_tag()
    bpy.context.view_layer.update()


def snap(ob, limb: str, side: str, to: str):
    """Switch a limb between IK and FK without it jumping.
    to='IK': place the IK control and pole where the limb is now, then switch to IK.
    to='FK': pose the FK controls where the limb is now, then switch to FK."""
    R = mapping_of(ob)
    pose = ob.pose.bones
    r_up, r_mid, r_end = LIMBS[limb]
    originals = [pose[R[f"{r}.{side}"]] for r in LIMBS[limb]]
    prop = ik_prop(limb, side)
    _update()
    current = [pb.matrix.copy() for pb in originals]

    if to == 'FK':
        for r, m in zip(LIMBS[limb], current):
            pose[f"RS_fk_{r}.{side}"].matrix = m
            _update()
        pose[ROOT][prop] = 0.0
    else:
        roll = pose.get(f"RS_foot_roll.{side}")
        if roll is not None:  # the IK control sits on the ankle only when the foot isn't rolled
            roll.rotation_euler = (0.0, 0.0, 0.0)
            _update()
        pose[f"RS_ik_{r_end}.{side}"].matrix = current[2]
        a, j, w = (m.translation for m in current)
        axis = (w - a).normalized()
        off = j - (a + axis * (j - a).dot(axis))
        if off.length > 1e-4 * (j - a).length:
            pole = pose[f"RS_pole_{limb}.{side}"]
            pos = j + off.normalized() * (j - a).length
            pole.matrix = Matrix.Translation(pos) @ pole.matrix.to_3x3().to_4x4()
        pose[ROOT][prop] = 1.0
    _update(ob)
