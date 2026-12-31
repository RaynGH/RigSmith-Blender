"""Call every PhysicsSmith panel's draw() with a stand-in layout, before and after adding the controls.

    blender --background --factory-startup --python tests/ui_smoke.py

Catches errors in panel code, which the headless tests can't otherwise reach. Exits 1 on failure.
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import bpy  # noqa: E402

import physicssmith  # noqa: E402
import rigs  # noqa: E402
from helpers import make_armature  # noqa: E402
import goo_scene  # noqa: E402
import test_drops  # noqa: E402
import test_goo  # noqa: E402
from physicssmith import goo, ui  # noqa: E402


class Fake:
    """Accepts any layout call."""
    def __getattr__(self, name):
        return lambda *a, **k: (Fake(), Fake()) if name == "panel" else Fake()

    def __setattr__(self, k, v):
        pass


def draw_all(ctx, label):
    for cls in ui.classes:
        if hasattr(cls, "poll") and not cls.poll(ctx):
            continue
        fake = type("PanelStandIn", (), {})()
        fake.layout = Fake()
        for k, v in vars(cls).items():
            if callable(v) and k not in ("draw", "poll", "draw_header"):
                setattr(fake, k, v.__get__(fake))
        cls.draw(fake, ctx)
        print(f"  {label}: drew {cls.__name__}")


ok = True
physicssmith.register()
try:
    bones, _ = rigs.xps_game_rip()
    ob = make_armature("A", bones)
    ctx = type("Ctx", (), {"active_object": ob, "object": ob, "scene": bpy.context.scene, "view_layer": bpy.context.view_layer})()
    draw_all(ctx, "new armature")
    bpy.ops.physicssmith.detect()
    ob.data.physicssmith.skipped = 2
    draw_all(ctx, "detected")
    bpy.ops.physicssmith.build()
    draw_all(ctx, "built")
    ob.data.physicssmith.still = True
    draw_all(ctx, "baked without motion")
    ctx.scene.use_preview_range = True
    ob["physicssmith_test"] = (3, 9)
    draw_all(ctx, "only a test baked")
    bpy.ops.object.mode_set(mode='OBJECT')
    a, b = goo_scene.balls()
    ball = goo_scene.stick(a, b)
    ctx = type("Ctx", (), {"active_object": ball, "object": ball, "scene": bpy.context.scene, "view_layer": bpy.context.view_layer})()
    draw_all(ctx, "goo selected")
    nodes = goo.look(goo.modifier(ball))[1]
    test_goo.old_sliders(goo.look(goo.modifier(ball))[0].node_tree, Cloud=0.5)
    draw_all(ctx, "goo with the old slider selected")
    nodes.remove(nodes["Cloud"])
    draw_all(ctx, "older goo selected")
    goo.modifier(ball).node_group = test_drops.old_nodes()
    draw_all(ctx, "goo without drips selected")
    for picked in ([a, b], [a]):
        ctx = type("Ctx", (), {"active_object": a, "object": a, "selected_objects": picked, "mode": 'OBJECT',
                               "scene": bpy.context.scene, "view_layer": bpy.context.view_layer})()
        draw_all(ctx, f"{len(picked)} mesh(es) selected")
    empty = type("Ctx", (), {"active_object": None, "object": None, "scene": bpy.context.scene, "view_layer": bpy.context.view_layer})()
    draw_all(empty, "nothing selected")
except Exception:
    traceback.print_exc()
    ok = False
finally:
    physicssmith.unregister()
print("UI SMOKE PASSED" if ok else "UI SMOKE FAILED")
sys.exit(0 if ok else 1)
