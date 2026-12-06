"""Control shapes. Drawn in bone space with use_custom_shape_bone_size, so Y=1 is the bone's tail.

Scale is set per control with custom_shape_scale_xyz = (s, 1, s): X/Z set the size,
Y stays proportional to the bone so "mid" shapes sit halfway along it.
"""
import math

import bpy

PREFIX = "WGT-RS_"


def _ring(r=1.0, y=0.0, n=32, plane="XZ"):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        c, s = r * math.cos(a), r * math.sin(a)
        pts.append({"XZ": (c, y, s), "XY": (c, s + y, 0.0), "YZ": (0.0, c + y, s)}[plane])
    return pts, [(i, (i + 1) % n) for i in range(n)]


def _merge(*parts):
    verts, edges = [], []
    for v, e in parts:
        o = len(verts)
        verts += v
        edges += [(a + o, b + o) for a, b in e]
    return verts, edges


def _box(y0=0.0, y1=1.0, r=1.0):
    v = [(x, y, z) for y in (y0, y1) for x in (-r, r) for z in (-r, r)]
    e = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
    return v, e


def _root():
    ring = _ring(1.0)
    arrows = []
    for a in range(4):
        ang = a * math.pi / 2
        c, s = math.cos(ang), math.sin(ang)
        px, pz = -s, c
        tip = (1.25 * c, 0, 1.25 * s)
        l = (1.05 * c + 0.1 * px, 0, 1.05 * s + 0.1 * pz)
        r = (1.05 * c - 0.1 * px, 0, 1.05 * s - 0.1 * pz)
        arrows.append(([tip, l, r], [(0, 1), (1, 2), (2, 0)]))
    return _merge(ring, *arrows)


_SHAPES = {
    "circle": lambda: _ring(1.0, 0.0),
    "circle_mid": lambda: _ring(1.0, 0.5),
    "box": lambda: _box(0.0, 1.0),
    "sphere": lambda: _merge(_ring(1, 0, 24, "XZ"), _ring(1, 0, 24, "XY"), _ring(1, 0, 24, "YZ")),
    "root": _root,
    # Face board: a square frame for joysticks, a thin vertical frame for sliders (XZ plane, facing forward).
    "square": lambda: ([(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)], [(0, 1), (1, 2), (2, 3), (3, 0)]),
    "slider": lambda: ([(-0.12, 0, -1), (0.12, 0, -1), (0.12, 0, 1), (-0.12, 0, 1)],
                       [(0, 1), (1, 2), (2, 3), (3, 0)]),
}


def _text_outline(text: str):
    """Outline of `text` (letters as edge loops, no fill) in the XZ plane, centered on x, base at z=0,
    cap height about 0.7. Built from a temporary font object and removed again."""
    cu = bpy.data.curves.new("RS_tmp_label", 'FONT')
    cu.body = text
    cu.align_x = 'CENTER'
    cu.fill_mode = 'NONE'
    cu.resolution_u = 2
    tob = bpy.data.objects.new("RS_tmp_label", cu)
    bpy.context.scene.collection.objects.link(tob)
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(tob.evaluated_get(deps))
        verts = [(v.co.x, 0.0, v.co.y) for v in me.vertices]
        edges = [tuple(e.vertices) for e in me.edges]
        bpy.data.meshes.remove(me)
    finally:
        bpy.data.objects.remove(tob)
        bpy.data.curves.remove(cu)
    return verts, edges


def _labeled(base: str, text: str, max_scale: float = 0.62, max_width: float = 3.0):
    """A frame shape with its label written above it.

    Board bones point forward with their X axis to the character's right, which is the viewer's
    LEFT when looking at the face. The text is mirrored on X so it reads left-to-right from the front.
    max_width is in frame half-sizes (the frame spans -1..1); boxes sit ~3.2 apart, so 3.0 can't collide.
    """
    verts, edges = _SHAPES[base]()
    tv, te = _text_outline(text)
    if tv:
        xs = [v[0] for v in tv]
        width = max(xs) - min(xs)
        scale = min(max_scale, max_width / width) if width > 0 else max_scale
        tv = [(-x * scale, 0.0, 1.15 + z * scale) for x, _, z in tv]
        verts, edges = _merge((verts, edges), (tv, te))
    return verts, edges


def get(kind: str):
    """kind is a shape name, or "text:<shape>:<label>[:<max scale>]" for a frame with its name above it."""
    name = PREFIX + kind
    ob = bpy.data.objects.get(name)
    if ob is not None and ob.type == 'MESH':
        return ob
    if kind.startswith("text:"):
        parts = kind.split(":")
        base, text = parts[1], parts[2]
        verts, edges = _labeled(base, text, float(parts[3])) if len(parts) > 3 else _labeled(base, text)
    else:
        verts, edges = _SHAPES[kind]()
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, edges, [])
    ob = bpy.data.objects.new(name, me)
    # Not linked to any scene: a custom shape counts as a user, so it's saved with the file.
    return ob
