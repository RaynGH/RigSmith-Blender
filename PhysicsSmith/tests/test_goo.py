"""Goo strands: they stay stuck to deforming meshes, stretch, snap, shrink back, stay stable, and bake."""
import bpy
import numpy as np
from mathutils import Matrix, Vector

import physicssmith
from goo_scene import balls, slide, stick
from helpers import check
from physicssmith import goo


def _fresh(end=60):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.frame_end = end
    return bpy.context.scene


def _verts(ob):
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def _points(ob, name):
    """An attribute of the drawn tubes, for telling the simulated state apart."""
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    out = np.empty(len(me.vertices), np.float32)
    me.attributes[name].data.foreach_get("value", out)
    return out


def _set(ob, name, value):
    goo.set_input(goo.modifier(ob), name, value)
    ob.update_tag()


def _play(scene, last, first=1):
    for f in range(first, last + 1):
        scene.frame_set(f)


def test_sticks():
    """On a bending, subdivided mesh the strands keep hold of the same spot of skin."""
    physicssmith.register()
    try:
        scene = _fresh(20)
        a, b = balls()
        arm = bpy.data.objects.new("Arm", bpy.data.armatures.new("Arm"))
        scene.collection.objects.link(arm)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode='EDIT')
        eb = arm.data.edit_bones.new("Bone")
        eb.head, eb.tail = (0.5, 0, 0), (0.5, 0, 1)
        bpy.ops.object.mode_set(mode='OBJECT')
        b.vertex_groups.new(name="Bone").add(list(range(len(b.data.vertices))), 1.0, 'REPLACE')
        b.modifiers.new("Arm", 'ARMATURE').object = arm
        sub = b.modifiers.new("Sub", 'SUBSURF')
        sub.levels = 1
        pb = arm.pose.bones["Bone"]
        pb.keyframe_insert("location", frame=1)
        pb.location = (0.2, 0, 0)
        pb.keyframe_insert("location", frame=15)
        scene.frame_set(1)
        ob = stick(a, b)
        check(goo.modifier(ob) is not None and len(ob.data.vertices) == 48, f"24 strands wanted: {ob.name}")
        check(not [w.message for w in goo.modifier(ob).node_warnings], "the node group has warnings")
        _set(ob, "Sticky Ends", 0.0)
        for f in (1, 15):
            _play(scene, f)
            dg = bpy.context.evaluated_depsgraph_get()
            for name, o in (("still", a), ("bending", b)):
                ev = o.evaluated_get(dg)
                inv = ev.matrix_world.inverted()
                sides = 8
                co = _verts(ob).reshape(48, -1, sides, 3)[:, 0].mean(axis=1)  # centre of each half's first ring
                half = co[(0 if o is a else 1)::2]
                far = max((ev.closest_point_on_mesh(inv @ Vector(p))[1] - inv @ Vector(p)).length for p in half)
                thick = goo.modifier(ob)[goo.input_id(goo.modifier(ob), "Thickness")]
                check(far < thick, f"frame {f}: strand left the {name} surface by {far:.4f} (thickness {thick:.4f})")
        sub.levels = 3  # more subdivision must not move them
        before = _verts(ob).copy()
        scene.frame_set(15)
        moved = np.abs(_verts(ob) - before).max()
        check(moved < 0.02, f"changing the subdivision level moved the strands by {moved:.3f}")
    finally:
        physicssmith.unregister()


def test_life():
    """Nothing before the stick frame; whole while close; snapped when far; then back to small drops."""
    physicssmith.register()
    try:
        scene = _fresh()
        a, b = balls()
        slide(b, ((1, 0.5), (10, 0.5), (20, 0.8), (35, 4.0)))
        scene.frame_set(8)
        ob = stick(a, b)
        _play(scene, 7)
        check(len(_verts(ob)) == 0, "strands visible before the stick frame")
        _play(scene, 20, 8)
        check(len(_verts(ob)) == 24 * 2 * 10 * 8, f"{len(_verts(ob))} vertices, want 3840")
        check(_points(ob, "broken").max() == 0, "strands snapped too early")
        co = _verts(ob).reshape(24, 2, 10, 8, 3).mean(axis=3)
        gap = np.linalg.norm(co[:, 0, -1] - co[:, 1, -1], axis=1).max()
        check(gap < 1e-4, f"the two halves of a whole strand don't meet ({gap:.5f})")
        _play(scene, 60, 21)
        check(_points(ob, "broken").min() == 1, "strands never snapped")
        co = _verts(ob).reshape(24, 2, 10, 8, 3).mean(axis=3)
        long = np.linalg.norm(co[:, :, -1] - co[:, :, 0], axis=2).max()
        check(long < 0.25, f"snapped strands didn't shrink back ({long:.2f} long)")
        _set(ob, "Amount", 0.5)
        _play(scene, 20)
        check(len(_verts(ob)) == 12 * 2 * 10 * 8, "Amount 0.5 should show half the strands")
    finally:
        physicssmith.unregister()


