"""Chains, controls, baked dynamics, wind, tail sway and breasts, on a plain armature (no other rig)."""
import math

import bpy
from mathutils import Quaternion, Vector

import physicssmith
import rigs
from helpers import check, make_armature, move_bone
from physicssmith import dynamics, rig
from physicssmith.core import BoneInfo, find_chains

WANT_HAIR = {"head hair 1", "hair base", "gdu hair front l1", "gdu hair front l2", "gdu hair front l3",
             "gdu hair back low1", "gdu hair back low2", "gdu hair side l"}


def _setup(name):
    bones, _ = rigs.xps_game_rip()
    ob = make_armature(name, bones)
    bpy.ops.physicssmith.detect()
    bpy.ops.physicssmith.build()
    return ob


def _turned_from_rest(ob, n):
    return (ob.pose.bones[n].tail - ob.data.bones[n].tail_local).length


def _turned(ob, n):
    return ob.pose.bones[n].matrix.to_quaternion().rotation_difference(
        ob.data.bones[n].matrix_local.to_quaternion()).angle


def test_detection():
    bones, _ = rigs.xps_game_rip()
    found = find_chains(bones)
    check(set(found.get("hair", [])) == WANT_HAIR, f"hair detection: {found.get('hair')}")
    check(found.get("tail") == ["tail 1", "tail 2", "tail 3", "tail 4"], f"tail detection: {found.get('tail')}")
    check(found.get("breast") == ["boob left 1", "boob right 1", "boob left 2", "boob right 2"]
          or set(found.get("breast", [])) == {"boob left 1", "boob right 1", "boob left 2", "boob right 2"},
          f"breast detection: {found.get('breast')}")
    body = {"head neck upper", "spine upper", "root hips", "arm left elbow", "leg left knee"}
    check(not body & {n for names in found.values() for n in names}, "a body bone was taken as a chain")

    def breasts(names):
        bs = [BoneInfo("chest", None, (0, 0, 1.3), (0, 0, 1.4))]
        bs += [BoneInfo(n, "chest", (0, -0.1, 1.35), (0, -0.15, 1.35)) for n in names]
        return set(find_chains(bs).get("breast", []))
    yes = ["boob left 1", "J_Sec_L_Bust1", "CC_Base_R_Breast", "lPectoral", "左胸", "右おっぱい", "Breast_R",
           "breasts.L"]
    no = ["Bust", "Chest_M", "上半身2", "胸", "subtitle_L", "L_Title", "DEF-spine.003"]
    got = breasts(yes + no)
    check(got == set(yes), f"breast names: missing {set(yes) - got}, wrong {got - set(yes)}")


def test_controls():
    physicssmith.register()
    try:
        ob = _setup("Ctrls")
        P, B = ob.pose.bones, ob.data.bones
        upd = bpy.context.view_layer.update
        state = rig.state_of(ob)
        dyn = {d: c for g, d, c in state["dynamics"]}
        check(len(dyn) == 7 + 4 + 4, f"dyn bones: {len(dyn)}")  # 7 hair (the hub gets none), 4 tail, 4 breast
        hub = next((c for c in (f"PS_hair_{i:03d}" for i in range(1, 20)) if c in P and "MCH" not in P[c].parent.name),
                   None)
        check(hub is not None and P[hub].parent.name == "unused bone",
              f"hair hub control should hang from the hair's own parent bone ({hub and P[hub].parent.name})")
        regions = sorted(b.name for b in B if b.name.startswith(("PS_hair_", "PS_tail_", "PS_breast_"))
                         and not b.name[-1].isdigit())
        check(regions == ["PS_breast_left", "PS_breast_right", "PS_hair_back", "PS_hair_front", "PS_hair_left",
                          "PS_tail_master"], f"region controls: {regions}")
        check(not ob.data.collections_all["PS Hair Detail"].is_visible, "per-bone hair controls should start hidden")
        check(ob.data.collections_all["PS Hair"].is_visible, "hair region controls should be visible")
        check(all(B[n].hide for n in WANT_HAIR), "original hair bones should be hidden")

        # Turning the head (here: the original bone, no other rig) carries all the hair.
        P["head neck upper"].rotation_mode = 'XYZ'
        P["head neck upper"].rotation_euler = (0.6, 0, 0)
        upd()
        for n in ("gdu hair front l3", "head hair 1"):
            check(abs(_turned(ob, n) - 0.6) < 1e-3, f"head turned {n} by {_turned(ob, n):.3f}, want 0.6")
        P["head neck upper"].rotation_euler = (0, 0, 0)
        upd()

        def moved(n):
            return (P[n].tail - B[n].tail_local).length
        for ctrl, should, shouldnt in (("PS_hair_front", "gdu hair front l3", "gdu hair back low2"),
                                       ("PS_hair_back", "gdu hair back low2", "gdu hair front l3"),
                                       ("PS_hair_left", "gdu hair side l", "gdu hair front l3"),
                                       ("PS_tail_master", "tail 4", "gdu hair side l"),
                                       ("PS_breast_left", "boob left 2", "boob right 2")):
            P[ctrl].rotation_mode = 'XYZ'
            P[ctrl].rotation_euler = (0.5, 0, 0)
            upd()
            check(moved(should) > 0.005, f"{ctrl} didn't move {should} ({moved(should):.4f})")
            check(moved(shouldnt) < 1e-5, f"{ctrl} moved {shouldnt}")
            if ctrl == "PS_hair_front":  # a 3-bone strand curls: every segment turns a little
                for seg in ("gdu hair front l1", "gdu hair front l2", "gdu hair front l3"):
                    check(_turned(ob, seg) > 0.1, f"front strand segment {seg} barely turned")
            P[ctrl].rotation_euler = (0, 0, 0)
            upd()
        check(B["PS_breast_left"].head_local.y < -0.17, "breast control should sit in front of the breast")

        # Remove puts everything back.
        bpy.ops.physicssmith.remove('EXEC_DEFAULT')
        check(not [b.name for b in B if b.name.startswith("PS_")], "remove left bones")
        check(not any(c.name.startswith("PS ") for pb in P for c in pb.constraints), "remove left constraints")
        check(not any(B[n].hide for n in WANT_HAIR), "remove left originals hidden")
        check(rig.STATE_KEY not in ob, "remove left state")
        check(not [c.name for c in ob.data.collections_all if c.name.startswith("PS ")], "remove left collections")
    finally:
        physicssmith.unregister()


