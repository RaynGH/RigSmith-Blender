# Rigsmith

Animator rigs for imported characters (XPS, MMD, FBX/glTF game rips, VRChat, ...), body and face.
Blender 4.2+ extension, developed on 4.5.

**→ [User Guide](docs/USER_GUIDE.md)**: install, one-click rigging, IK/FK and foot roll, face dots and
the face board, shape keys, effects, troubleshooting.

Hair, tail and breast physics are a separate add-on in this repository,
**[PhysicsSmith](PhysicsSmith/README.md)**, with its own version, tests and zip. Rigsmith
leaves those bones to it; the two work together in either order.

The rest of this page is for development.

## Install

Blender: **Edit → Preferences → Get Extensions → ⌄ (top right) → Install from Disk…** and pick
`dist/rigsmith-<version>.zip`. Then: 3D Viewport → **N** sidebar → **Rigsmith** tab.

## Build (tests + panel check + zip)

```
blender --background --factory-startup --python tools/build.py
blender --background --factory-startup --python tools/build.py -- --bump patch
```

`--bump patch|minor|major` raises the version in `rigsmith/blender_manifest.toml` before packaging.
The build stops at the first failing test.

## Tests

```
blender --background --factory-startup --python tests/run_tests.py   # everything
blender --background --factory-startup --python tests/ui_smoke.py    # panel code only
```

`tests/test_detection.py`, `test_rig.py`, `test_physics_bones.py`, `test_face.py`, `test_effects.py`; skeletons in `tests/rigs.py`.

## Check a real model (read-only, never saves the .blend)

```
blender --background --factory-startup "path/to/model.blend" --python tests/check_model.py
blender --background --factory-startup "path/to/model.blend" --python tests/check_model.py -- --render OUT_DIR
```

Reports detection, rest drift, IK/FK, foot roll, face board movement and shape-key links;
`--render` also writes `OUT_DIR/expressions.png` with the face in 8 board expressions.

## Code layout

- `rigsmith/core/` pure Python, no bpy: skeleton recognition, and hair/tail/breast detection (only to leave
  those bones to PhysicsSmith; `naming.py` and `skeleton.py` are copied in it; its tests check that the copies match)
- `rigsmith/rig/` the control rig: `common` (constants, records, drivers), `builder` (body),
  `limbs`, `face` (dots, pupils), `lifecycle` (generate/remove/update/snap)
- `rigsmith/face_board.py` board knobs, expressions
- `rigsmith/shape_keys.py` the character's own shape keys: finds them by name and puts them on the board
- `rigsmith/effects.py` the effects board in Properties > Object: rim glow, bloom
- `rigsmith/operators.py`, `ui.py`, `props.py`, `widgets.py` Blender commands, panel, data, shapes

- `PhysicsSmith/` the physics add-on: same layout (`physicssmith/`, `tests/`, `tools/build.py`)

## Roadmap

1. **Skeleton recognition** (done): map any humanoid skeleton to canonical roles. Covers Mixamo, Unreal, XPS,
   MMD (Japanese), Source/Valve, 3ds Max Biped, VRoid, DAZ, VRChat/CATS, Character Creator; skips twist/IK/end/
   physics bones; editable mapping in the panel.
2. **Control rig** (done): root, torso, hips, FK spine/neck/head, IK/FK arms and legs with poles and
   no-pop snapping, shoulders, fingers, toes, jaw, eye aim target. Built in place on the model's armature;
   the originals follow through constraints, so weights and unmapped bones (hair, breasts, face) are untouched.
   "Remove Control Rig" restores the armature exactly.
   Next for the rig: foot roll, IK/FK space switching (hand follows world/chest/head), stretchy limbs,
   twist-bone distribution, per-limb control visibility tied to the IK/FK switch.
2a. **Workflow** (done, 0.7): one-click Rig Character, Update Rig (keeps keys), Reset Pose
   (all/selected), IK/FK controls auto-hide by the slider, foot roll (RS_foot_roll: forward = heel up
   on the ball with the toe planted, back = toes up on the heel). Expected guesses are notes, not warnings.
   Next: IK hand space switching, mirror pose, picker panel, Euler rotation on controls, split rig.py.
2b. **Hair, tail & breasts**: moved to the PhysicsSmith add-on in 0.12 (built here 0.6-0.11). Rigsmith
   leaves those bones alone; Update Rig on an older rig drops its hair/tail/breast controls (asks first).
3. **Structural detection**: recognize skeletons with meaningless names (`Bone.023`) from shape and hierarchy.
4. **Face**: eye aim + jaw (done), a dot control per face bone (done; skips hubs, pupils and
   helper children). **Face board** (done, 0.8): knobs beside the head -> 25 ARKit-style channels
   (blink, wide, smile, frown, stretch, pucker, brows, mouth shift, jaw; teeth when the model has teeth bones; PUPILS slider scales pupil bones 50-150% and drives 瞳小-style keys), boxes labeled with text-outline widgets driving face bones (automatic
   from bone names/positions, or Record your own pose per channel) and shape keys matched by name
   (plain, ARKit, MMD, VRoid, VRChat; one per expression; Link… for others). See docs/goku_expressions.png.
   Next: more channels (sneer, cheek puff, lip roll, visemes), mirror record L<->R, then
   automatic face landmarks for unrigged faces and the ARKit 52 expressions.
   Also queued: scan the user's model library (read-only) to measure detection coverage and
   teach romanized-Japanese bone names (ude, hiza, ashi, kata...).
5. **Unrigged meshes**: build a skeleton and robust skin weights from scratch.
