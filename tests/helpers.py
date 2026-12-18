"""Shared test helpers: the failure list, check(), building armatures."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

failures = []
# Rigsmith, for the tests that run both add-ons together: a sibling checkout, or RIGSMITH_DIR.
RIGSMITH_DIR = os.environ.get("RIGSMITH_DIR", os.path.join(os.path.dirname(os.path.dirname(HERE)), "Rigsmith"))


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


def make_armature(name, bones, matrix=Matrix()):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    arm = bpy.data.armatures.new(name)
    ob = bpy.data.objects.new(name, arm)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    inv = matrix.inverted()
    bpy.ops.object.mode_set(mode='EDIT')
    for b in bones:
        eb = arm.edit_bones.new(b.name)
        eb.head, eb.tail = inv @ Vector(b.head), inv @ Vector(b.tail)
        eb.use_deform = b.deform
    for b in bones:
        if b.parent:
            arm.edit_bones[b.name].parent = arm.edit_bones[b.parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    ob.matrix_world = matrix
    return ob


def move_bone(ob, name, world_offset, frame=None):
    """Pose `name` so its head moves by world_offset (armature space), optionally keying it."""
    pb = ob.pose.bones[name]
    pb.location = pb.bone.matrix_local.inverted().to_3x3() @ Vector(world_offset)
    if frame is not None:
        pb.keyframe_insert("location", frame=frame)
