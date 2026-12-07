"""Effects board: Properties editor > Object tab > Rigsmith Effects.

Rim Glow  an emission rim on every material of a character, driven by sliders on its armature
          (glow, glow_strength, glow_width, glow_color custom properties), so it can be keyframed.
Bloom     a Glare (Bloom) node in the scene compositor, so the glow bleeds like an aura.

The glow sliders drive each material's group node rather than values inside the shared group:
the viewport only refreshes a material when something in the material itself changes.
"""
import bpy

TAG = "RS Rim Glow"
GROUP = TAG + " v2"
DEFAULTS = {"glow": 1.0, "glow_strength": 3.0, "glow_width": 0.6}
DEFAULT_COLOR = (1.0, 0.72, 0.12)
BLOOM = "RS Bloom"


# ---------------------------------------------------------------- character

def character(context):
    """The armature of the selected object: itself, its Armature modifier's target, or its parent."""
    ob = getattr(context, "object", None) or getattr(context, "active_object", None)
    if ob is None:
        return None
    if ob.type == 'ARMATURE':
        return ob
    if ob.type == 'MESH':
        for md in ob.modifiers:
            if md.type == 'ARMATURE' and md.object:
                return md.object
        if ob.parent and ob.parent.type == 'ARMATURE':
            return ob.parent
    return None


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


def shared_materials(arm):
    """Materials of this character that other objects use too (they would glow as well)."""
    mine = meshes_of(arm)
    return [m.name for m in materials_of(arm)
            if any(o.type == 'MESH' and o not in mine and any(s.material == m for s in o.material_slots)
                   for o in bpy.data.objects)]


# ---------------------------------------------------------------- rim glow

def has_glow(arm):
    return arm is not None and any(m.node_tree.nodes.get(TAG) for m in materials_of(arm))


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
    # New custom properties reach the evaluated copy (what drivers read) only when the object is tagged;
    # a driver that cannot find its property is marked invalid and stays off until the file is reloaded.
    arm.update_tag()


def _drive(tree, path, expr, arm, props, index=-1):
    fc = tree.driver_add(path, index) if index >= 0 else tree.driver_add(path)
    d = fc.driver
    d.type = 'SCRIPTED'
    while d.variables:
        d.variables.remove(d.variables[0])
    for var_name, prop in props:
        v = d.variables.new()
        v.name = var_name
        v.targets[0].id_type = 'OBJECT'
        v.targets[0].id = arm
        v.targets[0].data_path = prop
    # Last: setting the expression clears the "invalid" flag a half-built driver may have picked up
    # and makes Blender rebuild its dependencies, so the driver works without reloading the file.
    d.expression = expr


def glow_group():
    """Shared by every material and character: edge mask x Mask x Power -> emission in Color."""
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
    if gnode:  # set up by an older version
        remove_glow(mat)
    out = _output(nt)
    if out is None:
        return "skipped"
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
    return "added"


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


def clean_groups():
    for g in [g for g in bpy.data.node_groups if g.name.startswith(TAG) and g.users == 0]:
        bpy.data.node_groups.remove(g)


def apply_glow(arm):
    """Add (or refresh) the glow on every material of the character. Returns {status: count}."""
    add_props(arm)
    group = glow_group()
    counts = {}
    mats = materials_of(arm)
    for m in mats:
        s = add_glow(m, group, arm)
        counts[s] = counts.get(s, 0) + 1
    clean_groups()
    return counts


def strip_glow(arm):
    n = sum(remove_glow(m) > 0 for m in materials_of(arm))
    clean_groups()
    return n


# ---------------------------------------------------------------- bloom

def _comp_tree(scene, create=False):
    if create and not scene.use_nodes:
        scene.use_nodes = True
    return scene.node_tree if scene.use_nodes else None


def bloom_node(scene):
    nt = _comp_tree(scene)
    return nt.nodes.get(BLOOM) if nt else None


def _set(node, name, value):
    """Glare settings are sockets since Blender 4.4, node properties before."""
    if name.title() in node.inputs:
        node.inputs[name.title()].default_value = value
    elif hasattr(node, name.lower()):
        setattr(node, name.lower(), value)


def add_bloom(scene):
    if bloom_node(scene):
        return bloom_node(scene)
    nt = _comp_tree(scene, create=True)
    comp = next((n for n in nt.nodes if n.bl_idname == 'CompositorNodeComposite'), None)
    if comp is None:
        comp = nt.nodes.new('CompositorNodeComposite')
    img = comp.inputs["Image"]
    src = img.links[0].from_socket if img.is_linked else None
    if src is None:
        rl = next((n for n in nt.nodes if n.bl_idname == 'CompositorNodeRLayers'), None) \
            or nt.nodes.new('CompositorNodeRLayers')
        src = rl.outputs["Image"]
    glare = nt.nodes.new('CompositorNodeGlare')
    glare.name = glare.label = BLOOM
    glare.glare_type = 'BLOOM'
    _set(glare, "threshold", 1.0)   # only what is brighter than white: the glow, not lit skin
    _set(glare, "strength", 0.5)
    _set(glare, "size", 0.6)
    glare.location = (comp.location.x, comp.location.y + 220)
    comp.location.x += 220
    nt.links.new(src, glare.inputs["Image"])
    for lk in list(src.links):  # Composite and anything else that took the plain image (e.g. the Viewer)
        if lk.to_node not in (glare,) and lk.to_node.bl_idname in ('CompositorNodeComposite', 'CompositorNodeViewer'):
            nt.links.new(glare.outputs["Image"], lk.to_socket)
    nt.links.new(glare.outputs["Image"], img)
    return glare


