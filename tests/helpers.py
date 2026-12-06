"""Shared test helpers: the failure list, check(), building armatures, pose reset and drift."""
import math
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import rigs  # noqa: E402
import rigsmith  # noqa: E402
from rigsmith.core import REQUIRED, map_skeleton  # noqa: E402

failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond




def make_armature(name, bones, matrix=Matrix()):
    arm = bpy.data.armatures.new(name)
    ob = bpy.data.objects.new(name, arm)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    inv = matrix.inverted()
    bpy.ops.object.mode_set(mode='EDIT')
    for b in bones:
        eb = arm.edit_bones.new(b.name)
        eb.head = inv @ __import__("mathutils").Vector(b.head)
        eb.tail = inv @ __import__("mathutils").Vector(b.tail)
        eb.use_deform = b.deform
    for b in bones:
        if b.parent:
            arm.edit_bones[b.name].parent = arm.edit_bones[b.parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    ob.matrix_world = matrix
    return ob



def _reset(ob):
    from rigsmith import rig
    for pb in ob.pose.bones:
        pb.matrix_basis = Matrix()
    root = ob.pose.bones.get(rig.ROOT)
    if root:
        for k in list(root.keys()):
            if k.startswith("ik_"):
                root[k] = 0.0
    bpy.context.view_layer.update()


def _drift(ob, names):
    """Largest distance between a bone's posed and rest position (head and tail)."""
    worst = 0.0
    for n in names:
        pb, b = ob.pose.bones[n], ob.data.bones[n]
        worst = max(worst, (pb.head - b.head_local).length, (pb.tail - b.tail_local).length)
    return worst


