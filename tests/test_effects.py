"""Effects board: rim glow and bloom, through the operators the panel calls."""
import bpy

from helpers import check
import rigsmith
from rigsmith import effects


def _character():
    arm = bpy.data.objects.new("FX Arm", bpy.data.armatures.new("FX Arm"))
    bpy.context.scene.collection.objects.link(arm)
    bpy.ops.mesh.primitive_uv_sphere_add()
    body = bpy.context.active_object
    body.modifiers.new("Armature", 'ARMATURE').object = arm
    skin = bpy.data.materials.new("FX Skin")
    skin.use_nodes = True
    hair = bpy.data.materials.new("FX Hair")
    hair.use_nodes = True
    hn = hair.node_tree
    alpha = hn.nodes.new('ShaderNodeValue')  # stands in for an image's alpha
    hn.links.new(alpha.outputs[0], hn.nodes["Principled BSDF"].inputs["Alpha"])
    body.data.materials.append(skin)
    body.data.materials.append(hair)
    return arm, body, skin, hair


def _driven(mat):
    """Evaluate the glow node's Power after the drivers ran (what the renderer sees)."""
    bpy.context.view_layer.update()
    return mat.node_tree.nodes[effects.TAG].inputs["Power"].default_value


def test_effects():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rigsmith.register()
    try:
        _run()
    finally:
        rigsmith.unregister()


def _run():
    arm, body, skin, hair = _character()
    surf = skin.node_tree.nodes["Material Output"].inputs["Surface"]
    bsdf = skin.node_tree.nodes["Principled BSDF"]

    # Selecting a mesh finds its armature.
    bpy.context.view_layer.objects.active = body
    check(effects.character(bpy.context) == arm, "effects: mesh resolves to its armature")
    check(not effects.has_glow(arm), "effects: no glow before adding")

    check(bpy.ops.rigsmith.glow_add() == {'FINISHED'}, "effects: Add Rim Glow runs")
    check(effects.has_glow(arm), "effects: glow added")
    for key in ("glow", "glow_strength", "glow_width", "glow_color"):
        check(key in arm, f"effects: armature has slider {key}")
    check(surf.links[0].from_node.name == effects.TAG + " Add", "effects: glow added into the surface")
    check(hair.node_tree.nodes[effects.TAG].inputs["Mask"].is_linked, "effects: hair glow follows its alpha")
    check(not skin.node_tree.nodes[effects.TAG].inputs["Mask"].is_linked, "effects: skin glow is unmasked")
    check(len(skin.node_tree.animation_data.drivers) == 5, "effects: Power, Edge and 3 color drivers")

    # Sliders drive the material, and they can be keyframed.
    arm["glow"], arm["glow_strength"] = 0.5, 4.0
    arm.update_tag()  # what a slider edit in the panel does
    check(abs(_driven(skin) - 2.0) < 1e-4, f"effects: power = glow x strength ({_driven(skin)})")
    arm.keyframe_insert('["glow"]', frame=1)
    arm["glow"] = 1.0
    arm.keyframe_insert('["glow"]', frame=10)
    bpy.context.scene.frame_set(1)
    check(abs(_driven(skin) - 2.0) < 1e-4, "effects: keyframed glow at frame 1")
    bpy.context.scene.frame_set(10)
    check(abs(_driven(skin) - 4.0) < 1e-4, "effects: keyframed glow at frame 10")

    # Running it again adds nothing twice.
    bpy.ops.rigsmith.glow_add()
    check(sum(n.name.startswith(effects.TAG) for n in skin.node_tree.nodes) == 2, "effects: refresh adds no nodes")
    check(len(skin.node_tree.animation_data.drivers) == 5, "effects: refresh adds no drivers")
    check(len([g for g in bpy.data.node_groups if g.name.startswith(effects.TAG)]) == 1, "effects: one shared group")

    # Remove puts the materials back as they were.
    check(bpy.ops.rigsmith.glow_remove() == {'FINISHED'}, "effects: Remove Rim Glow runs")
    check(not effects.has_glow(arm), "effects: glow removed")
    check(surf.links[0].from_node == bsdf, "effects: surface reconnected to the original shader")
    check(not skin.node_tree.animation_data.drivers, "effects: drivers removed")
    check(not any(g.name.startswith(effects.TAG) for g in bpy.data.node_groups), "effects: group cleaned up")

    # Bloom.
    scene = bpy.context.scene
    check(bpy.ops.rigsmith.bloom_add() == {'FINISHED'}, "effects: Add Bloom runs")
    glare = effects.bloom_node(scene)
    check(glare is not None and glare.glare_type == 'BLOOM', "effects: bloom node added")
    comp = next(n for n in scene.node_tree.nodes if n.bl_idname == 'CompositorNodeComposite')
    check(comp.inputs["Image"].links[0].from_node == glare, "effects: composite takes the bloomed image")
    bpy.ops.rigsmith.bloom_add()
    check(sum(n.name == effects.BLOOM for n in scene.node_tree.nodes) == 1, "effects: bloom not added twice")
    check(bpy.ops.rigsmith.bloom_remove() == {'FINISHED'} and effects.bloom_node(scene) is None,
          "effects: bloom removed")
    check(comp.inputs["Image"].is_linked and comp.inputs["Image"].links[0].from_node.bl_idname != 'CompositorNodeGlare',
          "effects: composite reconnected")
