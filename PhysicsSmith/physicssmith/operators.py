"""PhysicsSmith commands."""
from contextlib import contextmanager

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

from . import dynamics, focus, goo, rig
from .core import TITLES

_GROUP_ITEMS = [("hair", "Hair", "Hair strands"), ("tail", "Tail", "Tails and other dangling chains"),
                ("breast", "Breasts", "Breast bones (one chain per breast)")]


def _armature(context):
    ob = context.active_object
    return ob if ob is not None and ob.type == 'ARMATURE' else None


def _editable(context):
    """Chains can be edited before the controls are built."""
    ob = _armature(context)
    return ob is not None and not rig.has_physics(ob)


class PHYSICSSMITH_OT_detect(bpy.types.Operator):
    """Find hair, tail and breast bones by name"""
    bl_idname = "physicssmith.detect"
    bl_label = "Detect Chains"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _editable(context)

    def execute(self, context):
        ob = _armature(context)
        found, skipped = rig.detect(ob)
        ob.data.physicssmith.skipped = skipped
        parts = [f"{TITLES[g]} {len(n)}" for g, n in found.items()]
        self.report({'INFO'}, ("Found: " + ", ".join(parts)) if parts else
                    "No hair, tail or breast bones found by name. Select them in Pose Mode and press +")
        return {'FINISHED'}


def _select_bones(context, names):
    ob = _armature(context)
    if ob.mode != 'POSE':
        bpy.ops.object.mode_set(mode='POSE')
    names = set(names)
    for b in ob.data.bones:
        b.select = b.name in names
        if b.name in names:
            b.hide = False


class PHYSICSSMITH_OT_select_chain(bpy.types.Operator):
    """Select this group's bones in Pose Mode"""
    bl_idname = "physicssmith.select_chain"
    bl_label = "Select Chain Bones"
    bl_options = {'REGISTER', 'UNDO'}

    group: EnumProperty(items=_GROUP_ITEMS)

    @classmethod
    def poll(cls, context):
        return _armature(context) is not None

    def execute(self, context):
        st = _armature(context).data.physicssmith
        _select_bones(context, [it.bone for it in st.chains if it.group == self.group])
        return {'FINISHED'}


class PHYSICSSMITH_OT_add_bones(bpy.types.Operator):
    """Add the selected bones (Pose Mode) to this group, e.g. a cape or ponytail the names didn't reveal"""
    bl_idname = "physicssmith.add_bones"
    bl_label = "Add Selected Bones"
    bl_options = {'REGISTER', 'UNDO'}

    group: EnumProperty(items=_GROUP_ITEMS)

    @classmethod
    def poll(cls, context):
        return _editable(context) and context.active_object.mode == 'POSE'

    def execute(self, context):
        ob = _armature(context)
        st = ob.data.physicssmith
        have = {it.bone for it in st.chains}
        elsewhere = rig.driven_elsewhere(ob)
        added = skipped = 0
        for pb in context.selected_pose_bones or []:
            if pb.name in have or pb.bone.get(rig.TAG):
                continue
            if pb.name in elsewhere:
                skipped += 1
                continue
            it = st.chains.add()
            it.group, it.bone = self.group, pb.name
            added += 1
        st.detected = True
        msg = f"Added {added} bone(s) to {TITLES[self.group]}"
        if skipped:
            msg += f"; {skipped} left out (another rig drives them)"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class PHYSICSSMITH_OT_remove_bones(bpy.types.Operator):
    """Take the selected bones (Pose Mode) out of hair, tail and breasts"""
    bl_idname = "physicssmith.remove_bones"
    bl_label = "Remove Selected Bones"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _editable(context) and context.active_object.mode == 'POSE'

    def execute(self, context):
        st = _armature(context).data.physicssmith
        sel = {pb.name for pb in context.selected_pose_bones or []}
        for i in reversed(range(len(st.chains))):
            if st.chains[i].bone in sel:
                st.chains.remove(i)
        return {'FINISHED'}


class PHYSICSSMITH_OT_build(bpy.types.Operator):
    """Add controls and simulation bones for the listed hair, tail and breast bones"""
    bl_idname = "physicssmith.build"
    bl_label = "Add Physics Controls"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if _editable(context) and rig.legacy_rigsmith(context.active_object):
            cls.poll_message_set("An older Rigsmith rig runs this hair: press Update Rig in Rigsmith first")
            return False
        return _editable(context)

    def execute(self, context):
        ob = _armature(context)
        st = ob.data.physicssmith
        if not st.detected:
            _, st.skipped = rig.detect(ob)
        try:
            n = rig.build(ob)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        if ob.mode != 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        self.report({'INFO'}, f"Physics controls on {n} bones. Animate, then Bake")
        return {'FINISHED'}


