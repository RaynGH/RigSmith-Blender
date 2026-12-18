"""PhysicsSmith and Rigsmith on the same character, in either order, through Update Rig and Remove."""
import math
import os
import sys

import bpy

import physicssmith
import rigs
from helpers import RIGSMITH_DIR, check, make_armature
from physicssmith import dynamics, rig

HAIR = ("gdu hair front l3", "head hair 1", "gdu hair side l")


def _turned(ob, n):
    return ob.pose.bones[n].matrix.to_quaternion().rotation_difference(
        ob.data.bones[n].matrix_local.to_quaternion()).angle


def _head_carries_hair(ob, ctrl, label):
    P = ob.pose.bones
    P[ctrl].rotation_mode = 'XYZ'
    P[ctrl].rotation_euler = (0.6, 0, 0)
    bpy.context.view_layer.update()
    for n in HAIR:
        check(abs(_turned(ob, n) - 0.6) < 1e-3, f"{label}: {ctrl} turned {n} by {_turned(ob, n):.3f}, want 0.6")
    P[ctrl].rotation_euler = (0, 0, 0)
    bpy.context.view_layer.update()


def _no_face_dots_on_physics(ob, label):
    """Rigsmith must leave hair/tail/breast bones and PhysicsSmith's own bones to PhysicsSmith."""
    chains = {it.bone for it in ob.data.physicssmith.chains}
    for pb in ob.pose.bones:
        if pb.name in chains or pb.bone.get(rig.TAG):
            rs = [c.name for c in pb.constraints if c.name.startswith("RS ")]
            check(not rs, f"{label}: Rigsmith put {rs} on {pb.name}")
    check(not [b.name for b in ob.data.bones if b.name.startswith(("RS_hair", "RS_tail", "RS_breast"))],
          f"{label}: Rigsmith still builds hair/tail/breast controls")


def test_shared_files():
    """Each add-on installs on its own, so the bone-name parsing is copied: the copies must not drift apart."""
    here = os.path.dirname(physicssmith.__file__)
    for name in ("naming.py", "skeleton.py"):
        with open(os.path.join(here, "core", name), encoding="utf-8") as a, \
                open(os.path.join(RIGSMITH_DIR, "rigsmith", "core", name), encoding="utf-8") as b:
            check(a.read() == b.read(), f"core/{name} differs between Rigsmith and PhysicsSmith")


def test_with_rigsmith():
    if not check(os.path.isdir(os.path.join(RIGSMITH_DIR, "rigsmith")), f"no Rigsmith at {RIGSMITH_DIR}"):
        return
    if RIGSMITH_DIR not in sys.path:
        sys.path.insert(0, RIGSMITH_DIR)
    import rigsmith
    rigsmith.register()
    physicssmith.register()
    try:
        bones, _ = rigs.xps_game_rip()

        # Rigsmith first, PhysicsSmith on top.
        ob = make_armature("RsThenPs", bones)
        bpy.ops.rigsmith.detect_skeleton()
        bpy.ops.rigsmith.rig_character()
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.physicssmith.detect()
        st = ob.data.physicssmith
        check(st.skipped == 0, f"Rigsmith-first: {st.skipped} chain bones seen as driven by another rig")
        check(len(st.chains) == 16, f"Rigsmith-first: {len(st.chains)} chain bones, want 16")
        bpy.ops.physicssmith.build()
        check(rig.has_physics(ob), "Rigsmith-first: physics controls not built")
        _no_face_dots_on_physics(ob, "Rigsmith-first")
        _head_carries_hair(ob, "RS_head", "Rigsmith-first")
        check(rig.state_of(ob)["fwd"] == rigsmith.rig.state_of(ob)["fwd"], "forward not taken from Rigsmith")

        # Bake through Rigsmith's torso control.
        P, scene = ob.pose.bones, bpy.context.scene
        P["RS_torso"].keyframe_insert("location", frame=1)
        P["RS_torso"].location = (0.4, 0, 0)
        P["RS_torso"].keyframe_insert("location", frame=8)
        bpy.ops.physicssmith.bake()
        tail_end = max(d for g, d, c in rig.state_of(ob)["dynamics"] if g == "tail")
        scene.frame_set(10)
        check(P[tail_end].rotation_quaternion.angle > math.radians(2), "Rigsmith-first: tail doesn't lag the torso")

        # Rigsmith's Update Rig and Remove leave the physics working.
        bpy.ops.rigsmith.update_rig('EXEC_DEFAULT')
        check(rig.has_physics(ob) and "PS_hair_front" in ob.pose.bones, "Update Rig removed the physics controls")
        check(dynamics.has_bake(ob), "Update Rig removed the physics bake")
        scene.frame_set(1)
        _head_carries_hair(ob, "RS_head", "after Update Rig")
        bpy.ops.rigsmith.remove_rig('EXEC_DEFAULT')
        check("PS_hair_front" in ob.pose.bones, "Rigsmith's Remove removed the physics controls")
        bpy.ops.object.mode_set(mode='OBJECT')
        _head_carries_hair(ob, "head neck upper", "after Rigsmith Remove")
        bpy.ops.physicssmith.remove('EXEC_DEFAULT')
        left = [b.name for b in ob.data.bones if b.name.startswith(("PS_", "RS_"))]
        check(not left, f"both removed, bones left: {left[:5]}")

        # PhysicsSmith first, Rigsmith rigs around it.
        ob = make_armature("PsThenRs", bones)
        bpy.ops.physicssmith.detect()
        bpy.ops.physicssmith.build()
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.rigsmith.detect_skeleton()
        bpy.ops.rigsmith.rig_character()
        _no_face_dots_on_physics(ob, "PhysicsSmith-first")
        _head_carries_hair(ob, "RS_head", "PhysicsSmith-first")
        faces = [b.name for b in ob.data.bones if b.name.startswith("RS_face_")]
        check(len(faces) >= 10, f"PhysicsSmith-first: Rigsmith face dots missing ({len(faces)})")
    finally:
        physicssmith.unregister()
        rigsmith.unregister()
