"""Control shapes. Drawn in bone space with use_custom_shape_bone_size, so Y=1 is the bone's tail.

Scale is set per control with custom_shape_scale_xyz = (s, 1, s): X/Z set the size,
Y stays proportional to the bone so "mid" shapes sit halfway along it.
"""
import math

import bpy

PREFIX = "WGT-PS_"


def _ring(r=1.0, y=0.0, n=32):
    pts = [(r * math.cos(2 * math.pi * i / n), y, r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return pts, [(i, (i + 1) % n) for i in range(n)]


_SHAPES = {
    "circle": lambda: _ring(1.0, 0.0),
    "circle_mid": lambda: _ring(1.0, 0.5),
}


def get(kind: str):
    name = PREFIX + kind
    ob = bpy.data.objects.get(name)
    if ob is not None and ob.type == 'MESH':
        return ob
    verts, edges = _SHAPES[kind]()
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, edges, [])
    # Not linked to any scene: a custom shape counts as a user, so it's saved with the file.
    return bpy.data.objects.new(name, me)