def remove_bloom(scene):
    node = bloom_node(scene)
    if node is None:
        return False
    nt = scene.node_tree
    src = node.inputs["Image"].links[0].from_socket if node.inputs["Image"].is_linked else None
    dests = [lk.to_socket for lk in node.outputs["Image"].links]
    nt.nodes.remove(node)
    if src:
        for d in dests:
            nt.links.new(src, d)
    return True


def show_compositor_in_viewports(screen):
    """Bloom is a compositor effect: let 3D views show it in Material Preview / Rendered."""
    n = 0
    for area in (screen.areas if screen else ()):
        if area.type == 'VIEW_3D':
            for sp in area.spaces:
                if sp.type == 'VIEW_3D' and sp.shading.use_compositor == 'DISABLED':
                    sp.shading.use_compositor = 'ALWAYS'
                    n += 1
    return n


# ---------------------------------------------------------------- operators

class RIGSMITH_OT_glow_add(bpy.types.Operator):
    """Add a rim glow to every material of this character, with sliders you can keyframe"""
    bl_idname = "rigsmith.glow_add"
    bl_label = "Add Rim Glow"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return character(context) is not None

    def execute(self, context):
        arm = character(context)
        counts = apply_glow(arm)
        total = sum(counts.values())
        if not total:
            self.report({'WARNING'}, f"{arm.name} has no meshes with node materials")
            return {'CANCELLED'}
        msg = f"Rim glow on {arm.name}: {total} materials"
        shared = shared_materials(arm)
        if shared:
            self.report({'WARNING'}, msg + f". Also used by other objects (they glow too): {', '.join(shared)}")
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


class RIGSMITH_OT_glow_remove(bpy.types.Operator):
    """Take the rim glow off this character's materials (the sliders and their keyframes stay)"""
    bl_idname = "rigsmith.glow_remove"
    bl_label = "Remove Rim Glow"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return character(context) is not None

    def execute(self, context):
        arm = character(context)
        n = strip_glow(arm)
        self.report({'INFO'}, f"Rim glow removed from {n} materials of {arm.name}")
        return {'FINISHED'}


class RIGSMITH_OT_bloom_add(bpy.types.Operator):
    """Add a Bloom glare to the scene compositor, so bright glows bleed outward"""
    bl_idname = "rigsmith.bloom_add"
    bl_label = "Add Bloom"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        add_bloom(context.scene)
        show_compositor_in_viewports(context.screen)
        self.report({'INFO'}, "Bloom added. It shows in Material Preview and Rendered view")
        return {'FINISHED'}


class RIGSMITH_OT_bloom_remove(bpy.types.Operator):
    """Remove the Bloom glare from the scene compositor"""
    bl_idname = "rigsmith.bloom_remove"
    bl_label = "Remove Bloom"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        remove_bloom(context.scene)
        return {'FINISHED'}


# ---------------------------------------------------------------- panels

class _Props:
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "object"


class RIGSMITH_PT_effects(_Props, bpy.types.Panel):
    bl_label = "Rigsmith Effects"

    @classmethod
    def poll(cls, context):
        return character(context) is not None

    def draw(self, context):
        arm = character(context)
        if arm is not context.object:
            self.layout.label(text=f"Character: {arm.name}", icon='OUTLINER_OB_ARMATURE')


class RIGSMITH_PT_rim_glow(_Props, bpy.types.Panel):
    bl_label = "Rim Glow"
    bl_parent_id = "RIGSMITH_PT_effects"

    def draw(self, context):
        layout = self.layout
        arm = character(context)
        if arm is None:
            return
        if not has_glow(arm):
            row = layout.row()
            row.scale_y = 1.4
            row.operator("rigsmith.glow_add", icon='LIGHT_SUN')
            return
        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = True  # the keyframe dot next to each slider
        for key, text in (("glow", "Amount"), ("glow_strength", "Brightness"),
                          ("glow_width", "Width"), ("glow_color", "Color")):
            if key in arm:
                col.prop(arm, f'["{key}"]', text=text)
        row = layout.row(align=True)
        row.operator("rigsmith.glow_add", text="Refresh", icon='FILE_REFRESH')
        row.operator("rigsmith.glow_remove", text="Remove", icon='TRASH')


class RIGSMITH_PT_bloom(_Props, bpy.types.Panel):
    bl_label = "Bloom (whole scene)"
    bl_parent_id = "RIGSMITH_PT_effects"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        node = bloom_node(context.scene)
        if node is None:
            layout.operator("rigsmith.bloom_add", icon='SHADING_RENDERED')
            layout.label(text="Makes the glow bleed outward like an aura", icon='INFO')
            return
        col = layout.column()
        col.use_property_split = True
        for name in ("Strength", "Threshold", "Size"):
            if name in node.inputs:
                col.prop(node.inputs[name], "default_value", text=name)
            elif hasattr(node, name.lower()):
                col.prop(node, name.lower(), text=name)
        layout.operator("rigsmith.bloom_remove", text="Remove", icon='TRASH')


classes = (RIGSMITH_OT_glow_add, RIGSMITH_OT_glow_remove, RIGSMITH_OT_bloom_add, RIGSMITH_OT_bloom_remove,
           RIGSMITH_PT_effects, RIGSMITH_PT_rim_glow, RIGSMITH_PT_bloom)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
