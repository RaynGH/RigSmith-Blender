"""Sidebar panels: 3D Viewport > N > Rigsmith.

Rigsmith (main)          Rig Character / Update Rig, Reset Pose, status
  Arms & Legs            IK/FK sliders and snapping                       (rigged)
  Face Expressions       board channels grouped by area, record/reset, shape keys   (rigged)
  Hair, Tail & Breasts   chain lists before rigging; dynamics after
  Show                   control collections                              (rigged)
  Bone Mapping           detection results, editable (closed by default)
"""
import re

import bpy

from . import face_board, rig
from .core import REQUIRED, role_group

_MAP_GROUPS = (
    ("torso", "Torso & Head"),
    ("arm.L", "Left Arm"),
    ("hand.L", "Left Hand"),
    ("arm.R", "Right Arm"),
    ("hand.R", "Right Hand"),
    ("leg.L", "Left Leg"),
    ("leg.R", "Right Leg"),
)
# Face Expressions sections: (title, icon, channel-name prefixes)
_EXPR_GROUPS = (
    ("Brows", 'HIDE_OFF', ("brow",)),
    ("Eyes & Pupils", 'HIDE_OFF', ("eye", "pupil")),
    ("Mouth", 'MOD_SMOOTH', ("mouth",)),
    ("Jaw", 'MOD_SMOOTH', ("jaw",)),
    ("Teeth", 'MOD_SMOOTH', ("teeth",)),
)


def _channel_label(ch: str) -> str:
    """mouthSmile_L -> Smile L (the section title already says "Mouth")."""
    base, _, side = ch.partition("_")
    for prefix in ("brow", "eye", "mouth", "jaw", "teethUpper", "teethLower"):  # "pupil" kept: "Pupil Shrink"
        if base.startswith(prefix) and len(base) > len(prefix):
            rest = base[len(prefix):]
            if prefix.startswith("teeth"):
                rest = ("Upper " if prefix.endswith("Upper") else "Lower ") + rest
            base = rest
            break
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", base)
    return words[:1].upper() + words[1:] + (f" {side}" if side else "")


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


class _Panel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Rigsmith"


class _Sub(_Panel):
    bl_parent_id = "RIGSMITH_PT_main"


class _RiggedSub(_Sub):
    @classmethod
    def poll(cls, context):
        return rig.has_rig(_armature(context))


class RIGSMITH_PT_main(_Panel, bpy.types.Panel):
    bl_label = "Rigsmith"

    def draw(self, context):
        layout = self.layout
        ob = _armature(context)
        if ob is None:
            layout.label(text="Select an armature", icon='INFO')
            return
        st = ob.data.rigsmith
        rigged = rig.has_rig(ob)
        if rigged:
            row = layout.row(align=True)
            row.scale_y = 1.3
            row.operator("rigsmith.update_rig", icon='FILE_REFRESH')
            row.operator("rigsmith.reset_pose", icon='LOOP_BACK').selected_only = False
            row = layout.row(align=True)
            row.operator("rigsmith.reset_pose", text="Reset Selected", icon='RESTRICT_SELECT_OFF').selected_only = True
            row.operator("rigsmith.remove_rig", text="Remove", icon='TRASH')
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
        row = col.row()
        row.alert = found < len(REQUIRED)
        row.label(text=f"{st.convention}   ·   core bones {found}/{len(REQUIRED)}",
                  icon='CHECKMARK' if found == len(REQUIRED) else 'ERROR')
        if not rigged:  # once rigged, these are history; Bone Mapping still has everything
            for n in st.notes:
                col.label(text=n.text, icon='DOT')
        if st.warnings:
            box = layout.box()
            for w in st.warnings:
                box.label(text=w.text, icon='ERROR')