def test_stable():
    """The tightest, bounciest settings on a violent shake neither explode nor give broken numbers."""
    physicssmith.register()
    try:
        scene = _fresh(50)
        scene.render.fps = 12
        a, b = balls()
        slide(b, [(1, 0.5)] + [(f, 0.55 + 0.5 * (f % 2)) for f in range(4, 50)])
        scene.frame_set(1)
        ob = stick(a, b)
        for name, v in (("Firmness", 12.0), ("Damping", 0.0), ("Snap Distance", 50.0), ("Sag", 3.0)):
            _set(ob, name, v)
        worst = 0.0
        for f in range(1, 51):
            scene.frame_set(f)
            co = _verts(ob)
            check(np.isfinite(co).all(), f"broken numbers on frame {f}")
            worst = max(worst, np.abs(co).max())
        check(worst < 4, f"strands flew off ({worst:.1f} m)")
    finally:
        physicssmith.unregister()


def test_patches():
    """Two patches on one mesh, through Edit Mode; and clear errors when there's nothing to stick to."""
    physicssmith.register()
    try:
        _fresh()
        a, b = balls(0.3)
        bpy.ops.object.select_all(action='DESELECT')
        b.select_set(True)
        a.select_set(True)
        bpy.context.view_layer.objects.active = a
        bpy.ops.object.join()
        inner = [p for p in a.data.polygons if abs((a.matrix_world @ p.center).x - 0.15) < 0.25]
        for seq in (a.data.vertices, a.data.edges, a.data.polygons):
            seq.foreach_set("select", [False] * len(seq))
        for p in inner:
            p.select = True
        bpy.ops.object.mode_set(mode='EDIT')
        check(bpy.ops.physicssmith.goo_add(count=10) == {'FINISHED'}, "two patches refused")
        ob = bpy.context.active_object
        co = _verts(ob).reshape(10, 2, -1, 3)
        check(goo.TAG in ob and co[:, 0].mean(axis=1)[:, 0].max() < 0.2 < co[:, 1, -80:].max(),
              "strands don't run from one patch to the other")

        _fresh()
        a, b = balls(3.0)
        try:
            bpy.context.view_layer.objects.active = a
            a.select_set(True)
            b.select_set(True)
            r = bpy.ops.physicssmith.goo_add(reach=0.1)
        except RuntimeError as e:
            r = str(e)
        check("too far apart" in str(r), f"far apart surfaces should be refused: {r}")
        check(not [o for o in bpy.data.objects if goo.TAG in o], "a refused goo left an object behind")
    finally:
        physicssmith.unregister()


def test_bake():
    """Baked, the strands show the same thing when jumping straight to a frame, and Clear undoes it."""
    physicssmith.register()
    try:
        scene = _fresh(25)
        a, b = balls()
        slide(b, ((1, 0.5), (12, 1.0), (20, 0.7)))
        scene.frame_set(1)
        ob = stick(a, b)
        _play(scene, 22)
        live = _verts(ob).copy()
        check(bpy.ops.physicssmith.goo_bake() == {'FINISHED'}, "bake failed")
        scene.frame_set(1)
        scene.frame_set(22)
        baked = _verts(ob)
        check(len(baked) == len(live) and np.abs(baked - live).max() < 1e-4, "the bake doesn't match live playback")
        check(bpy.ops.physicssmith.goo_clear() == {'FINISHED'}, "clear failed")
        groups = set(bpy.data.node_groups.keys())
        two = stick(a, b, count=5)
        check(set(bpy.data.node_groups.keys()) == groups and two is not ob, "goo objects should share their node groups")
    finally:
        physicssmith.unregister()


