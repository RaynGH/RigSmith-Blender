"""Bake only what's needed: Blender works out every visible object again on every frame."""
from __future__ import annotations

from contextlib import contextmanager

GEOMETRY = {'MESH', 'CURVE', 'CURVES', 'SURFACE', 'META', 'FONT', 'POINTCLOUD', 'VOLUME', 'GREASEPENCIL'}


@contextmanager
def geometry_off(context, keep=()):
    """Hide the scene's meshes and curves for a moment, apart from those in `keep`.

    One that something visible depends on, such as the mesh a bone's constraint follows, is still worked out: Blender
    sees to that. Afterwards everything is shown, selected and active as before."""
    objects = context.view_layer.objects
    off = [o for o in objects if o and o.type in GEOMETRY and not o.hide_viewport and o.library is None
           and o not in keep]
    selected, active = [o for o in off if o.select_get()], objects.active
    try:
        for o in off:
            o.hide_viewport = True
        yield
    finally:
        for o in off:
            o.hide_viewport = False
        for o in selected:
            o.select_set(True)
        objects.active = active
