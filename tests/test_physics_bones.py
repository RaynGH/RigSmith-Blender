"""Hair, tail and breasts are left to the PhysicsSmith add-on: Rigsmith builds no controls on them and no
face dots on or under them, and they still follow the body. Plus face dots on a game rip, and the cleanup
of rigs built before 0.12 (when hair/tail/breasts were part of Rigsmith)."""
import bpy
from mathutils import Vector

import rigs
import rigsmith
from helpers import check, make_armature

HAIR = {"head hair 1", "hair base", "gdu hair front l1", "gdu hair front l2", "gdu hair front l3",
        "gdu hair back low1", "gdu hair back low2", "gdu hair side l"}


def test_physics_left_alone():
    from rigsmith import rig
    from rigsmith.core import find_secondary
    bones, _ = rigs.xps_game_rip()
    found = find_secondary(bones, set())
    check(set(found.get("hair", [])) == HAIR, f"hair detection: {found.get('hair')}")
    check(found.get("tail") == ["tail 1", "tail 2", "tail 3", "tail 4"], f"tail detection: {found.get('tail')}")
    check(len(found.get("breast", [])) == 4, f"breast detection: {found.get('breast')}")

    rigsmith.register()
    try:
        ob = make_armature("Phys", bones)
        bpy.ops.rigsmith.detect_skeleton()
        bpy.ops.rigsmith.rig_character()
        P, B = ob.pose.bones, ob.data.bones
        physics = rig.physics_bones(ob)
        check(HAIR | {"tail 4", "boob left 2"} <= physics, "physics bones not recognised")
        check(not [b.name for b in B if b.name.startswith(rig.common.LEGACY_PHYSICS)],
              "Rigsmith still builds hair/tail/breast controls")
        for n in sorted(physics):
            rs = [c.name for c in P[n].constraints if c.name.startswith("RS ")]
            check(not rs, f"Rigsmith constrained physics bone {n}: {rs}")
            check(not B[n].hide, f"Rigsmith hid physics bone {n}")
        check("dynamics" not in rig.state_of(ob), "rig state still lists dynamics")

        # The hair still follows the head, through its own parents.
        upd = bpy.context.view_layer.update
        P["RS_head"].rotation_mode = 'XYZ'
        P["RS_head"].rotation_euler = (0.6, 0, 0)
        upd()
        for n in ("unused gd head def", "head jaw", "gdu hair front l3", "head hair 1"):
            turned = P[n].matrix.to_quaternion().rotation_difference(
                B[n].matrix_local.to_quaternion()).angle
            check(abs(turned - 0.6) < 1e-3, f"head control turned {n} by {turned:.3f}, want 0.6")
        P["RS_head"].rotation_euler = (0, 0, 0)
        upd()

        # Face: one dot per face feature; helpers, pupils, hair and the head-mesh bone get none.
        def face_dot(pb):
            for c in pb.constraints:
                if c.name == "RS Copy" and c.subtarget in P:
                    t = P[c.subtarget]
                    t = t.parent if t.name.startswith("RS_MCH_off_face") else t
                    if t.name.startswith("RS_face_"):
                        return t.name
            return None
        face_bones = sorted(pb.name for pb in P if not pb.name.startswith("RS_") and face_dot(pb))
        check(face_bones == sorted(["head eyebrow left", "head eyelid upper left", "head lip lower", "head lip upper",
                                    "head lip upper left 3", "head lip upper right 3", "head lip lower left 3",
                                    "head lip lower right 3", "head eyelid lower left", "head eyebrow right",
                                    "head cheek left", "head teeth upper", "head teeth lower"]),
              f"face dots on: {face_bones}")
        lip = face_dot(P["head lip lower"])
        m = P[lip].bone.matrix_local
        y, z = m.col[1].xyz, m.col[2].xyz
        check(y.dot(Vector((0, -1, 0))) > 0.99 and z.dot(Vector((0, 0, 1))) > 0.99,
              f"face dot isn't aligned with the face: y={tuple(round(v, 2) for v in y)}")
        check(P[lip].parent.parent.name == "RS_jaw",
              f"lower lip dot hangs from {P[lip].parent.parent.name}, want RS_jaw (through its expr bone)")
        P[lip].location = (0.0, 0.01, 0.0)
        upd()
        check((P["head lip lower"].head - B["head lip lower"].head_local).length > 0.009, "lip dot doesn't move the lip")
        P[lip].location = (0, 0, 0)
        P["RS_jaw"].rotation_mode = 'XYZ'
        P["RS_jaw"].rotation_euler = (0.4, 0, 0)
        upd()
        check((P["head lip lower"].head - B["head lip lower"].head_local).length > 0.005, "jaw doesn't carry the lip")
        P["RS_jaw"].rotation_euler = (0, 0, 0)
        upd()

        # A rig from before 0.12: Rigsmith's own hair controls, their collection and keys go on Update Rig.
        bpy.ops.object.mode_set(mode='EDIT')
        eb = ob.data.edit_bones.new("RS_hair_front")
        eb.head, eb.tail = (0, -0.2, 1.8), (0, -0.25, 1.8)
        eb[rig.TAG] = True
        bpy.ops.object.mode_set(mode='OBJECT')
        ob.data.collections.new("RS Hair").assign(B["RS_hair_front"])
        P["RS_hair_front"].keyframe_insert("location", frame=1)
        P["RS_head"].keyframe_insert("rotation_euler", frame=1)  # an ordinary key, which must stay

        def keyed():
            from bpy_extras import anim_utils
            ad = ob.animation_data
            bag = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
            return {fc.data_path.split('"')[1] for fc in (bag.fcurves if bag else [])}
        check({"RS_hair_front", "RS_head"} <= keyed(), "test setup: keys not set")
        check(rig.legacy_physics(ob), "legacy hair controls not noticed")
        rig.update(ob)
        check(not rig.legacy_physics(ob), "Update Rig kept the old hair controls")
        check("RS Hair" not in ob.data.collections_all, "Update Rig kept the old RS Hair collection")
        check("RS_hair_front" not in keyed(), "Update Rig kept keys of the old hair controls")
        check("RS_head" in keyed(), "Update Rig dropped an ordinary control's keys")
        rig.remove(ob)
        check(not [b.name for b in B if b.name.startswith("RS_")], "remove left bones")
    finally:
        rigsmith.unregister()
