"""The edit-mode builder: creates every Rigsmith bone and records what generate() must wire up.

The body (root, torso, spine, neck, head, jaw, eyes) is built here; limbs and the face
live in their own modules and use the helpers below.
"""
from __future__ import annotations

from mathutils import Vector

from .common import JAW_EXPR, ROOT, TAG, Ctrl, Drive, Track, same_rest
from . import face, limbs


class Builder:
    def __init__(self, ob, roles: dict[str, str]):
        self.ob, self.arm, self.R = ob, ob.data, roles
        self.d2c: dict[str, str] = {}  # original bone -> bone its children's controls should hang from
        self.ctrls: list[Ctrl] = []
        self.drive: list[Drive] = []
        self.mch: list[str] = []
        self.copies: list[Drive] = []  # MCH "follow" bones copying originals
        self.iks = []
        self.tracks = []
        self.rolls = []
        self.regions = []
        self.visibility = []
        self.roll_ctrls: list[str] = []
        self.top_level: list[str] = []
        self.face: list[str] = []  # original face bones that got a dot control
        self.face_info: dict[str, list[str]] = {}  # original face bone -> [dot control, expr bone]
        self.knobs: dict[str, list] = {}  # board knob -> [kind "1d"/"2d", range]
        self.frames: list[str] = []  # board frames (drawn, not selectable)
        self.pupils: list[str] = []  # original pupil bones under the eyes

    # --- edit-mode helpers --------------------------------------------------------------------
    def eb(self, name):
        return self.arm.edit_bones[name]

    def under(self, *names) -> list:
        """Every bone below these, nearest first. (Blender's children_recursive is slow: it climbs up from every
        bone in the armature, each time.)"""
        children, place = {}, {}
        for i, b in enumerate(self.arm.edit_bones):
            place[b.name] = i
            if b.parent:
                children.setdefault(b.parent.name, []).append(b.name)
        out, level = {}, names
        while level:
            level = sorted({c for n in level for c in children.get(n, ()) if c not in out}, key=place.get)
            out.update(dict.fromkeys(level))
        return list(out)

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

    def oriented(self, name, head, direction, length, parent):
        """Bone along `direction` with a roll that depends only on the direction, so two bones built
        with the same direction share their rest orientation (and so their rotation axes)."""
        b = self.new(name, head, head + direction * length, 0.0, parent)
        b.align_roll(self.up if abs(direction.dot(self.up)) < 0.9 else -self.fwd)
        return b

    def follow(self, original: str, source: str, tag: str) -> str:
        """Bone the original should copy: source itself when the rest matches, else an offset child."""
        if same_rest(self.eb(original), self.eb(source)):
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

    def show(self, name, shape, size, palette, coll, lock_loc=True):
        self.ctrls.append(Ctrl(name, shape, size, palette, coll, lock_loc))

    def control(self, role, name, parent, shape, size, coll, lock_loc=True, side=None):
        """FK-style control: exact copy of the original, original copies it."""
        orig = self.R[role]
        self.copy(name, orig, parent)
        self.drive.append(Drive(orig, name))
        self.d2c[orig] = name
        self.show(name, shape, size, side, coll, lock_loc)
        return name

    # --- build --------------------------------------------------------------------------------
    def measure(self):
        """Character height, floor, and up/forward directions, all in armature space."""
        R, ob = self.R, self.ob
        inv = ob.matrix_world.inverted().to_3x3()
        up = (inv @ Vector((0, 0, 1))).normalized()
        pts = [p for n in R.values() for p in (self.eb(n).head, self.eb(n).tail)]
        self.floor = min(p.dot(up) for p in pts)
        self.H = max(p.dot(up) for p in pts) - self.floor or 1.0
        # Forward = direction the feet point (falls back to -Y).
        fwd = Vector()
        for s in "LR":
            foot, toe = R.get(f"foot.{s}"), R.get(f"toe.{s}")
            if foot:
                tip = self.eb(toe).head if toe else self.eb(foot).tail
                fwd += tip - self.eb(foot).head
        fwd -= up * fwd.dot(up)
        self.fwd = fwd.normalized() if fwd.length > 1e-6 else (inv @ Vector((0, -1, 0))).normalized()
        self.up = up

    def build(self, skip: set[str]):
        """skip: hair/tail/breast bones, left to PhysicsSmith (no face dots on or under them)."""
        self.measure()
        self.build_body()
        self.build_eyes()
        for s in "LR":
            limbs.build(self, "arm", s)
            limbs.build(self, "leg", s)
        face.build(self, skip)

    def build_body(self):
        R, H, up = self.R, self.H, self.up
        self.top_level = [b.name for b in self.arm.edit_bones if b.parent is None]

        hips = R["hips"]
        hips_head = self.eb(hips).head.copy()
        ground = hips_head - up * (hips_head.dot(up) - self.floor)
        self.new(ROOT, ground, ground + up * 0.1 * H)
        self.show(ROOT, "root", 0.35 * H, None, "root", False)
        for name in self.top_level:
            self.eb(name).parent = self.eb(ROOT)

        # Torso: upright pivot at the hips; moves the whole body.
        self.new("RS_torso", hips_head, hips_head + up * 0.1 * H, parent=ROOT)
        self.show("RS_torso", "circle", 0.2 * H, None, "torso", False)
        body = R.get("body_root")
        if body and body != hips:
            self.drive.append(Drive(body, self.follow(body, "RS_torso", "body_root")))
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
            self.oriented(JAW_EXPR, self.eb(R["jaw"]).head.copy(), self.fwd, 0.03 * H, "RS_head")
            self.mch.append(JAW_EXPR)
            self.control("jaw", "RS_jaw", JAW_EXPR, "circle_mid", 0.03 * H, "face")

    def build_eyes(self):
        R, H, fwd = self.R, self.H, self.fwd
        eyes = [s for s in "LR" if f"eye.{s}" in R]
        if not eyes:
            return
        dist = 0.25 * H
        centers = [self.eb(R[f"eye.{s}"]).head.copy() for s in eyes]
        mid = sum(centers, Vector()) / len(centers)
        self.new("RS_eyes", mid + fwd * dist, mid + fwd * (dist + 0.04 * H), parent="RS_head")
        self.show("RS_eyes", "circle", 0.05 * H, None, "face", False)
        for s, c in zip(eyes, centers):
            target = f"RS_eye_target.{s}"
            self.new(target, c + fwd * dist, c + fwd * (dist + 0.02 * H), parent="RS_eyes")
            self.show(target, "circle", 0.015 * H, s, "face", False)
            aim = f"RS_MCH_eye_aim.{s}"
            self.new(aim, c, c + fwd * 0.05 * H, parent="RS_head")
            self.mch.append(aim)
            self.tracks.append(Track(aim, target))
            # Animators can still rotate the eye itself on top of the aim.
            self.control(f"eye.{s}", f"RS_eye.{s}", aim, "circle_mid", 0.012 * H, "face", side=s)
