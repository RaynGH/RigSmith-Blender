"""Rim glow: a gold edge glow on a character, controlled by sliders on its armature.

How to use (Blender 4.5):
  1. Select the character's armature, or any of its meshes.
  2. Scripting tab -> Open this file -> Run Script (or paste it into a new text and run).
  3. Select the armature -> Object Properties -> Custom Properties:
       glow           0..1, keyframe it to power up / down
       glow_strength  how bright the edge gets
       glow_width     how far the glow reaches in from the silhouette (0..1)
       glow_color     the color
  For the glow to bleed like an aura, add a Glare node (type Bloom) in the compositor.

Run it again on the same character: nothing is added twice. To take it off, set MODE = "remove" below
and run it with the character selected.
"""
import bpy

MODE = "add"  # "add" or "remove"

TAG = "RS Rim Glow"
DEFAULTS = {"glow": 1.0, "glow_strength": 3.0, "glow_width": 0.6}
DEFAULT_COLOR = (1.0, 0.72, 0.12)


def character(context):
    ob = context.active_object
    if ob and ob.type == 'ARMATURE':
        return ob
    if ob and ob.type == 'MESH':
        for md in ob.modifiers:
            if md.type == 'ARMATURE' and md.object:
                return md.object
        if ob.parent and ob.parent.type == 'ARMATURE':
            return ob.parent
    raise RuntimeError("Select the character's armature (or one of its meshes) first.")


def meshes_of(arm):
    return [o for o in bpy.data.objects if o.type == 'MESH' and (
        o.parent == arm or any(md.type == 'ARMATURE' and md.object == arm for md in o.modifiers))]


def materials_of(arm):
    seen = []
    for o in meshes_of(arm):
        for slot in o.material_slots:
            m = slot.material
            if m and m.use_nodes and m not in seen:
                seen.append(m)
    return seen


def add_props(arm):
    for key, val in DEFAULTS.items():
        if key not in arm:
            arm[key] = val
    arm.id_properties_ui("glow").update(min=0.0, max=1.0, description="Rim glow amount (keyframe it)")
    arm.id_properties_ui("glow_strength").update(min=0.0, soft_max=20.0, description="Rim glow brightness")
    arm.id_properties_ui("glow_width").update(min=0.01, max=1.0, description="How far in from the edge it glows")
    if "glow_color" not in arm:
        arm["glow_color"] = DEFAULT_COLOR
    arm.id_properties_ui("glow_color").update(subtype='COLOR', min=0.0, max=1.0, description="Rim glow color")


def _drive(tree, path, expr, arm, props, index=-1):
    fc = tree.driver_add(path, index) if index >= 0 else tree.driver_add(path)
    d = fc.driver
    d.type = 'SCRIPTED'
    d.expression = expr
    while d.variables:
        d.variables.remove(d.variables[0])
    for var_name, prop in props:
        v = d.variables.new()
        v.name = var_name
        v.targets[0].id_type = 'OBJECT'
        v.targets[0].id = arm
        v.targets[0].data_path = prop


GROUP = TAG + " v2"


def glow_group():
    """Shared by every material and character: edge mask x Mask x Power -> emission in Color.
    The sliders drive each material's group node (not values inside the group): the viewport only
    refreshes a material when something in the material itself changes."""
    existing = bpy.data.node_groups.get(GROUP)
    if existing:
        return existing
    g = bpy.data.node_groups.new(GROUP, 'ShaderNodeTree')
    for name, kind, default in (("Mask", 'NodeSocketFloat', 1.0), ("Power", 'NodeSocketFloat', 3.0),
                                ("Edge", 'NodeSocketFloat', 0.4), ("Color", 'NodeSocketColor', DEFAULT_COLOR + (1.0,))):
        g.interface.new_socket(name, in_out='INPUT', socket_type=kind).default_value = default
    g.interface.new_socket("Glow", in_out='OUTPUT', socket_type='NodeSocketShader')
    N, L = g.nodes, g.links
    gin, gout = N.new('NodeGroupInput'), N.new('NodeGroupOutput')
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs["Blend"].default_value = 0.5           # Facing = 1 - |N.V|: 0 facing you, 1 at the silhouette
    edge = N.new('ShaderNodeMapRange')
    edge.interpolation_type = 'SMOOTHSTEP'
    edge.inputs["From Max"].default_value = 1.0
    mask = N.new('ShaderNodeMath')
    mask.operation = 'MULTIPLY'
    amount = N.new('ShaderNodeMath')
    amount.operation = 'MULTIPLY'
    emit = N.new('ShaderNodeEmission')
    L.new(lw.outputs["Facing"], edge.inputs["Value"])
    L.new(gin.outputs["Edge"], edge.inputs["From Min"])
    L.new(edge.outputs["Result"], mask.inputs[0])
    L.new(gin.outputs["Mask"], mask.inputs[1])
    L.new(mask.outputs[0], amount.inputs[0])
    L.new(gin.outputs["Power"], amount.inputs[1])
    L.new(gin.outputs["Color"], emit.inputs["Color"])
    L.new(amount.outputs[0], emit.inputs["Strength"])
    L.new(emit.outputs[0], gout.inputs["Glow"])
    for i, n in enumerate((gin, lw, edge, mask, amount, emit, gout)):
        n.location = (i * 200 - 600, 0)
    return g


