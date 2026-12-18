"""Generate, remove, update, reset and snap the control rig."""
from __future__ import annotations

import bpy
from mathutils import Matrix

from .. import face_board, widgets
from ..core import REQUIRED, map_skeleton
from .builder import Builder
from .common import (COLLECTIONS, DEFAULT_IK, JAW_EXPR, LEGACY_COLLECTIONS, LEGACY_PHYSICS, LIMBS, PALETTE, ROOT,
                     STATE_KEY, TAG, add_driver, armature_bones, bone_path, has_rig, ik_prop, mapping_of,
                     physics_bones, prop_var, refresh, save_state, state_of)


def _collection(arm, key):
    name, visible = COLLECTIONS[key]
    coll = arm.collections_all.get(name)
    if coll is None:
        coll = arm.collections.new(name)
        coll.is_visible = visible
    return coll


def _take_over(ob, names, state):
    """Original bones the rig now drives: clear their pose, mute their own constraints (MMD IK etc.
    would fight the controls) and hide them. All recorded in state so remove() can undo it."""
    for name in names:
        pb = ob.pose.bones[name]
        pb.matrix_basis = Matrix()
        for c in pb.constraints:
            if not c.mute and not c.name.startswith("RS "):
                c.mute = True
                state["muted"].append([name, c.name])
        bone = ob.data.bones[name]
        if not bone.hide:
            bone.hide = True
            state["hidden"].append(name)


def _constraint(pb, kind, name, ob, target):
    c = pb.constraints.new(kind)
    c.name, c.target, c.subtarget = name, ob, target
    return c


def _wire(ob, b):
    """Constraints and drivers for everything the builder recorded."""
    pose = ob.pose.bones
    root_slider = lambda prop: prop_var("ik", ob, f'{bone_path(ROOT)}["{prop}"]')  # noqa: E731

    # Originals copy their controls; IK copies blend in by the limb's IK/FK slider.
    for d in b.drive + b.copies:
        c = _constraint(pose[d.owner], 'COPY_TRANSFORMS', d.cname, ob, d.source)
        if d.ik_prop:
            add_driver(c, "influence", "ik", [root_slider(d.ik_prop)])
    for ik in b.iks:
        c = _constraint(pose[ik.owner], 'IK', "RS IK Solver", ob, ik.target)
        c.pole_target, c.pole_subtarget = ob, ik.pole
        c.pole_angle = ik.pole_angle
        c.chain_count = 2
    for t in b.tracks:
        _constraint(pose[t.owner], 'DAMPED_TRACK', "RS Aim", ob, t.target)
    for r in b.rolls:
        c = _constraint(pose[r.pivot], 'TRANSFORM', "RS Roll", ob, r.ctrl)
        c.owner_space = c.target_space = 'LOCAL'
        c.map_from = c.map_to = 'ROTATION'
        c.from_min_x_rot, c.from_max_x_rot = r.lo, r.hi
        c.to_min_x_rot, c.to_max_x_rot = r.lo, r.hi
    for name in b.roll_ctrls:
        pose[name].rotation_mode = 'XYZ'
        pose[name].lock_rotation = (False, True, True)
    for reg in b.regions:
        c = _constraint(pose[reg.owner], 'COPY_ROTATION', "RS Region", ob, reg.ctrl)
        c.owner_space = c.target_space = 'LOCAL'
        c.influence = reg.influence
    # IK controls show only in IK, FK controls only in FK (driven by the slider, so it follows keys too).
    for v in b.visibility:
        add_driver(ob.data, f'bones["{v.bone}"].hide', "ik < 0.5" if v.mode == "ik" else "ik > 0.5",
                   [root_slider(v.ik_prop)])

    # IK/FK switches live on the root control: keyable, and saved in the action.
    rootpb = pose[ROOT]
    used = {d.ik_prop for d in b.drive if d.ik_prop}
    for limb in LIMBS:
        for s in "LR":
            p = ik_prop(limb, s)
            if p in used:
                rootpb[p] = DEFAULT_IK[limb]
                rootpb.id_properties_ui(p).update(
                    min=0.0, max=1.0, soft_min=0.0, soft_max=1.0,
                    description=f"0 = FK, 1 = IK ({'left' if s == 'L' else 'right'} {limb})")


