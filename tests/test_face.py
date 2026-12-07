"""Face board: knobs, labels, expressions, teeth, pupils, record/reset, shape keys."""
import math  # noqa: F401
import traceback  # noqa: F401

import bpy  # noqa: F401
from mathutils import Matrix, Vector  # noqa: F401

import rigs  # noqa: F401
import rigsmith  # noqa: F401
from rigsmith.core import REQUIRED, map_skeleton  # noqa: F401
from helpers import _drift, _reset, check, failures, make_armature  # noqa: F401


def test_face_board():
    from rigsmith import face_board as fb, rig
    bones, _ = rigs.xps_game_rip()
    rigsmith.register()
    try:
        ob = make_armature("Board", bones)
        # A mesh with shape keys, bound to the armature, like a model with expressions.
        me = bpy.data.meshes.new("Face")
        me.from_pydata([(0, -0.1, 1.6), (0.01, -0.1, 1.6), (0, -0.1, 1.61)], [], [(0, 1, 2)])
        mob = bpy.data.objects.new("Face", me)
        bpy.context.scene.collection.objects.link(mob)
        mod = mob.modifiers.new("Armature", 'ARMATURE')
        mod.object = ob
        for k in ("Basis", "Blink_L", "eyeBlinkRight", "smile", "あ", "瞳小", "random thing"):
            mob.shape_key_add(name=k)

        bpy.context.view_layer.objects.active = ob
        bpy.ops.rigsmith.rig_character()
        P, B = ob.pose.bones, ob.data.bones
        upd = lambda: rig.refresh(ob)
        state = rig.state_of(ob)
        knobs = state["knobs"]
        check(len(knobs) == 11 and all(B[f].hide_select for f in state["frames"]), f"board knobs: {sorted(knobs)}")
        check(state.get("pupils") == ["head pupil left"], f"pupil bones: {state.get('pupils')}")
        # Every frame carries its name, drawn as text above the box.
        for f in state["frames"]:
            shape = P[f].custom_shape
            check(shape is not None and shape.name.startswith("WGT-RS_text:") and len(shape.data.vertices) > 30,
                  f"{f} has no label ({shape.name if shape else None})")
        check(P["RS_board_frame_jaw"].custom_shape.name.endswith(":JAW"), "jaw frame label")
        # Labels must read left-to-right from the FRONT (camera at -Y looking +Y: viewer's right = +X).
        for f in ("RS_board_frame_jaw", "RS_board_frame_brow.L", "RS_board_frame_teeth.lower"):
            rot = B[f].matrix_local.to_3x3()
            text = [rot @ v.co for v in P[f].custom_shape.data.vertices if v.co.z > 1.1]
            q = max(len(text) // 4, 1)
            first = sum(v.x for v in text[:q]) / q
            last = sum(v.x for v in text[-q:]) / q
            check(first < last, f"{f}: label reads right-to-left from the front ({first:.3f} vs {last:.3f})")
        linked = sorted((k, c) for _, k, c in state["shape_links"])
        check(linked == [("Blink_L", "eyeBlink_L"), ("eyeBlinkRight", "eyeBlink_R"),
                         ("smile", "mouthSmile_L+mouthSmile_R"), ("あ", "jawOpen"), ("瞳小", "pupilShrink")],
              f"shape key links: {linked}")

        deps = bpy.context.evaluated_depsgraph_get

        def chan(ch):
            return ob.evaluated_get(deps()).pose.bones[fb.BOARD][ch]

        def key(name):
            return me.shape_keys.evaluated_get(deps()).key_blocks[name].value

        def moved(n):
            return P[n].head - B[n].head_local

        def knob(name, x=0.0, z=0.0):
            for k in knobs:
                P[k].location = (0, 0, 0)
            if name:
                P[f"RS_board_{name}"].location = (x, 0, z)
            upd()

        r = knobs["RS_board_corner.L"][1]
        left, up = Vector((1, 0, 0)), Vector((0, 0, 1))
        knob("corner.L", z=10 * r)  # past the limit
        check(abs(chan("mouthSmile_L") - 1) < 1e-6 and chan("mouthFrown_L") == 0,
              f"smile knob -> channel: smile={chan('mouthSmile_L')} frown={chan('mouthFrown_L')} "
              f"knob z={P['RS_board_corner.L'].location.z} r={r} "
              f"invalid drivers={[fc.data_path for fc in ob.animation_data.drivers if not fc.driver.is_valid][:4]}")
        c = moved("head lip upper left 3")
        check(c.dot(up) > 0.002 and c.dot(left) > 0, f"smile L didn't lift the left corner up/out ({c})")
        check(moved("head lip upper right 3").length < 1e-6, "smile L moved the right corner")
        check(abs(key("smile") - 0.5) < 1e-4, f"'smile' key should be half (one side): {key('smile')}")

        knob("corner.L", x=-r)  # outward for the left corner = toward the character's left
        check(chan("mouthStretch_L") > 0.99, "corner outward should be stretch")
        knob("jaw", z=-r)
        check(moved("head lip lower").dot(up) < -0.003, "jaw knob down didn't open the jaw")
        check(abs(key("あ") - 1) < 1e-4, "'あ' should follow jawOpen")
        knob("jaw", x=-r)
        check(moved("head lip lower").dot(left) > 0.001, "jawLeft should swing the jaw to the character's left")

        up_lid, low_lid = "head eyelid upper left", "head eyelid lower left"
        gap0 = (B[up_lid].head_local - B[low_lid].head_local).length
        knob("blink.L", z=-r)
        gap = (P[up_lid].head - P[low_lid].head).length
        check(gap < 0.2 * gap0, f"blink L left the lids {gap / gap0:.0%} open")
        check(abs(key("Blink_L") - 1) < 1e-4 and key("eyeBlinkRight") < 1e-6,
              f"blink shape keys: Blink_L={key('Blink_L')} eyeBlinkRight={key('eyeBlinkRight')}")
        # The lid slides over the eyeball the whole way down: a straight path would cut into the ball
        # and let the iris show through the closed lid (seen on Bardock).
        eye_c = B["head eyeball left"].head_local
        r0 = (B[up_lid].head_local - eye_c).length
        for t in (0.1, 0.25, 0.5, 0.75, 1.0):
            knob("blink.L", z=-t * r)
            rad = (P[up_lid].head - eye_c).length
            check(rad > 0.999 * r0 and rad < 1.03 * r0,
                  f"blink {t:.0%}: upper lid at {rad / r0:.3f} of the eyeball radius (should ride on it)")
        def pupil_scale():
            return P["head pupil left"].matrix.to_scale().x / B["head pupil left"].matrix_local.to_scale().x
        for z, want in ((-r, 0.5), (0.0, 1.0), (r, 1.5), (-0.5 * r, 0.75)):
            knob("pupils", z=z)
            check(abs(pupil_scale() - want) < 1e-3, f"PUPILS at {z / r:+.1f}: pupil scale {pupil_scale():.3f}, want {want}")
        knob("pupils", z=-r)
        check(abs(key("瞳小") - 1) < 1e-4, "'瞳小' should follow the PUPILS slider down")
        knob("teeth.upper", z=r)
        check(moved("head teeth upper").dot(up) > 0.001 and moved("head teeth lower").length < 1e-6,
              "TEETH UP knob should move only the upper teeth")
        knob("teeth.lower", x=-r)
        check(moved("head teeth lower").dot(left) > 0.0005, "TEETH LOW knob sideways")
        knob("brow.R", z=r)
        check(moved("head eyebrow right").dot(up) > 0.002 and moved("head eyebrow left").length < 1e-6,
              "brow R up")
        knob(None)
        d = max(moved(n).length for n in B.keys() if not n.startswith("RS_"))
        check(d < 1e-5, f"face moved with the board at rest ({d})")

        # Record: pose a dot, save it as mouthUp, and the mouth knob reproduces it.
        lip_dot = next(dot for o, (dot, e) in state["face"].items() if o == "head lip upper")
        P[lip_dot].location = (0, 0, 0.01)  # local Z = up
        upd()
        fb.record(ob, rig.state_of(ob), "mouthUp")
        upd()
        check(P[lip_dot].location.length < 1e-9 and moved("head lip upper").length < 1e-6, "record didn't reset")
        knob("mouth", z=r)
        check(abs(moved("head lip upper").dot(up) - 0.01) < 1e-5, "recorded mouthUp not reproduced")
        check(moved("head lip upper left 3").length < 1e-6, "recorded expression should replace the automatic one")
        rig.update(ob)
        P = ob.pose.bones
        knob("mouth", z=r)
        check(abs(moved("head lip upper").dot(up) - 0.01) < 1e-5, "update lost the recorded expression")
        fb.reset(ob, rig.state_of(ob), "mouthUp")
        upd()
        check(moved("head lip upper left 3").dot(up) > 0.0005, "reset didn't restore the automatic mouthUp")
        # A recorded blink replaces the automatic one, curved part included (here: record "no movement").
        knob(None)
        fb.record(ob, rig.state_of(ob), "eyeBlink_L")
        knob("blink.L", z=-r)
        check(moved(up_lid).length < 1e-6, f"recorded blink kept part of the automatic one ({moved(up_lid).length})")
        fb.reset(ob, rig.state_of(ob), "eyeBlink_L")
        upd()
        check(moved(up_lid).length > 0.003, "reset didn't restore the automatic blink")
        knob(None)

        rig.remove(ob)
        check(not (me.shape_keys.animation_data and len(me.shape_keys.animation_data.drivers)),
              "remove left shape-key drivers")
        check(not (ob.animation_data and len(ob.animation_data.drivers)), "remove left object drivers")
    finally:
        rigsmith.unregister()


