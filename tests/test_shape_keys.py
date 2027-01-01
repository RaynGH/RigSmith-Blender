"""The character's own shape keys on the face board: which ones it finds, and what it does with them."""
import bpy

import rigs
import rigsmith
from helpers import check, make_armature


def test_names():
    """One key per expression, in every naming style."""
    from rigsmith import shape_keys
    both = lambda ch: (f"{ch}_L", f"{ch}_R")  # noqa: E731
    for style, names, want in (
        ("ARKit", "eyeBlinkLeft eyeBlinkRight browInnerUp browOuterUpLeft browOuterUpRight mouthFunnel mouthPucker "
                  "jawOpen jawLeft cheekPuff",
         {"eyeBlinkLeft": ("eyeBlink_L",), "eyeBlinkRight": ("eyeBlink_R",), "browInnerUp": both("browUp"),
          "browOuterUpLeft": ("browUp_L",), "browOuterUpRight": ("browUp_R",), "mouthPucker": both("mouthPucker"),
          "jawOpen": ("jawOpen",), "jawLeft": ("jawLeft",)}),
        ("MMD", "まばたき ウィンク ウィンク右 ウィンク２ ｳｨﾝｸ２右 びっくり 怒り 下 あ い う お 左口角上げ 右口角上げ 笑い",
         {"ウィンク２": ("eyeBlink_L",), "ｳｨﾝｸ２右": ("eyeBlink_R",), "びっくり": both("eyeWide"),
          "下": both("browDown"), "怒り": both("browSqueeze"), "あ": ("jawOpen",), "い": both("mouthStretch"),
          "う": both("mouthPucker"), "左口角上げ": ("mouthSmile_L",), "右口角上げ": ("mouthSmile_R",)}),
        ("MMD, no winks", "まばたき 怒り", {"まばたき": both("eyeBlink"), "怒り": both("browDown")}),
        ("VRoid", "Fcl_ALL_Joy Fcl_BRW_Angry Fcl_EYE_Close Fcl_EYE_Close_L Fcl_EYE_Close_R Fcl_EYE_Spread Fcl_MTH_A "
                  "Fcl_MTH_Fun Fcl_MTH_U",
         {"Fcl_BRW_Angry": both("browDown"), "Fcl_EYE_Close_L": ("eyeBlink_L",), "Fcl_EYE_Close_R": ("eyeBlink_R",),
          "Fcl_EYE_Spread": both("eyeWide"), "Fcl_MTH_A": ("jawOpen",), "Fcl_MTH_Fun": both("mouthSmile"),
          "Fcl_MTH_U": both("mouthPucker")}),
        ("older VRoid", "Face.M_F00_000_00_Fcl_EYE_Close", {"Face.M_F00_000_00_Fcl_EYE_Close": both("eyeBlink")}),
        ("VRChat", "vrc.blink vrc.v_aa vrc.v_ou vrc.v_sil vrc.lowerlid_left",
         {"vrc.blink": both("eyeBlink"), "vrc.v_aa": ("jawOpen",), "vrc.v_ou": both("mouthPucker")}),
        ("plain", "Left Blink|Eye_R_Blink|Blink|Smile|Happy|EyebrowUp_L|EyebrowUp_R|blendShape1.jawOpen|Eyes.Open|O",
         {"Left Blink": ("eyeBlink_L",), "Eye_R_Blink": ("eyeBlink_R",), "Smile": both("mouthSmile"),
          "EyebrowUp_L": ("browUp_L",), "EyebrowUp_R": ("browUp_R",), "blendShape1.jawOpen": ("jawOpen",)}),
        ("one wink", "Blink_L Blink", {"Blink": both("eyeBlink")}),
    ):
        got = shape_keys.choose(names.split("|") if "|" in names else names.split())
        check(got == want, f"{style} shape keys: {got}")


