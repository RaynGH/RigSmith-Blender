"""Bake only what's needed.

Blender works out every visible object again on every frame, so a bake hides what it has no use for. And while you're
still trying things out, Test Bake does just the frames you're working on: the timeline's Preview Range."""
from __future__ import annotations

from contextlib import contextmanager

TEST = "physicssmith_test"  # on each object whose bake only covers a test: its first and last frame
RUN_UP = 1.0  # seconds baked before a test's first frame, so the hair and goo are already moving when it starts
GEOMETRY = {'MESH', 'CURVE', 'CURVES', 'SURFACE', 'META', 'FONT', 'POINTCLOUD', 'VOLUME', 'GREASEPENCIL'}


def test_frames(scene):
    """The frames to try out, or None when no Preview Range is set."""
    return (scene.frame_preview_start, scene.frame_preview_end) if scene.use_preview_range else None


def with_run_up(scene, first):
    """Where a test that starts on `first` has to start baking."""
    lead = round(RUN_UP * scene.render.fps / scene.render.fps_base)
    return min(first, max(scene.frame_start, first - lead))


def mark(ob, frames=None):
    """Remember that this object's bake only covers these frames. None: it covers them all, or there is none."""
    if frames:
        ob[TEST] = frames
    elif TEST in ob:
        del ob[TEST]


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