def test_paint():
    """Redder weight paint gets more strands, on either surface; the faintest leftovers get none."""
    physicssmith.register()
    try:
        for painted in (0, 1):
            _fresh()
            obs = []
            for z in (0.0, 0.05):
                bpy.ops.mesh.primitive_grid_add(size=2, x_subdivisions=40, y_subdivisions=40, location=(0, 0, z))
                obs.append(bpy.context.object)
            ob = obs[painted]
            vg = ob.vertex_groups.new(name="Goo")
            for v in ob.data.vertices:  # none, faint, red, from left to right
                vg.add([v.index], 0.02 if v.co.x < -0.5 else 0.25 if v.co.x < 0.25 else 1.0, 'REPLACE')
            ob.physicssmith_parts.part = "Goo"
            new = stick(*obs, count=100)
            x = _ends(new)[painted]
            check(len(x) == 100, f"{len(x)} strands, want 100")
            check(x.min() > -0.56, f"strands on unpainted skin ({x.min():.2f})")
            weak, red = (x < 0.2).sum() / 0.7, (x > 0.25).sum() / 0.75  # per metre
            check(2.5 < red / max(weak, 1) < 7, f"4x the paint gave {red / max(weak, 1):.1f}x the strands")

        # A faint fringe that is nearer than the red part must not take all the goo, whichever surface comes first.
        # Several tries, because Blender makes a sphere's faces in a different order each time.
        for k in range(6):
            _fresh()
            a, b = balls()
            vg = b.vertex_groups.new(name="Goo")
            for v in b.data.vertices:
                vg.add([v.index], 0.1 if v.co.x < -0.45 else 1.0, 'REPLACE')
            b.physicssmith_parts.part = "Goo"
            x = _ends(stick(b, a, count=60) if k % 2 else stick(a, b, count=60))[0 if k % 2 else 1]
            past = (x > 0.05).mean()  # about 0.9
            check(past > 0.7, f"the faint tip took the goo ({past:.0%} past it)")

        # Neighbours on one mesh whose weights fade into each other are still two parts.
        scene, body = _hand_scene()
        palm = [v.index for v in body.data.vertices if v.co.x > 1.0]
        body.vertex_groups["head"].add(palm, 0.2, 'REPLACE')
        body.physicssmith_parts.part, body.physicssmith_parts.part_2 = "head", "hand"
        check(bpy.ops.physicssmith.goo_add(count=12) == {'FINISHED'}, "fading neighbours refused")
        a, b = _ends(bpy.context.active_object)
        check(a.max() < 0.51 < b.min(), f"parts mixed up: {a.max():.2f}, {b.min():.2f}")
    finally:
        physicssmith.unregister()


def _low(ob):
    return float(_verts(ob)[:, 2].min())


def _sagging():
    """Two balls pulled apart by frame 15 and held there, with slack strands that never snap."""
    scene = _fresh(30)
    a, b = balls()
    slide(b, ((1, 0.5), (15, 0.9)))
    scene.frame_set(1)
    ob = stick(a, b)
    _set(ob, "Snap Distance", 50.0)
    return scene, ob


def test_restart():
    """A setting changed halfway holds from the first frame after Restart, and a new bake replaces the old one."""
    physicssmith.register()
    try:
        scene, ob = _sagging()
        _play(scene, 30)
        scene.frame_set(20)
        soft = _low(ob)
        _set(ob, "Sag", 3.0)
        scene.frame_set(15)
        scene.frame_set(20)
        check(abs(_low(ob) - soft) < 1e-4, "played frames no longer keep the old motion: Restart and its note can go")
        check(bpy.ops.physicssmith.goo_restart() == {'FINISHED'} and scene.frame_current == 1, "restart failed")
        _play(scene, 20)
        heavy = _low(ob)
        check(heavy < soft - 0.02, f"restart kept the old sag ({soft:.3f}, {heavy:.3f})")
        check(goo.modifier(ob)[goo.input_id(goo.modifier(ob), "Sag")] == 3.0, "restart changed a setting")

        def baked():
            scene.frame_set(1)
            scene.frame_set(20)
            return _low(ob)
        bpy.ops.physicssmith.goo_bake()
        _set(ob, "Sag", 1.0)
        check(abs(baked() - heavy) < 1e-3, "a bake should hold its motion when a setting changes")
        bpy.ops.physicssmith.goo_bake()
        check(abs(baked() - soft) < 1e-3, "baking again didn't replace the old motion")
        _set(ob, "Sag", 3.0)
        bpy.ops.physicssmith.goo_restart()
        _play(scene, 20)
        check(abs(_low(ob) - heavy) < 1e-3, "restart left the bake in place")
    finally:
        physicssmith.unregister()


