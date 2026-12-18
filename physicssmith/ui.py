"""Sidebar panel: 3D Viewport > N > PhysicsSmith.

PhysicsSmith        chains (before), controls (after)
  Simulation        settings, Bake, Clear            (once the controls exist)
  Show              control collections              (once the controls exist)
"""
import bpy

from . import rig
from .core import GROUPS, TITLES


def _armature(context):
    ob = context.active_object
    return ob if ob is not None and ob.type == 'ARMATURE' else None


class _Panel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PhysicsSmith"


class _Built(_Panel):
    bl_parent_id = "PHYSICSSMITH_PT_main"

    @classmethod
    def poll(cls, context):
        return rig.has_physics(_armature(context))


class PHYSICSSMITH_PT_main(_Panel, bpy.types.Panel):
    bl_label = "PhysicsSmith"

    def draw(self, context):
        layout = self.layout
        ob = _armature(context)
        if ob is None:
            layout.label(text="Select an armature", icon='INFO')
            return
        if rig.has_physics(ob):
            row = layout.row(align=True)
            row.operator("physicssmith.reset_pose", icon='LOOP_BACK').selected_only = False
            row.operator("physicssmith.remove", text="Remove", icon='TRASH')
            return
        if rig.legacy_rigsmith(ob):
            box = layout.box()
            box.label(text="Hair/tail run by an older Rigsmith rig", icon='ERROR')
            box.label(text="To use PhysicsSmith: Rigsmith > Update Rig")
            box.label(text="(removes the old hair controls and their keys)")
            return
        self.draw_chains(ob)

    def draw_chains(self, ob):
        st = ob.data.physicssmith
        layout = self.layout
        layout.operator("physicssmith.detect", icon='VIEWZOOM', text="Detect Again" if st.detected else "Detect")
        counts = {}
        for it in st.chains:
            counts[it.group] = counts.get(it.group, 0) + 1
        col = layout.column(align=True)
        for group in GROUPS:
            row = col.row(align=True)
            row.label(text=f"{TITLES[group]}: {counts.get(group, 0)} bones")
            sub = row.row(align=True)
            sub.enabled = counts.get(group, 0) > 0
            sub.operator("physicssmith.select_chain", text="", icon='RESTRICT_SELECT_OFF').group = group
            row.operator("physicssmith.add_bones", text="", icon='ADD').group = group
        layout.operator("physicssmith.remove_bones", icon='REMOVE')
        if ob.mode != 'POSE':
            layout.label(text="Pose Mode: select bones, then + or Remove", icon='INFO')
        if st.skipped:
            box = layout.box()
            box.label(text=f"{st.skipped} bones are driven by another rig", icon='ERROR')
            box.label(text="(e.g. hair rigged by an older Rigsmith): left out")
        row = layout.row()
        row.scale_y = 1.5
        row.operator("physicssmith.build", icon='PHYSICS')


class PHYSICSSMITH_PT_simulation(_Built, bpy.types.Panel):
    bl_label = "Simulation"

    def draw(self, context):
        ob = _armature(context)
        st = ob.data.physicssmith
        groups = {g for g, _, _ in rig.state_of(ob).get("dynamics", [])}
        layout = self.layout
        row = layout.row(align=True)
        for g, prop in (("hair", "use_hair"), ("tail", "use_tail"), ("breast", "use_breast")):
            if g in groups:
                row.prop(st, prop, toggle=True)
        strands = groups & {"hair", "tail"}
        if strands:
            col = layout.column(align=True)
            if "breast" in groups:
                col.label(text=" & ".join(TITLES[g] for g in ("hair", "tail") if g in strands))
            col.prop(st, "stiffness", slider=True)
            col.prop(st, "damping", slider=True)
            col.prop(st, "gravity", slider=True)

            col = layout.column(align=True)
            col.label(text="Wind", icon='FORCE_WIND')
            col.prop(st, "wind", slider=True, text="Strength")
            sub = col.column(align=True)
            sub.active = st.wind > 0
            sub.prop(st, "wind_dir")
            sub.prop(st, "turbulence", slider=True)
        if "tail" in groups:
            col = layout.column(align=True)
            col.label(text="Tail Sway (idle motion)", icon='MOD_WAVE')
            col.prop(st, "sway", slider=True, text="Strength")
            sub = col.column(align=True)
            sub.active = st.sway > 0
            sub.prop(st, "sway_speed", text="Speed")
        if "breast" in groups:
            col = layout.column(align=True)
            col.label(text="Breasts")
            col.prop(st, "breast_stiffness", slider=True)
            col.prop(st, "breast_damping", slider=True)
            col.prop(st, "breast_amount", slider=True)
            col.prop(st, "breast_limit")
        layout.label(text=f"Frames {context.scene.frame_start}–{context.scene.frame_end} (scene range)")
        row = layout.row(align=True)
        row.scale_y = 1.2
        row.operator("physicssmith.bake", icon='PHYSICS')
        row.operator("physicssmith.clear", text="", icon='X')
        if st.still:
            box = layout.box()
            box.label(text="The last bake has no motion", icon='ERROR')
            box.label(text="Keyframe the root or body moving,")
            box.label(text="then bake again")


class PHYSICSSMITH_PT_show(_Built, bpy.types.Panel):
    bl_label = "Show"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        ob = _armature(context)
        grid = self.layout.grid_flow(columns=2, align=True)
        for name, _ in rig.COLLECTIONS.values():
            coll = ob.data.collections_all.get(name)
            if coll is not None:
                grid.prop(coll, "is_visible", text=name.removeprefix("PS "), toggle=True)


classes = (PHYSICSSMITH_PT_main, PHYSICSSMITH_PT_simulation, PHYSICSSMITH_PT_show)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