class RIGSMITH_PT_limbs(_RiggedSub, bpy.types.Panel):
    bl_label = "Arms & Legs"

    def draw(self, context):
        ob = _armature(context)
        root = ob.pose.bones[rig.ROOT]
        layout = self.layout
        layout.label(text="0 = FK, 1 = IK.  → snaps without the limb jumping.")
        for limb, title in (("arm", "Arms"), ("leg", "Legs")):
            col = layout.column(align=True)
            col.label(text=title)
            for side, side_name in (("L", "Left"), ("R", "Right")):
                prop = rig.ik_prop(limb, side)
                if prop not in root:
                    continue
                split = col.split(factor=0.22, align=True)
                split.label(text=side_name)
                row = split.row(align=True)
                row.prop(root, f'["{prop}"]', text="IK", slider=True)
                for to in ("FK", "IK"):
                    op = row.operator("rigsmith.snap_ik_fk", text=f"→{to}")
                    op.limb, op.side, op.to = limb, side, to


class RIGSMITH_PT_face(_RiggedSub, bpy.types.Panel):
    bl_label = "Face Expressions"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        ob = _armature(context)
        return rig.has_rig(ob) and face_board.BOARD in ob.pose.bones

    def draw_header(self, context):
        n = len(rig.state_of(_armature(context)).get("shape_links", []))
        self.layout.label(text="", icon='MONKEY')
        if n:
            self.layout.label(text=f"({n} shape keys)")

    def draw(self, context):
        ob = _armature(context)
        board = ob.pose.bones[face_board.BOARD]
        state = rig.state_of(ob)
        links = {}
        for mesh, key, chans in state.get("shape_links", []):
            for ch in chans.split("+"):
                links.setdefault(ch, []).append(key)
        layout = self.layout
        col = layout.column(align=True)
        col.label(text="Animate with the board knobs beside the head.")
        col.label(text="Change one: pose the face dots, press ●  (↺ = automatic).")

        for title, icon, prefixes in _EXPR_GROUPS:
            chans = [ch for ch in face_board.CHANNELS if ch.startswith(prefixes) and ch in board]
            if not chans:
                continue
            n_rec = sum(face_board.is_recorded(ob, ch) for ch in chans)
            header, body = layout.panel(f"rigsmith_expr_{title}", default_closed=title != "Mouth")
            header.label(text=title + (f"  ({n_rec} recorded)" if n_rec else ""), icon=icon)
            if body is None:
                continue
            grid = body.column(align=True)
            for ch in chans:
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
        row = layout.row(align=True)
        row.operator("rigsmith.reconnect_shape_keys", icon='FILE_REFRESH')
        row.operator("rigsmith.link_shape_key", text="Link…", icon='LINKED')


