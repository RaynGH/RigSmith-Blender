"""Physics controls: built on the character's own armature, removed again without a trace.

Per chain bone, top to bottom:  region MCH -> control (hidden "detail") -> dyn bone -> next segment.
  * A few region controls (hair: front/left/right/back/top; tail: one master; breasts: one each) are what
    the animator normally uses. Each segment's region MCH copies its region control's rotation, divided
    by the strand length, so a strand curls along its length.
  * Per-bone controls stay available in the hidden "Detail" collections for fine tweaks.
  * Dyn bones are what baked dynamics rotate, so the animator's keys are never touched.
  * The original bone copies its dyn bone.
Hubs (a bone 2+ strands hang from, like "hair base") get a plain control that moves them all.

Controls hang from the chain's original parent bone (the head for hair, the hips for a tail, the chest
for breasts), so they follow the body whatever drives it: plain FK, Rigsmith, or any other rig.
"""
from __future__ import annotations

import json
from typing import NamedTuple

import bpy
from mathutils import Matrix, Vector

from . import widgets
from .core import BoneInfo, find_chains

TAG = "physicssmith"
STATE_KEY = "physicssmith_state"
PREFIX = "PS_"
COLLECTIONS = {
    "hair": ("PS Hair", True),
    "hair_detail": ("PS Hair Detail", False),
    "tail": ("PS Tail", True),
    "tail_detail": ("PS Tail Detail", False),
    "breast": ("PS Breasts", True),
    "breast_detail": ("PS Breasts Detail", False),
    "mch": ("PS Mechanism", False),
}
# Violet hair, pink tail, orange breasts.
PALETTE = {"hair": 'THEME06', "tail": 'THEME05', "breast": 'THEME02'}


class Ctrl(NamedTuple):
    name: str
    shape: str
    size: float
    group: str
    coll: str


class Region(NamedTuple):
    owner: str
    ctrl: str
    influence: float


# --- stored state -------------------------------------------------------------------------------

def state_of(ob) -> dict:
    return json.loads(ob.get(STATE_KEY, "{}"))


def save_state(ob, state: dict):
    ob[STATE_KEY] = json.dumps(state)


def has_physics(ob) -> bool:
    return ob is not None and ob.type == 'ARMATURE' and STATE_KEY in ob


def armature_bones(ob) -> list[BoneInfo]:
    mw = ob.matrix_world
    return [BoneInfo(b.name, b.parent.name if b.parent else None, tuple(mw @ b.head_local),
                     tuple(mw @ b.tail_local), b.use_deform) for b in ob.data.bones]


# Rigsmith's own bones (body controls; on rigs built before Rigsmith 0.12 also hair/tail/breast controls).
OTHER_RIG_TAGS = ("rigsmith",)
OTHER_RIG_PREFIXES = ("RS_",)
LEGACY_RIGSMITH = ("RS_hair_", "RS_tail_", "RS_breast_", "RS_MCH_hair_", "RS_MCH_tail_", "RS_MCH_breast_")


def legacy_rigsmith(ob) -> bool:
    """Hair/tail/breasts still run by a Rigsmith rig from before 0.12: it must be updated in Rigsmith first
    (Update Rig drops those controls), or the two would fight over the same bones."""
    return ob is not None and any(b.name.startswith(LEGACY_RIGSMITH) for b in ob.data.bones)


def other_rig_bones(ob) -> set[str]:
    return {b.name for b in ob.data.bones
            if b.name.startswith(OTHER_RIG_PREFIXES) or any(b.get(t) for t in OTHER_RIG_TAGS)}


def driven_elsewhere(ob) -> set[str]:
    """Bones another rig already drives with a Copy Transforms (e.g. hair rigged by Rigsmith before
    0.12): building on those would fight it, so they're left out."""
    out = set()
    for pb in ob.pose.bones:
        if pb.name.startswith(PREFIX) or pb.bone.get(TAG):
            continue
        if any(c.type == 'COPY_TRANSFORMS' and not c.mute and not c.name.startswith("PS ") for c in pb.constraints):
            out.add(pb.name)
    return out


def chains_of(ob) -> dict[str, list[str]]:
    bones = ob.data.bones
    out: dict[str, list[str]] = {}
    for it in ob.data.physicssmith.chains:
        if it.bone in bones and it.bone not in out.get(it.group, []):
            out.setdefault(it.group, []).append(it.bone)
    return out


def detect(ob) -> tuple[dict[str, list[str]], int]:
    """Find the chains by name and store them. Returns (chains, bones skipped because another rig drives
    them)."""
    elsewhere = driven_elsewhere(ob)
    ours = {b.name for b in ob.data.bones if b.get(TAG)}
    found = find_chains(armature_bones(ob), skip=ours | other_rig_bones(ob))
    skipped = sum(n in elsewhere for names in found.values() for n in names)
    found = {g: [n for n in names if n not in elsewhere] for g, names in found.items()}
    found = {g: names for g, names in found.items() if names}
    st = ob.data.physicssmith
    st.chains.clear()
    for g, names in found.items():
        for n in names:
            it = st.chains.add()
            it.group, it.bone = g, n
    st.detected = True
    return found, skipped


