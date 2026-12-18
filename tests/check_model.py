"""Check Rigsmith on a real model, read-only: the .blend is opened in memory and never saved.

    blender --background --factory-startup "path/to/model.blend" --python tests/check_model.py
    blender --background --factory-startup "model.blend" --python tests/check_model.py -- --render OUT_DIR

Reports what detection found, builds (or updates) the rig, and measures: rest drift, IK/FK auto-hide,
foot roll, the face board (blink, jaw, smile), hair/tail and shape keys. With --render, also renders
the face for each board expression into OUT_DIR/expressions.png (EEVEE).
Exits with code 1 if a hard check fails.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import rigsmith  # noqa: E402
from rigsmith import rig  # noqa: E402
from rigsmith.core import REQUIRED  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
render_dir = argv[argv.index("--render") + 1] if "--render" in argv else None
problems = []


def say(msg):
    print("  " + msg)


def problem(msg):
    problems.append(msg)
    print("  !! " + msg)


rigsmith.register()
arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']
if not arms:
    print("No armature in this file.")
    sys.exit(1)
ob = max(arms, key=lambda o: len(o.data.bones))
bpy.context.view_layer.objects.active = ob
if ob.mode != 'OBJECT':
    bpy.ops.object.mode_set(mode='OBJECT')
for o in bpy.data.objects:  # judge the rig on its own, without the file's animation (memory only)
    if o.animation_data:
        o.animation_data.action = None
print(f"\n== {os.path.basename(bpy.data.filepath)}: armature '{ob.name}', {len(ob.data.bones)} bones")

if rig.has_rig(ob):
    say("Already rigged: running Update Rig")
    rig.update(ob)
else:
    bpy.ops.rigsmith.detect_skeleton()
st = ob.data.rigsmith
R = rig.mapping_of(ob)
core = sum(r in R for r in REQUIRED)
say(f"Convention: {st.convention}   core bones {core}/{len(REQUIRED)}")
for w in st.warnings:
    say(f"warning: {w.text}")
missing = [r for r in REQUIRED if r not in R]
if missing:
    problem("missing core bones: " + ", ".join(missing))
from rigsmith.core import find_secondary  # noqa: E402
groups = find_secondary(rig.armature_bones(ob), set(R.values()))
say("Left to PhysicsSmith: " + (", ".join(f"{g} {len(v)}" for g, v in groups.items()) or "none"))
if missing:
    print("\nCannot build the rig until those bones are mapped.")
    sys.exit(1)

if not rig.has_rig(ob):
    bpy.ops.rigsmith.rig_character()
if ob.mode != 'OBJECT':
    bpy.ops.object.mode_set(mode='OBJECT')
P, B = ob.pose.bones, ob.data.bones
state = rig.state_of(ob)
rig.reset_pose(ob)
rig.refresh(ob)
originals = [b.name for b in B if not b.get(rig.TAG)]
drift = max(max((P[n].head - B[n].head_local).length, (P[n].tail - B[n].tail_local).length) for n in originals)
say(f"Rig: {len(B) - len(originals)} bones added; rest drift {drift * 1000:.3f} mm")
if drift > 1e-3:
    problem(f"bones move at rest ({drift * 1000:.2f} mm)")
say(f"Face: {len(state.get('face', {}))} dots, pupils {len(state.get('pupils', []))}, "
    f"board knobs {len(state.get('knobs', {}))}, shape keys linked {len(state.get('shape_links', []))}")
for mesh, key, ch in state.get("shape_links", []):
    say(f"   {mesh}: '{key}' <- {ch}")

up = Vector(state["up"])
# IK/FK auto-hide on the left arm.
if "RS_ik_hand.L" in B:
    for ik in (0.0, 1.0):
        P[rig.ROOT]["ik_arm.L"] = ik
        rig.refresh(ob)
        if B["RS_fk_upper_arm.L"].hide != (ik > 0.5) or B["RS_ik_hand.L"].hide != (ik < 0.5):
            problem(f"IK/FK auto-hide wrong at IK={ik}")
    P[rig.ROOT]["ik_arm.L"] = 0.0
# Foot roll forward lifts the heel.
if "RS_foot_roll.L" in P and "foot.L" in R:
    P[rig.ROOT]["ik_leg.L"] = 1.0
    P["RS_foot_roll.L"].rotation_euler = (-0.6, 0, 0)
    rig.refresh(ob)
    lift = (P[R["foot.L"]].head - B[R["foot.L"]].head_local).dot(up)
    say(f"Foot roll 34°: heel lifts {lift * 100:.1f} cm")
    if lift <= 0:
        problem("foot roll didn't lift the heel")
    P["RS_foot_roll.L"].rotation_euler = (0, 0, 0)

knobs = state.get("knobs", {})


def knob(pose):
    for k in knobs:
        P[k].location = (0, 0, 0)
    for k, (x, z) in pose.items():
        if f"RS_board_{k}" in P:
            P[f"RS_board_{k}"].location = (x, 0, z)
    rig.refresh(ob)


def biggest_move():
    return max((P[o].head - B[o].head_local).length for o in state.get("face", {})) if state.get("face") else 0.0


r = next(iter(knobs.values()))[1] if knobs else 0.0
EXPRESSIONS = {
    "neutral": {},
    "smile": {"corner.L": (0, r), "corner.R": (0, r)},
    "frown": {"corner.L": (0, -r), "corner.R": (0, -r)},
    "blink": {"blink.L": (0, -r), "blink.R": (0, -r)},
    "jaw open": {"jaw": (0, -r)},
    "brows up": {"brow.L": (0, r), "brow.R": (0, r), "blink.L": (0, 0.6 * r), "blink.R": (0, 0.6 * r)},
    "angry": {"brow.L": (r, -r), "brow.R": (-r, -r)},
    "shocked": {"pupils": (0, -r), "brow.L": (0, r), "brow.R": (0, r), "blink.L": (0, r), "blink.R": (0, r)},
}
if knobs:
    for label, pose in list(EXPRESSIONS.items())[1:]:
        knob(pose)
        say(f"Board '{label}': face bones move up to {biggest_move() * 100:.2f} cm")
    knob({})

if render_dir:
    import numpy as np
    os.makedirs(render_dir, exist_ok=True)
    mw = ob.matrix_world
    pts = [mw @ B[o].head_local for o in state.get("face", {})] or [mw @ B[R["head"]].head_local]
    center = sum(pts, Vector()) / len(pts)
    fwd = (mw.to_3x3() @ Vector(state["fwd"])).normalized()
    cam = bpy.data.objects.new("RS_check_cam", bpy.data.cameras.new("RS_check_cam"))
    cam.data.lens = 85
    bpy.context.scene.collection.objects.link(cam)
    head_h = max(0.25, 0.1 * (max(p.z for p in pts) - min(p.z for p in pts)))
    cam.location = center + fwd * 0.62 * max(1.0, head_h / 0.25)
    cam.rotation_euler = (-fwd).to_track_quat('-Z', 'Y').to_euler()
    sc = bpy.context.scene
    sc.camera = cam
    sc.render.engine = 'BLENDER_EEVEE_NEXT'
    sc.eevee.taa_render_samples = 8
    sc.render.resolution_x = sc.render.resolution_y = 360
    tiles = []
    for label, pose in EXPRESSIONS.items():
        knob(pose)
        path = os.path.join(render_dir, label.replace(" ", "_") + ".png")
        sc.render.filepath = path
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(path)
        tiles.append(np.array(img.pixels[:], dtype=np.float32).reshape(img.size[1], img.size[0], 4))
    knob({})
    h, w = tiles[0].shape[:2]
    cols = 4
    rows = math.ceil(len(tiles) / cols)
    sheet = np.ones((h * rows, w * cols, 4), dtype=np.float32)
    for i, t in enumerate(tiles):
        row, col = divmod(i, cols)
        sheet[(rows - 1 - row) * h:(rows - row) * h, col * w:(col + 1) * w] = t
    im = bpy.data.images.new("RS_check_sheet", w * cols, h * rows)
    im.pixels = sheet.ravel()
    im.filepath_raw = os.path.join(render_dir, "expressions.png")
    im.file_format = 'PNG'
    im.save()
    say(f"Rendered {len(tiles)} expressions -> {im.filepath_raw}  ({', '.join(EXPRESSIONS)})")

print(f"\n{'PROBLEMS: ' + str(len(problems)) if problems else 'MODEL OK'}  (file not saved)")
sys.exit(1 if problems else 0)
