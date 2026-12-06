import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from . import dynamics, face_board, rig
from .core import BoneInfo, find_secondary, map_skeleton


def armature_bones(obj) -> list[BoneInfo]:
    """Bones in world space, so imports with a rotated armature object (FBX Y-up) still read Z-up."""
    mw = obj.matrix_world
    return [
        BoneInfo(
            name=b.name,
            parent=b.parent.name if b.parent else None,
            head=tuple(mw @ b.head_local),
            tail=tuple(mw @ b.tail_local),
            deform=b.use_deform,
        )
        for b in obj.data.bones
    ]


def _armature_poll(context):
    ob = context.active_object
    return ob is not None and ob.type == 'ARMATURE'


class RIGSMITH_OT_detect_skeleton(bpy.types.Operator):
    """Recognize the active armature's skeleton and map its bones to body roles"""
    bl_idname = "rigsmith.detect_skeleton"
    bl_label = "Detect Skeleton"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if _armature_poll(context) and rig.has_rig(context.active_object):
            cls.poll_message_set("Remove the control rig before detecting again")
            return False
        return _armature_poll(context)

    def execute(self, context):
        result = detect(context.active_object)
        missing = result.missing
        msg = f"{result.convention}: mapped {len(result.roles) - list(result.roles.values()).count(None)} bones"
        if missing:
            self.report({'WARNING'}, msg + f", missing {', '.join(missing)}")
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


def detect(ob):
    """Map the skeleton and find hair/tail chains; store both on the armature."""
    result = map_skeleton(armature_bones(ob))
    st = ob.data.rigsmith
    st.mapping.clear()
    for role, bone in result.roles.items():
        it = st.mapping.add()
        it.role = role
        it.bone = bone or ""
    st.warnings.clear()
    for w in result.warnings:
        st.warnings.add().text = w
    st.notes.clear()
    for n in result.notes:
        st.notes.add().text = n
    st.convention = result.convention
    st.detected = True

    st.secondary.clear()
    mapped = {b for b in result.roles.values() if b}
    for group, names in find_secondary(armature_bones(ob), mapped).items():
        for n in names:
            it = st.secondary.add()
            it.role, it.bone = group, n
    return result


class RIGSMITH_OT_rig_character(bpy.types.Operator):
    """Detect the skeleton (if not done yet) and build the control rig, in one click"""
    bl_idname = "rigsmith.rig_character"
    bl_label = "Rig Character"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _armature_poll(context) and not rig.has_rig(context.active_object)

    def execute(self, context):
        ob = context.active_object
        if not ob.data.rigsmith.detected:
            detect(ob)
        try:
            rig.generate(ob)
        except ValueError as e:
            self.report({'ERROR'}, f"{e}. Fix them under Bone Mapping, then press Rig Character again.")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{ob.data.rigsmith.convention}: control rig ready")
        return {'FINISHED'}


class RIGSMITH_OT_update_rig(bpy.types.Operator):
    """Rebuild the control rig in place (after updating Rigsmith or changing the mapping).
    Keys on the controls are kept, and baked dynamics are re-baked"""
    bl_idname = "rigsmith.update_rig"
    bl_label = "Update Rig"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _armature_poll(context) and rig.has_rig(context.active_object)

    def execute(self, context):
        ob = context.active_object
        try:
            rebake = rig.update(ob)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        if rebake:
            bpy.ops.rigsmith.bake_dynamics()
        self.report({'INFO'}, "Rig updated" + (" and dynamics re-baked" if rebake else ""))
        return {'FINISHED'}


class RIGSMITH_OT_reset_pose(bpy.types.Operator):
    """Put the rig's controls back to their rest pose (keys are not deleted)"""
    bl_idname = "rigsmith.reset_pose"
    bl_label = "Reset Pose"
    bl_options = {'REGISTER', 'UNDO'}

    selected_only: BoolProperty(name="Selected Only", default=False)

    @classmethod
    def poll(cls, context):
        return _armature_poll(context) and rig.has_rig(context.active_object)

    def execute(self, context):
        rig.reset_pose(context.active_object, self.selected_only)
        context.view_layer.update()
        return {'FINISHED'}


