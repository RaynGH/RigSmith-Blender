"""Data stored on each armature: which bones are hair/tail/breasts, and the bake settings."""
import bpy
from bpy.props import BoolProperty, CollectionProperty, FloatProperty, IntProperty, PointerProperty, StringProperty


class PHYSICSSMITH_PG_chain_bone(bpy.types.PropertyGroup):
    group: StringProperty()  # "hair", "tail", "breast"
    bone: StringProperty()


class PHYSICSSMITH_PG_armature(bpy.types.PropertyGroup):
    detected: BoolProperty(default=False)
    # Chain bones left out at detection because another rig (an older Rigsmith) already drives them.
    skipped: IntProperty(default=0)
    chains: CollectionProperty(type=PHYSICSSMITH_PG_chain_bone)
    # The last bake had no motion in it: the body isn't keyed to move.
    still: BoolProperty(default=False)

    # Hair and tail.
    stiffness: FloatProperty(
        name="Stiffness", default=0.25, min=0.01, max=1.0,
        description="How strongly each bone springs back to its posed direction. Low = floppy, high = stiff")
    damping: FloatProperty(
        name="Damping", default=0.5, min=0.0, max=1.0,
        description="How quickly the swinging dies down. Low = bouncy, high = settles fast")
    gravity: FloatProperty(
        name="Gravity", default=0.0, min=0.0, max=1.0,
        description="Extra droop while moving. The rest pose already hangs naturally, so 0 is usually right")
    wind: FloatProperty(
        name="Wind", default=0.0, min=0.0, soft_max=2.0, max=5.0,
        description="Wind strength. Works on a still character too: bake to see it")
    wind_dir: FloatProperty(
        name="Direction", default=0.0, subtype='ANGLE',
        description="Where the wind comes from, around the character: 0° = blowing into the face, "
                    "90° = from the character's left, 180° = from behind")
    turbulence: FloatProperty(
        name="Turbulence", default=0.5, min=0.0, max=1.0,
        description="Gusts and per-strand flutter. 0 = steady wind, 1 = gusty and chaotic")
    sway: FloatProperty(
        name="Tail Sway", default=0.0, min=0.0, soft_max=1.0, max=3.0,
        description="The tail swishes on its own, like a living tail, even when the body is still")
    sway_speed: FloatProperty(
        name="Sway Speed", default=0.5, min=0.05, max=3.0,
        description="Swishes per second")

    # Breasts.
    breast_stiffness: FloatProperty(
        name="Firmness", default=0.3, min=0.02, max=1.0,
        description="How fast the breasts spring back. Low = soft and slow, high = firm and quick")
    breast_damping: FloatProperty(
        name="Damping", default=0.15, min=0.0, max=1.0,
        description="How quickly the bounce dies down. Low = keeps bouncing, high = settles at once")
    breast_amount: FloatProperty(
        name="Jiggle", default=1.0, min=0.0, soft_max=2.0, max=4.0,
        description="Scales the whole motion: 0 = none, 1 = natural, 2 = exaggerated")
    breast_limit: FloatProperty(
        name="Limit", default=0.44, min=0.02, max=1.57, subtype='ANGLE',
        description="The furthest the breasts can swing, before Jiggle scales it")

    collide: BoolProperty(
        name="Body Collision", default=True,
        description="Hands, arms and the rest of the body push the hair and breasts out of the way when baking, "
                    "also those of other characters in view")
    collide_size: FloatProperty(
        name="Size", default=1.0, min=0.2, soft_min=0.5, soft_max=1.5, max=3.0,
        description="How thick the body is for collisions. Raise it if hair still sinks in, lower it if hair or "
                    "breasts move before they're touched")

    use_hair: BoolProperty(name="Hair", default=True, description="Simulate hair when baking")
    use_tail: BoolProperty(name="Tail", default=True, description="Simulate the tail when baking")
    use_breast: BoolProperty(name="Breasts", default=True, description="Simulate the breasts when baking")

    def groups_on(self):
        return [g for g, on in (("hair", self.use_hair), ("tail", self.use_tail), ("breast", self.use_breast))
                if on]

    def bake_settings(self):
        """For dynamics.bake_many."""
        return dict(stiffness=self.stiffness, damping=self.damping, gravity=self.gravity, groups=self.groups_on(),
                    wind=self.wind, wind_dir=self.wind_dir, turbulence=self.turbulence, sway=self.sway,
                    sway_speed=self.sway_speed, group_params=self.group_params(), collide=self.collide,
                    collide_size=self.collide_size)

    def group_params(self):
        return {"breast": {"stiffness": self.breast_stiffness, "damping": self.breast_damping, "gravity": 0.0,
                           "limit": self.breast_limit, "amount": self.breast_amount, "roots_only": True}}


class PHYSICSSMITH_PG_parts(bpy.types.PropertyGroup):
    """On each mesh object: where new goo strands may stick."""
    part: StringProperty(
        name="Part", description="Only stick to this vertex group, such as a hand or one you painted. "
                                  "Redder weight paint gets more strands. Empty = wherever the surfaces touch")
    part_2: StringProperty(
        name="Second Part", description="The other end, when both are on the same mesh. "
                                         "Redder weight paint gets more strands")
    children: BoolProperty(
        name="With Child Bones", default=True,
        description="Include the bones below it: a hand with its fingers. Off = exactly the picked group")


classes = (PHYSICSSMITH_PG_chain_bone, PHYSICSSMITH_PG_armature, PHYSICSSMITH_PG_parts)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Armature.physicssmith = PointerProperty(type=PHYSICSSMITH_PG_armature)
    bpy.types.Object.physicssmith_parts = PointerProperty(type=PHYSICSSMITH_PG_parts)


def unregister():
    del bpy.types.Object.physicssmith_parts
    del bpy.types.Armature.physicssmith
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
