# Rigsmith User Guide

Rigsmith turns the skeleton that comes with a downloaded character (XPS, MMD, FBX/glTF game rips,
VRChat, Mixamo, …) into an animator-friendly rig: IK/FK arms and legs, foot roll, hair and tail
controls with baked follow-through, face controls and a face board for expressions.

It works **on top of** the model's own armature. The mesh and its weights are never changed, and
**Remove** puts the armature back exactly as it was.

**Contents**
1. [Install and update](#1-install-and-update)
2. [Rig a character in one click](#2-rig-a-character-in-one-click)
3. [The Rigsmith panel](#3-the-rigsmith-panel)
4. [Body controls](#4-body-controls)
5. [Arms and legs: IK/FK, snapping, foot roll](#5-arms-and-legs-ikfk-snapping-foot-roll)
6. [Hair, tail and breasts](#6-hair-tail-and-breasts)
7. [Face](#7-face)
8. [Effects: rim glow and bloom](#8-effects-rim-glow-and-bloom)
9. [Everyday tools: Update, Reset, Remove](#9-everyday-tools-update-reset-remove)
10. [Troubleshooting](#10-troubleshooting)
11. [What to expect from different models](#11-what-to-expect-from-different-models)

---

## 1. Install and update

**Install**
1. In Blender (4.2 or newer): **Edit → Preferences → Get Extensions**.
2. Click **⌄** (top right) → **Install from Disk…** and pick `rigsmith-<version>.zip`.
3. Open the 3D Viewport sidebar with **N** and click the **Rigsmith** tab.

**Update to a newer version**
1. Install the new zip the same way (no need to uninstall first).
2. **Restart Blender** so none of the old code stays loaded.
3. On each rigged character, press **Update Rig**. Your pose, keys and settings are kept.

---

## 2. Rig a character in one click

1. Import or open your character and **select its armature**.
2. In the Rigsmith tab, press **Rig Character**.

That's it. Rigsmith recognizes the skeleton, finds hair and tail bones, builds the controls and
switches to Pose Mode.

**Want to check first?** Press **Detect Only (check first)**. You'll see which naming style was
recognized (XPS, MMD, Mixamo…) and **core bones 16/16**. Open **Bone Mapping** to see exactly which
bone plays which role, and fix any mistakes from the dropdowns before pressing **Rig Character**.

> If a required bone can't be found, Rig Character tells you which one. Pick it in **Bone Mapping**
> (red rows are the missing ones) and press **Rig Character** again.

---

## 3. The Rigsmith panel

| Section | What it's for |
|---|---|
| **Rigsmith** (top) | Rig Character / Update Rig, Reset Pose, Reset Selected, Remove, and the detection result |
| **Arms & Legs** | IK/FK slider per limb and the snap buttons |
| **Face Expressions** | Every board expression, grouped (Brows, Eyes & Pupils, Mouth, Jaw, Teeth), Record / Reset, shape keys |
| **Hair, Tail & Breasts** | Before rigging: which bones count as hair, tail or breasts. After rigging: dynamics (bake, wind, tail sway, breast jiggle) |
| **Show** | Toggle groups of controls on and off |
| **Bone Mapping** | Which original bone plays which role; editable (closed by default) |

**Colors:** blue = character's **left**, red = character's **right**, yellow = center. Hair controls
are violet, tail controls pink, face board frames grey.

**Show** toggles: Root, Torso, Face, Arms FK, Arms IK, Fingers, Legs FK, Legs IK, Face Board, Hair,
Hair Detail, Tail, Tail Detail, Mechanism. *Hair Detail*, *Tail Detail* and *Mechanism* start hidden.

---

## 4. Body controls

| Control | Shape | What it does |
|---|---|---|
| **Root** | Big ring with arrows on the floor | Moves the whole character. Move the character with this, not by moving the object (see the hair note in §6). |
| **Torso** | Large ring at the hips | Moves the whole upper body. Legs in IK stay planted. |
| **Hips** | Ring at the pelvis | Rotates the hips without dragging the spine. |
| **Spine, neck, head** | Rings along the spine | FK rotation, one ring per bone. |
| **Shoulders** | Rings at the clavicles | Shrug and roll the shoulders. |
| **Fingers** | Small rings per joint | FK, three joints per finger. |
| **Toes** | Ring at the toe | Bends the toes (works in IK and FK). |
| **Eye target** | Ring in front of the face, with two small rings | Where the eyes look. Follows the head. Each eye can still be rotated on its own. |
| **Jaw** | Small ring at the jaw | Rotate to open and move the jaw. |

Nothing moves when you first rig: every control starts exactly where the model was.

---

## 5. Arms and legs: IK/FK, snapping, foot roll

**FK and IK**
- **FK**: rotate the arm or leg joint by joint (rings on the upper arm, forearm, hand / thigh, shin, foot).
- **IK**: move the hand or foot (box) and the limb follows. The small **sphere** (pole) sets which way
  the elbow or knee points.
- In **Arms & Legs**, each limb has an **IK** slider: **0 = FK, 1 = IK**, anything between blends.
  Arms start in FK, legs in IK. The slider can be keyed.
- Only the controls of the mode you're in are shown. Drag the slider and the other set disappears.

**Switching without a jump:** press **→FK** or **→IK** next to a limb. The limb stays exactly where it
is and the other mode takes over from that pose.

**Foot roll** (legs in IK): the ring just behind each heel only rotates on one axis.
- **Rotate forward:** the heel lifts and the foot rolls onto the ball; the toes stay on the ground.
  Use it for push-offs and tiptoes.
- **Rotate backward:** the foot rocks onto the heel and the toes lift. Use it for heel strikes.

---

## 6. Hair, tail and breasts

**Before rigging**
Rigsmith finds hair and tail bones by name (`hair`, `bangs`, `ponytail`, `braid`, `tail`, 髪, 尻尾…),
and breast bones too (`breast`, `boob`, `bust`, `pectoral`, 胸, おっぱい…, only bones with a left/right
side, so the chest itself is never picked). The **Hair, Tail & Breasts** section shows how many it found.
To add bones it missed (a cape, a scarf, ears, a ponytail with an odd name): enter **Pose Mode**, select
the bones, and press **+** next to Hair, Tail or Breasts. **Remove Selected Bones** takes bones out. These buttons work *before* rigging; to change the
hair/tail bones of a rigged character, press **Remove**, adjust, then **Rig Character** again (keys on
controls are kept, since the controls get the same names).

**Controls**
- **Hair regions:** rings floating just outside the head: **Front**, **Left**, **Right**, **Back**
  and **Top** (only the areas the model has hair in). Rotating one sweeps every strand in that area.
  The rotation is spread down each strand, so hair curls instead of swinging stiffly from the root.
- **Hair base / hub:** if the model has a bone all the strands hang from, it gets a ring that moves
  all the hair at once.
- **Tail master:** one ring at the tail's base that curls the whole tail.
- **Breasts:** one ring floating just in front of each breast (orange, in **Breasts**). Rotate it to
  lift, lower or turn that breast.
- **Detail controls:** one ring per hair, tail or breast bone for fine tweaks. Turn on **Hair Detail**,
  **Tail Detail** or **Breasts Detail** in **Show**.

**Dynamics (follow-through)**
Animate the character first, then in **Hair, Tail & Breasts**:

| Setting | Default | What it does |
|---|---|---|
| **Hair / Tail / Breasts** | on | Which groups get simulated |
| **Stiffness** | 0.25 | How quickly strands spring back to their posed direction. Low = floppy, high = stiff |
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

A run or a jump bounces them; a hit or a sudden stop makes them overshoot and settle. As with hair,
the motion comes from the body's movement, so a character standing still doesn't jiggle.

Press **Bake Dynamics**. It simulates over the scene's frame range (shown above the button) and
keys the result. Then play the animation.

- **Your keys are safe:** the simulation goes onto hidden bones. Keys you set on hair, tail and breast
  controls stay.
- **The bake is a snapshot:** if you change the animation, bake again. Each bake replaces the last.
- **✕** next to Bake removes the simulation; **Ctrl+Z** undoes a bake.
- With wind or sway on, 2 seconds are simulated *before* your first frame, so the motion is already
  going when the shot starts.
- Works on a completely still character too: wind and sway need no body motion.

**Limits:** hair can pass through the head or shoulders on big moves (no collision yet). Dynamics
react to the rig's **Root** control, not to moving the whole object in Object Mode.

---

## 7. Face

### Face dots
Each face bone (brows, eyelids, lips, cheeks, chin, nose, teeth…) gets a small flat ring on the face.
Grab one and **move**, rotate or scale it. With **G** the axes line up with the face: X = left/right,
Z = up/down, Y = in/out. Lip dots under the jaw follow the jaw.

Rings in crowded areas (lips, eyelids) are smaller so they don't overlap.

### The face board
A labeled board floats beside the head and follows it. Its layout mirrors the face (from the
front, the character's right side is on your left):

| | | |
|---|---|---|
| **BROW R** | | **BROW L** |
| **BLINK R** | **PUPILS** | **BLINK L** |
| **MOUTH R** | **MOUTH** | **MOUTH L** |
| **TEETH UP** | **JAW** | **TEETH LOW** |

Move a knob inside its box (it can't leave it):

| Knob | Up / Down | Left / Right |
|---|---|---|
| **BROW L / R** | raise / lower | squeeze toward the center (angry) |
| **BLINK L / R** | wide open / blink | — |
| **PUPILS** | bigger (up to 1.5×) / smaller (down to 0.5×) | — |
| **MOUTH L / R** (corners) | smile / frown | out = stretch, in = pucker |
| **MOUTH** | whole mouth up / down | shift left / right |
| **JAW** | — / open | swing left / right |
| **TEETH UP / TEETH LOW** | that row up / down | slide left / right |

Key the knobs like any control. The **TEETH** knobs only appear on models with teeth bones.

**Classic anime shock:** PUPILS down + BLINK L and R up + BROW L and R up (a little JAW optional).
On their own, small pupils can sit half under heavy eyelids; widening the eyes fixes that.

### Changing an expression (Record)
Rigsmith guesses each expression from the face bone names and positions. If one doesn't look right:
1. Open **Face Expressions** and the group it's in (e.g. **Mouth**).
2. Pose the face dots (and the jaw, if needed) the way you want, e.g. a proper smile.
3. Press **●** next to the expression (e.g. *Smile L*). The dots snap back, and from now on that
   board knob produces your pose.
4. **↺** goes back to the automatic version.

Recorded expressions survive **Update Rig**.

### Shape keys
The board also drives the character's **shape keys** (on meshes using this armature). Names are
matched automatically, for example:

| Board expression | Shape key names it picks up |
|---|---|
| Blink L / R | `Blink_L`, `eyeBlinkLeft`, `wink_l`…; `blink`, `まばたき` (both eyes) |
| Smile | `Smile_L`, `mouthSmileLeft`; `smile`, `にっこり` (both sides) |
| Jaw open | `jawOpen`, `mouthOpen`, `A`, `あ` |
| Pupils small / big | `pupil_small`, `瞳小` / `pupil_big`, `瞳大` |
| Brows up / down | `browUp_L`, `browOuterUpLeft`; `上` / `angry`, `怒り`, `下` |
| Pucker | `pucker`, `kiss`, `mouthFunnel`, `う` |

(ARKit names like `eyeBlinkLeft` and `mouthSmileRight` work too.) A key without a side follows both
sides. Keys that already have their own driver are left alone.

- **Added or renamed shape keys after rigging?** Press **Reconnect Shape Keys**.
- **A name Rigsmith doesn't recognize?** Press **Link…**, pick the expression, the mesh and the key.

**Making expression shape keys from a pose:** pose the face with the dots (body in rest pose), select
the **mesh**, and in **Properties → Modifiers**, open **⌄** on its **Armature** modifier → **Save as
Shape Key**. Rename the new key (e.g. `Smile`), then clear the face pose (**Alt+G / Alt+R / Alt+S**).
Press **Reconnect Shape Keys** and the board drives it.

---

## 8. Effects: rim glow and bloom

Select the character (its armature or any of its meshes) and open **Properties → Object → Rigsmith Effects**.
It works on any character with an armature, rigged with Rigsmith or not.

**Rim Glow**: press **Add Rim Glow** and every material of the character gets a glowing edge. The sliders:

| Slider | What it does |
|---|---|
| **Amount** | 0 = off, 1 = full. Keyframe it (hover and press **I**) to power up and down. |
| **Brightness** | How bright the edge gets. |
| **Width** | How far in from the silhouette it glows. Around 0.4 for close-ups, 0.6 for wide shots. |
| **Color** | The glow color. A warm gold like (1, 0.7, 0.1) reads better than pure yellow. |

All of them can be keyframed. The sliders live on the armature, so they travel with the character.
**Refresh** picks up meshes or materials added later; **Remove** puts the materials back as they were
(the sliders and their keys stay, in case you add it again). If another object shares one of the
character's materials, it glows too: Rigsmith warns you when you add the glow.

**Bloom (whole scene)**: adds a Bloom glare to the scene compositor so the glow bleeds outward like an aura.
It shows in **Material Preview** and **Rendered** view and in renders. **Strength** sets how much it spreads,
**Threshold** how bright something must be to bloom (1 = only the glow and other emissions).

---

## 9. Everyday tools: Update, Reset, Remove

| Button | What it does |
|---|---|
| **Update Rig** | Rebuilds the rig with the current Rigsmith version (or after changing Bone Mapping / hair bones). Keeps your keys, your current pose (even unkeyed), IK/FK values, Show toggles and recorded expressions, and re-bakes dynamics if they were baked. |
| **Reset Pose** | Puts all controls back to rest. Keys are not deleted. |
| **Reset Selected** | Same, for the selected controls only. |
| **Remove** | Removes the control rig and restores the armature exactly. Asks first. Baked dynamics go with it. |

---

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| **"Map these bones first: …"** | Open **Bone Mapping**, pick the missing (red) bones, press **Rig Character** again. |
| **A body part moves the wrong bone** | Fix it in **Bone Mapping**, then **Update Rig**. |
| **Warning: the model probably faces +Y** | Rotate the model 180° on Z so it faces the front view (Numpad 1), then rig. If it's already rigged: Remove, rotate, Rig Character. |
| **The rig looks wrong after installing a new version** | Restart Blender, then press **Update Rig** on the character. |
| **IK and FK controls both show / don't swap** | Scrub the timeline once; if it persists, press **Update Rig**. |
| **Hair passes through the head** | Raise **Stiffness** or **Damping** and bake again. |
| **An expression barely shows** | The model may have little geometry there (e.g. a painted mouth). Record your own pose for it, or use a shape key. |
| **The model's own IK or physics stopped working** | Rigsmith switches off a model's own constraints on bones it controls (they would fight the controls). **Remove** switches them back on. |

---

## 11. What to expect from different models

| Model source | Body rig | Notes |
|---|---|---|
| XPS / XNALara ports | usually one click | Game rips with helper bones ("unused …") are handled |
| MMD (Japanese bone names) | usually one click | Face often comes as shape keys, which the board drives |
| Mixamo, VRChat, VRoid, Unity/Unreal, DAZ, Character Creator, Source, 3ds Max Biped | usually one click | |
| Raw game rips with romanized Japanese names (`j_ude_a_l`, `hiza`…) | partial | Fill the gaps in **Bone Mapping** |
| Meaningless bone names (`Bone.023`) | manual | Map the core bones yourself in **Bone Mapping** |
| Animals, creatures, mechs | not yet | Humanoids only for now |

**Face:** automatic expressions work best when face bones have readable names (`lip`, `eyelid`,
`brow`, `cheek`, `upper`/`lower`). Otherwise use **Record**. Models with no face bones but expression
shape keys still get a working board through the shape keys.