def test_links():
    """On a rig: left and right as the mesh moves, keyframed keys left alone, and what each button does."""
    from rigsmith import rig, shape_keys
    rigsmith.register()
    try:
        ob = make_armature("Keys", rigs.xps_game_rip()[0])
        me = bpy.data.meshes.new("Keyed Face")
        me.from_pydata([(0.03, -0.1, 1.6), (-0.03, -0.1, 1.6), (0, -0.1, 1.5)], [], [(0, 1, 2)])
        mob = bpy.data.objects.new("Keyed Face", me)
        bpy.context.scene.collection.objects.link(mob)
        mob.modifiers.new("Armature", 'ARMATURE').object = ob
        # Which of the three points each key lowers. Blink_L and Blink_R are named the wrong way round.
        for name, points in (("Basis", ()), ("Blink", (0, 1)), ("Blink_L", (1,)), ("Blink_R", (0,)), ("Smile", (2,)),
                             ("Sad", (2,)), ("Fancy", (2,)), ("Flat", (2,))):
            key = mob.shape_key_add(name=name, from_mix=False)
            for i in points:
                key.data[i].co.z -= 0.01
        keys = me.shape_keys.key_blocks
        for name, value in (("Sad", 1.0), ("Smile", 0.0)):  # animated, and a leftover that does nothing
            keys[name].value = value
            keys[name].keyframe_insert("value", frame=1)
        bpy.context.view_layer.objects.active = ob

        def links():
            return {k: c for _, k, c in rig.state_of(ob)["shape_links"]}

        def value(name):
            deps = bpy.context.evaluated_depsgraph_get()
            return round(me.shape_keys.evaluated_get(deps).key_blocks[name].value, 3)

        def knob(name, z):
            ob.pose.bones[f"RS_board_{name}"].location.z = z * rig.state_of(ob)["knobs"][f"RS_board_{name}"][1]
            rig.refresh(ob)

        bpy.ops.rigsmith.rig_character()
        first = {"Blink_L": "eyeBlink_R", "Blink_R": "eyeBlink_L", "Smile": "mouthSmile_L+mouthSmile_R"}
        check(links() == first, f"links after rigging: {links()}")
        knob("blink.L", -1)
        check((value("Blink"), value("Blink_L"), value("Blink_R")) == (0, 0, 1), "BLINK L should close the left eye only")
        knob("blink.L", 0)
        bpy.context.scene.frame_set(1)
        check(value("Sad") == 1, "an animated key should keep playing")
        check(shape_keys.link(ob, rig.state_of(ob)) == ["Sad"], "the animated key wasn't reported")

        # Link… takes over even animated keys, one side or both, and leaves the other links as they are.
        bpy.ops.rigsmith.link_shape_key(channel="mouthFrown_L+mouthFrown_R", mesh="Keyed Face", key="Sad")
        check(links() == {**first, "Sad": "mouthFrown_L+mouthFrown_R"}, f"links after Link…: {links()}")
        knob("corner.L", -1)
        knob("corner.R", -1)
        check(value("Sad") == 1, f"both corners down should give all of 'Sad': {value('Sad')}")

        # Update Rig keeps the links of an older Rigsmith, even if it would choose others now.
        state = rig.state_of(ob)
        shape_keys.unlink(ob, state)
        state["shape_links"] = [["Keyed Face", "Blink", "eyeBlink_L+eyeBlink_R"]]
        rig.save_state(ob, state)
        bpy.ops.rigsmith.update_rig()
        kept = {"Blink": "eyeBlink_L+eyeBlink_R", "Smile": first["Smile"], "Sad": "mouthFrown_L+mouthFrown_R"}
        check(links() == kept, f"links after Update Rig: {links()}")
        bpy.ops.rigsmith.reconnect_shape_keys()
        check(links() == {**first, "Sad": kept["Sad"]}, f"links after Reconnect: {links()}")

        bpy.ops.rigsmith.remove_rig()
        check(not len(me.shape_keys.animation_data.drivers), "Remove left shape key drivers")
        bpy.context.scene.frame_set(1)
        check(value("Sad") == 1, "the key's own keyframes should play again after Remove")
    finally:
        rigsmith.unregister()
