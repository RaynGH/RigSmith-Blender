"""What makes baking fast: skipping what a bake doesn't need. The result has to be the same as without."""
from contextlib import nullcontext

import bpy
import numpy as np

import body_scene
import physicssmith
import test_collision
import test_drops
from goo_scene import balls, slide, stick
from helpers import check, make_armature, move_bone
from physicssmith import collision, drops, dynamics, focus, goo


def _keys(ob):
    return {(fc.data_path, fc.array_index): np.array([k.co[1] for k in fc.keyframe_points])
            for fc in dynamics._fcurves(ob) if fc.group and fc.group.name == dynamics.KEY_GROUP}


def _apart(a, b):
    return max(np.abs(a[k] - b[k]).max() for k in a) if a.keys() == b.keys() else np.inf


def _scene_state():
    vl = bpy.context.view_layer
    return ([(o.name, o.select_get(), o.hide_viewport, o.hide_get()) for o in vl.objects], vl.objects.active,
            bpy.context.scene.frame_current)


def _tree_state():
    return sorted((t.name, len(t.nodes), sorted((x.from_node.name, x.from_socket.identifier, x.to_node.name,
                                                 x.to_socket.identifier) for x in t.links),
                   [(n.name, n.node_tree.name) for n in t.nodes if n.type == 'GROUP']) for t in bpy.data.node_groups)


def test_meshes_off():
    """The meshes rest while the hair is baked, unless the character's motion hangs on one. All is put back after."""
    physicssmith.register()
    real = dynamics.geometry_off
    try:
        # The character hangs on a vertex of a mesh, which another armature bends.
        ob = test_collision._character()
        scene, link = bpy.context.scene, bpy.context.scene.collection.objects.link
        driver = bpy.data.objects.new("Driver", ob.data.copy())
        link(driver)
        puller = body_scene.skin(driver)
        puller.hide_render = True
        bpy.context.view_layer.update()
        move_bone(driver, "root", (0, 0, 0), frame=1)
        move_bone(driver, "root", (0.3, 0.1, 0.2), frame=8)
        c = ob.pose.bones["root"].constraints.new('COPY_LOCATION')
        c.target, c.subtarget = puller, "head"
        extra = balls()
        extra[0].hide_viewport = True
        extra[1].hide_set(True)
        for o in bpy.context.selected_objects:
            o.select_set(False)
        puller.select_set(True)
        ob.select_set(True)
        bpy.context.view_layer.objects.active = puller
        scene.frame_set(4)
        before = _scene_state()
        skin = next(o for o in scene.objects if o.type == 'MESH' and o.find_armature() == ob)
        seen = []
        job = [(ob, ob.data.physicssmith.bake_settings())]
        dynamics.bake_many(job, 1, 30, lambda f: seen.append(skin.visible_get()))
        check(not any(seen) and len(seen) == 30, "the character's mesh wasn't hidden while baking")
        check(_scene_state() == before, "baking changed what's shown or selected")
        fast = _keys(ob)
        dynamics.geometry_off = lambda context: nullcontext()
        dynamics.bake_many(job, 1, 30)
        slow = _keys(ob)
        check(_apart(fast, slow) < 1e-6, f"hiding the meshes changed the bake by {_apart(fast, slow)}")
        check(max(np.abs(v).max() for (_, i), v in fast.items() if i) > 0.05, "the test's character doesn't swing")

        try:
            with focus.geometry_off(bpy.context):
                raise KeyError
        except KeyError:
            pass
        check(_scene_state() == before, "an error while baking left meshes hidden")
    finally:
        dynamics.geometry_off = real
        physicssmith.unregister()