def _output(nt):
    outs = [n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL']
    return next((n for n in outs if n.is_active_output), outs[0] if outs else None)


def _alpha_source(nt, surface_node):
    """The socket that makes this material see-through, so the glow follows it (hair cards, eye decals)."""
    for node in [surface_node] + [n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED']:
        if node and "Alpha" in node.inputs and node.inputs["Alpha"].is_linked:
            return node.inputs["Alpha"].links[0].from_socket
    return None


def _drive_node(nt, gnode, arm):
    idx = {s.name: i for i, s in enumerate(gnode.inputs)}
    base = f'nodes["{gnode.name}"].inputs'
    _drive(nt, f'{base}[{idx["Power"]}].default_value', "g*s", arm, [("g", '["glow"]'), ("s", '["glow_strength"]')])
    _drive(nt, f'{base}[{idx["Edge"]}].default_value', "1-w", arm, [("w", '["glow_width"]')])
    for i in range(3):
        _drive(nt, f'{base}[{idx["Color"]}].default_value', "c", arm, [("c", f'["glow_color"][{i}]')], i)


def _drop_drivers(mat):
    ad = mat.node_tree.animation_data
    if ad:
        for fc in [fc for fc in ad.drivers if fc.data_path.startswith(f'nodes["{TAG}')]:
            ad.drivers.remove(fc)


def add_glow(mat, group, arm):
    nt = mat.node_tree
    gnode = nt.nodes.get(TAG)
    if gnode and gnode.type == 'GROUP' and gnode.node_tree == group:
        _drop_drivers(mat)
        _drive_node(nt, gnode, arm)
        return "updated"
    if gnode:  # set up by an older version of this script
        remove_glow(mat)
    out = _output(nt)
    if out is None:
        return "skipped (no output)"
    surf = out.inputs["Surface"]
    src = surf.links[0].from_socket if surf.is_linked else None
    gnode = nt.nodes.new('ShaderNodeGroup')
    gnode.node_tree = group
    gnode.name = gnode.label = TAG
    add = nt.nodes.new('ShaderNodeAddShader')
    add.name = add.label = TAG + " Add"
    if src:
        nt.links.new(src, add.inputs[0])
    nt.links.new(gnode.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], surf)
    alpha = _alpha_source(nt, src.node if src else None)
    if alpha:
        nt.links.new(alpha, gnode.inputs["Mask"])
    add.location = (out.location.x, out.location.y + 160)
    gnode.location = (out.location.x - 220, out.location.y + 300)
    out.location.x += 220
    _drive_node(nt, gnode, arm)
    return "added" + (" (follows alpha)" if alpha else "")


def remove_glow(mat):
    nt = mat.node_tree
    _drop_drivers(mat)
    add = nt.nodes.get(TAG + " Add")
    if add:
        src = add.inputs[0].links[0].from_socket if add.inputs[0].is_linked else None
        dests = [lk.to_socket for lk in add.outputs[0].links]
        if src:
            for d in dests:
                nt.links.new(src, d)
    removed = 0
    for n in [n for n in nt.nodes if n.name.startswith(TAG)]:
        nt.nodes.remove(n)
        removed += 1
    return removed


def _clean_groups():
    for g in [g for g in bpy.data.node_groups if g.name.startswith(TAG) and g.users == 0]:
        bpy.data.node_groups.remove(g)


def main(context=bpy.context):
    arm = character(context)
    mats = materials_of(arm)
    if MODE == "remove":
        n = sum(remove_glow(m) > 0 for m in mats)
        _clean_groups()
        print(f"Rim glow removed from {n} materials of {arm.name}.")
        return
    add_props(arm)
    group = glow_group()
    shared = []
    mine = meshes_of(arm)
    for m in mats:
        if any(o.type == 'MESH' and o not in mine and any(s.material == m for s in o.material_slots)
               for o in bpy.data.objects):
            shared.append(m.name)
        print(f"  {m.name}: {add_glow(m, group, arm)}")
    _clean_groups()
    print(f"Rim glow on {arm.name}: {len(mats)} materials. Sliders: select {arm.name} -> Object Properties"
          " -> Custom Properties (glow, glow_strength, glow_width, glow_color).")
    if shared:
        print("  Note: these materials are also used by other objects, which will glow too:", ", ".join(shared))


if __name__ == "__main__":
    main()