def test_reset():
    """Reset brings back the settings, tint and size it was made with, and drops only the goo's own keyframes."""
    physicssmith.register()
    try:
        for stored in (True, False):  # False: goo made before the original settings were remembered
            scene, ob = _sagging()
            md = goo.modifier(ob)
            home = dict(ob[goo.HOME])
            tint = md[goo.input_id(md, "Material")].node_tree
            if not stored:
                del ob[goo.HOME]
            for name, value in (("Sag", 3.0), ("Detail", 4), ("Stick Frame", 7), ("Thickness", 0.5)):
                _set(ob, name, value)
            md.keyframe_insert(f'["{goo.input_id(md, "Amount")}"]', frame=3)
            ob.keyframe_insert("hide_render", frame=3)
            tint.nodes["Tint"].outputs[0].default_value = (1, 0, 0, 1)
            tint.nodes["Tint"].outputs[0].keyframe_insert("default_value", frame=3)
            where = np.array([v.co for v in ob.data.vertices])
            check(bpy.ops.physicssmith.goo_reset() == {'FINISHED'}, "reset failed")
            got = {n: md[goo.input_id(md, n)] for n in ("Sag", "Detail", "Stick Frame", *goo.SIZES)}
            check(got["Sag"] == 1.0 and got["Detail"] == 10, f"settings not reset: {got}")
            check(got["Stick Frame"] == (1 if stored else 7), f"stick frame: {got}")
            for n in goo.SIZES:
                off = got[n] / home[n]
                check(0.999 < off < 1.001 if stored else 0.6 < off < 1.6, f"{n} came back {off:.2f}x the original")
            keyed = [f.data_path for f in goo._fcurves(ob) or []]
            check(keyed == ["hide_render"], f"keyframes left: {keyed}")
            check(not list(goo._fcurves(tint) or []), "the tint kept its keyframes")
            check(tint.nodes["Tint"].outputs[0].default_value[2] > 0.9, "tint not reset")
            check(np.array_equal(where, [v.co for v in ob.data.vertices]), "reset moved the strands")
            _play(scene, 20)
            check(len(_verts(ob)) > 0, "no strands after reset")
    finally:
        physicssmith.unregister()


def _contrast(scene, ob):
    """How much the goo changes the picture where it covers it, on a background."""
    import os
    import tempfile
    path = os.path.join(tempfile.gettempdir(), f"ps_goo_test_{os.getpid()}.png")
    shots = []
    for hidden in (True, False):
        ob.hide_render = hidden
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(path)
        shots.append(np.array(im.pixels[:]).reshape(-1, 4)[:, :3])
        bpy.data.images.remove(im)
    os.remove(path)
    diff = np.abs(shots[0] - shots[1]).max(axis=1)
    return float(np.sort(diff)[-400:].mean())


