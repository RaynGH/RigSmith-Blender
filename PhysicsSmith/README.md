# PhysicsSmith

Baked hair, tail and breast physics for rigged characters in Blender 4.2+ (XPS, MMD, FBX/glTF game rips,
VRoid, ...). It works on any armature: rigged with [Rigsmith](../README.md)
or not. The mesh and its weights are never changed, and **Remove** puts the armature back as it was.

## Install

Blender: **Edit → Preferences → Get Extensions → ⌄ → Install from Disk…** and pick
`dist/physicssmith-<version>.zip`. The panel is in the 3D Viewport sidebar: **N → PhysicsSmith**.

## Use it

Select the character's armature, then in **PhysicsSmith**:

1. **Detect.** PhysicsSmith finds the chains by bone name:
   - **Hair:** `hair`, `bangs`, `ponytail`, `braid`, 髪…
   - **Tail:** `tail`, 尻尾…
   - **Breasts:** `breast`, `boob`, `bust`, `pectoral`, 胸, おっぱい…. Only bones with a left/right
     side count, so the chest itself is never picked.

   To add bones it missed (a cape, a scarf, ears, a ponytail with an odd name), enter **Pose Mode**,
   select the bones, and press **+** next to Hair, Tail or Breasts. **Remove Selected Bones** takes bones
   out.
2. **Add Physics Controls.**
3. Animate the character, then **Bake Physics** (in **Simulation**).

To change the chain bones later: **Remove**, adjust, **Add Physics Controls** again. Keys on the controls
are kept, since the controls get the same names.

### Controls

- **Hair regions:** rings floating just outside the head: **Front**, **Left**, **Right**, **Back** and
  **Top** (only the areas the model has hair in). Rotating one sweeps every strand in that area. The
  rotation is spread down each strand, so hair curls instead of swinging stiffly from the root.
- **Hair base / hub:** if the model has a bone all the strands hang from, it gets a ring that moves all
  the hair at once.
- **Tail master:** one ring at the tail's base that curls the whole tail.
- **Breasts:** one ring floating just in front of each breast. Rotate it to lift, lower or turn that
  breast.
- **Detail controls:** one ring per bone, for fine tweaks. Turn on **Hair Detail**, **Tail Detail** or
  **Breasts Detail** in **Show**.

Colors: hair violet, tail pink, breasts orange. The controls hang from the chain's own parent bone (the
head, the hips, the chest), so they follow the body whatever moves it.

### Simulation

| Setting | Default | What it does |
|---|---|---|
| **Hair / Tail / Breasts** | on | Which groups get simulated |
| **Stiffness** | 0.25 | How quickly strands spring back to their pose. Low = floppy, high = stiff. Strands are always firmer near the root than at the tip |
| **Damping** | 0.50 | How fast the swinging dies down. Low = bouncy, high = settles fast |
| **Gravity** | 0 | Extra droop while moving. The rest pose already hangs naturally, so 0 is usually right |
| **Wind → Strength** | 0 | Wind on the hair (and a little on the tail). 0.5 = breeze, 1 = strong |
| **Wind → Direction** | 0° | Where the wind comes from: 0° = into the face, 90° = from the character's left, 180° = from behind |
| **Wind → Turbulence** | 0.5 | 0 = steady push; higher = gusts, and every strand flutters on its own |
| **Tail Sway → Strength** | 0 | The tail swishes on its own like a living tail. 0.5 gentle, 1 lively, 2 big lash |
| **Tail Sway → Speed** | 0.5 | Swishes per second |

Breasts have their own settings (wind and tail sway leave them alone):

| Setting | Default | What it does |
|---|---|---|
| **Firmness** | 0.30 | How fast they spring back. Low = soft and slow, high = firm and quick |
| **Damping** | 0.15 | How fast the bounce dies down. Low = keeps bouncing, high = settles at once |
| **Jiggle** | 1.0 | Scales the whole motion: 0 = none, 1 = natural, 2 = exaggerated (anime) |
| **Limit** | 25° | The furthest they can swing on a big move, so a jump or a punch never flings them |

A run or a jump bounces them; a hit or a sudden stop makes them overshoot and settle. Each breast swings
as one piece from its root bone.

**Bake Physics** simulates over the scene's frame range (shown above the button) and keys the result.

- **It reacts to keyframed motion.** Key the root or body moving first, then bake. Dragging a control
  during playback shows nothing. If nothing is keyed to move, the panel says so after the bake.

- **Your keys are safe:** the simulation goes onto hidden bones. Keys you set on the controls stay.
- **The bake is a snapshot:** if you change the animation, bake again. Each bake replaces the last.
- **✕** next to Bake removes the simulation; **Ctrl+Z** undoes a bake.
- With wind or sway on, 2 seconds are simulated *before* your first frame, so the motion is already going
  when the shot starts.
- A still character only moves with wind or tail sway; hair and breasts otherwise follow body motion.
- Baked, so playback costs nothing.