def _dress(ob, b):
    """Shapes, colors, collections, locks."""
    pose, bones = ob.pose.bones, ob.data.bones
    for c in b.ctrls:
        pb = pose[c.name]
        pb.custom_shape = widgets.get(c.shape)
        pb.use_custom_shape_bone_size = True
        s = c.size / max(bones[c.name].length, 1e-6)
        pb.custom_shape_scale_xyz = (s, s, s) if c.shape in ("sphere", "root") else (s, 1.0, s)
        pb.color.palette = PALETTE.get(c.palette, 'THEME09')
        bones[c.name].show_wire = True
        if c.lock_loc:
            pb.lock_location = (True, True, True)
        _collection(ob.data, c.coll).assign(bones[c.name])
    mch = _collection(ob.data, "mch")
    for name in b.mch:
        mch.assign(bones[name])


def generate(ob) -> list[str]:
    """Build the control rig on ob. Returns warnings."""
    R = mapping_of(ob)
    missing = [r for r in REQUIRED if r not in R]
    if missing:
        raise ValueError("Map these bones first: " + ", ".join(missing))
    if has_rig(ob):
        raise ValueError("This armature already has a Rigsmith rig. Remove it first.")
    skip = physics_bones(ob)

    state = {"muted": [], "hidden": [], "show_in_front": ob.show_in_front}
    _take_over(ob, set(R.values()), state)

    prev_mode = ob.mode
    bpy.ops.object.mode_set(mode='EDIT')
    b = Builder(ob, R)
    try:
        b.build(skip)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    _take_over(ob, b.face, state)  # face bones are only known after the build

    _wire(ob, b)
    _dress(ob, b)
    ob.show_in_front = True
    state.update({
        "top_level": b.top_level,
        "up": list(b.up), "fwd": list(b.fwd),  # armature space; wind direction, face expressions
        "face": b.face_info,
        "jaw_expr": JAW_EXPR if JAW_EXPR in ob.data.bones else None,
        "knobs": b.knobs, "frames": b.frames, "pupils": b.pupils,
    })
    save_state(ob, state)
    face_board.setup(ob, state)  # adds shape-key links to state
    save_state(ob, state)
    if prev_mode != 'EDIT':
        bpy.ops.object.mode_set(mode='POSE')
    return []


def _drop_legacy_physics_keys(ob):
    """Keys on the hair/tail/breast bones of a rig built before 0.12 (they go with the rig)."""
    ad = ob.animation_data
    if ad is None or ad.action is None:
        return
    try:  # Blender 4.4+: layered actions
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
        fcs = cb.fcurves if cb is not None else None
    except (ImportError, AttributeError):
        fcs = ad.action.fcurves
    for fc in [fc for fc in (fcs or []) if fc.data_path.startswith(tuple(f'pose.bones["{p}' for p in LEGACY_PHYSICS))]:
        fcs.remove(fc)


def remove(ob):
    state = state_of(ob)
    _drop_legacy_physics_keys(ob)
    face_board.unlink_shape_keys(ob, state)
    if ob.animation_data:
        for fc in list(ob.animation_data.drivers):
            # Constraint influences on the originals, and everything on Rigsmith's own bones.
            if '.constraints["RS ' in fc.data_path or fc.data_path.startswith('pose.bones["RS_'):
                ob.animation_data.drivers.remove(fc)
    if ob.data.animation_data:
        for fc in list(ob.data.animation_data.drivers):
            if fc.data_path.startswith('bones["RS_'):
                ob.data.animation_data.drivers.remove(fc)
    for pb in ob.pose.bones:
        for c in list(pb.constraints):
            if c.name.startswith("RS "):
                pb.constraints.remove(c)
    for bone, cname in state.get("muted", []):
        pb = ob.pose.bones.get(bone)
        if pb and cname in pb.constraints:
            pb.constraints[cname].mute = False
    for bone in state.get("hidden", []):
        if bone in ob.data.bones:
            ob.data.bones[bone].hide = False
    ob.show_in_front = state.get("show_in_front", ob.show_in_front)

    prev_mode = ob.mode
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = ob.data.edit_bones
    for eb in [eb for eb in ebs if eb.get(TAG)]:
        ebs.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')
    for name in [n for n, _ in COLLECTIONS.values()] + list(LEGACY_COLLECTIONS):
        coll = ob.data.collections_all.get(name)
        if coll is not None:
            ob.data.collections.remove(coll)
    if STATE_KEY in ob:
        del ob[STATE_KEY]
    if prev_mode == 'POSE':
        bpy.ops.object.mode_set(mode='POSE')


