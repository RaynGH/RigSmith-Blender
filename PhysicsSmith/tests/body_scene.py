"""A simple character with skin, for the collision tests: 1.7 tall, facing -Y, in a T-pose."""
import bmesh
import bpy
from mathutils import Matrix, Vector

from physicssmith.core import BoneInfo

BONES = [
    ("root", None, (0, 0, 0), (0, 0, 0.2)),
    ("spine lower", "root", (0, 0, 0.95), (0, 0, 1.2)),
    ("spine upper", "spine lower", (0, 0, 1.2), (0, 0, 1.45)),
    ("head neck", "spine upper", (0, 0, 1.45), (0, 0, 1.55)),
    ("head", "head neck", (0, 0, 1.55), (0, 0, 1.75)),
    ("arm left upper", "spine upper", (0.17, 0, 1.42), (0.45, 0, 1.42)),
    ("arm left lower", "arm left upper", (0.45, 0, 1.42), (0.70, 0, 1.42)),
    ("arm left hand", "arm left lower", (0.70, 0, 1.42), (0.88, 0, 1.42)),
    ("breast left", "spine upper", (0.08, -0.07, 1.30), (0.09, -0.19, 1.29)),
    ("breast right", "spine upper", (-0.08, -0.07, 1.30), (-0.09, -0.19, 1.29)),
    ("hair back 1", "head", (0, 0.10, 1.66), (0, 0.14, 1.54)),
    ("hair back 2", "hair back 1", (0, 0.14, 1.54), (0, 0.15, 1.40)),
    ("hair back 3", "hair back 2", (0, 0.15, 1.40), (0, 0.155, 1.26)),
    ("hair back 4", "hair back 3", (0, 0.155, 1.26), (0, 0.16, 1.12)),
]
# bone: center, size along each axis (radii)
SKIN = {
    "spine lower": ((0, 0, 1.08), (0.14, 0.10, 0.15)),
    "spine upper": ((0, 0, 1.32), (0.17, 0.11, 0.16)),
    "head neck": ((0, 0, 1.50), (0.05, 0.05, 0.06)),
    "head": ((0, 0, 1.66), (0.085, 0.10, 0.12)),
    "arm left upper": ((0.31, 0, 1.42), (0.15, 0.045, 0.045)),
    "arm left lower": ((0.58, 0, 1.42), (0.14, 0.035, 0.035)),
    "arm left hand": ((0.79, 0, 1.42), (0.09, 0.045, 0.02)),
    "breast left": ((0.085, -0.12, 1.295), (0.06, 0.06, 0.06)),
    "breast right": ((-0.085, -0.12, 1.295), (0.06, 0.06, 0.06)),
    "hair back 1": ((0, 0.12, 1.60), (0.03, 0.03, 0.07)),
    "hair back 2": ((0, 0.145, 1.47), (0.03, 0.03, 0.08)),
    "hair back 3": ((0, 0.153, 1.33), (0.03, 0.03, 0.08)),
    "hair back 4": ((0, 0.158, 1.19), (0.025, 0.025, 0.08)),
}


def bones():
    return [BoneInfo(n, p, h, t) for n, p, h, t in BONES]


def skin(ob, only=None):
    """The mesh, on the armature `ob`."""
    bm = bmesh.new()
    layer = bm.verts.layers.deform.verify()
    names = [n for n in SKIN if only is None or n in only]
    for i, n in enumerate(names):
        center, radii = SKIN[n]
        made = bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=1.0,
                                         matrix=Matrix.Translation(center) @ Matrix.Diagonal((*radii, 1)))
        for v in made["verts"]:
            v[layer][i] = 1.0
    me = bpy.data.meshes.new(ob.name + " skin")
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(ob.name + " skin", me)
    bpy.context.scene.collection.objects.link(o)
    o.matrix_world = ob.matrix_world
    for n in names:
        o.vertex_groups.new(name=n)
    o.modifiers.new("Armature", 'ARMATURE').object = ob
    return o


def aim(ob, name, target, frame):
    """Key a bone's rotation so that it points at `target` (armature space)."""
    bpy.context.scene.frame_set(frame)
    pb = ob.pose.bones[name]
    pb.rotation_mode = 'QUATERNION'
    m = pb.matrix.copy()
    turn = m.to_3x3().col[1].rotation_difference(Vector(target) - m.translation)
    pb.matrix = Matrix.Translation(m.translation) @ turn.to_matrix().to_4x4() @ m.to_3x3().normalized().to_4x4()
    pb.keyframe_insert("rotation_quaternion", frame=frame)
    bpy.context.view_layer.update()
