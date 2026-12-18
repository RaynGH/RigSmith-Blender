"""PhysicsSmith commands."""
import bpy
from bpy.props import BoolProperty, EnumProperty

from . import dynamics, rig
from .core import TITLES

_GROUP_ITEMS = [("hair", "Hair", "Hair strands"), ("tail", "Tail", "Tails and other dangling chains"),
                ("breast", "Breasts", "Breast bones (one chain per breast)")]


def _armature(context):
    ob = context.active_object
    return ob if ob is not None and ob.type == 'ARMATURE' else None


def _editable(context):
    """Chains can be edited before the controls are built."""
    ob = _armature(context)
    return ob is not None and not rig.has_physics(ob)


class PHYSICSSMITH_OT_detect(bpy.types.Operator):
    """Find hair, tail and breast bones by name"""
    bl_idname = "physicssmith.detect"
    bl_label = "Detect Chains"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _editable(context)

    def execute(self, context):
        ob = _armature(context)
        found, skipped = rig.detect(ob)
        ob.data.physicssmith.skipped = skipped
        parts = [f"{TITLES[g]} {len(n)}" for g, n in found.items()]
        self.report({'INFO'}, ("Found: " + ", ".join(parts)) if parts else
                    "No hair, tail or breast bones found by name. Select them in Pose Mode and press +")
        return {'FINISHED'}


def _select_bones(context, names):
    ob = _armature(context)
    if ob.mode != 'POSE':
        bpy.ops.object.mode_set(mode='POSE')
    names = set(names)
    for b in ob.data.bones:
        b.select = b.name in names
        if b.name in names:
            b.hide = False


class PHYSICSSMITH_OT_select_chain(bpy.types.Operator):
    """Select this group's bones in Pose Mode"""
    bl_idname = "physicssmith.select_chain"
    bl_label = "Select Chain Bones"
    bl_options = {'REGISTER', 'UNDO'}

    group: EnumProperty(items=_GROUP_ITEMS)

    @classmethod
    def poll(cls, context):
        return _armature(context) is not None

    def execute(self, context):
        st = _armature(context).data.physicssmith
        _select_bones(context, [it.bone for it in st.chains if it.group == self.group])
        return {'FINISHED'}


class PHYSICSSMITH_OT_add_bones(bpy.types.Operator):
    """Add the selected bones (Pose Mode) to this group, e.g. a cape or ponytail the names didn't reveal"""
    bl_idname = "physicssmith.add_bones"
    bl_label = "Add Selected Bones"
    bl_options = {'REGISTER', 'UNDO'}

    group: EnumProperty(items=_GROUP_ITEMS)

    @classmethod
    def poll(cls, context):
        return _editable(context) and context.active_object.mode == 'POSE'

    def execute(self, context):
        ob = _armature(context)
        st = ob.data.physicssmith
        have = {it.bone for it in st.chains}
        elsewhere = rig.driven_elsewhere(ob)
        added = skipped = 0
        for pb in context.selected_pose_bones or []:
            if pb.name in have or pb.bone.get(rig.TAG):
                continue
            if pb.name in elsewhere:
                skipped += 1
                continue
            it = st.chains.add()
            it.group, it.bone = self.group, pb.name
            added += 1
        st.detected = True
        msg = f"Added {added} bone(s) to {TITLES[self.group]}"
        if skipped:
            msg += f"; {skipped} left out (another rig drives them)"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class PHYSICSSMITH_OT_remove_bones(bpy.types.Operator):
    """Take the selected bones (Pose Mode) out of hair, tail and breasts"""
    bl_idname = "physicssmith.remove_bones"
    bl_label = "Remove Selected Bones"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _editable(context) and context.active_object.mode == 'POSE'

    def execute(self, context):
        st = _armature(context).data.physicssmith
        sel = {pb.name for pb in context.selected_pose_bones or []}
        for i in reversed(range(len(st.chains))):
            if st.chains[i].bone in sel:
                st.chains.remove(i)
        return {'FINISHED'}


