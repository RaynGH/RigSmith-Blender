import bpy
from bpy.props import BoolProperty, CollectionProperty, FloatProperty, PointerProperty, StringProperty


class RIGSMITH_PG_map_item(bpy.types.PropertyGroup):
    role: StringProperty(name="Role")
    bone: StringProperty(name="Bone", description="Bone of this armature that plays this role")


class RIGSMITH_PG_message(bpy.types.PropertyGroup):
    text: StringProperty()


class RIGSMITH_PG_armature(bpy.types.PropertyGroup):
    detected: BoolProperty(default=False)
    convention: StringProperty(name="Convention")
    mapping: CollectionProperty(type=RIGSMITH_PG_map_item)
    warnings: CollectionProperty(type=RIGSMITH_PG_message)
    notes: CollectionProperty(type=RIGSMITH_PG_message)
    # Secondary chains: role = group ("hair", "tail"), bone = bone name.
    secondary: CollectionProperty(type=RIGSMITH_PG_map_item)
    # Hand-made shape-key links: role = channel ("a" or "a+b" to average), bone = "mesh object\tkey name".
    face_links: CollectionProperty(type=RIGSMITH_PG_map_item)

    # Dynamics (follow-through) settings.
    dyn_stiffness: FloatProperty(
        name="Stiffness", default=0.25, min=0.01, max=1.0,
        description="How strongly each bone springs back to its posed direction. Low = floppy, high = stiff")
    dyn_damping: FloatProperty(
        name="Damping", default=0.5, min=0.0, max=1.0,
        description="How quickly the swinging dies down. Low = bouncy, high = settles fast")
    dyn_gravity: FloatProperty(
        name="Gravity", default=0.0, min=0.0, max=1.0,
        description="Extra droop while moving. The rest pose already hangs naturally, so 0 is usually right")
    dyn_wind: FloatProperty(
        name="Wind", default=0.0, min=0.0, soft_max=2.0, max=5.0,
        description="Wind strength. Works on a still character too: bake to see it")
    dyn_wind_dir: FloatProperty(
        name="Direction", default=0.0, subtype='ANGLE',
        description="Where the wind comes from, around the character: 0° = blowing into the face, "
                    "90° = from the character's left, 180° = from behind")
    dyn_turbulence: FloatProperty(
        name="Turbulence", default=0.5, min=0.0, max=1.0,
        description="Gusts and per-strand flutter. 0 = steady wind, 1 = gusty and chaotic")
    dyn_sway: FloatProperty(
        name="Tail Sway", default=0.0, min=0.0, soft_max=1.0, max=3.0,
        description="The tail swishes on its own, like a living tail, even when the body is still")
    dyn_sway_speed: FloatProperty(
        name="Sway Speed", default=0.5, min=0.05, max=3.0,
        description="Swishes per second")
    dyn_hair: BoolProperty(name="Hair", default=True, description="Simulate hair when baking")
    dyn_tail: BoolProperty(name="Tail", default=True, description="Simulate the tail when baking")
    dyn_breast: BoolProperty(name="Breasts", default=True, description="Simulate the breasts when baking")
    dyn_breast_stiffness: FloatProperty(
        name="Firmness", default=0.3, min=0.02, max=1.0,
        description="How fast the breasts spring back. Low = soft and slow, high = firm and quick")
    dyn_breast_damping: FloatProperty(
        name="Damping", default=0.15, min=0.0, max=1.0,
        description="How quickly the bounce dies down. Low = keeps bouncing, high = settles at once")
    dyn_breast_amount: FloatProperty(
        name="Jiggle", default=1.0, min=0.0, soft_max=2.0, max=4.0,
        description="Scales the whole motion: 0 = none, 1 = natural, 2 = exaggerated")
    dyn_breast_limit: FloatProperty(
        name="Limit", default=0.44, min=0.02, max=1.57, subtype='ANGLE',
        description="The furthest the breasts can swing, before Jiggle scales it")

    def item(self, role):
        for it in self.mapping:
            if it.role == role:
                return it
        return None


classes = (RIGSMITH_PG_map_item, RIGSMITH_PG_message, RIGSMITH_PG_armature)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Armature.rigsmith = PointerProperty(type=RIGSMITH_PG_armature)


def unregister():
    del bpy.types.Armature.rigsmith
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
