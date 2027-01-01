# Rigsmith User Guide

Rigsmith turns the skeleton that comes with a downloaded character (XPS, MMD, FBX/glTF game rips,
VRChat, Mixamo, …) into an animator-friendly rig: IK/FK arms and legs, foot roll, face controls and a face board for
expressions. Hair, tail and breast physics are in the companion add-on **PhysicsSmith**.

It works **on top of** the model's own armature. The mesh and its weights are never changed, and
**Remove** puts the armature back exactly as it was.

**Contents**
1. [Install and update](#1-install-and-update)
2. [Rig a character in one click](#2-rig-a-character-in-one-click)
3. [The Rigsmith panel](#3-the-rigsmith-panel)
4. [Body controls](#4-body-controls)
5. [Arms and legs: IK/FK, snapping, foot roll](#5-arms-and-legs-ikfk-snapping-foot-roll)
6. [Hair, tail and breasts (PhysicsSmith)](#6-hair-tail-and-breasts)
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

That's it. Rigsmith recognizes the skeleton, builds the controls and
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
| **Show** | Toggle groups of controls on and off |
| **Bone Mapping** | Which original bone plays which role; editable (closed by default) |

**Colors:** blue = character's **left**, red = character's **right**, yellow = center. Face board
frames are grey.

**Show** toggles: Root, Torso, Face, Arms FK, Arms IK, Fingers, Legs FK, Legs IK, Face Board, Mechanism.
*Mechanism* starts hidden.

---

## 4. Body controls

| Control | Shape | What it does |
|---|---|---|
| **Root** | Big ring with arrows on the floor | Moves the whole character. Move the character with this, not by moving the object (hair physics follow bones, not the object). |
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

Hair, tail and breast physics live in a separate add-on, **[PhysicsSmith](../PhysicsSmith/README.md)**: detection by bone name, hair
region controls, a tail master, a control per breast, and baked follow-through with wind, tail sway and
breast jiggle. It also has sticky **Goo Strands** between two surfaces. Rigsmith builds the body and the face and leaves those bones alone. They keep following the
head, hips and chest, and get no face dots. Add PhysicsSmith before or after rigging; Rigsmith's
**Update Rig** and **Remove** leave it working.

**Rigged with an older Rigsmith (0.11 or before)?** Your hair controls and their baked motion keep working
as they are. Pressing **Update Rig** removes them and their keys (Rigsmith asks first). After that,
add the physics with PhysicsSmith.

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
The board also drives the character's own **shape keys** (on meshes using this armature). Rigsmith finds them by
name, in the styles models usually come in:

| Board expression | Plain and ARKit | MMD | VRoid, VRChat |
|---|---|---|---|
| Blink | `Blink_L`, `eyeBlinkLeft`, `Left Blink`, `Blink` | `ウィンク２`, `ウィンク`, `まばたき` | `Fcl_EYE_Close_L`, `vrc.blink` |
| Wide | `eyeWideLeft`, `Surprised` | `びっくり` | `Fcl_EYE_Spread` |
| Smile | `Smile_L`, `mouthSmileLeft`, `Happy`, `Grin` | `口角上げ`, `にっこり`, `にやり` | `Fcl_MTH_Fun` |
| Frown | `Frown`, `mouthFrownLeft`, `Sad` | `口角下げ` | `Fcl_MTH_Sorrow` |
| Stretch | `mouthStretchLeft`, `I` | `口横広げ`, `い` | `Fcl_MTH_I`, `vrc.v_ih` |
| Pucker | `mouthPucker`, `Kiss`, `U` | `う` | `Fcl_MTH_U`, `vrc.v_ou` |
| Brows up | `browUp_L`, `browOuterUpLeft`, `browInnerUp` | `上` | `Fcl_BRW_Surprised` |
| Brows down | `browDownLeft`, `Angry` | `下`, `怒り` | `Fcl_BRW_Angry` |
| Jaw open | `jawOpen`, `Mouth Open`, `A` | `あ` | `Fcl_MTH_A`, `vrc.v_aa` |
| Pupils small / big | `pupil_small` / `pupil_big` | `瞳小` / `瞳大` | |

- **One key per expression.** If a model has several for the same thing (`Blink`, `Blink_L`, `vrc.blink`), the board
  takes the best one. A key for each side beats one for both, so you can wink.
- **Left and right** go by what the key moves, not only by its name: some models have them swapped.
- **Keys you've already animated** (keyframes or a driver of their own) are left alone. Rigsmith tells you which.
- **`O`, `E`, cheeks, tongue and whole-face keys** (`Fcl_ALL_Joy`, `笑い`) have no knob of their own. Animate them
  with their own sliders, or connect them with **Link…**.
- **Link…** connects any key to an expression, for one side or both, even if it's already animated (the board then
  takes over from its keyframes). Pick the expression, the mesh and the key.
- **Reconnect Shape Keys** chooses again. Press it after adding or renaming shape keys, or on a rig made before
  Rigsmith 0.13 to get the newer choices. Your Link… connections stay. **Update Rig** keeps the links a rig has and
  only adds what was missing.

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
| **Update Rig** | Rebuilds the rig with the current Rigsmith version (or after changing Bone Mapping). Keeps your keys, your current pose (even unkeyed), IK/FK values, Show toggles, recorded expressions and shape key links. On a rig from Rigsmith 0.11 or before it also removes the old hair/tail/breast controls (asks first). |
| **Reset Pose** | Puts all controls back to rest. Keys are not deleted. |
| **Reset Selected** | Same, for the selected controls only. |
| **Remove** | Removes the control rig and restores the armature exactly. Asks first. PhysicsSmith controls stay. |

---

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| **"Map these bones first: …"** | Open **Bone Mapping**, pick the missing (red) bones, press **Rig Character** again. |
| **A body part moves the wrong bone** | Fix it in **Bone Mapping**, then **Update Rig**. |
| **Warning: the model probably faces +Y** | Rotate the model 180° on Z so it faces the front view (Numpad 1), then rig. If it's already rigged: Remove, rotate, Rig Character. |
| **The rig looks wrong after installing a new version** | Restart Blender, then press **Update Rig** on the character. |
| **IK and FK controls both show / don't swap** | Scrub the timeline once; if it persists, press **Update Rig**. |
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
