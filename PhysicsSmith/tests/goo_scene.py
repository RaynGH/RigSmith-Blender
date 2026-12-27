"""Two balls that touch, for the goo tests."""
import bpy


def balls(gap=0.0):
    out = []
    for x in (-0.5, 0.5 + gap):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, location=(x, 0, 0.5), segments=32, ring_count=16)
        out.append(bpy.context.object)
    return out


def stick(a, b, **kw):
    """Through the button."""
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for o in (b, a):
        o.select_set(True)
    bpy.context.view_layer.objects.active = a
    bpy.ops.physicssmith.goo_add(**kw)
    return bpy.context.active_object


def slide(ob, keys):
    for f, x in keys:
        ob.location.x = x
        ob.keyframe_insert("location", frame=f)
