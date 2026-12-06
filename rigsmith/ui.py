import bpy

import re

from . import face_board, rig
from .core import REQUIRED, role_group


def _channel_label(ch: str) -> str:
    """mouthSmile_L -> Mouth Smile L"""
    base, _, side = ch.partition("_")
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", base)
    return (words[:1].upper() + words[1:] + (f" {side}" if side else ""))

_GROUPS = (
    ("torso", "Torso & Head"),
    ("arm.L", "Left Arm"),
    ("hand.L", "Left Hand"),
    ("arm.R", "Right Arm"),
    ("hand.R", "Right Hand"),
    ("leg.L", "Left Leg"),
    ("leg.R", "Right Leg"),
)


def _pretty(role: str) -> str:
    base, _, side = role.partition(".")
    words = [w.lstrip("0") or "0" if w.isdigit() else w for w in base.split("_")]
    label = " ".join(w.capitalize() for w in words)
    # Arms/legs/hands sit under a "Left .../Right ..." header; sided bones in the torso group
    # (the eyes) need the side in their own label.
    if side and role_group(role) == "torso":
        label = f"{'Left' if side == 'L' else 'Right'} {label}"
    return label


def _armature(context):
    ob = context.active_object
    return ob if ob is not None and ob.type == 'ARMATURE' else None


