"""Shared pieces of the rig: constants, small queries, named records, and the one driver helper."""
from __future__ import annotations

import json
import math
from typing import NamedTuple

import bpy
from mathutils import Vector

from ..core import BoneInfo, find_secondary

ROOT = "RS_root"
STATE_KEY = "rigsmith_state"
TAG = "rigsmith"
JAW_EXPR = "RS_MCH_jaw_expr"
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
    "mch": ("RS Mechanism", False),
}
# Collections of rigs built before 0.12, when hair/tail/breasts were part of Rigsmith (removed with the rig).
LEGACY_COLLECTIONS = ("RS Hair", "RS Hair Detail", "RS Tail", "RS Tail Detail", "RS Breasts", "RS Breasts Detail")
LEGACY_PHYSICS = ("RS_hair_", "RS_tail_", "RS_breast_", "RS_MCH_hair_", "RS_MCH_tail_", "RS_MCH_breast_")
# Bones the PhysicsSmith add-on adds carry this tag; Rigsmith leaves them alone.
PHYSICS_TAG = "physicssmith"
# Sides: blue, red, yellow. Board frames: grey.
PALETTE = {"L": 'THEME04', "R": 'THEME01', None: 'THEME09', "board": 'THEME13'}


# --- named records the builder collects in edit mode and generate() applies afterwards -------

class Ctrl(NamedTuple):
    """A control the animator sees: its shape, size (world units), color key, collection."""
    name: str
    shape: str
    size: float
    palette: str | None
    coll: str
    lock_loc: bool


class Drive(NamedTuple):
    """`owner` copies `source` (Copy Transforms). With ik_prop, influence follows that IK/FK slider."""
    owner: str
    source: str
    cname: str = "RS Copy"
    ik_prop: str | None = None


class IK(NamedTuple):
    owner: str
    target: str
    pole: str
    pole_angle: float


class Track(NamedTuple):
    owner: str
    target: str


class Roll(NamedTuple):
    """Foot-roll pivot: rotates on X with the roll control, within [lo, hi]."""
    pivot: str
    ctrl: str
    lo: float
    hi: float


class Region(NamedTuple):
    """A hair/tail segment's region MCH copies its region control's rotation at `influence`."""
    owner: str
    ctrl: str
    influence: float


class Visibility(NamedTuple):
    """Control shown only while its limb is in `mode` ("ik" or "fk")."""
    bone: str
    ik_prop: str
    mode: str


# --- queries ------------------------------------------------------------------------------------

def ik_prop(limb: str, side: str) -> str:
    return f"ik_{limb}.{side}"


def has_rig(ob) -> bool:
    return ob is not None and ob.type == 'ARMATURE' and ROOT in ob.data.bones


def mapping_of(ob) -> dict[str, str]:
    bones = ob.data.bones
    return {it.role: it.bone for it in ob.data.rigsmith.mapping if it.bone and it.bone in bones}


def physics_bones(ob) -> set[str]:
    """Hair, tail and breast bones (by name), and anything PhysicsSmith set up: Rigsmith leaves these
    to PhysicsSmith, and gives no face dots on or under them."""
    mapped = set(mapping_of(ob).values())
    out = {n for names in find_secondary(armature_bones(ob), mapped).values() for n in names}
    for pb in ob.pose.bones:
        if pb.bone.get(PHYSICS_TAG) or any(c.name.startswith("PS ") for c in pb.constraints):
            out.add(pb.name)
    return out - mapped


def legacy_physics(ob) -> bool:
    """A rig built before 0.12 still carries Rigsmith's own hair/tail/breast controls."""
    return ob is not None and any(b.name.startswith(LEGACY_PHYSICS) for b in ob.data.bones)


def state_of(ob) -> dict:
    return json.loads(ob.get(STATE_KEY, "{}"))


def save_state(ob, state: dict):
    ob[STATE_KEY] = json.dumps(state)


def armature_bones(obj) -> list[BoneInfo]:
    """Bones in world space, so imports with a rotated armature object (FBX Y-up) still read Z-up."""
    mw = obj.matrix_world
    return [
        BoneInfo(
            name=b.name,
            parent=b.parent.name if b.parent else None,
            head=tuple(mw @ b.head_local),
            tail=tuple(mw @ b.tail_local),
            deform=b.use_deform,
        )
        for b in obj.data.bones
    ]


def refresh(ob=None):
    """Re-evaluate the scene. With ob: also tag it, because a property set from Python tags nothing,
    and armature-level drivers (IK/FK control visibility) would keep their old value."""
    if ob is not None:
        ob.update_tag()
        ob.data.update_tag()
    bpy.context.view_layer.update()


def action_curves(owner):
    """The F-curves that animate `owner` (an object's animation data, or an NLA strip)."""
    action = owner.action
    if action is None:
        return ()
    try:  # Blender 4.4+: layered actions
        from bpy_extras import anim_utils
        bag = anim_utils.action_get_channelbag_for_slot(action, owner.action_slot)
        return bag.fcurves if bag is not None else ()
    except (ImportError, AttributeError):
        return action.fcurves


def bone_path(bone: str) -> str:
    """'pose.bones["..."]' with the name escaped, safe for any bone name."""
    return f'pose.bones["{bpy.utils.escape_identifier(bone)}"]'


# --- drivers ------------------------------------------------------------------------------------

def prop_var(name: str, ob, data_path: str):
    """Driver variable reading a property of ob (e.g. a board channel or an IK/FK slider)."""
    return ("SINGLE_PROP", name, ob, data_path)


def bone_var(name: str, ob, bone: str, transform: str, space: str = 'LOCAL_SPACE'):
    """Driver variable reading a bone's transform channel (e.g. 'LOC_Z')."""
    return ("TRANSFORMS", name, ob, bone, transform, space)


def add_driver(owner, path: str, expression: str, variables, index: int = -1):
    """One place that builds drivers. Expressions stay "simple" (arithmetic, min/max), so they run
    even when Blender's auto-run of Python scripts is off."""
    fc = owner.driver_add(path, index) if index >= 0 else owner.driver_add(path)
    d = fc.driver
    d.type = 'SCRIPTED'
    d.expression = expression
    for v in variables:
        var = d.variables.new()
        var.type, var.name = v[0], v[1]
        t = var.targets[0]
        if v[0] == "SINGLE_PROP":
            t.id_type = 'OBJECT'
            t.id, t.data_path = v[2], v[3]
        else:
            t.id, t.bone_target, t.transform_type, t.transform_space = v[2], v[3], v[4], v[5]
    return fc


# --- geometry -----------------------------------------------------------------------------------

def same_rest(a, b, eps=1e-5) -> bool:
    return (a.head - b.head).length < eps and (a.tail - b.tail).length < eps and abs(a.roll - b.roll) < eps


def pole_angle(base, ik, pole: Vector) -> float:
    """Pole angle that keeps the IK chain at its rest pose (base/ik are edit bones)."""
    axis = (base.tail - base.head).normalized()
    normal = (ik.tail - base.head).cross(pole - base.head)
    projected = normal.cross(axis)
    x = base.x_axis
    # Signed angle from the bone's X axis to the pole direction, around the bone axis.
    return -math.atan2(x.cross(projected).dot(axis), x.dot(projected))