def test_bake():
    physicssmith.register()
    try:
        ob = _setup("Bake")
        P = ob.pose.bones
        dyn = {d: c for g, d, c in rig.state_of(ob)["dynamics"]}
        # The animator's own key on a hair control must survive baking.
        strand = dyn[next(d for d in dyn if "hair" in d)]
        P[strand].rotation_mode = 'QUATERNION'
        P[strand].rotation_quaternion = Quaternion((0, 0, 1), 0.2)
        P[strand].keyframe_insert("rotation_quaternion", frame=1)

        # The body whips sideways over frames 1-8, then holds: hair and tail lag, overshoot, settle.
        scene = bpy.context.scene
        move_bone(ob, "root ground", (0, 0, 0), frame=1)
        move_bone(ob, "root ground", (0.4, 0, 0), frame=8)
        st = ob.data.physicssmith
        n = dynamics.bake(ob, 1, 60, st.stiffness, st.damping, st.gravity, ["hair", "tail"])
        check(n == 11, f"baked {n} of 11 hair+tail bones")

        def swing(f, d):
            scene.frame_set(f)
            return P[d].rotation_quaternion.angle
        tail_end = max(d for d in dyn if "tail" in d)
        a1, a10, a60 = swing(1, tail_end), swing(10, tail_end), swing(60, tail_end)
        print(f"  tail tip swing: frame1={math.degrees(a1):.2f}°, frame10={math.degrees(a10):.2f}°, "
              f"frame60={math.degrees(a60):.2f}°")
        check(a1 < 1e-3, f"dynamics not at rest on the first frame ({a1})")
        check(a10 > math.radians(2), f"tail doesn't lag behind the body ({math.degrees(a10):.2f}°)")
        check(a60 < math.radians(1), f"tail doesn't settle ({math.degrees(a60):.2f}° at 60)")
        scene.frame_set(1)
        check(abs(P[strand].rotation_quaternion.angle - 0.2) < 1e-4, "animator's hair key was lost")
        check(dynamics.has_bake(ob), "has_bake false after baking")
        breast_dyn = next(d for d in dyn if "breast" in d)
        check(swing(10, breast_dyn) < 1e-6, "a hair+tail bake moved the breasts")

        bpy.ops.physicssmith.bake()  # the button: every group, the panel's settings
        check(swing(10, breast_dyn) > 1e-3, "Bake button didn't simulate the breasts")
        dynamics.clear(ob)
        check(not dynamics.has_bake(ob), "clear left dynamics keys")
        scene.frame_set(1)
        check(abs(P[strand].rotation_quaternion.angle - 0.2) < 1e-4, "clear removed the animator's key")
    finally:
        physicssmith.unregister()