class PHYSICSSMITH_OT_build(bpy.types.Operator):
    """Add controls and simulation bones for the listed hair, tail and breast bones"""
    bl_idname = "physicssmith.build"
    bl_label = "Add Physics Controls"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if _editable(context) and rig.legacy_rigsmith(context.active_object):
            cls.poll_message_set("An older Rigsmith rig runs this hair: press Update Rig in Rigsmith first")
            return False
        return _editable(context)

    def execute(self, context):
        ob = _armature(context)
        st = ob.data.physicssmith
        if not st.detected:
            _, st.skipped = rig.detect(ob)
        try:
            n = rig.build(ob)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        if ob.mode != 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        self.report({'INFO'}, f"Physics controls on {n} bones. Animate, then Bake")
        return {'FINISHED'}


class PHYSICSSMITH_OT_remove(bpy.types.Operator):
    """Remove the physics controls and baked motion; the bones go back to how they were"""
    bl_idname = "physicssmith.remove"
    bl_label = "Remove Physics"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return rig.has_physics(_armature(context))

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        rig.remove(_armature(context))
        _armature(context).data.physicssmith.still = False
        return {'FINISHED'}


class PHYSICSSMITH_OT_reset_pose(bpy.types.Operator):
    """Put the hair, tail and breast controls back to rest (keys are not deleted)"""
    bl_idname = "physicssmith.reset_pose"
    bl_label = "Reset Controls"
    bl_options = {'REGISTER', 'UNDO'}

    selected_only: BoolProperty(default=False)

    @classmethod
    def poll(cls, context):
        return rig.has_physics(_armature(context))

    def execute(self, context):
        rig.reset_pose(_armature(context), self.selected_only)
        return {'FINISHED'}


class PHYSICSSMITH_OT_bake(bpy.types.Operator):
    """Simulate over the scene's frame range and key the result.
    Your own keys on the controls are kept; bake again after changing the animation"""
    bl_idname = "physicssmith.bake"
    bl_label = "Bake Physics"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = _armature(context)
        return rig.has_physics(ob) and bool(rig.state_of(ob).get("dynamics"))

    def execute(self, context):
        ob = _armature(context)
        st = ob.data.physicssmith
        scene = context.scene
        n = dynamics.bake(ob, scene.frame_start, scene.frame_end, st.stiffness, st.damping, st.gravity,
                          st.groups_on(), wind=st.wind, wind_dir=st.wind_dir, turbulence=st.turbulence,
                          sway=st.sway, sway_speed=st.sway_speed, group_params=st.group_params())
        st.still = n > 0 and not dynamics.moved(ob, st.groups_on())
        if st.still:
            self.report({'WARNING'}, f"Nothing to react to: the body doesn't move in frames {scene.frame_start}-"
                                     f"{scene.frame_end}. Keyframe the root or body, then bake again")
        else:
            self.report({'INFO'}, f"Baked {n} bones over frames {scene.frame_start}-{scene.frame_end}")
        return {'FINISHED'}


class PHYSICSSMITH_OT_clear(bpy.types.Operator):
    """Remove the baked motion of the groups switched on (your own keys stay)"""
    bl_idname = "physicssmith.clear"
    bl_label = "Clear Bake"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return rig.has_physics(_armature(context))

    def execute(self, context):
        ob = _armature(context)
        dynamics.clear(ob, ob.data.physicssmith.groups_on())
        ob.data.physicssmith.still = False
        return {'FINISHED'}


classes = (PHYSICSSMITH_OT_detect, PHYSICSSMITH_OT_select_chain, PHYSICSSMITH_OT_add_bones,
           PHYSICSSMITH_OT_remove_bones, PHYSICSSMITH_OT_build, PHYSICSSMITH_OT_remove, PHYSICSSMITH_OT_reset_pose,
           PHYSICSSMITH_OT_bake, PHYSICSSMITH_OT_clear)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