class RIGSMITH_PT_hair(_Sub, bpy.types.Panel):
    bl_label = "Hair, Tail & Breasts"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        ob = _armature(context)
        if ob is None or not ob.data.rigsmith.detected:
            return False
        return not rig.has_rig(ob) or bool(rig.state_of(ob).get("dynamics"))

    def draw(self, context):
        ob = _armature(context)
        if rig.has_rig(ob):
            self.draw_dynamics(context, ob)
        else:
            self.draw_chains(ob)

    def draw_chains(self, ob):
        st = ob.data.rigsmith
        layout = self.layout
        counts = {}
        for it in st.secondary:
            counts[it.role] = counts.get(it.role, 0) + 1
        col = layout.column(align=True)
        for group, title in (("hair", "Hair"), ("tail", "Tail"), ("breast", "Breasts")):
            row = col.row(align=True)
            row.label(text=f"{title}: {counts.get(group, 0)} bones")
            sub = row.row(align=True)
            sub.enabled = counts.get(group, 0) > 0
            sub.operator("rigsmith.secondary_select", text="", icon='RESTRICT_SELECT_OFF').group = group
            row.operator("rigsmith.secondary_add", text="", icon='ADD').group = group
        layout.operator("rigsmith.secondary_remove", icon='REMOVE')
        if ob.mode != 'POSE':
            layout.label(text="Pose Mode: select bones, then + or Remove", icon='INFO')

    def draw_dynamics(self, context, ob):
        st = ob.data.rigsmith
        groups = {g for g, _, _ in rig.state_of(ob).get("dynamics", [])}
        layout = self.layout
        row = layout.row(align=True)
        if "hair" in groups:
            row.prop(st, "dyn_hair", toggle=True)
        if "tail" in groups:
            row.prop(st, "dyn_tail", toggle=True)
        if "breast" in groups:
            row.prop(st, "dyn_breast", toggle=True)
        strands = groups & {"hair", "tail"}
        if strands:
            col = layout.column(align=True)
            if "breast" in groups:
                col.label(text=" & ".join(g.title() for g in ("hair", "tail") if g in strands))
            col.prop(st, "dyn_stiffness", slider=True)
            col.prop(st, "dyn_damping", slider=True)
            col.prop(st, "dyn_gravity", slider=True)

            col = layout.column(align=True)
            col.label(text="Wind", icon='FORCE_WIND')
            col.prop(st, "dyn_wind", slider=True, text="Strength")
            sub = col.column(align=True)
            sub.active = st.dyn_wind > 0
            sub.prop(st, "dyn_wind_dir")
            sub.prop(st, "dyn_turbulence", slider=True)
        if "breast" in groups:
            col = layout.column(align=True)
            col.label(text="Breasts")
            col.prop(st, "dyn_breast_stiffness", slider=True)
            col.prop(st, "dyn_breast_damping", slider=True)
            col.prop(st, "dyn_breast_amount", slider=True)
            col.prop(st, "dyn_breast_limit")
        if "tail" in groups:
            col = layout.column(align=True)
            col.label(text="Tail Sway (idle motion)", icon='MOD_WAVE')
            col.prop(st, "dyn_sway", slider=True, text="Strength")
            sub = col.column(align=True)
            sub.active = st.dyn_sway > 0
            sub.prop(st, "dyn_sway_speed", text="Speed")
        layout.label(text=f"Frames {context.scene.frame_start}–{context.scene.frame_end} (scene range)")
        row = layout.row(align=True)
        row.scale_y = 1.2
        row.operator("rigsmith.bake_dynamics", icon='PHYSICS')
        row.operator("rigsmith.clear_dynamics", text="", icon='X')


class RIGSMITH_PT_show(_RiggedSub, bpy.types.Panel):
    bl_label = "Show"

    def draw(self, context):
        ob = _armature(context)
        grid = self.layout.grid_flow(columns=2, align=True)
        for name, _ in rig.COLLECTIONS.values():
            coll = ob.data.collections_all.get(name)
            if coll is not None:
                grid.prop(coll, "is_visible", text=name.removeprefix("RS "), toggle=True)


class RIGSMITH_PT_mapping(_Sub, bpy.types.Panel):
    bl_label = "Bone Mapping"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        ob = _armature(context)
        return ob is not None and ob.data.rigsmith.detected

    def draw(self, context):
        ob = _armature(context)
        st = ob.data.rigsmith
        layout = self.layout
        if rig.has_rig(ob):
            layout.label(text="Change a bone, then press Update Rig.", icon='INFO')
        else:
            layout.label(text="Fix any wrong bone here; red = required but missing.")
        layout.operator("rigsmith.select_mapped", icon='RESTRICT_SELECT_OFF')
        if rig.has_rig(ob):
            for n in st.notes:
                layout.label(text=n.text, icon='DOT')
        by_group = {}
        for it in st.mapping:
            by_group.setdefault(role_group(it.role), []).append(it)
        for gid, title in _MAP_GROUPS:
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


# Sub-panels show in registration order.
classes = (RIGSMITH_PT_main, RIGSMITH_PT_limbs, RIGSMITH_PT_face, RIGSMITH_PT_hair, RIGSMITH_PT_show,
           RIGSMITH_PT_mapping)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
