"""Call every Rigsmith panel's draw() with a stand-in layout, before/after detection and with a rig.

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
from mathutils import Vector  # noqa: E402

import rigs  # noqa: E402
import rigsmith  # noqa: E402
from rigsmith import ui, effects  # noqa: E402


class Fake:
    """Accepts any layout call; panel() returns (header, body) like the real one."""
    def __getattr__(self, name):
        def f(*a, **k):
            return (Fake(), Fake()) if name == "panel" else Fake()
        return f

    def __setattr__(self, k, v):
        pass


def draw_all(ctx, label):
    for cls in ui.classes + tuple(c for c in effects.classes if issubclass(c, bpy.types.Panel)):
        if hasattr(cls, "poll") and not cls.poll(ctx):
            continue
        fake = type("PanelStandIn", (), {})()
        fake.layout = Fake()
        for k, v in vars(cls).items():  # helper methods, like a real panel instance has
            if callable(v) and k not in ("draw", "poll", "draw_header"):
                setattr(fake, k, v.__get__(fake))
        if hasattr(cls, "draw_header"):
            cls.draw_header(fake, ctx)
        cls.draw(fake, ctx)
        print(f"  {label}: drew {cls.__name__}")


ok = True
rigsmith.register()
try:
    bones, _ = rigs.xps_game_rip()
    arm = bpy.data.armatures.new("A")
    ob = bpy.data.objects.new("A", arm)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode='EDIT')
    for b in bones:
        eb = arm.edit_bones.new(b.name)
        eb.head, eb.tail = Vector(b.head), Vector(b.tail)
    for b in bones:
        if b.parent:
            arm.edit_bones[b.name].parent = arm.edit_bones[b.parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    ctx = type("Ctx", (), {"active_object": ob, "object": ob, "scene": bpy.context.scene})()
    draw_all(ctx, "new armature")
    bpy.ops.rigsmith.detect_skeleton()
    draw_all(ctx, "detected")
    bpy.ops.rigsmith.rig_character()
    draw_all(ctx, "rigged")
    from rigsmith import dynamics
    dynamics.bake(ob, 1, 3, 0.25, 0.5, 0.0)
    draw_all(ctx, "baked")
    effects.add_bloom(bpy.context.scene)
    ob["glow"], ob["glow_strength"], ob["glow_width"], ob["glow_color"] = 1.0, 3.0, 0.6, (1, .7, .1)
    draw_all(ctx, "effects on")
    # Every channel gets a readable label in its section.
    labels = {ch: ui._channel_label(ch) for ch in rigsmith.face_board.CHANNELS}
    print("  labels:", labels["mouthSmile_L"], "|", labels["pupilShrink"], "|", labels["teethLowerLeft"],
          "|", labels["jawOpen"])
    assert labels["mouthSmile_L"] == "Smile L" and labels["pupilShrink"] == "Pupil Shrink"
    assert labels["teethLowerLeft"] == "Lower Left" and labels["jawOpen"] == "Open"
    grouped = {ch for _, _, p in ui._EXPR_GROUPS for ch in rigsmith.face_board.CHANNELS if ch.startswith(p)}
    assert grouped == set(rigsmith.face_board.CHANNELS), f"ungrouped: {set(rigsmith.face_board.CHANNELS) - grouped}"
except Exception:
    traceback.print_exc()
    ok = False
finally:
    rigsmith.unregister()
print("UI SMOKE PASSED" if ok else "UI SMOKE FAILED")
sys.exit(0 if ok else 1)
