"""Bake Everything: all characters and goo in the scene, hidden ones too; and the bake stays fast."""
import bpy
import numpy as np

import physicssmith
import rigs
from goo_scene import balls, slide, stick
from helpers import check, make_armature, move_bone
from physicssmith import dynamics, goo


def _character():
    bones, _ = rigs.xps_game_rip()
    ob = make_armature("A", bones)
    bpy.ops.physicssmith.detect()
    bpy.ops.physicssmith.build()
    bpy.ops.object.mode_set(mode='OBJECT')
    move_bone(ob, "root ground", (0, 0, 0), frame=1)
    move_bone(ob, "root ground", (0.4, 0, 0), frame=8)
    return ob


def _swing(ob, frame):
    bpy.context.scene.frame_set(frame)
    return max(ob.pose.bones[d].rotation_quaternion.angle for _, d, _ in dynamics._items(ob))


def _low(ob, frame):
    """Lowest point of the goo when jumping straight to a frame."""
    bpy.context.scene.frame_set(1)
    bpy.context.scene.frame_set(frame)
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    return min((v.co.z for v in me.vertices), default=None)


def test_bake_all():
    physicssmith.register()
    try:
        one = _character()
        scene = bpy.context.scene
        scene.frame_end = 30
        two = one.copy()
        two.data = one.data.copy()
        two.name = "B"
        two.animation_data.action = one.animation_data.action.copy()
        scene.collection.objects.link(two)
        two.data.physicssmith.use_hair = False

        goos = []
        for k in range(4):
            a, b = balls()
            a.location.y = b.location.y = 3 + 2 * k
            slide(b, ((1, 0.5), (15, 0.9)))
            scene.frame_set(1)
            goos.append(stick(a, b, count=8))
            goo.set_input(goo.modifier(goos[-1]), "Snap Distance", 50.0)
        shown, eye, screen, unrendered = goos
        unrendered.hide_render = True
        eye.hide_set(True)
        screen.hide_viewport = True
        two.hide_viewport = True
        scene.frame_set(5)
        check(bpy.ops.physicssmith.bake_all() == {'FINISHED'}, "bake everything failed")
        check(scene.frame_current == 5, "bake everything changed the frame")
        check(eye.hide_get() and screen.hide_viewport and two.hide_viewport and not shown.hide_get(),
              "hidden objects weren't hidden again")
        two.hide_viewport = screen.hide_viewport = False
        eye.hide_set(False)
        check(_swing(one, 10) > 0.03 and _swing(two, 10) > 0.03, "a character wasn't baked")
        hair = {d for g, d, _ in dynamics._items(two) if g == "hair"}
        check(max(two.pose.bones[d].rotation_quaternion.angle for d in hair) < 1e-6, "a switched off group was baked")
        lows = [_low(ob, 28) for ob in (shown, eye, screen)]
        check(None not in lows and max(lows) - min(lows) < 1e-3, f"goo not baked the same: {lows}")

        def slack(ob):  # a setting that only shows if the goo is simulated again
            goo.set_input(goo.modifier(ob), "Sag", 3.0)
            ob.update_tag()
        for ob in (shown, unrendered):
            slack(ob)
        check(abs(_low(shown, 28) - lows[0]) < 1e-3, "the goo wasn't baked")
        bpy.ops.physicssmith.bake_all()
        check(_low(shown, 28) < lows[0] - 0.01, "baking everything again kept the goo's old motion")

        for ob in list(scene.objects):
            bpy.data.objects.remove(ob)
        check(not bpy.ops.physicssmith.bake_all.poll(), "nothing to bake, but the button is on")
    finally:
        physicssmith.unregister()


def test_shrunk_bones():
    """A strand scaled to zero (hidden hair) doesn't stop the bake, and swings again once it's back."""
    physicssmith.register()
    try:
        ob = _character()
        P, scene = ob.pose.bones, bpy.context.scene
        tail = [(d, c) for g, d, c in dynamics._items(ob) if g == "tail"]
        flat = next(c for g, _, c in dynamics._items(ob) if g == "hair")
        move_bone(ob, "root ground", (0.4, 0, 0), frame=40)  # still from 8 to 40, then moves again
        move_bone(ob, "root ground", (0, 0, 0), frame=46)
        for f, s in ((1, 1), (10, 1), (11, 0), (30, 0), (31, 1)):
            P[tail[0][1]].scale = (s, s, s)
            P[tail[0][1]].keyframe_insert("scale", frame=f)
        P[flat].scale = (0, 1, 1)
        P[flat].keyframe_insert("scale", frame=1)
        dynamics.bake_many([(ob, ob.data.physicssmith.bake_settings())], 1, 60)

        def swing(f):
            scene.frame_set(f)
            return max(P[d].rotation_quaternion.angle for d, _ in tail)
        check(swing(8) > 0.03 and swing(47) > 0.03, "the tail doesn't swing before or after it was shrunk")
        check(swing(20) < 1e-6 and swing(32) < 0.01, f"the tail isn't calm when shrunk or just back: {swing(20)}, {swing(32)}")
        bad = [fc.data_path for fc in dynamics._fcurves(ob)
               if not np.isfinite([k.co[1] for k in fc.keyframe_points]).all()]
        check(not bad, f"broken keys: {bad[:3]}")
    finally:
        physicssmith.unregister()


def test_bake_speed():
    """Each frame is evaluated once, however long the strands and however many the characters."""
    physicssmith.register()
    seen = []

    def count(*_):
        seen.append(1)
    try:
        ob = _character()
        bpy.app.handlers.depsgraph_update_post.append(count)
        bpy.app.handlers.frame_change_post.append(count)
        st = ob.data.physicssmith
        st.wind = 0.5
        dynamics.bake_many([(ob, st.bake_settings())], 1, 40)
        check(len(seen) <= 40 + 5, f"the scene was evaluated {len(seen)} times for 40 frames")
        fcs = [fc for fc in dynamics._fcurves(ob) if fc.group and fc.group.name == dynamics.KEY_GROUP]
        frames = np.array([k.co[0] for k in fcs[0].keyframe_points])
        swinging = len(dynamics._items(ob)) - 2  # the breast tips ride along
        check(len(fcs) == 4 * swinging and np.array_equal(frames, np.arange(1, 41)),
              f"{len(fcs)} curves for {swinging} bones, keys on {frames}")
    finally:
        for h in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.frame_change_post):
            if count in h:
                h.remove(count)
        physicssmith.unregister()