def test_visible():
    """The goo reads on a dark background and on one of its own color; older goo gets there with one button."""
    physicssmith.register()
    try:
        scene = _fresh(20)
        a, b = balls()
        slide(b, ((1, 0.5), (12, 0.8)))
        scene.frame_set(1)
        ob = stick(a, b)
        _play(scene, 12)
        a.hide_render = b.hide_render = True
        scene.render.engine = 'BLENDER_EEVEE_NEXT' if bpy.app.version < (5, 0) else 'BLENDER_EEVEE'
        scene.eevee.taa_render_samples = 4
        scene.render.resolution_x, scene.render.resolution_y = 160, 120
        scene.view_settings.view_transform = 'Standard'
        bpy.ops.object.camera_add(location=(0.15, -2, 0.5), rotation=(np.pi / 2, 0, 0))
        scene.camera = bpy.context.object
        scene.camera.data.lens = 90
        bpy.ops.object.light_add(type='SUN', rotation=(0.7, 0.3, 0.4))
        bpy.context.object.data.energy = 3
        world = scene.world = bpy.data.worlds.new("World")
        world.use_nodes = True
        back = world.node_tree.nodes["Background"].inputs[0]
        nodes = goo.look(goo.modifier(ob))[1]
        for name, color in (("dark", (0.01, 0.01, 0.01, 1)), ("same", (*goo.COLOR, 1))):
            back.default_value = color
            seen = []
            for amount in (0.0, 0.25, goo.CLOUD, 0.75, 1.0):
                goo.knob(nodes, "Cloud").default_value = amount
                seen.append(_contrast(scene, ob))
            bare, now = seen[0], seen[2]
            check(now > (3 * bare if name == "dark" else 0.12),
                  f"{name} background: contrast {now:.2f} (tint only {bare:.2f})")
            if name == "dark":
                print("  visibility 0 to 1:", " ".join(f"{v:.2f}" for v in seen))
                steps = np.diff(seen)
                check(min(steps) > 0.02 and max(steps) < 0.6 * (seen[-1] - bare), f"visibility isn't gradual: {seen}")

        # Goo with the old material: same named nodes, no Cloud.
        mat = goo.look(goo.modifier(ob))[0]
        nodes.remove(nodes["Cloud"])
        nodes["Tint"].outputs[0].default_value = (1, 0, 0, 1)
        goo.knob(nodes, "Depth").default_value = 0.6
        bpy.context.view_layer.objects.active = ob
        check(bpy.ops.physicssmith.goo_look() == {'FINISHED'}, "updating the look failed")
        same, nodes = goo.look(goo.modifier(ob))
        check(same == mat and "Cloud" in nodes, "the look wasn't updated in place")
        check(tuple(nodes["Tint"].outputs[0].default_value) == (1, 0, 0, 1)
              and abs(goo.knob(nodes, "Depth").default_value - 0.6) < 1e-6, "updating the look lost the tint")
        nodes.remove(nodes["Cloud"])
        bpy.ops.physicssmith.goo_reset()
        nodes = goo.look(goo.modifier(ob))[1]
        check("Cloud" in nodes and nodes["Tint"].outputs[0].default_value[2] > 0.9, "reset didn't update the look")
    finally:
        physicssmith.unregister()


def old_sliders(tree, **values):
    """Put back the Value nodes that goo had for these settings up to 0.3.0."""
    for name, v in values.items():
        new, old = tree.nodes[name], tree.nodes.new('ShaderNodeValue')
        old.outputs[0].default_value = v
        for link in list(new.outputs[0].links):
            tree.links.new(old.outputs[0], link.to_socket)
        tree.nodes.remove(new)
        old.name = name


def test_sliders():
    """Visibility and Tint Strength drag from 0 to 1, also on goo from when they had no useful range."""
    physicssmith.register()
    try:
        def ends(name):
            p = goo.knob(nodes, name).bl_rna.properties["default_value"]
            return p.soft_min, p.soft_max

        def played():
            """Visibility on two frames, as the animation plays."""
            got = []
            for f in (1, 10):
                scene.frame_set(f)
                got.append(round(goo.knob(nodes, "Cloud").default_value, 3))
            return got

        for button in ("goo_look", "goo_reset"):
            scene = _fresh(20)
            ob = stick(*balls())
            bpy.context.view_layer.objects.active = ob
            mat, nodes = goo.look(goo.modifier(ob))
            check(goo.dated(nodes) is None and ends("Cloud") == ends("Depth") == (0, 1), "slider without a 0-1 range")

            old_sliders(mat.node_tree, Cloud=3000.0, Depth=0.6)
            check(goo.dated(nodes) == 'SLIDERS' and ends("Cloud") != (0, 1), "the test's old goo isn't old")
            nodes["Tint"].outputs[0].default_value = (1, 0, 0, 1)
            for frame, v in ((1, 0.2), (10, 500.0)):
                nodes["Cloud"].outputs[0].default_value = v
                nodes["Cloud"].outputs[0].keyframe_insert("default_value", frame=frame)
            check(played() == [0.2, 500.0], "the test's old goo isn't animated")
            links, count = len(mat.node_tree.links), len(nodes)
            check(getattr(bpy.ops.physicssmith, button)() == {'FINISHED'}, f"{button} failed")
            check(goo.dated(nodes) is None and ends("Cloud") == ends("Depth") == (0, 1), f"{button} left the old sliders")
            check((links, count) == (len(mat.node_tree.links), len(nodes)), f"{button} changed the material")
            depth, green = goo.knob(nodes, "Depth").default_value, nodes["Tint"].outputs[0].default_value[1]
            now = played()
            if button == "goo_look":
                check(now == [0.2, 1.0], f"fixing the slider lost its keyframes: {now}")
                check(abs(depth - 0.6) < 1e-6 and green == 0, "fixing the sliders lost a setting")
            else:
                check(now == [goo.CLOUD, goo.CLOUD] and depth == 1, f"reset kept old settings: {now}, {depth}")
    finally:
        physicssmith.unregister()