def test_asked_together():
    """Asking for all the hair at once which bones touch the body gives the same bake as pushing one by one."""
    physicssmith.register()
    real, push = collision.Contacts.touching, collision.Contacts.push
    count = [0]

    def counted(self, *args):
        count[0] += 1
        return push(self, *args)
    collision.Contacts.push = counted
    try:
        for scale in (1.0, 0.01):
            ob = test_collision._character()
            ob.scale = (scale,) * 3
            for o in bpy.context.scene.objects:
                if o.type == 'MESH':
                    o.scale = ob.scale
            test_collision._nod(ob)
            bpy.context.view_layer.update()
            job = [(ob, ob.data.physicssmith.bake_settings())]
            asked, got = [], []
            for touching in (real, lambda self, bones: set(bones)):
                collision.Contacts.touching = touching
                count[0] = 0
                dynamics.bake_many(job, 1, 60)
                asked.append(count[0])
                got.append(_keys(ob))
            check(_apart(*got) == 0, f"asking together changed the bake by {_apart(*got)}, at scale {scale}")
            check(0 < asked[0] < 0.7 * asked[1], f"pushed {asked[0]} times instead of {asked[1]}, at scale {scale}")
    finally:
        collision.Contacts.touching, collision.Contacts.push = real, push
        physicssmith.unregister()


def _everything(ob, frames):
    out = []
    for f in frames:
        bpy.context.scene.frame_set(f)
        out.append(test_drops._verts(ob).copy())
    return out


def _same(a, b):
    return ([len(x) for x in a] == [len(x) for x in b]
            and max(np.abs(x - y).max() for x, y in zip(a, b) if len(x)) < 1e-5)


def _slow_bake(ob):
    """Blender's own bake, with everything drawn and shown."""
    goo.clear_bake(ob)
    drops.refresh(bpy.context, goo.is_goo)
    with bpy.context.temp_override(object=ob, active_object=ob, selected_objects=[ob], selected_editable_objects=[ob]):
        bpy.ops.object.simulation_nodes_cache_bake(selected=True)


def test_goo_not_drawn():
    """The goo's bake skips the drawing and unused meshes: same goo after, with and without drops. Other goo and the
    node groups are left as they were."""
    physicssmith.register()
    try:
        frames = (4, 15, 28, 40)
        scene, a, b, ob, _ = test_drops._dripping(40)
        test_drops._floor()
        md = goo.modifier(ob)
        for o in (a, b):
            o.select_set(True)
        c, d = balls()
        c.location.y = d.location.y = 4
        slide(d, ((1, 0.5), (15, 0.9)))
        scene.frame_set(1)
        other = stick(c, d, count=6)
        for drip in (1.0, 0.0):
            goo.set_input(md, "Drips", drip)
            ob.update_tag()
            _slow_bake(ob)
            want = _everything(ob, frames)
            _slow_bake(other)
            others = _everything(other, frames)
            shown, trees = _scene_state(), _tree_state()
            goo.bake(bpy.context, [ob])
            scene.frame_set(shown[2])
            check(_scene_state() == shown, "baking goo changed what's shown or selected")
            check(_tree_state() == trees, "baking goo changed its node groups")
            check(_same(want, _everything(ob, frames)), f"the goo bakes differently, drips {drip}")
            check(_same(others, _everything(other, frames)), "baking one goo spoiled another's bake")

        # A file from 0.5 has slower groups for asking the meshes: baking replaces them.
        lists = [bpy.data.node_groups[f"{drops.WORLD}: {question}"] for question in drops._ASK]
        for t in lists:
            for n in t.nodes:
                if n.type == 'GROUP':
                    old = n.node_tree.name.removesuffix(" v2")
                    if old not in bpy.data.node_groups:
                        n.node_tree.copy().name = old
                    n.node_tree = bpy.data.node_groups[old]
        goo.bake(bpy.context, [ob])
        used = {n.node_tree.name for t in lists for n in t.nodes if n.type == 'GROUP'}
        check(used == {f"PS Goo {question} v2" for question in drops._ASK}, f"still asks with {used}")

        # Drips that are 0 now but keyframed to start later still land.
        key = f'["{goo.input_id(md, "Drips")}"]'
        for f, value in ((1, 0.0), (6, 1.0)):
            goo.set_input(md, "Drips", value)
            md.keyframe_insert(key, frame=f)
        scene.frame_set(1)
        check(not goo._inputs(ob, "Drips", "Splash") and goo._drops(ob), "keyframed drips weren't noticed")
        goo.bake(bpy.context, [ob])
        scene.frame_set(40)
        loose = test_drops._loose(ob)
        check(loose is not None and (loose["on"] >= 0).sum() > 0, "keyframed drips don't land")
    finally:
        physicssmith.unregister()