def _controls(ob):
    return [pb for pb in ob.pose.bones if pb.name.startswith("RS_") and not pb.name.startswith("RS_MCH")]


def update(ob):
    """Rebuild the rig in place (after updating Rigsmith or editing the mapping).

    The character looks the same before and after: keys on controls survive (Blender stores them by
    bone name and the rebuilt controls have the same names), the current frame is re-evaluated so
    they show at once, and then every control's pose as it was on screen is put back, including
    unkeyed tweaks. IK/FK slider values and Show toggles are carried over too."""
    root = ob.pose.bones[ROOT]
    props = {k: root[k] for k in root.keys() if k.startswith("ik_")}
    pose = {pb.name: (pb.rotation_mode, pb.location.copy(), pb.rotation_quaternion.copy(),
                      pb.rotation_euler.copy(), tuple(pb.rotation_axis_angle), pb.scale.copy())
            for pb in _controls(ob)}
    shown = {c.name: c.is_visible for c in ob.data.collections_all if c.name.startswith("RS ")}
    mode = ob.mode
    remove(ob)
    # Refresh detection messages with the current rules, without touching the (possibly hand-edited) mapping.
    result = map_skeleton(armature_bones(ob))
    st = ob.data.rigsmith
    st.warnings.clear()
    for w in result.warnings:
        st.warnings.add().text = w
    st.notes.clear()
    for n in result.notes:
        st.notes.add().text = n
    generate(ob)
    root = ob.pose.bones[ROOT]
    for k, v in props.items():
        if k in root:
            root[k] = v
    for c in ob.data.collections_all:
        if c.name in shown:
            c.is_visible = shown[c.name]
    # Keyed channels: evaluate the current frame so the new controls pick up the animation now,
    # not only after the next frame change. Then restore exactly what was on screen.
    scene = bpy.context.scene
    scene.frame_set(scene.frame_current)
    P = ob.pose.bones
    for name, (rmode, loc, quat, euler, axis_angle, scale) in pose.items():
        pb = P.get(name)
        if pb is None:
            continue
        pb.rotation_mode = rmode
        pb.location = loc
        pb.rotation_quaternion = quat
        pb.rotation_euler = euler
        pb.rotation_axis_angle = axis_angle
        pb.scale = scale
    refresh(ob)
    if mode == 'OBJECT' and ob.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')


def reset_pose(ob, selected_only=False):
    """Put controls back to their rest pose. Mechanism and dyn bones (baked motion) are left alone."""
    for pb in _controls(ob):
        if selected_only and not pb.bone.select:
            continue
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)
        pb.rotation_axis_angle = (0, 0, 1, 0)
        pb.scale = (1, 1, 1)


def snap(ob, limb: str, side: str, to: str):
    """Switch a limb between IK and FK without it jumping.
    to='IK': place the IK control and pole where the limb is now, then switch to IK.
    to='FK': pose the FK controls where the limb is now, then switch to FK."""
    R = mapping_of(ob)
    pose = ob.pose.bones
    r_up, r_mid, r_end = LIMBS[limb]
    originals = [pose[R[f"{r}.{side}"]] for r in LIMBS[limb]]
    prop = ik_prop(limb, side)
    refresh()
    current = [pb.matrix.copy() for pb in originals]

    if to == 'FK':
        for r, m in zip(LIMBS[limb], current):
            pose[f"RS_fk_{r}.{side}"].matrix = m
            refresh()
        pose[ROOT][prop] = 0.0
    else:
        roll = pose.get(f"RS_foot_roll.{side}")
        if roll is not None:  # the IK control sits on the ankle only when the foot isn't rolled
            roll.rotation_euler = (0.0, 0.0, 0.0)
            refresh()
        pose[f"RS_ik_{r_end}.{side}"].matrix = current[2]
        a, j, w = (m.translation for m in current)
        axis = (w - a).normalized()
        off = j - (a + axis * (j - a).dot(axis))
        if off.length > 1e-4 * (j - a).length:
            pole = pose[f"RS_pole_{limb}.{side}"]
            pos = j + off.normalized() * (j - a).length
            pole.matrix = Matrix.Translation(pos) @ pole.matrix.to_3x3().to_4x4()
        pose[ROOT][prop] = 1.0
    refresh(ob)