def _hand_scene():
    """One mesh made of three balls in a row (head, palm, finger), with a hand bone and its finger."""
    scene = _fresh(20)
    arm = bpy.data.objects.new("Arm", bpy.data.armatures.new("Arm"))
    scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    hand = arm.data.edit_bones.new("hand")
    hand.head, hand.tail = (1.6, 0, 0.5), (1.1, 0, 0.5)
    finger = arm.data.edit_bones.new("finger")
    finger.head, finger.tail, finger.parent = (1.1, 0, 0.5), (0.6, 0, 0.5), hand
    bpy.ops.object.mode_set(mode='OBJECT')
    obs = []
    for name, x, r in (("head", 0.0, 0.5), ("finger", 0.75, 0.2), ("hand", 1.3, 0.3)):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=(x, 0, 0.5), segments=24, ring_count=12)
        o = bpy.context.object
        o.vertex_groups.new(name=name).add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
        obs.append(o)
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.join()
    body = bpy.context.object
    body.modifiers.new("Arm", 'ARMATURE').object = arm
    return scene, body


def _ends(ob):
    """x of where each strand sticks, on both surfaces, from the stored points."""
    co = np.array([v.co for v in ob.data.vertices])
    return co[0::2, 0], co[1::2, 0]


def test_parts():
    """Strands stick only to the picked vertex groups; a hand brings its fingers along unless told not to."""
    physicssmith.register()
    try:
        scene, body = _hand_scene()
        pick = body.physicssmith_parts
        check(not bpy.ops.physicssmith.goo_add.poll(), "one mesh without two parts should be refused")
        pick.part, pick.part_2 = "head", "hand"
        check(bpy.ops.physicssmith.goo_add(count=12) == {'FINISHED'}, "two parts of one mesh refused")
        a, b = _ends(bpy.context.active_object)
        check(a.max() < 0.51 and 0.54 < b.min() and b.max() < 0.96,
              f"head to hand should reach the finger: {a.max():.2f}, {b.min():.2f}..{b.max():.2f}")

        def again(**kw):
            for o in bpy.context.selected_objects:
                o.select_set(False)
            body.select_set(True)
            bpy.context.view_layer.objects.active = body
            return bpy.ops.physicssmith.goo_add(count=12, **kw)
        pick.children = False
        again()
        _, b = _ends(bpy.context.active_object)
        check(b.min() > 0.99, f"without child bones it should stick to the palm only ({b.min():.2f})")

        pick.children, pick.part, pick.part_2 = True, "hand", "finger"
        try:
            r = again()
        except RuntimeError as e:
            r = str(e)
        check("overlap" in str(r), f"overlapping parts should be refused: {r}")

        # Two objects, a part on one of them, and a mesh whose modifier changes the vertex count.
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.3, location=(1.3, 0, 1.1), segments=24, ring_count=12)
        ball = bpy.context.object
        body.modifiers.new("Dec", 'TRIANGULATE')
        body.modifiers.new("Weld", 'WELD')
        pick.part = "head"
        body.select_set(True)
        bpy.context.view_layer.objects.active = body
        check(bpy.ops.physicssmith.goo_add(count=12) == {'FINISHED'}, "part + whole object refused")
        a, _ = _ends(bpy.context.active_object)
        check(a.max() < 0.51, f"the ball touches the hand, but only the head was picked ({a.max():.2f})")
    finally:
        physicssmith.unregister()