def test_idle_motion():
    """Still character: wind moves the hair, sway moves the tail, nothing moves without them."""
    physicssmith.register()
    try:
        ob = _setup("Idle")
        P, B = ob.pose.bones, ob.data.bones
        scene = bpy.context.scene
        fwd, left = Vector((0, -1, 0)), Vector((1, 0, 0))
        bake = lambda **kw: dynamics.bake(ob, 1, 72, 0.25, 0.5, 0.0, **kw)  # noqa: E731

        def offset(n, f):
            scene.frame_set(f)
            return P[n].tail - B[n].tail_local

        bake()
        still = max(offset(n, f).length for f in (1, 36, 72) for n in ("gdu hair front l3", "tail 4", "boob left 2"))
        check(still < 1e-6, f"no wind/sway but things moved ({still:.6f})")

        bake(wind=1.0, wind_dir=0.0, turbulence=0.5)
        frames = range(1, 73)
        back = [offset("gdu hair front l3", f).dot(-fwd) for f in frames]
        print(f"  wind 0°: bangs pushed back {min(back) * 100:.1f}-{max(back) * 100:.1f} cm")
        check(min(back) > 0.002, "wind from the front didn't push the bangs back on every frame")
        check(max(back) - min(back) > 0.003, "wind is perfectly steady: no gusts/flutter")
        check(abs(back[1] - back[0]) < 0.01, "pop at the start: warm-up didn't run")
        check(max(offset("tail 4", f).length for f in frames) > 0.01, "wind should move the tail too")
        boob = max(offset("boob left 2", f).length for f in frames)
        check(boob < 1e-6, f"wind moved the breasts ({boob:.6f})")

        bake(wind=1.0, wind_dir=math.pi, turbulence=0.0)
        check(offset("gdu hair front l3", 36).dot(fwd) > 0.002, "wind from behind didn't push the bangs forward")

        bake(sway=1.0, sway_speed=0.5)
        side = [offset("tail 4", f).dot(left) for f in frames]
        print(f"  sway: tail tip side-to-side {min(side) * 100:.1f} to {max(side) * 100:.1f} cm")
        check(min(side) < -0.02 and max(side) > 0.02, "tail doesn't swish both ways")
        check(max(offset("gdu hair front l3", f).length for f in frames) < 1e-6, "tail sway moved the hair")
    finally:
        physicssmith.unregister()


def test_breasts():
    """A hop bounces the breasts, they settle, the limit and the jiggle amount hold."""
    physicssmith.register()
    try:
        ob = _setup("Breasts")
        P = ob.pose.bones
        scene = bpy.context.scene
        for f, z in ((1, 0.0), (5, 0.12), (10, 0.0)):
            move_bone(ob, "root ground", (0, 0, z), frame=f)
        up = Vector((0, 0, 1))
        dyn = {d: c for g, d, c in rig.state_of(ob)["dynamics"] if g == "breast"}
        tip = next(c.subtarget for c in P["boob left 1"].constraints if c.name == "PS Copy")  # the swinging root
        end = next(c.subtarget for c in P["boob left 2"].constraints if c.name == "PS Copy")
        hair = next(d for g, d, c in rig.state_of(ob)["dynamics"] if g == "hair")

        def bake(**kw):
            prm = {"stiffness": 0.3, "damping": 0.15, "gravity": 0.0, "limit": math.radians(25), "roots_only": True,
                   **kw}
            dynamics.bake(ob, 1, 72, 0.25, 0.5, 0.0, groups=["breast"], group_params={"breast": prm})

        def angles():
            return [(scene.frame_set(f), P[tip].rotation_quaternion.angle)[1] for f in range(1, 73)]

        def lag(f):
            scene.frame_set(f)
            c = P[dyn[tip]]
            return (P[tip].tail - P[tip].head).normalized().dot(up) - (c.tail - c.head).normalized().dot(up)
        bake(amount=1.0)
        curve = [lag(f) for f in range(1, 73)]
        a = angles()
        flips = sum(1 for x, y in zip(curve, curve[1:]) if x * y < 0 and max(abs(x), abs(y)) > 1e-3)
        print(f"  breast hop: peak {math.degrees(max(a)):.1f}°, {flips} bounces, frame 72 {math.degrees(a[-1]):.2f}°")
        check(max(a) > math.radians(3), f"breasts barely move on a hop ({math.degrees(max(a)):.2f}°)")
        check(flips >= 2, f"breasts don't bounce back and forth ({flips} sign changes)")
        check(a[-1] < math.radians(0.5), f"breasts don't settle ({math.degrees(a[-1]):.2f}°)")
        scene.frame_set(30)
        check(P[hair].rotation_quaternion.angle < 1e-6, "breast-only bake moved the hair")
        check(P[end].rotation_quaternion.angle < 1e-6, "the breast's tip bone should ride along, not swing")
        check(_turned_from_rest(ob, "boob left 2") > 1e-3, "the breast's tip bone didn't move with the breast")
        peak = max(a)

        bake(amount=1.0, limit=math.radians(4))
        check(max(angles()) <= math.radians(4) + 1e-4, "limit 4° exceeded")
        bake(amount=2.0, limit=math.radians(80))
        big = max(angles())
        check(big > 1.6 * peak, f"Jiggle 2 should about double the motion ({math.degrees(big):.1f}° vs "
                                f"{math.degrees(peak):.1f}°)")
    finally:
        physicssmith.unregister()


