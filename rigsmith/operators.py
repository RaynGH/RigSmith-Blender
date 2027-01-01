import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from . import face_board, rig, shape_keys
from .core import map_skeleton
from .rig import armature_bones

def _armature_poll(context):
    ob = context.active_object
    return ob is not None and ob.type == 'ARMATURE'


def _report(op, done, ob, left_alone):
    """Say what was done, how many shape keys the board drives, and which it left alone."""
    n = len(rig.state_of(ob).get("shape_links", []))
    text = done + (f", {n} shape key{'s' if n > 1 else ''} on the face board" if n else "")
    if left_alone:
        text += (f". Left alone, already animated: {', '.join(left_alone[:5])}{'…' if len(left_alone) > 5 else ''}"
                 " (Link… puts them on the board anyway)")
    op.report({'WARNING'} if left_alone else {'INFO'}, text)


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
    """Map the skeleton and store the mapping on the armature."""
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
            left_alone = rig.generate(ob)
        except ValueError as e:
            self.report({'ERROR'}, f"{e}. Fix them under Bone Mapping, then press Rig Character again.")
            return {'CANCELLED'}
        _report(self, f"{ob.data.rigsmith.convention}: control rig ready", ob, left_alone)
        return {'FINISHED'}


class RIGSMITH_OT_update_rig(bpy.types.Operator):
    """Rebuild the control rig in place (after updating Rigsmith or changing the mapping).
    Keys on the controls are kept"""
    bl_idname = "rigsmith.update_rig"
    bl_label = "Update Rig"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _armature_poll(context) and rig.has_rig(context.active_object)

    def invoke(self, context, event):
        if rig.legacy_physics(context.active_object):
            return context.window_manager.invoke_confirm(
                self, event, title="Update Rig", icon='WARNING', confirm_text="Update",
                message="This rig still has hair/tail/breast controls from an older Rigsmith. Physics now "
                        "lives in the PhysicsSmith add-on, so updating removes those controls and their keys.")
        return self.execute(context)

    def execute(self, context):
        ob = context.active_object
        try:
            left_alone = rig.update(ob)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        _report(self, "Rig updated", ob, left_alone)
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


_CHANNEL_ITEMS = [(c, c, "") for c in face_board.CHANNELS]
# Link… also offers both sides at once, for keys like "blink both eyes".
_LINK_ITEMS = [(f"{c}+{c[:-1]}R", f"{c[:-2]} (both sides)", "") for c in face_board.CHANNELS if c.endswith("_L")]
_LINK_ITEMS += _CHANNEL_ITEMS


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
        rig.refresh(ob)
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
        rig.refresh(ob)
        return {'FINISHED'}


class RIGSMITH_OT_reconnect_shape_keys(bpy.types.Operator):
    """Choose the shape keys the board drives again: run this after adding or renaming shape keys.
    The ones you connected with Link… stay"""
    bl_idname = "rigsmith.reconnect_shape_keys"
    bl_label = "Reconnect Shape Keys"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _board_poll(context)

    def execute(self, context):
        ob = context.active_object
        left_alone = shape_keys.link(ob, rig.state_of(ob), keep=False)
        _report(self, "Reconnected", ob, left_alone)
        return {'FINISHED'}


class RIGSMITH_OT_link_shape_key(bpy.types.Operator):
    """Connect a shape key whose name isn't recognized to a face board expression"""
    bl_idname = "rigsmith.link_shape_key"
    bl_label = "Link Shape Key"
    bl_options = {'REGISTER', 'UNDO'}

    channel: EnumProperty(name="Expression", items=_LINK_ITEMS)
    mesh: StringProperty(name="Mesh")
    key: StringProperty(name="Shape Key")

    @classmethod
    def poll(cls, context):
        return _board_poll(context)

    def invoke(self, context, event):
        ms = shape_keys.meshes(context.active_object)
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
        shape_keys.link(ob, rig.state_of(ob))
        self.report({'INFO'}, f"'{self.key}' now follows {self.channel}")
        return {'FINISHED'}


classes = (RIGSMITH_OT_record_expression, RIGSMITH_OT_reset_expression, RIGSMITH_OT_reconnect_shape_keys,
           RIGSMITH_OT_link_shape_key,
           RIGSMITH_OT_detect_skeleton, RIGSMITH_OT_select_bone, RIGSMITH_OT_select_mapped,
           RIGSMITH_OT_rig_character, RIGSMITH_OT_update_rig, RIGSMITH_OT_reset_pose,
           RIGSMITH_OT_remove_rig, RIGSMITH_OT_snap_ik_fk)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