class PHYSICSSMITH_OT_remove(bpy.types.Operator):
    """Remove the physics controls and baked motion; the bones go back to how they were"""
    bl_idname = "physicssmith.remove"
    bl_label = "Remove Physics"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return rig.has_physics(_armature(context))

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        rig.remove(_armature(context))
        _armature(context).data.physicssmith.still = False
        return {'FINISHED'}


class PHYSICSSMITH_OT_reset_pose(bpy.types.Operator):
    """Put the hair, tail and breast controls back to rest (keys are not deleted)"""
    bl_idname = "physicssmith.reset_pose"
    bl_label = "Reset Controls"
    bl_options = {'REGISTER', 'UNDO'}

    selected_only: BoolProperty(default=False)

    @classmethod
    def poll(cls, context):
        return rig.has_physics(_armature(context))

    def execute(self, context):
        rig.reset_pose(_armature(context), self.selected_only)
        return {'FINISHED'}


class PHYSICSSMITH_OT_bake(bpy.types.Operator):
    """Simulate over the scene's frame range and key the result.
    Your own keys on the controls are kept; bake again after changing the animation"""
    bl_idname = "physicssmith.bake"
    bl_label = "Bake Physics"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = _armature(context)
        return rig.has_physics(ob) and bool(rig.state_of(ob).get("dynamics"))

    def execute(self, context):
        ob = _armature(context)
        st = ob.data.physicssmith
        scene = context.scene
        n = dynamics.bake_many([(ob, st.bake_settings())], scene.frame_start, scene.frame_end)
        st.still = n > 0 and not dynamics.moved(ob, st.groups_on())
        if st.still:
            self.report({'WARNING'}, f"Nothing to react to: the body doesn't move in frames {scene.frame_start}-"
                                     f"{scene.frame_end}. Keyframe the root or body, then bake again")
        else:
            self.report({'INFO'}, f"Baked {n} bones over frames {scene.frame_start}-{scene.frame_end}")
        return {'FINISHED'}


class PHYSICSSMITH_OT_clear(bpy.types.Operator):
    """Remove the baked motion of the groups switched on (your own keys stay)"""
    bl_idname = "physicssmith.clear"
    bl_label = "Clear Bake"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return rig.has_physics(_armature(context))

    def execute(self, context):
        ob = _armature(context)
        dynamics.clear(ob, ob.data.physicssmith.groups_on())
        ob.data.physicssmith.still = False
        return {'FINISHED'}


def bakeable(context):
    """What Bake Everything bakes in this scene: (armatures with physics, goo objects that render)."""
    obs = [o for o in context.view_layer.objects if o.library is None]
    return ([o for o in obs if o.type == 'ARMATURE' and rig.has_physics(o) and o.data.physicssmith.groups_on()],
            [o for o in obs if not o.hide_render and goo.modifier(o)])


@contextmanager
def _shown(obs):
    """Show hidden objects for a moment: Blender doesn't work out the motion of hidden ones."""
    was = [(o, o.hide_viewport, o.hide_get()) for o in obs]
    try:
        for o, off, hidden in was:
            if off:
                o.hide_viewport = False
            if hidden:
                o.hide_set(False)
        yield
    finally:
        for o, off, hidden in was:
            if hidden:
                o.hide_set(True)
            if off:
                o.hide_viewport = True


def _count(n, one, many):
    return f"{n} {one if n == 1 else many}"


class _BakeScene:
    @classmethod
    def poll(cls, context):
        return context.mode in {'OBJECT', 'POSE'} and any(bakeable(context))

    def bake(self, context, first, last, test=False):
        """Every character in the scene, then the goo. Returns (what to warn about, what was baked in words, and the
        objects)."""
        wm = context.window_manager
        rigs, goos = bakeable(context)
        with _shown(rigs + goos):
            # Still hidden: their whole collection is.
            hidden = [o.name for o in rigs + goos if not o.visible_get()]
            rigs, goos = ([o for o in obs if o.name not in hidden] for obs in (rigs, goos))
            wm.progress_begin(first, last + 1)
            try:
                dynamics.bake_many([(o, o.data.physicssmith.bake_settings()) for o in rigs], first, last,
                                   wm.progress_update)
                goo.bake(context, goos, (first, last))  # last: it sticks to the characters
            finally:
                wm.progress_end()
        still = [o for o in rigs if not dynamics.moved(o, o.data.physicssmith.groups_on())]
        for o in rigs:
            o.data.physicssmith.still = o in still and not test  # a few frames say little about the whole animation
        done = " and ".join(_count(len(obs), *words) for obs, words in
                            ((rigs, ("character", "characters")), (goos, ("goo", "goos"))) if obs)
        notes = [f"{why}: {', '.join(names)}" for why, names in (
            ("Skipped, in a hidden collection", hidden),
            ("Skipped, hair from an older Rigsmith", [o.name for o in context.view_layer.objects
                                                      if o.type == 'ARMATURE' and rig.legacy_rigsmith(o)]),
            ("Not moving in these frames" if test else "Not keyed to move, so the hair stays still",
             [o.name for o in still]),
        ) if names]
        return notes, done or "nothing", rigs + goos