def test_old_rigsmith():
    """A character whose hair an older Rigsmith (before 0.12) still runs: its controls aren't taken for hair,
    and building is refused until Rigsmith's Update Rig has dropped them."""
    physicssmith.register()
    try:
        bones, _ = rigs.xps_game_rip()
        ob = make_armature("Old", bones)
        bpy.ops.object.mode_set(mode='EDIT')
        eb = ob.data.edit_bones.new("RS_hair_front")
        eb.head, eb.tail = (0, -0.2, 1.8), (0, -0.25, 1.8)
        eb["rigsmith"] = True
        bpy.ops.object.mode_set(mode='OBJECT')
        found, _ = rig.detect(ob)
        check("RS_hair_front" not in found.get("hair", []), "an old Rigsmith control was taken for a hair bone")
        check(rig.legacy_rigsmith(ob), "old Rigsmith hair controls not noticed")
        check(not bpy.ops.physicssmith.build.poll(), "Add Physics Controls should be off for an old Rigsmith rig")
        try:
            rig.build(ob)
            check(False, "build should refuse while an old Rigsmith rig runs the hair")
        except ValueError:
            pass
        check(not rig.has_physics(ob), "a refused build left controls behind")
    finally:
        physicssmith.unregister()


def test_no_motion():
    """Baking a character that isn't keyed to move says so, instead of reporting success."""
    physicssmith.register()
    try:
        ob = _setup("Still")
        st = ob.data.physicssmith
        bpy.context.scene.frame_end = 20
        bpy.ops.physicssmith.bake()
        check(st.still and not dynamics.moved(ob), "a bake with no motion wasn't flagged")
        move_bone(ob, "root ground", (0, 0, 0), frame=1)
        move_bone(ob, "root ground", (0.3, 0, 0), frame=8)
        bpy.ops.physicssmith.bake()
        check(dynamics.moved(ob) and not st.still, "a bake with motion was flagged as still")
    finally:
        physicssmith.unregister()


def test_long_strand():
    """An 8-bone ponytail on loose settings swings, doesn't fold over, and comes to rest."""
    physicssmith.register()
    try:
        bones = [BoneInfo("root", None, (0, 0, 0), (0, 0, 0.1)), BoneInfo("head", "root", (0, 0, 1.6), (0, 0, 1.8))]
        for i in range(8):
            z = 1.7 - 0.05 * i
            bones.append(BoneInfo(f"ponytail {i + 1}", f"ponytail {i}" if i else "head",
                                  (0, 0.1, z), (0, 0.1, z - 0.05)))
        ob = make_armature("Pony", bones)
        bpy.ops.physicssmith.detect()
        bpy.ops.physicssmith.build()
        scene = bpy.context.scene
        move_bone(ob, "root", (0, 0, 0), frame=1)
        move_bone(ob, "root", (0.4, 0, 0), frame=8)
        dynamics.bake(ob, 1, 80, 0.176, 0.18, 0.0)
        down = Vector((0, 0, -1))

        def lean(f):
            scene.frame_set(f)
            return max(math.degrees((ob.pose.bones[f"ponytail {i}"].tail - ob.pose.bones[f"ponytail {i}"].head)
                                    .angle(down)) for i in range(1, 9))
        curve = [lean(f) for f in range(1, 81)]
        print(f"  8-bone ponytail: peak lean {max(curve):.0f}°, frame 40 {curve[39]:.0f}°, frame 80 {curve[79]:.1f}°")
        check(max(curve) > 15, "a long strand barely swings")
        check(max(curve) < 85, f"a long strand folds over ({max(curve):.0f}°)")
        check(curve[79] < 3, f"a long strand never settles ({curve[79]:.0f}° at frame 80)")
    finally:
        physicssmith.unregister()