def test_test_bake():
    """Test Bake does the Preview Range only, moves like the full bake there, and says that it's only a test."""
    physicssmith.register()
    try:
        ob = make_armature("A", body_scene.bones())
        body_scene.skin(ob)
        bpy.ops.physicssmith.detect()
        bpy.ops.physicssmith.build()
        bpy.ops.object.mode_set(mode='OBJECT')
        scene = bpy.context.scene
        scene.frame_start, scene.frame_end = 1, 90
        for f in range(1, 91, 6):  # runs, so everything bounces all the time
            move_bone(ob, "root", (0, 0, 0.05 * (f // 6 % 2)), frame=f)
        a, b = balls()
        a.location.y = b.location.y = 3
        slide(b, ((1, 0.5), (50, 0.5), (60, 0.9)))
        scene.frame_set(1)
        ball = stick(a, b, count=8)
        goo.set_input(goo.modifier(ball), "Snap Distance", 50.0)
        check(not bpy.ops.physicssmith.bake_test.poll(), "Test Bake is on without a Preview Range")

        bpy.ops.physicssmith.bake_all()
        full, whole = _keys(ob), _everything(ball, (45, 58, 65))
        scene.use_preview_range = True
        scene.frame_preview_start, scene.frame_preview_end = 45, 65
        scene.use_custom_simulation_range = True
        scene.simulation_frame_start, scene.simulation_frame_end = 7, 9
        scene.frame_set(33)
        check(bpy.ops.physicssmith.bake_test() == {'FINISHED'}, "the test bake failed")
        check((scene.frame_current, scene.use_custom_simulation_range, scene.simulation_frame_start,
               scene.simulation_frame_end) == (33, True, 7, 9), "the test bake changed the scene's settings")
        fc = next(fc for fc in dynamics._fcurves(ob) if fc.group and fc.group.name == dynamics.KEY_GROUP)
        check(tuple(fc.range()) == (21, 65), f"the test covers {tuple(fc.range())}, not 45-65 after a second's run-up")
        breast = {d for g, d, _ in dynamics._items(ob) if g == "breast"}

        def off(first, bones):
            return max(np.abs(full[k][44:65] - v[45 - first:66 - first]).max() for k, v in _keys(ob).items()
                       if (k[0].split('"')[1] in breast) == bones)
        check(off(21, False) < 0.005 and off(21, True) < 0.03,  # they bounce for longer
              f"in a test the hair is {off(21, False)} off, the breasts {off(21, True)}")
        part = _everything(ball, (45, 58, 65))
        far = max(np.abs(x - y).max() if len(x) == len(y) else 9 for x, y in zip(whole, part))
        check(far < 0.01, f"the goo moves differently in a test, by {far}")
        goo.set_input(goo.modifier(ball), "Sag", 3.0)  # only shows if the goo isn't baked
        ball.update_tag()
        check(_same(part, _everything(ball, (45, 58, 65))), "the test didn't bake the goo")
        check([tuple(o[focus.TEST]) for o in (ob, ball)] == [(45, 65)] * 2, "it isn't marked as a test")
        dynamics.bake_many([(ob, ob.data.physicssmith.bake_settings())], 45, 65)
        check(off(45, True) > 0.1, "this animation doesn't show whether the run-up works")

        bpy.ops.physicssmith.bake_all()
        fc = next(fc for fc in dynamics._fcurves(ob) if fc.group and fc.group.name == dynamics.KEY_GROUP)
        check(tuple(fc.range()) == (1, 90), "Bake Everything only did the Preview Range")
        check(focus.TEST not in ob and focus.TEST not in ball, "still marked as a test after Bake Everything")
        for o in (ob, ball):
            focus.mark(o, (1, 2))
        dynamics.clear(ob)
        goo.clear_bake(ball)
        check(focus.TEST not in ob and focus.TEST not in ball, "still marked as a test after clearing")

        # Near the start there is less to run up from; past the scene's range it just starts there.
        for start, first in ((10, 1), (1, 1), (-20, -20), (80, 56)):
            got = focus.with_run_up(scene, start)
            check(got == first, f"a test from {start} starts at {got}, not {first}")
    finally:
        physicssmith.unregister()