# --- building -----------------------------------------------------------------------------------

class _Builder:
    def __init__(self, ob):
        self.ob, self.arm = ob, ob.data
        self.d2c: dict[str, str] = {}  # original -> bone its children's controls hang from
        self.ctrls: list[Ctrl] = []
        self.drive: list[tuple[str, str]] = []  # (original, source)
        self.mch: list[str] = []
        self.regions: list[Region] = []
        self.dynamics: list[tuple[str, str, str]] = []  # (group, dyn bone, its control), parents first
        self.measure()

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

    def oriented(self, name, head, direction, length, parent):
        """Bone along `direction` with a roll that depends only on the direction, so bones built with the
        same direction share their rotation axes."""
        b = self.new(name, head, head + direction * length, 0.0, parent)
        b.align_roll(self.up if abs(direction.dot(self.up)) < 0.9 else -self.fwd)
        return b

    def ctrl_parent(self, original):
        p = self.eb(original).parent
        while p is not None:
            if p.name in self.d2c:
                return self.d2c[p.name]
            if not p.get(TAG):
                return p.name
            p = p.parent
        return None

    def measure(self):
        """Up/forward and character height, in armature space. Taken from Rigsmith when it rigged this
        character (it knows where the feet point), else world up and -Y forward."""
        ob = self.ob
        inv = ob.matrix_world.inverted().to_3x3()
        rs = json.loads(ob.get("rigsmith_state", "{}"))
        self.up = Vector(rs["up"]) if "up" in rs else (inv @ Vector((0, 0, 1))).normalized()
        fwd = Vector(rs["fwd"]) if "fwd" in rs else inv @ Vector((0, -1, 0))
        fwd -= self.up * fwd.dot(self.up)
        self.fwd = fwd.normalized() if fwd.length > 1e-6 else Vector((0, -1, 0))
        bones = [b for b in self.arm.edit_bones if b.use_deform and not b.get(TAG)] or list(self.arm.edit_bones)
        heights = [p.dot(self.up) for b in bones for p in (b.head, b.tail)]
        self.H = (max(heights) - min(heights)) if heights else 1.0
        self.H = self.H or 1.0

    def show(self, name, shape, size, group, coll):
        self.ctrls.append(Ctrl(name, shape, size, group, coll))

    # --- chains ---------------------------------------------------------------------------------
    def _regions(self, group, strands):
        """Which region control each strand belongs to, and that region's outward direction."""
        up, fwd = self.up, self.fwd
        left = up.cross(fwd)  # character's left
        if group == "breast":  # one control per breast, pointing the way the breast does
            out, dirs = [], {}
            for s in strands:
                side = (self.eb(s[-1]).tail - self.eb(s[0]).head).dot(left) + self.eb(s[0]).head.dot(left)
                region = "left" if side > 1e-6 else "right" if side < -1e-6 else "mid"
                d = self.eb(s[-1]).tail - self.eb(s[0]).head
                d = d.normalized() if d.length > 1e-6 else fwd
                dirs[region] = (dirs[region] + d).normalized() if region in dirs else d
                out.append(region)
            return out, dirs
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

    def build(self, groups: dict[str, list[str]]):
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

            # Region controls, hanging where the group hangs from (head for hair, hips for a tail).
            region_parent = self.ctrl_parent(members[0])
            region_of, dirs = self._regions(group, strands) if strands else ([], {})
            region_ctrl = {}
            for region in sorted(set(region_of)):
                idx = [i for i, r in enumerate(region_of) if r == region]
                d = dirs[region]
                if group == "hair":
                    center = sum((self.eb(strands[i][0]).head for i in idx), Vector()) / len(idx)
                    reach = max((self.eb(n).tail - center).dot(d) for i in idx for n in strands[i])
                    pos = center + d * (max(reach, 0.0) + 0.04 * H)
                elif group == "breast":  # just in front of the tip, so it doesn't hide inside the mesh
                    pos = sum((self.eb(strands[i][-1]).tail for i in idx), Vector()) / len(idx) + d * 0.03 * H
                else:
                    pos = self.eb(strands[idx[0]][0]).head.copy()
                name = f"{PREFIX}{group}_{region}"
                self.oriented(name, pos, d, 0.05 * H, region_parent)
                self.show(name, "circle" if group == "hair" else "circle_mid", 0.035 * H, group, group)
                region_ctrl[region] = (name, d)

            for i, n in enumerate(members, 1):
                hp = parent_of[n]
                parent = self.d2c[hp] if hp else self.ctrl_parent(n)
                ctrl = f"{PREFIX}{group}_{i:03d}"
                if n in hubs:
                    self.copy(ctrl, n, parent)
                    self.show(ctrl, "circle_mid", 0.03 * H, group, group)
                    self.drive.append((n, ctrl))
                    self.d2c[n] = ctrl
                    continue
                strand = strands[strand_of[n]]
                rname, d = region_ctrl[region_of[strand_of[n]]]
                reg = f"{PREFIX}MCH_{group}_reg_{i:03d}"
                self.oriented(reg, self.eb(n).head.copy(), d, max(self.eb(n).length, 1e-3), parent)
                self.mch.append(reg)
                self.regions.append(Region(reg, rname, 1.0 / len(strand)))

                self.copy(ctrl, n, reg)
                self.show(ctrl, "circle_mid", 0.018 * H, group, f"{group}_detail")
                dyn = f"{PREFIX}MCH_{group}_dyn_{i:03d}"
                self.copy(dyn, n, ctrl)
                self.mch.append(dyn)
                self.drive.append((n, dyn))
                self.d2c[n] = dyn
                self.dynamics.append((group, dyn, ctrl))