class RIGSMITH_PT_main(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Rigsmith"
    bl_label = "Rigsmith"

    def draw(self, context):
        layout = self.layout
        ob = _armature(context)
        if ob is None:
            layout.label(text="Select an armature", icon='INFO')
            return
        st = ob.data.rigsmith
        if rig.has_rig(ob):
            row = layout.row(align=True)
            row.scale_y = 1.3
            row.operator("rigsmith.update_rig", icon='FILE_REFRESH')
            row.operator("rigsmith.reset_pose", icon='LOOP_BACK').selected_only = False
            row = layout.row(align=True)
            row.operator("rigsmith.reset_pose", text="Reset Selected", icon='RESTRICT_SELECT_OFF').selected_only = True
        else:
            row = layout.row()
            row.scale_y = 1.5
            row.operator("rigsmith.rig_character", icon='OUTLINER_OB_ARMATURE')
            layout.operator("rigsmith.detect_skeleton", icon='VIEWZOOM',
                            text="Re-detect Only" if st.detected else "Detect Only (check first)")
        if not st.detected:
            return

        mapped = {it.role for it in st.mapping if it.bone}
        found = sum(r in mapped for r in REQUIRED)
        col = layout.column(align=True)
        col.label(text=st.convention, icon='OUTLINER_OB_ARMATURE')
        row = col.row()
        row.alert = found < len(REQUIRED)
        row.label(text=f"Core bones: {found} / {len(REQUIRED)}",
                  icon='CHECKMARK' if found == len(REQUIRED) else 'ERROR')
        for n in st.notes:
            col.label(text=n.text, icon='DOT')
        if st.warnings:
            box = layout.box()
            for w in st.warnings:
                box.label(text=w.text, icon='ERROR')
        layout.operator("rigsmith.select_mapped", icon='RESTRICT_SELECT_OFF')


class RIGSMITH_PT_mapping(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Rigsmith"
    bl_label = "Bone Mapping"
    bl_parent_id = "RIGSMITH_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        ob = _armature(context)
        return ob is not None and ob.data.rigsmith.detected

    def draw(self, context):
        ob = _armature(context)
        st = ob.data.rigsmith
        layout = self.layout
        layout.label(text="Fix any wrong bone here; red = required but missing.")
        by_group = {}
        for it in st.mapping:
            by_group.setdefault(role_group(it.role), []).append(it)
        for gid, title in _GROUPS:
            items = by_group.get(gid, [])
            if not items:
                continue
            done = sum(bool(it.bone) for it in items)
            header, body = layout.panel(f"rigsmith_map_{gid}", default_closed=gid.startswith("hand"))
            header.label(text=f"{title}  ({done}/{len(items)})")
            if body is None:
                continue
            col = body.column(align=True)
            for it in items:
                row = col.row(align=True)
                row.alert = not it.bone and it.role in REQUIRED
                split = row.split(factor=0.35, align=True)
                split.label(text=_pretty(it.role))
                split.prop_search(it, "bone", ob.data, "bones", text="")
                sub = row.row(align=True)
                sub.enabled = bool(it.bone)
                sub.operator("rigsmith.select_bone", text="", icon='RESTRICT_SELECT_OFF').bone = it.bone


class RIGSMITH_PT_control_rig(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Rigsmith"
    bl_label = "Control Rig"
    bl_parent_id = "RIGSMITH_PT_main"

    @classmethod
    def poll(cls, context):
        ob = _armature(context)
        return ob is not None and ob.data.rigsmith.detected

    def draw(self, context):
        ob = _armature(context)
        st = ob.data.rigsmith
        layout = self.layout
        if not rig.has_rig(ob):
            self.draw_chains(layout, ob)
            layout.label(text="Press Rig Character above to build the rig", icon='INFO')
            return

        root = ob.pose.bones[rig.ROOT]
        for limb, title in (("arm", "Arms"), ("leg", "Legs")):
            box = layout.box()
            box.label(text=f"{title}   (0 = FK, 1 = IK)")
            for side, side_name in (("L", "Left"), ("R", "Right")):
                prop = rig.ik_prop(limb, side)
                if prop not in root:
                    continue
                split = box.split(factor=0.22)
                split.label(text=side_name)
                row = split.row(align=True)
                row.prop(root, f'["{prop}"]', text="IK", slider=True)
                for to in ("FK", "IK"):
                    op = row.operator("rigsmith.snap_ik_fk", text=f"→{to}")
                    op.limb, op.side, op.to = limb, side, to

        box = layout.box()
        box.label(text="Show")
        grid = box.grid_flow(columns=2, align=True)
        for key, (name, _) in rig.COLLECTIONS.items():
            coll = ob.data.collections_all.get(name)
            if coll is not None:
                grid.prop(coll, "is_visible", text=name.removeprefix("RS "), toggle=True)

        self.draw_face_board(layout, ob)

        groups = {g for g, _, _ in rig.state_of(ob).get("dynamics", [])}
        if groups:
            box = layout.box()
            box.label(text="Hair & Tail Dynamics", icon='FORCE_WIND')
            row = box.row(align=True)
            if "hair" in groups:
                row.prop(st, "dyn_hair", toggle=True)
            if "tail" in groups:
                row.prop(st, "dyn_tail", toggle=True)
            col = box.column(align=True)
            col.prop(st, "dyn_stiffness", slider=True)
            col.prop(st, "dyn_damping", slider=True)
            col.prop(st, "dyn_gravity", slider=True)

            col = box.column(align=True)
            col.label(text="Wind", icon='FORCE_WIND')
            col.prop(st, "dyn_wind", slider=True, text="Strength")
            sub = col.column(align=True)
            sub.active = st.dyn_wind > 0
            sub.prop(st, "dyn_wind_dir")
            sub.prop(st, "dyn_turbulence", slider=True)
            if "tail" in groups:
                col = box.column(align=True)
                col.label(text="Tail Sway (idle motion)", icon='MOD_WAVE')
                col.prop(st, "dyn_sway", slider=True, text="Strength")
                sub = col.column(align=True)
                sub.active = st.dyn_sway > 0
                sub.prop(st, "dyn_sway_speed", text="Speed")
            box.label(text=f"Frames {context.scene.frame_start}–{context.scene.frame_end} (scene range)")
            row = box.row(align=True)
            row.operator("rigsmith.bake_dynamics", icon='PHYSICS')
            row.operator("rigsmith.clear_dynamics", text="", icon='X')
        layout.operator("rigsmith.remove_rig", icon='TRASH')

    def draw_face_board(self, layout, ob):
        P = ob.pose.bones
        if face_board.BOARD not in P:
            return
        board = P[face_board.BOARD]
        state = rig.state_of(ob)
        links = {}
        for mesh, key, chans in state.get("shape_links", []):
            for ch in chans.split("+"):
                links.setdefault(ch, []).append(key)

        header, body = layout.panel("rigsmith_face_board", default_closed=True)
        n_rec = sum(face_board.is_recorded(ob, ch) for ch in face_board.CHANNELS)
        header.label(text=f"Face Expressions  ({len(state.get('shape_links', []))} shape keys)",
                     icon='MONKEY')
        if body is None:
            return
        col = body.column(align=True)
        col.label(text="Move the board knobs beside the head to animate.")
        col.label(text="To change one: pose the face dots, then press ●.")
        if n_rec:
            col.label(text=f"{n_rec} recorded by you (↺ = back to automatic)")
        grid = body.column(align=True)
        for ch in face_board.CHANNELS:
            if ch not in board:  # e.g. teeth channels on a model without teeth bones
                continue
            row = grid.row(align=True)
            split = row.split(factor=0.42, align=True)
            split.label(text=_channel_label(ch))
            sub = split.row(align=True)
            sub.prop(board, f'["{ch}"]', text="", slider=True)
            sub.operator("rigsmith.record_expression", text="", icon='REC').channel = ch
            rr = sub.row(align=True)
            rr.enabled = face_board.is_recorded(ob, ch)
            rr.operator("rigsmith.reset_expression", text="", icon='LOOP_BACK').channel = ch
            if ch in links:
                grid.label(text="      → " + ", ".join(links[ch]), icon='SHAPEKEY_DATA')
        row = body.row(align=True)
        row.operator("rigsmith.reconnect_shape_keys", icon='FILE_REFRESH')
        row.operator("rigsmith.link_shape_key", text="Link…", icon='LINKED')

    def draw_chains(self, layout, ob):
        st = ob.data.rigsmith
        box = layout.box()
        box.label(text="Hair & Tail Chains", icon='OUTLINER_OB_CURVES')
        counts = {}
        for it in st.secondary:
            counts[it.role] = counts.get(it.role, 0) + 1
        for group, title in (("hair", "Hair"), ("tail", "Tail")):
            row = box.row(align=True)
            row.label(text=f"{title}: {counts.get(group, 0)} bones")
            sub = row.row(align=True)
            sub.enabled = counts.get(group, 0) > 0
            sub.operator("rigsmith.secondary_select", text="", icon='RESTRICT_SELECT_OFF').group = group
            row.operator("rigsmith.secondary_add", text="", icon='ADD').group = group
        row = box.row()
        row.operator("rigsmith.secondary_remove", icon='REMOVE')
        if ob.mode != 'POSE':
            box.label(text="Pose Mode: select bones, then + or Remove", icon='INFO')


# Sub-panels show in registration order: the rig controls first, the long mapping list last.
classes = (RIGSMITH_PT_main, RIGSMITH_PT_control_rig, RIGSMITH_PT_mapping)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