class RIGSMITH_OT_select_bone(bpy.types.Operator):
    """Select this bone in Pose Mode to check it in the viewport"""
    bl_idname = "rigsmith.select_bone"
    bl_label = "Select Bone"
    bl_options = {'REGISTER', 'UNDO'}

    bone: StringProperty()

    @classmethod
    def poll(cls, context):
        return _armature_poll(context)

    def execute(self, context):
        ob = context.active_object
        bone = ob.data.bones.get(self.bone)
        if bone is None:
            self.report({'WARNING'}, f"No bone named '{self.bone}'")
            return {'CANCELLED'}
        if ob.mode != 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        for b in ob.data.bones:
            b.select = False
        bone.select = True
        ob.data.bones.active = bone
        return {'FINISHED'}


class RIGSMITH_OT_select_mapped(bpy.types.Operator):
    """Select every mapped bone in Pose Mode, to spot anything missed or wrong"""
    bl_idname = "rigsmith.select_mapped"
    bl_label = "Select Mapped Bones"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _armature_poll(context) and context.active_object.data.rigsmith.detected

    def execute(self, context):
        ob = context.active_object
        mapped = {it.bone for it in ob.data.rigsmith.mapping if it.bone}
        if ob.mode != 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        for b in ob.data.bones:
            b.select = b.name in mapped
        return {'FINISHED'}


class RIGSMITH_OT_generate_rig(bpy.types.Operator):
    """Add animator controls (IK/FK limbs, torso, fingers, eyes, jaw) on top of the mapped bones.
    The mesh and its weights are not changed"""
    bl_idname = "rigsmith.generate_rig"
    bl_label = "Generate Control Rig"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return _armature_poll(context) and ob.data.rigsmith.detected and not rig.has_rig(ob)

    def execute(self, context):
        ob = context.active_object
        try:
            warnings = rig.generate(ob)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        for w in warnings:
            self.report({'WARNING'}, w)
        self.report({'INFO'}, "Control rig generated")
        return {'FINISHED'}


class RIGSMITH_OT_remove_rig(bpy.types.Operator):
    """Remove the Rigsmith controls and restore the armature as it was"""
    bl_idname = "rigsmith.remove_rig"
    bl_label = "Remove Control Rig"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _armature_poll(context) and rig.has_rig(context.active_object)

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        rig.remove(context.active_object)
        self.report({'INFO'}, "Control rig removed")
        return {'FINISHED'}