**Limits:** hair can pass through the head or shoulders on big moves (no collision yet). The simulation
reacts to bones moving (a rig's root or torso control), not to moving the whole object in Object Mode.

### Goo Strands

Clear, tinted, sticky strands between two surfaces. They stretch thin, sag, wobble, run together, and snap;
the ends shrink back into drops. They need no armature and no Rigsmith.

1. Go to the frame where the two surfaces **touch**.
2. In Object Mode, select the **two meshes**, or **one mesh** when both ends are on the same body. Then open
   **N → PhysicsSmith → Goo Strands** and pick the **part** of each to stick to: a vertex group, such as
   `hand.l` or `head`. On a rigged character there's one for every bone.
   - **With Child Bones** includes the bones below it, so a hand comes with its fingers.
   - With two meshes a part can be left empty: the goo then sticks wherever they touch.
   - If a character is made of several meshes, select the one that has the part (usually the body).
3. **Add Goo Strands.** The number of strands is in the redo panel.
4. Animate the surfaces moving apart and play from the scene's start frame.

**Paint where the goo goes:** a vertex group is what Weight Paint fills, and redder paint gets more strands: red is
thick with goo, green has about half as many, blue a few, unpainted none. **Strands** stays the total, so paint
shares them out. Add a **new** vertex group for this (not named after a bone), paint it and pick it as the part.
Don't paint on a bone's own group, such as `hand.l`: that changes how the character bends.

For an exact spot without painting, select **two separate patches of faces on one mesh** in Edit Mode
and press the same button.

The strands play live. **Bake Goo** stores the motion in the .blend, so jumping around the timeline and
rendering always match: do it before the final render, and again after changing the animation or a setting
(baking again replaces the old bake).

Blender remembers the frames it has already played. Change **Sag, Firmness, Damping or Snap Distance** halfway
and only the frames after that use the new value, which looks as if the setting were animated. So:

- **Restart Motion** forgets the played and baked motion and goes back to the start frame. Settings stay.
- **Reset Settings** also puts the settings and tint back to how they were when the goo was added, and removes
  keyframes on them. The strands stay stuck where they are.

Goo made before the **Visibility** setting existed has a **Make Easier to See** button in its place.

Select the goo object to change it:

| Setting | What it does |
|---|---|
| **Stick Frame** | The frame the strands appear on, already stuck |
| **Amount** | Shows fewer of the strands. Can be keyframed |
| **Thickness** | Strand thickness before stretching |
| **Snap Distance** | How far they stretch before snapping. Each strand varies a little |
| **Sag** | How much they hang down, most when they have gone slack |
| **Firmness / Damping** | How fast they wobble / how fast the wobble dies down |
| **Clump** | How much neighbouring strands run together in the middle |
| **Beads / Sticky Ends** | Droplet-like unevenness / how wide they are where they stick |
| **Detail / Sides** | Smoothness of each strand. Lower is faster |
| **Visibility** | How much body the liquid has of its own, with pale edges. 0 = perfectly clear, which is hard to see on dark or similar colors |
| **Tint / Tint Strength** | The liquid's color, and how strongly it colors what's behind it |

**Speed:** the motion runs in Blender's own Geometry Nodes, not in Python: about 4 ms per frame for 24
strands and 6 ms for 100, on a 130,000-vertex deforming character. The material is made for EEVEE and uses no
ray-traced refraction, so what's behind the goo is tinted but not bent.

**Limits:** strands don't collide with the body between their ends, and a snapped strand doesn't stick again:
add new goo for the next touch. A modifier that rebuilds the mesh with a changing vertex count (such as an
animated Boolean) makes them lose their place.

### With Rigsmith

Rigsmith (0.12 and later) builds the body and face rig and leaves hair, tail and breasts to PhysicsSmith.
Add them in either order; Rigsmith's **Update Rig** and **Remove** leave the physics working, and
PhysicsSmith takes the character's facing from Rigsmith (for the wind direction).

A character rigged with an older Rigsmith still has Rigsmith's own hair/tail controls. PhysicsSmith leaves
such a character alone until you press **Update Rig** in Rigsmith, which removes those old controls and
their keys. After that, add the physics here.

## Build (tests + panel check + zip)

Run these from this folder (`PhysicsSmith/`). The zip goes to `PhysicsSmith/dist/`.

```
blender --background --factory-startup --python tools/build.py
blender --background --factory-startup --python tools/build.py -- --bump patch
```

## Tests

```
blender --background --factory-startup --python tests/run_tests.py   # everything
blender --background --factory-startup --python tests/ui_smoke.py    # panel code only
```

`tests/test_physics.py` runs on a plain armature, `tests/test_goo.py` tests the sticky strands. `tests/test_with_rigsmith.py` runs both add-ons
together, in either order, through Update Rig and Remove. It uses the Rigsmith in this
repository (or the one in `RIGSMITH_DIR`).

## Code layout

- `physicssmith/core/` pure Python, no bpy: chain recognition by bone name (`naming.py` and
  `skeleton.py` are copies of Rigsmith's, since each add-on installs on its own; a test checks they match)
- `rig.py` build / remove the controls; `dynamics.py` the simulation and bake
- `goo.py` sticky strands: where they stick (Python, once), the node group that moves them, the material
- `operators.py`, `ui.py`, `props.py`, `widgets.py` Blender commands, panel, data, shapes
