import bpy
from bpy.props import BoolProperty, CollectionProperty, PointerProperty, StringProperty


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
    # Hand-made shape-key links: role = channel ("a" or "a+b" to average), bone = "mesh object\tkey name".
    face_links: CollectionProperty(type=RIGSMITH_PG_map_item)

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