class RIGSMITH_OT_snap_ik_fk(bpy.types.Operator):
    """Switch this limb between IK and FK, keeping its current pose"""
    bl_idname = "rigsmith.snap_ik_fk"
    bl_label = "Snap IK/FK"
    bl_options = {'REGISTER', 'UNDO'}

    limb: EnumProperty(items=[("arm", "Arm", ""), ("leg", "Leg", "")])
    side: EnumProperty(items=[("L", "Left", ""), ("R", "Right", "")])
    to: EnumProperty(items=[("IK", "IK", ""), ("FK", "FK", "")])

    @classmethod
    def poll(cls, context):
        return _armature_poll(context) and rig.has_rig(context.active_object)

    def execute(self, context):
        try:
            rig.snap(context.active_object, self.limb, self.side, self.to)
        except KeyError as e:
            self.report({'WARNING'}, f"This limb has no rig: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


_GROUP_ITEMS = [("hair", "Hair", "Hair strands"), ("tail", "Tail", "Tails and other dangling chains")]


def _select_bones(context, names):
    ob = context.active_object
    if ob.mode != 'POSE':
        bpy.ops.object.mode_set(mode='POSE')
    names = set(names)
    for b in ob.data.bones:
        b.select = b.name in names
        if b.name in names:
            b.hide = False


class RIGSMITH_OT_secondary_select(bpy.types.Operator):
    """Select this group's bones in Pose Mode"""
    bl_idname = "rigsmith.secondary_select"
    bl_label = "Select Chain Bones"
    bl_options = {'REGISTER', 'UNDO'}

    group: EnumProperty(items=_GROUP_ITEMS)

    @classmethod
    def poll(cls, context):
        return _armature_poll(context)

    def execute(self, context):
        st = context.active_object.data.rigsmith
        _select_bones(context, [it.bone for it in st.secondary if it.role == self.group])
        return {'FINISHED'}


class RIGSMITH_OT_secondary_add(bpy.types.Operator):
    """Add the selected bones (Pose Mode) to this group, e.g. a cape or ponytail the names didn't reveal"""
    bl_idname = "rigsmith.secondary_add"
    bl_label = "Add Selected Bones"
    bl_options = {'REGISTER', 'UNDO'}

    group: EnumProperty(items=_GROUP_ITEMS)

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return _armature_poll(context) and ob.mode == 'POSE' and not rig.has_rig(ob)

    def execute(self, context):
        ob = context.active_object
        st = ob.data.rigsmith
        mapped = {it.bone for it in st.mapping if it.bone}
        have = {it.bone for it in st.secondary}
        added = 0
        for pb in context.selected_pose_bones or []:
            if pb.name in mapped or pb.name in have or pb.name.startswith("RS_"):
                continue
            it = st.secondary.add()
            it.role, it.bone = self.group, pb.name
            added += 1
        self.report({'INFO'}, f"Added {added} bone(s) to {self.group}")
        return {'FINISHED'}


class RIGSMITH_OT_secondary_remove(bpy.types.Operator):
    """Remove the selected bones (Pose Mode) from hair/tail"""
    bl_idname = "rigsmith.secondary_remove"
    bl_label = "Remove Selected Bones"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return _armature_poll(context) and ob.mode == 'POSE' and not rig.has_rig(ob)

    def execute(self, context):
        st = context.active_object.data.rigsmith
        sel = {pb.name for pb in context.selected_pose_bones or []}
        for i in reversed(range(len(st.secondary))):
            if st.secondary[i].bone in sel:
                st.secondary.remove(i)
        return {'FINISHED'}


def _groups(st):
    return [g for g, on in (("hair", st.dyn_hair), ("tail", st.dyn_tail)) if on]


class RIGSMITH_OT_bake_dynamics(bpy.types.Operator):
    """Simulate follow-through for hair/tail over the scene's frame range and key it.
    Your own keys on the hair/tail controls are kept; re-bake after changing the animation"""
    bl_idname = "rigsmith.bake_dynamics"
    bl_label = "Bake Dynamics"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return _armature_poll(context) and rig.has_rig(ob) and bool(rig.state_of(ob).get("dynamics"))

    def execute(self, context):
        ob = context.active_object
        st = ob.data.rigsmith
        scene = context.scene
        n = dynamics.bake(ob, scene.frame_start, scene.frame_end,
                          st.dyn_stiffness, st.dyn_damping, st.dyn_gravity, _groups(st),
                          wind=st.dyn_wind, wind_dir=st.dyn_wind_dir, turbulence=st.dyn_turbulence,
                          sway=st.dyn_sway, sway_speed=st.dyn_sway_speed)
        self.report({'INFO'}, f"Baked {n} bones over frames {scene.frame_start}-{scene.frame_end}")
        return {'FINISHED'}


class RIGSMITH_OT_clear_dynamics(bpy.types.Operator):
    """Remove the baked hair/tail motion (your own keys stay)"""
    bl_idname = "rigsmith.clear_dynamics"
    bl_label = "Clear Dynamics"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _armature_poll(context) and rig.has_rig(context.active_object)

    def execute(self, context):
        ob = context.active_object
        dynamics.clear(ob, _groups(ob.data.rigsmith))
        return {'FINISHED'}


_CHANNEL_ITEMS = [(c, c, "") for c in face_board.CHANNELS]


def _board_poll(context):
    ob = context.active_object
    return _armature_poll(context) and rig.has_rig(ob) and face_board.BOARD in ob.pose.bones


class RIGSMITH_OT_record_expression(bpy.types.Operator):
    """Save the current pose of the face dots (and jaw) as this expression. The dots go back to rest,
    and from now on this board knob produces your pose"""
    bl_idname = "rigsmith.record_expression"
    bl_label = "Record Expression"
    bl_options = {'REGISTER', 'UNDO'}

    channel: EnumProperty(items=_CHANNEL_ITEMS)

    @classmethod
    def poll(cls, context):
        return _board_poll(context)

    def execute(self, context):
        ob = context.active_object
        state = rig.state_of(ob)
        n = face_board.record(ob, state, self.channel)
        if n == 0:
            self.report({'WARNING'}, f"{self.channel}: no face dots were posed, so it now does nothing. "
                                     "Use Reset to go back to the automatic version")
        else:
            self.report({'INFO'}, f"{self.channel}: recorded {n} posed controls")
        rig._update(ob)
        return {'FINISHED'}


class RIGSMITH_OT_reset_expression(bpy.types.Operator):
    """Forget the recorded pose and go back to the automatic expression"""
    bl_idname = "rigsmith.reset_expression"
    bl_label = "Reset Expression"
    bl_options = {'REGISTER', 'UNDO'}

    channel: EnumProperty(items=_CHANNEL_ITEMS)

    @classmethod
    def poll(cls, context):
        return _board_poll(context)

    def execute(self, context):
        ob = context.active_object
        face_board.reset(ob, rig.state_of(ob), self.channel)
        rig._update(ob)
        return {'FINISHED'}


class RIGSMITH_OT_reconnect_shape_keys(bpy.types.Operator):
    """Connect the board to the character's shape keys again: run this after adding or renaming shape keys"""
    bl_idname = "rigsmith.reconnect_shape_keys"
    bl_label = "Reconnect Shape Keys"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _board_poll(context)

    def execute(self, context):
        ob = context.active_object
        links = face_board.link_shape_keys(ob, rig.state_of(ob))
        self.report({'INFO'}, f"{len(links)} shape key(s) connected to the face board")
        return {'FINISHED'}


class RIGSMITH_OT_link_shape_key(bpy.types.Operator):
    """Connect a shape key whose name isn't recognized to a face board expression"""
    bl_idname = "rigsmith.link_shape_key"
    bl_label = "Link Shape Key"
    bl_options = {'REGISTER', 'UNDO'}

    channel: EnumProperty(name="Expression", items=_CHANNEL_ITEMS)
    mesh: StringProperty(name="Mesh")
    key: StringProperty(name="Shape Key")

    @classmethod
    def poll(cls, context):
        return _board_poll(context)

    def invoke(self, context, event):
        ms = face_board.meshes(context.active_object)
        if not ms:
            self.report({'WARNING'}, "No mesh using this armature has shape keys yet")
            return {'CANCELLED'}
        if self.mesh not in [m.name for m in ms]:
            self.mesh = ms[0].name
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "channel")
        layout.prop_search(self, "mesh", bpy.data, "objects")
        m = bpy.data.objects.get(self.mesh)
        if m and m.type == 'MESH' and m.data.shape_keys:
            layout.prop_search(self, "key", m.data.shape_keys, "key_blocks")

    def execute(self, context):
        ob = context.active_object
        m = bpy.data.objects.get(self.mesh)
        if not (m and m.type == 'MESH' and m.data.shape_keys and self.key in m.data.shape_keys.key_blocks):
            self.report({'ERROR'}, "Pick a mesh and one of its shape keys")
            return {'CANCELLED'}
        links = ob.data.rigsmith.face_links
        for i in reversed(range(len(links))):
            if links[i].bone == f"{self.mesh}\t{self.key}":
                links.remove(i)
        it = links.add()
        it.role, it.bone = self.channel, f"{self.mesh}\t{self.key}"
        face_board.link_shape_keys(ob, rig.state_of(ob))
        self.report({'INFO'}, f"'{self.key}' now follows {self.channel}")
        return {'FINISHED'}


classes = (RIGSMITH_OT_record_expression, RIGSMITH_OT_reset_expression, RIGSMITH_OT_reconnect_shape_keys,
           RIGSMITH_OT_link_shape_key,
           RIGSMITH_OT_detect_skeleton, RIGSMITH_OT_select_bone, RIGSMITH_OT_select_mapped,
           RIGSMITH_OT_rig_character, RIGSMITH_OT_update_rig, RIGSMITH_OT_reset_pose,
           RIGSMITH_OT_generate_rig, RIGSMITH_OT_remove_rig, RIGSMITH_OT_snap_ik_fk,
           RIGSMITH_OT_secondary_select, RIGSMITH_OT_secondary_add, RIGSMITH_OT_secondary_remove,
           RIGSMITH_OT_bake_dynamics, RIGSMITH_OT_clear_dynamics)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