class PHYSICSSMITH_OT_bake_all(_BakeScene, bpy.types.Operator):
    """Bake the hair, tail and breasts of every character in the scene, then all the goo, over the scene's frame
    range. Each uses its own settings and replaces its old bake. Do this last, before rendering"""
    bl_idname = "physicssmith.bake_all"
    bl_label = "Bake Everything"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        first, last = context.scene.frame_start, context.scene.frame_end
        notes, done, _ = self.bake(context, first, last)
        self.report({'WARNING'} if notes else {'INFO'}, ". ".join([f"Baked {done} over frames {first}-{last}", *notes]))
        return {'FINISHED'}


class PHYSICSSMITH_OT_bake_test(_BakeScene, bpy.types.Operator):
    """Bake every character and all the goo, but only over the timeline's Preview Range: quick, to see how a part of
    the animation looks. Replaces the old bakes, so use Bake Everything before rendering"""
    bl_idname = "physicssmith.bake_test"
    bl_label = "Test Bake"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if not focus.test_frames(context.scene):
            cls.poll_message_set("Pick the frames first: with the mouse over the timeline, press P and drag over them")
            return False
        return super().poll(context)

    def execute(self, context):
        first, last = focus.test_frames(context.scene)
        notes, done, obs = self.bake(context, focus.with_run_up(context.scene, first), last, test=True)
        for o in obs:
            focus.mark(o, (first, last))
        self.report({'WARNING'} if notes else {'INFO'}, ". ".join(
            [f"Test: baked {done} over frames {first}-{last} only", *notes, "Bake Everything before you render"]))
        return {'FINISHED'}


def _patches(me):
    """The selected faces as separate connected groups."""
    faces = {p.index: p.vertices[:] for p in me.polygons if p.select}
    owner: dict[int, int] = {}

    def find(v):
        while owner.setdefault(v, v) != v:
            owner[v] = owner[owner[v]]
            v = owner[v]
        return v
    for vs in faces.values():
        for v in vs[1:]:
            owner[find(v)] = find(vs[0])
    groups: dict[int, list[int]] = {}
    for i, vs in faces.items():
        groups.setdefault(find(vs[0]), []).append(i)
    return list(groups.values())


class PHYSICSSMITH_OT_goo_add(bpy.types.Operator):
    """Stretch clear, sticky strands between two surfaces, starting on the current frame.
    Select two mesh objects where they touch, one mesh with two parts picked above, or two separate patches
    of faces on one mesh in Edit Mode"""
    bl_idname = "physicssmith.goo_add"
    bl_label = "Add Goo Strands"
    bl_options = {'REGISTER', 'UNDO'}

    count: IntProperty(name="Strands", default=24, min=1, soft_max=100, max=500,
                       description="How many strands. Fewer is faster")
    reach: FloatProperty(name="Reach", default=0.0, min=0.0, subtype='DISTANCE',
                         description="Stick wherever two objects are this close. 0 = work it out from how they touch")
    seed: IntProperty(name="Seed", default=0, min=0, description="A different arrangement of strands")

    @classmethod
    def poll(cls, context):
        obs = goo.sources(context)
        if context.mode == 'EDIT_MESH' or (context.mode == 'OBJECT' and len(obs) == 2):
            return True
        if context.mode == 'OBJECT' and len(obs) == 1:
            pick = obs[0].physicssmith_parts
            if pick.part and pick.part_2:
                return True
            cls.poll_message_set("Pick two parts of this mesh, or select a second mesh")
            return False
        cls.poll_message_set("Select one or two mesh objects in Object Mode, or two patches of faces in Edit Mode")
        return False

    def execute(self, context):
        editing = context.mode == 'EDIT_MESH'
        try:
            if editing:
                ob = context.active_object
                bpy.ops.object.mode_set(mode='OBJECT')
                found = _patches(ob.data)
                if len(found) != 2:
                    raise ValueError(f"Select exactly two separate patches of faces ({len(found)} selected)")
                a, b = (goo.Surface(ob, p) for p in found)
            else:
                a, b = goo.surfaces(goo.sources(context))
            new = goo.create(context, a, b, self.count, self.reach, self.seed, patches=editing)
        except ValueError as e:
            if editing:
                bpy.ops.object.mode_set(mode='EDIT')
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        new.select_set(True)
        context.view_layer.objects.active = new
        self.report({'INFO'}, f"{len(new.data.vertices) // 2} strands stuck on frame {context.scene.frame_current}. "
                              "Move the surfaces apart and play from the start")
        return {'FINISHED'}


