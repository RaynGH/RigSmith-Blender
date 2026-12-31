"""Sidebar panel: 3D Viewport > N > PhysicsSmith.

PhysicsSmith        chains (before), controls (after)
  Simulation        settings, Bake, Clear            (once the controls exist)
  Show              control collections              (once the controls exist)
Goo Strands         sticky strands between two surfaces; their settings when a goo object is selected
Before You Render   Bake Everything, Test Bake     (once there is something to bake)
"""
import bpy

from . import dynamics, focus, goo, rig
from .core import GROUPS, TITLES
from .operators import bakeable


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
        if groups & dynamics.COLLIDES:
            row = layout.row(align=True)
            row.prop(st, "collide", icon='MOD_PHYSICS')
            sub = row.row(align=True)
            sub.active = st.collide
            sub.prop(st, "collide_size", slider=True)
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


class PHYSICSSMITH_PT_goo(_Panel, bpy.types.Panel):
    bl_label = "Goo Strands"

    def draw(self, context):
        layout = self.layout
        ob = context.active_object
        md = goo.modifier(ob)
        if md is None:
            self.draw_parts(context)
            row = layout.row()
            row.scale_y = 1.5
            row.operator("physicssmith.goo_add", icon='OUTLINER_OB_CURVES')
            layout.label(text="Sticks as they are on this frame", icon='INFO')
            return

        def settings(where, *names):
            col = where.column(align=True)
            for name in names:
                key = goo.input_id(md, name)
                if key:
                    col.prop(md, f'["{key}"]', text=name)

        settings(layout, "Amount", "Thickness", "Sag")
        _, nodes = goo.look(md)
        if nodes:
            col = layout.column(align=True)
            dated = goo.dated(nodes)
            if dated:
                col.operator("physicssmith.goo_look", icon='HIDE_OFF',
                             text="Fix Visibility Slider" if dated == 'SLIDERS' else "Make Easier to See")
            else:
                col.prop(goo.knob(nodes, "Cloud"), "default_value", text="Visibility", slider=True)
            col.prop(goo.knob(nodes, "Tint"), "default_value", text="Tint")
        if goo.input_id(md, "Drips"):
            settings(layout, "Drips", "Splash")
        else:
            layout.operator("physicssmith.goo_update", icon='ADD')
        header, more = layout.panel("physicssmith_goo_more", default_closed=True)
        header.label(text="More")
        if more:
            settings(more, "Stick Frame", "Snap Distance", "Firmness", "Damping")
            settings(more, "Clump", "Beads", "Sticky Ends")
            if nodes and not dated:
                more.prop(goo.knob(nodes, "Depth"), "default_value", text="Tint Strength", slider=True)
            settings(more, "Detail", "Sides")
        row = layout.row(align=True)
        row.scale_y = 1.2
        row.operator("physicssmith.goo_bake", icon='PHYSICS')
        row.operator("physicssmith.goo_clear", text="", icon='X')
        row = layout.row(align=True)
        row.operator("physicssmith.goo_restart", icon='FILE_REFRESH')
        row.operator("physicssmith.goo_reset", icon='LOOP_BACK')
        col = layout.column(align=True)
        col.label(text="Frames already played keep the old motion.", icon='INFO')
        col.label(text="Restart after changing a setting", icon='BLANK1')

    def draw_parts(self, context):
        """Where to stick: a vertex group on each selected mesh, or two on one mesh."""
        layout = self.layout
        obs = goo.sources(context)
        if getattr(context, "mode", 'OBJECT') == 'EDIT_MESH':
            layout.label(text="Select two separate patches of faces", icon='FACESEL')
        elif len(obs) in (1, 2):
            picks = [(o, "part") for o in obs] if len(obs) == 2 else [(obs[0], "part"), (obs[0], "part_2")]
            for o, prop in picks:
                col = layout.column(align=True)
                col.label(text=o.name, icon='MESH_DATA')
                col.prop_search(o.physicssmith_parts, prop, o, "vertex_groups", text="")
            for o in obs:
                layout.prop(o.physicssmith_parts, "children",
                            text="With Child Bones" if len(obs) == 1 else f"With Child Bones ({o.name})")
            if len(obs) == 2:
                layout.label(text="Empty = wherever they touch")
        else:
            layout.label(text="Select one or two meshes")


class PHYSICSSMITH_PT_render(_Panel, bpy.types.Panel):
    bl_label = "Before You Render"

    @classmethod
    def poll(cls, context):
        return any(bakeable(context))

    def draw(self, context):
        rigs, goos = bakeable(context)
        layout = self.layout
        row = layout.row()
        row.scale_y = 1.3
        row.operator("physicssmith.bake_all", icon='PHYSICS')
        layout.label(text=f"Characters: {len(rigs)}   Goo: {len(goos)}")
        frames = focus.test_frames(context.scene)
        layout.operator("physicssmith.bake_test", icon='PREVIEW_RANGE',
                        text=f"Test Bake {frames[0]}–{frames[1]}" if frames else "Test Bake")
        if not frames:
            layout.label(text="Pick its frames: P over the timeline", icon='INFO')
        tests = sorted({tuple(o[focus.TEST]) for o in rigs + goos if focus.TEST in o})
        if tests:
            box = layout.box()
            box.label(text="Only a test is baked: " + ", ".join(f"{a}–{b}" for a, b in tests), icon='ERROR')
            box.label(text="Bake Everything before you render", icon='BLANK1')


classes = (PHYSICSSMITH_PT_main, PHYSICSSMITH_PT_simulation, PHYSICSSMITH_PT_show, PHYSICSSMITH_PT_goo,
           PHYSICSSMITH_PT_render)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