def _collection(arm, key):
    name, visible = COLLECTIONS[key]
    coll = arm.collections_all.get(name)
    if coll is None:
        coll = arm.collections.new(name)
        coll.is_visible = visible
    return coll


def _constraint(pb, kind, name, ob, target):
    c = pb.constraints.new(kind)
    c.name, c.target, c.subtarget = name, ob, target
    return c


def build(ob) -> int:
    """Add the physics controls for the stored chains. Returns the number of chain bones set up."""
    if has_physics(ob):
        raise ValueError("This character already has PhysicsSmith controls. Remove them first.")
    if legacy_rigsmith(ob):
        raise ValueError("An older Rigsmith rig still runs this character's hair/tail. "
                         "Press Update Rig in Rigsmith first, then add physics here.")
    groups = chains_of(ob)
    taken = {n for names in groups.values() for n in names}
    clash = taken & driven_elsewhere(ob)
    if clash:
        raise ValueError(f"Another rig already drives {len(clash)} of these bones (e.g. {sorted(clash)[0]}). "
                         "Detect again to leave them out.")
    if not taken:
        raise ValueError("No hair, tail or breast bones listed. Press Detect, or add bones by hand.")

    # The originals stop following their own pose and constraints: the controls drive them now.
    state = {"muted": [], "hidden": []}
    for name in sorted(taken):
        pb = ob.pose.bones[name]
        pb.matrix_basis = Matrix()
        for c in pb.constraints:
            if not c.mute and not c.name.startswith("PS "):
                c.mute = True
                state["muted"].append([name, c.name])
        if not pb.bone.hide:
            pb.bone.hide = True
            state["hidden"].append(name)

    mode = ob.mode
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        b = _Builder(ob)
        b.build(groups)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')

    P, B = ob.pose.bones, ob.data.bones
    for owner, source in b.drive:
        _constraint(P[owner], 'COPY_TRANSFORMS', "PS Copy", ob, source)
    for r in b.regions:
        c = _constraint(P[r.owner], 'COPY_ROTATION', "PS Region", ob, r.ctrl)
        c.owner_space = c.target_space = 'LOCAL'
        c.influence = r.influence
    for c in b.ctrls:
        pb = P[c.name]
        pb.custom_shape = widgets.get(c.shape)
        pb.use_custom_shape_bone_size = True
        s = c.size / max(B[c.name].length, 1e-6)
        pb.custom_shape_scale_xyz = (s, 1.0, s)
        pb.color.palette = PALETTE.get(c.group, 'THEME09')
        pb.lock_location = (True, True, True)
        B[c.name].show_wire = True
        _collection(ob.data, c.coll).assign(B[c.name])
    mch = _collection(ob.data, "mch")
    for name in b.mch:
        mch.assign(B[name])
    state.update({"dynamics": [list(d) for d in b.dynamics], "up": list(b.up), "fwd": list(b.fwd)})
    save_state(ob, state)
    if mode == 'POSE':
        bpy.ops.object.mode_set(mode='POSE')
    return len(taken)


def remove(ob):
    """Take every PhysicsSmith bone, constraint and baked key off; the originals are as before."""
    from . import dynamics
    state = state_of(ob)
    dynamics.clear(ob)
    for pb in ob.pose.bones:
        for c in list(pb.constraints):
            if c.name.startswith("PS "):
                pb.constraints.remove(c)
    for bone, cname in state.get("muted", []):
        pb = ob.pose.bones.get(bone)
        if pb and cname in pb.constraints:
            pb.constraints[cname].mute = False
    for bone in state.get("hidden", []):
        if bone in ob.data.bones:
            ob.data.bones[bone].hide = False
    mode = ob.mode
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = ob.data.edit_bones
    for eb in [eb for eb in ebs if eb.get(TAG)]:
        ebs.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')
    for name, _ in COLLECTIONS.values():
        coll = ob.data.collections_all.get(name)
        if coll is not None:
            ob.data.collections.remove(coll)
    if STATE_KEY in ob:
        del ob[STATE_KEY]
    if mode == 'POSE':
        bpy.ops.object.mode_set(mode='POSE')


def reset_pose(ob, selected_only=False):
    """Controls back to rest (baked dyn bones are left alone)."""
    for pb in ob.pose.bones:
        if not pb.name.startswith(PREFIX) or pb.name.startswith(PREFIX + "MCH"):
            continue
        if selected_only and not pb.bone.select:
            continue
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)
        pb.rotation_axis_angle = (0, 0, 1, 0)
        pb.scale = (1, 1, 1)