class PHYSICSSMITH_OT_goo_bake(bpy.types.Operator):
    """Store the strands' motion over the scene's frame range, so scrubbing and renders always match.
    Bake again after changing the animation or the settings"""
    bl_idname = "physicssmith.goo_bake"
    bl_label = "Bake Goo"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return goo.modifier(context.active_object) is not None

    def execute(self, context):
        goo.bake(context, [context.active_object])
        self.report({'INFO'}, f"Goo baked over frames {context.scene.frame_start}-{context.scene.frame_end}")
        return {'FINISHED'}


class PHYSICSSMITH_OT_goo_clear(bpy.types.Operator):
    """Remove the goo's bake, so it plays live again"""
    bl_idname = "physicssmith.goo_clear"
    bl_label = "Clear Goo Bake"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return goo.modifier(context.active_object) is not None

    def execute(self, context):
        goo.clear_bake(context.active_object)
        return {'FINISHED'}


class PHYSICSSMITH_OT_goo_restart(bpy.types.Operator):
    """Forget the motion played so far and go back to the start frame, ready to play with the current settings.
    Clears the goo's bake. Settings stay as they are"""
    bl_idname = "physicssmith.goo_restart"
    bl_label = "Restart Motion"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return goo.modifier(context.active_object) is not None

    def execute(self, context):
        goo.restart(context, context.active_object)
        self.report({'INFO'}, "Goo restarted. Press Play")
        return {'FINISHED'}


class PHYSICSSMITH_OT_goo_look(bpy.types.Operator):
    """This goo was made with an older material. Bring it up to date, with a Visibility slider that works from 0 to 1.
    Keeps the tint and the motion"""
    bl_idname = "physicssmith.goo_look"
    bl_label = "Make Easier to See"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return goo.modifier(context.active_object) is not None

    def execute(self, context):
        goo.update_look(goo.modifier(context.active_object))
        return {'FINISHED'}


class PHYSICSSMITH_OT_goo_update(bpy.types.Operator):
    """This goo was made before it could drip and splash. Add those two sliders to it.
    Keeps the strands, settings and keyframes. Clears the goo's bake, so bake it again"""
    bl_idname = "physicssmith.goo_update"
    bl_label = "Add Drips & Splash"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return goo.modifier(context.active_object) is not None

    def execute(self, context):
        goo.update_nodes(context, context.active_object)
        self.report({'INFO'}, "Goo can drip and splash now. Raise the sliders, then bake it again")
        return {'FINISHED'}


class PHYSICSSMITH_OT_goo_reset(bpy.types.Operator):
    """Put every goo setting and the tint back to how they were when the goo was added, and restart the motion.
    Removes keyframes on those settings and clears the goo's bake. The strands stay stuck where they are"""
    bl_idname = "physicssmith.goo_reset"
    bl_label = "Reset Settings"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return goo.modifier(context.active_object) is not None

    def execute(self, context):
        goo.reset(context, context.active_object)
        self.report({'INFO'}, "Goo settings reset. Press Play")
        return {'FINISHED'}


classes = (PHYSICSSMITH_OT_detect, PHYSICSSMITH_OT_select_chain, PHYSICSSMITH_OT_add_bones,
           PHYSICSSMITH_OT_remove_bones, PHYSICSSMITH_OT_build, PHYSICSSMITH_OT_remove, PHYSICSSMITH_OT_reset_pose,
           PHYSICSSMITH_OT_bake, PHYSICSSMITH_OT_clear, PHYSICSSMITH_OT_bake_all, PHYSICSSMITH_OT_bake_test,
           PHYSICSSMITH_OT_goo_add, PHYSICSSMITH_OT_goo_bake, PHYSICSSMITH_OT_goo_clear,
           PHYSICSSMITH_OT_goo_restart, PHYSICSSMITH_OT_goo_look, PHYSICSSMITH_OT_goo_update,
           PHYSICSSMITH_OT_goo_reset)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
