"""Goo strands: clear, sticky strings between two surfaces, that stretch, sag, wobble and snap.

Built for speed. Python only runs once, to choose where the strands stick. After that everything is a
Geometry Nodes group:
  * Each strand is two points (its two halves), stuck to a triangle of each surface by vertex index and
    weights, so following a deforming character costs six position lookups per strand and no searching.
  * A small simulation zone holds one spring per strand (the same idea as the hair: carry momentum,
    pull back to the posed place, lose energy), solved exactly so it is stable at any frame rate.
  * The tubes are only drawn from those points afterwards, so the cache or bake stays tiny.

Halves run from their own surface to the strand's middle. While a strand is whole its two halves compute
the same middle and meet there; once it snaps they part and shrink back to their own side.
"""
from __future__ import annotations

import random
from contextlib import contextmanager, nullcontext

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import drops
from .dynamics import _fcurves
from .focus import geometry_off, mark
from .nodes import Nodes

GROUP = "PS Goo Strands v2"
MATERIAL = "PS Goo"
TAG = "physicssmith_goo"
MODIFIER = "Goo Strands"
HOME = "physicssmith_goo_home"  # on each goo object: the settings it was made with that depend on the scene
COLOR = (0.25, 0.65, 0.95)
CLOUD = 0.5  # how much body the liquid has of its own: 0 = only tints what's behind it
SIZES = {"Thickness": 0.11, "Snap Distance": 5.0}  # times the size of the sticky patch

# (name, socket type, default, min, max, subtype, description); None = no limit
INPUTS = [
    ("Surface A", 'NodeSocketObject', None, None, None, None, "First surface the strands stick to"),
    ("Surface B", 'NodeSocketObject', None, None, None, None, "Second surface the strands stick to"),
    ("Material", 'NodeSocketMaterial', None, None, None, None, ""),
    ("Stick Frame", 'NodeSocketInt', 1, None, None, None, "The strands appear on this frame, stuck to both surfaces"),
    ("Amount", 'NodeSocketFloat', 1.0, 0.0, 1.0, 'FACTOR', "How many of the strands to show"),
    ("Thickness", 'NodeSocketFloat', 0.01, 0.0, None, 'DISTANCE', "Strand radius before it stretches thin"),
    ("Snap Distance", 'NodeSocketFloat', 0.5, 0.0, None, 'DISTANCE',
     "How far a strand stretches before it snaps. Each one varies a little"),
    ("Sag", 'NodeSocketFloat', 1.0, 0.0, 3.0, None, "How much strands hang down, most when they have gone slack"),
    ("Firmness", 'NodeSocketFloat', 2.5, 0.2, 12.0, None, "Wobbles per second. Low = slow and heavy, high = tight"),
    ("Damping", 'NodeSocketFloat', 0.2, 0.0, 0.95, 'FACTOR', "How fast the wobble dies down"),
    ("Clump", 'NodeSocketFloat', 0.7, 0.0, 1.0, 'FACTOR', "How much neighbouring strands run together in the middle"),
    ("Beads", 'NodeSocketFloat', 0.5, 0.0, 2.0, None, "Uneven, droplet-like thickness along the strand"),
    ("Sticky Ends", 'NodeSocketFloat', 2.0, 0.0, 6.0, None, "How much the strand widens where it sticks"),
    ("Detail", 'NodeSocketInt', 10, 3, 32, None, "Segments per half strand. Lower is faster"),
    ("Sides", 'NodeSocketInt', 8, 3, 16, None, "Sides around the strand. Lower is faster"),
    ("Drips", 'NodeSocketFloat', 0.0, 0.0, 1.0, 'FACTOR',
     "Drops fall from torn and sagging strands, land on what is below and slide down. 0 = none"),
    ("Splash", 'NodeSocketFloat', 0.0, 0.0, 1.0, 'FACTOR',
     "Drops fly out when the two surfaces smack together. The harder the hit, the more. 0 = none"),
    ("Gravity", 'NodeSocketFloat', 9.81, 0.0, None, None, "How fast loose drops fall. Set from the character's size"),
]


# --- node group ---------------------------------------------------------------------------------

def node_group():
    old = bpy.data.node_groups.get(GROUP)
    if old:
        return old
    t = bpy.data.node_groups.new(GROUP, 'GeometryNodeTree')
    t.is_modifier = True
    t.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    t.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    for name, kind, default, lo, hi, sub, desc in INPUTS:
        s = t.interface.new_socket(name, in_out='INPUT', socket_type=kind)
        s.description = desc
        if sub:
            s.subtype = sub
        if default is not None:
            s.default_value = default
        if lo is not None:
            s.min_value = lo
        if hi is not None:
            s.max_value = hi
        s.hide_in_modifier = name == "Gravity"
    b = Nodes(t)
    gin = t.nodes.new('NodeGroupInput').outputs
    I = {name: gin[name] for name, *_ in INPUTS}
    down = (0.0, 0.0, -1.0)
    thick = b.m('MAXIMUM', I["Thickness"], 1e-6)

    # Where each strand is stuck: three vertices and weights on each surface.
    pos = b.add('GeometryNodeInputPosition')

    def anchor(ob, key):
        info = t.nodes.new('GeometryNodeObjectInfo')
        info.transform_space = 'ORIGINAL'
        b.put(info.inputs["Object"], ob)
        p = [b.add('FunctionNodeTransformPoint',
                   b.add('GeometryNodeSampleIndex', info.outputs["Geometry"], pos, b.attr(f"{key}{i}", 'INT'),
                         data_type='FLOAT_VECTOR', domain='POINT'),
                   info.outputs["Transform"]) for i in range(3)]
        w = b.add('ShaderNodeSeparateXYZ', b.attr(f"{key}w", 'FLOAT_VECTOR')).node.outputs
        at = b.v('ADD', b.v('ADD', b.scale(p[0], w[0]), b.scale(p[1], w[1])), b.scale(p[2], w[2]))
        n = b.v('NORMALIZE', b.v('CROSS_PRODUCT', b.v('SUBTRACT', p[1], p[0]), b.v('SUBTRACT', p[2], p[0])))
        return at, n
    at_a, n_a = anchor(I["Surface A"], "a")
    at_b, n_b = anchor(I["Surface B"], "b")
    side = b.m('GREATER_THAN', b.attr("side"), 0.5)
    rnd = b.attr("rnd")
    mine = b.switch(side, at_a, at_b, 'VECTOR')
    other = b.switch(side, at_b, at_a, 'VECTOR')
    normal = b.switch(side, n_a, n_b, 'VECTOR')
    gap = b.v('SUBTRACT', at_b, at_a)
    L = b.length(gap)
    centre = b.scale(b.v('ADD', at_a, at_b), 0.5)
    snap_at = b.m('MULTIPLY', I["Snap Distance"], b.m('MULTIPLY_ADD', rnd, 0.6, 0.7))
    frame = b.frame()
    stuck = b.m('GREATER_THAN', frame, b.m('SUBTRACT', I["Stick Frame"], 0.5))

    # --- simulation: one spring per strand -----------------------------------------------------
    geo = gin["Geometry"]
    geo = b.store(geo, "mid", centre, 'FLOAT_VECTOR')
    geo = b.store(geo, "vel", (0.0, 0.0, 0.0), 'FLOAT_VECTOR')
    geo = b.store(geo, "rest", L)
    geo = b.store(geo, "broken", 0.0)
    geo = b.store(geo, "age", 0.0)
    for name in drops.WHEN:
        geo = b.store(geo, name, L if name == "gap" else 0.0)
    sin_, sout = t.nodes.new('GeometryNodeSimulationInput'), t.nodes.new('GeometryNodeSimulationOutput')
    sin_.pair_with_output(sout)
    t.links.new(geo, sin_.inputs["Geometry"])
    dt = sin_.outputs["Delta Time"]
    mid, vel, rest = b.attr("mid", 'FLOAT_VECTOR'), b.attr("vel", 'FLOAT_VECTOR'), b.attr("rest")

    broken = b.m('MULTIPLY', stuck, b.m('MAXIMUM', b.attr("broken"), b.m('GREATER_THAN', L, snap_at)))
    age = b.m('MULTIPLY', broken, b.m('ADD', b.attr("age"), dt))
    # A stretched strand stays long for a while (slack), then slowly draws itself in again.
    slack = b.m('MAXIMUM', L, b.m('ADD', L, b.m('MULTIPLY', b.m('SUBTRACT', rest, L),
                                                b.m('EXPONENT', b.m('MULTIPLY', dt, -0.7)))))
    length = b.switch(b.m('GREATER_THAN', broken, 0.5), b.switch(stuck, L, slack), rest)
    axis = b.v('NORMALIZE', gap)
    across = b.v('SUBTRACT', down, b.scale(axis, b.dot(down, axis)))
    droop = b.m('MULTIPLY', I["Sag"], b.m('ADD', b.m('MULTIPLY', L, 0.06), b.m('MULTIPLY', 0.45, b.m(
        'SQRT', b.m('MAXIMUM', 0.0, b.m('SUBTRACT', b.m('MULTIPLY', length, length), b.m('MULTIPLY', L, L)))))))
    whole_goal = b.v('ADD', centre, b.scale(across, droop))
    # Snapped: each half shrinks to a short drop hanging off its own surface.
    hang = b.v('NORMALIZE', b.v('ADD', b.scale(normal, 0.6), down))
    shrink = b.m('MULTIPLY_ADD', b.m('EXPONENT', b.m('MULTIPLY', age, -5.0)), 0.42, 0.02)
    stub = b.m('MAXIMUM', b.m('MULTIPLY', rest, shrink), b.m('MULTIPLY', thick, 4.0))
    torn_goal = b.v('ADD', mine, b.scale(hang, stub))
    goal = b.switch(b.m('GREATER_THAN', broken, 0.5), whole_goal, torn_goal, 'VECTOR')

    # Damped spring toward the goal, solved exactly over the time step: can't blow up at any setting.
    w0 = b.m('MULTIPLY', I["Firmness"], 6.283185)
    decay = b.m('MULTIPLY', I["Damping"], w0)
    wd = b.m('MULTIPLY', w0, b.m('SQRT', b.m('SUBTRACT', 1.0, b.m('MULTIPLY', I["Damping"], I["Damping"]))))
    fade = b.m('EXPONENT', b.m('MULTIPLY', b.m('MULTIPLY', decay, dt), -1.0))
    c, s = b.m('COSINE', b.m('MULTIPLY', wd, dt)), b.m('DIVIDE', b.m('SINE', b.m('MULTIPLY', wd, dt)), wd)
    off = b.v('SUBTRACT', mid, goal)
    off1 = b.scale(b.v('ADD', b.scale(off, c), b.scale(b.v('ADD', vel, b.scale(off, decay)), s)), fade)
    vel1 = b.scale(b.v('SUBTRACT', b.scale(vel, c), b.scale(b.v(
        'ADD', b.scale(off, b.m('MULTIPLY', w0, w0)), b.scale(vel, decay)), s)), fade)
    # Never swing further than the strand is long.
    reach = b.m('ADD', b.m('MULTIPLY', length, 0.5), thick)
    far = b.length(off1)
    keep = b.m('DIVIDE', b.m('MINIMUM', far, reach), b.m('MAXIMUM', far, 1e-9))
    new_mid = b.v('ADD', goal, b.scale(off1, keep))
    new_mid = b.switch(stuck, centre, new_mid, 'VECTOR')
    new_vel = b.scale(vel1, b.m('MULTIPLY', keep, stuck))

    when = drops.when(b, stuck, broken, age, L, side, thick, I)

    # All new values are read from the old state first, then written.
    cap = t.nodes.new('GeometryNodeCaptureAttribute')
    cap.domain = 'POINT'
    for kind, name, value in (('VECTOR', "mid", new_mid), ('VECTOR', "vel", new_vel), ('FLOAT', "rest", length),
                              ('FLOAT', "broken", broken), ('FLOAT', "age", age),
                              *(('FLOAT', name, when[name]) for name in drops.WHEN)):
        cap.capture_items.new(kind, name)
        t.links.new(value, cap.inputs[name])
    t.links.new(sin_.outputs["Geometry"], cap.inputs["Geometry"])
    g = cap.outputs["Geometry"]
    for name, kind in (("mid", 'FLOAT_VECTOR'), ("vel", 'FLOAT_VECTOR'), ("rest", 'FLOAT'), ("broken", 'FLOAT'),
                       ("age", 'FLOAT'), *((name, 'FLOAT') for name in drops.WHEN)):
        g = b.store(g, name, cap.outputs[name], kind)
    t.links.new(g, sout.inputs["Geometry"])

    # --- drawing: points -> curves -> tubes ----------------------------------------------------
    geo = sout.outputs["Geometry"]
    # Loose drops start from the strands' state. Without either slider there is nothing to work out.
    some = b.m('GREATER_THAN', b.m('ADD', I["Drips"], I["Splash"]), 0.0)
    source = b.store(b.store(geo, "spot", mine, 'FLOAT_VECTOR'), "out", normal, 'FLOAT_VECTOR')
    loose = drops.add(b, b.switch(some, None, source, 'GEOMETRY'), I, thick)
    hide = b.m('MAXIMUM', b.m('SUBTRACT', 1.0, stuck), b.m('GREATER_THAN', b.attr("order"), I["Amount"]))
    # Strands run together with their group's leading strand as they stretch, while both are whole.
    lead = b.attr("lead", 'INT')
    lead_mid = b.add('GeometryNodeFieldAtIndex', b.attr("mid", 'FLOAT_VECTOR'), lead, data_type='FLOAT_VECTOR',
                     domain='POINT')
    lead_broken = b.add('GeometryNodeFieldAtIndex', b.attr("broken"), lead, data_type='FLOAT', domain='POINT')
    whole = b.m('SUBTRACT', 1.0, b.m('MAXIMUM', b.attr("broken"), lead_broken), clamp=True)
    stretch = b.smooth(b.m('DIVIDE', L, b.m('MAXIMUM', I["Snap Distance"], 1e-6)), 0.05, 0.4)
    pull = b.m('MULTIPLY', b.m('MULTIPLY', I["Clump"], whole),
               b.m('MULTIPLY', stretch, b.m('SUBTRACT', 1.25, b.m('MULTIPLY', rnd, 0.7))), clamp=True)
    c2 = t.nodes.new('GeometryNodeCaptureAttribute')
    c2.domain = 'POINT'
    c2.capture_items.new('VECTOR', "mid")
    t.links.new(b.mixv(pull, b.attr("mid", 'FLOAT_VECTOR'), lead_mid), c2.inputs["mid"])
    t.links.new(geo, c2.inputs["Geometry"])
    geo, mid = c2.outputs["Geometry"], c2.outputs["mid"]
    geo = b.add('GeometryNodeDeleteGeometry', geo, hide, domain='POINT', mode='ALL')
    geo = b.add('GeometryNodeMeshToPoints', geo)
    torn = b.m('GREATER_THAN', b.attr("broken"), 0.5)
    fresh = b.smooth(b.attr("age"), 0.0, 0.12)
    # Everything that depends on the surfaces is worked out once per half, not once per drawn point.
    root = b.v('SUBTRACT', mine, b.scale(normal, b.m('MULTIPLY', thick, 0.5)))
    far_end = b.mixv(b.m('MULTIPLY', torn, fresh), b.v('SUBTRACT', other, b.scale(
        b.switch(side, n_b, n_a, 'VECTOR'), b.m('MULTIPLY', thick, 0.5))), b.v('SUBTRACT', b.scale(mid, 2.0), root))
    cap = t.nodes.new('GeometryNodeCaptureAttribute')
    cap.domain = 'POINT'
    thin = b.m('SQRT', b.m('DIVIDE', b.m('MULTIPLY', I["Snap Distance"], 0.15),
                           b.m('MULTIPLY_ADD', I["Snap Distance"], 0.15, L)))
    thin = b.m('MULTIPLY', b.m('MULTIPLY', thick, thin), b.attr("fat"))
    neck = b.m('MULTIPLY', b.smooth(b.m('DIVIDE', L, b.m('MAXIMUM', snap_at, 1e-6)), 0.7, 1.0),
               b.m('SUBTRACT', 1.0, torn))
    show = b.m('MAXIMUM', b.smooth(L, 0.0, b.m('MULTIPLY', thick, 3.0)), torn)
    items = (('VECTOR', "root", root), ('VECTOR', "far", far_end), ('FLOAT', "thin", thin), ('FLOAT', "neck", neck),
             ('FLOAT', "show", show), ('FLOAT', "tip", b.m('MULTIPLY', torn, fresh)), ('FLOAT', "full", b.attr("drip")),
             ('FLOAT', "half", b.length(b.v('SUBTRACT', mid, root))), ('INT', "id", b.add('GeometryNodeInputIndex')))
    for kind, name, value in items:
        cap.capture_items.new(kind, name)
        t.links.new(value, cap.inputs[name])
    t.links.new(geo, cap.inputs["Geometry"])
    C = cap.outputs

    dup = b.add('GeometryNodeDuplicateElements', C["Geometry"], None, I["Detail"], domain='POINT').node
    even = b.m('DIVIDE', dup.outputs["Duplicate Index"], b.m('SUBTRACT', I["Detail"], 1.0))
    # f: 0 at the surface .. 1 in the middle, with the points gathered at the round ends where they matter.
    f = b.m('POWER', even, 1.8)
    f = b.m('ADD', f, b.m('MULTIPLY', C["tip"], b.m('SUBTRACT', b.smooth(even, 0.0, 1.0), f)))
    u = b.m('MULTIPLY', f, 0.5)
    iu = b.m('SUBTRACT', 1.0, u)
    ctrl = b.v('SUBTRACT', b.scale(mid, 2.0), b.scale(b.v('ADD', C["root"], C["far"]), 0.5))
    path = b.v('ADD', b.v('ADD', b.scale(C["root"], b.m('MULTIPLY', iu, iu)),
                          b.scale(ctrl, b.m('MULTIPLY', b.m('MULTIPLY', u, iu), 2.0))),
               b.scale(C["far"], b.m('MULTIPLY', u, u)))
    # Beads use the position along the whole strand, so both halves agree in the middle.
    along = b.switch(side, u, iu)
    noise = t.nodes.new('ShaderNodeTexNoise')
    noise.noise_dimensions = '1D'
    b.put(noise.inputs["W"], b.m('ADD', b.m('MULTIPLY', along, 9.0), b.m('MULTIPLY', rnd, 137.0)))
    noise.inputs["Scale"].default_value = 1.0
    noise.inputs["Detail"].default_value = 0.0
    bead = b.m('MULTIPLY_ADD', b.m('MULTIPLY', b.smooth(noise.outputs[0], 0.45, 0.75), I["Beads"]), 1.4, 1.0)
    from_root = b.m('DIVIDE', b.m('MULTIPLY', f, C["half"]), b.m('MULTIPLY', thick, 4.0))
    flare = b.m('MULTIPLY', b.m('MULTIPLY', thick, I["Sticky Ends"]), b.m('EXPONENT', b.m('MULTIPLY', from_root, -1.0)))
    necked = b.m('SUBTRACT', 1.0, b.m('MULTIPLY', b.m('MULTIPLY', C["neck"], 0.6), b.m('MULTIPLY', f, f)))
    x = b.m('DIVIDE', b.m('SUBTRACT', f, 0.8), 0.16)
    drop = b.m('MULTIPLY', b.m('MULTIPLY', thick, b.m('MULTIPLY_ADD', C["full"], 1.3, 0.7)), b.m('EXPONENT', b.m('MULTIPLY', b.m('MULTIPLY', x, x), -1.0)))
    radius = b.m('ADD', b.m('MULTIPLY', b.m('MULTIPLY', C["thin"], bead), necked),
                 b.m('ADD', flare, b.m('MULTIPLY', drop, C["tip"])))
    # Both ends close like a drop: at the surface always, in the middle only once snapped.
    dome = b.m('SUBTRACT', 1.0, b.m('DIVIDE', b.m('MULTIPLY', f, C["half"]),
                                    b.m('MULTIPLY', thick, b.m('MULTIPLY_ADD', I["Sticky Ends"], 0.8, 0.5))), clamp=True)
    close = b.m('SUBTRACT', 1.0, b.m('MULTIPLY', C["tip"], b.m('POWER', f, 8.0)))
    close = b.m('MULTIPLY', close, b.m('SUBTRACT', 1.0, b.m('MULTIPLY', dome, dome)))
    radius = b.m('MULTIPLY', b.m('MULTIPLY', radius, b.m('SQRT', close)), C["show"])

    setp = t.nodes.new('GeometryNodeSetPosition')
    t.links.new(dup.outputs["Geometry"], setp.inputs["Geometry"])
    t.links.new(path, setp.inputs["Position"])
    geo = b.store(setp.outputs[0], "goo_radius", radius)
    geo = b.store(geo, "goo_f", f)
    curves = b.add('GeometryNodePointsToCurves', geo, C["id"], f)
    rad = b.attr("goo_radius")
    circle = t.nodes.new('GeometryNodeCurvePrimitiveCircle')
    b.put(circle.inputs["Resolution"], I["Sides"])
    [s for s in circle.inputs if s.name == "Radius" and s.enabled][0].default_value = 1.0
    tube = t.nodes.new('GeometryNodeCurveToMesh')
    if "Scale" in tube.inputs:  # Blender 4.5+
        t.links.new(rad, tube.inputs["Scale"])
    else:
        curves = b.add('GeometryNodeSetCurveRadius', curves, None, rad)
    t.links.new(curves, tube.inputs["Curve"])
    t.links.new(circle.outputs["Curve"], tube.inputs["Profile Curve"])
    geo = b.add('GeometryNodeSetShadeSmooth', tube.outputs["Mesh"], None, True)
    geo = b.add('GeometryNodeSetMaterial', geo, None, I["Material"])
    join = t.nodes.new('GeometryNodeJoinGeometry')
    t.links.new(b.switch(some, None, loose, 'GEOMETRY'), join.inputs[0])
    t.links.new(geo, join.inputs[0])
    t.links.new(join.outputs[0], t.nodes.new('NodeGroupOutput').inputs["Geometry"])
    return t


# --- material -----------------------------------------------------------------------------------

def _slider(node, name, value):
    """Make this Mix node a 0 to 1 setting: it passes its factor on. (A Value node's slider runs from -10000 to
    10000, so the smallest drag goes from nothing to everything.)"""
    node.data_type = 'FLOAT'
    node.name = node.label = name
    factor, a, b = (next(s for s in node.inputs if s.identifier == i) for i in ("Factor_Float", "A_Float", "B_Float"))
    factor.default_value, a.default_value, b.default_value = min(max(value, 0.0), 1.0), 0.0, 1.0
    return node.outputs[0]


def material(color=COLOR, into=None, depth=1.0, cloud=CLOUD):
    """Clear, tinted and wet, without ray-traced refraction. Two layers under a sharp highlight:
    what's behind, tinted; and some body of the liquid's own ("Cloud"), which is what makes it readable on a dark
    or similar background: a little light of its own, and pale edges like the rim of a real drop.
    `into`: build it in this material instead of a new one."""
    m = into or bpy.data.materials.new(MATERIAL)
    m.use_nodes = True
    m.surface_render_method = 'BLENDED'
    m.use_transparency_overlap = False
    m.use_backface_culling = True
    m.diffuse_color = (*color, 0.4 + 0.5 * cloud)
    nt = m.node_tree
    nt.nodes.clear()
    link = nt.links.new

    def N(kind, **props):
        n = nt.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = (((len(nt.nodes) - 1) // 3) * 220, -((len(nt.nodes) - 1) % 3) * 200)
        return n

    def edge(scale, base, strength):
        """(scale * how edge-on the surface is + base) * strength, 0 to 1."""
        more = N('ShaderNodeMath', operation='MULTIPLY_ADD')
        link(facing.outputs["Facing"], more.inputs[0])
        more.inputs[1].default_value, more.inputs[2].default_value = scale, base
        amount = N('ShaderNodeMath', operation='MULTIPLY', use_clamp=True)
        link(more.outputs[0], amount.inputs[0])
        if strength is None:
            amount.inputs[1].default_value = 1.0
        else:
            link(strength, amount.inputs[1])
        return amount.outputs[0]

    def blend(fac, a, b):
        """Two colors; a socket or a value each."""
        n = N('ShaderNodeMix', data_type='RGBA')
        link(fac, n.inputs["Factor"])
        for sock, v in zip([x for x in n.inputs if x.name in "AB" and x.type == 'RGBA'], (a, b)):
            if isinstance(v, bpy.types.NodeSocket):
                link(v, sock)
            else:
                sock.default_value = v
        return [x for x in n.outputs if x.type == 'RGBA'][0]

    def shader(fac, a, b):
        n = N('ShaderNodeMixShader')
        for x, sock in zip((fac, a, b), n.inputs):
            link(x, sock)
        return n.outputs[0]

    white = (1.0, 1.0, 1.0, 1.0)
    tint = N('ShaderNodeRGB', name="Tint", label="Tint")
    tint.outputs[0].default_value = (*color, 1.0)
    tint = tint.outputs[0]
    depth = _slider(N('ShaderNodeMix'), "Depth", depth)  # how strongly it colors what's behind
    cloud = _slider(N('ShaderNodeMix'), "Cloud", cloud)
    facing = N('ShaderNodeLayerWeight')
    facing.inputs["Blend"].default_value = 0.35
    clear = N('ShaderNodeBsdfTransparent')
    link(blend(edge(1.2, 0.45, depth), white, tint), clear.inputs["Color"])
    rim = edge(1.1, 0.0, None)
    pale = blend(rim, tint, white)
    lit = N('ShaderNodeBsdfDiffuse')
    link(pale, lit.inputs["Color"])
    glow = N('ShaderNodeEmission')
    link(pale, glow.inputs["Color"])
    shine = N('ShaderNodeMath', operation='MULTIPLY_ADD')  # brightest at the rim, so it stands out from its own color
    link(rim, shine.inputs[0])
    shine.inputs[1].default_value, shine.inputs[2].default_value = 0.6, 0.25
    link(shine.outputs[0], glow.inputs["Strength"])
    body = N('ShaderNodeAddShader')
    link(lit.outputs[0], body.inputs[0])
    link(glow.outputs[0], body.inputs[1])
    wet = N('ShaderNodeBsdfAnisotropic')
    wet.inputs["Roughness"].default_value = 0.08
    wet.inputs["Color"].default_value = white
    fresnel = N('ShaderNodeFresnel')
    fresnel.inputs["IOR"].default_value = 1.5
    liquid = shader(edge(1.5, 0.25, cloud), clear.outputs[0], body.outputs[0])
    out = N('ShaderNodeOutputMaterial')
    link(shader(fresnel.outputs[0], liquid, wet.outputs[0]), out.inputs["Surface"])
    return m


# --- choosing where to stick --------------------------------------------------------------------

# Modifiers that keep the mesh's own vertices first and in order, so a strand can hold on to the mesh's
# own vertices whatever the viewport and render subdivision levels are.
_KEEPS_ORDER = {'ARMATURE', 'CAST', 'CLOTH', 'COLLISION', 'CORRECTIVE_SMOOTH', 'CURVE', 'DATA_TRANSFER', 'DISPLACE',
                'HOOK', 'LAPLACIANDEFORM', 'LAPLACIANSMOOTH', 'LATTICE', 'MESH_DEFORM', 'MULTIRES',
                'NORMAL_EDIT', 'SHRINKWRAP', 'SIMPLE_DEFORM', 'SMOOTH', 'SOFT_BODY', 'SOLIDIFY', 'SUBSURF',
                'SURFACE_DEFORM', 'UV_PROJECT', 'UV_WARP', 'VERTEX_WEIGHT_EDIT', 'VERTEX_WEIGHT_MIX',
                'VERTEX_WEIGHT_PROXIMITY', 'WARP', 'WAVE', 'WEIGHTED_NORMAL'}


def part_groups(ob, name, children=True) -> set[str]:
    """The vertex groups that make up a body part: the group itself and, when it belongs to a bone, those of
    the bones below it (a hand's own group is just the palm; the fingers hang from it)."""
    if name not in ob.vertex_groups:
        raise ValueError(f"{ob.name} has no vertex group called {name!r}")
    names = {name}
    if children:
        for md in ob.modifiers:
            if md.type == 'ARMATURE' and md.object and name in md.object.data.bones:
                names |= {b.name for b in md.object.data.bones[name].children_recursive}
    return names & set(ob.vertex_groups.keys())


class Surface:
    """Triangles of a mesh object as they are on screen now, in world space, with the vertex indices the
    node group will look up. Optionally only some of it: chosen polygons, or the vertex groups in `groups`.

    `paint` is each triangle's weight in those groups, 1 at its strongest: more weight gets more strands.
    `core` marks the triangles that are well painted at every corner, not just at the edge of the paint."""

    def __init__(self, ob, polygons=None, groups=None):
        self.ob = ob
        dg = bpy.context.evaluated_depsgraph_get()
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh(preserve_all_data_layers=True, depsgraph=dg)
        try:
            self.keeps_order = all(md.type in _KEEPS_ORDER for md in ob.modifiers if md.show_viewport or md.show_render) \
                and len(me.vertices) >= len(ob.data.vertices)
            src = ob.data if self.keeps_order else me
            if polygons is not None and not self.keeps_order:
                raise ValueError(f"{ob.name} has a modifier that rebuilds its mesh, so selected faces can't be used. "
                                 "Use two objects instead")
            co = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)[:len(src.vertices)]
            mw = np.array(ob.matrix_world, np.float32)
            self.co = co @ mw[:3, :3].T + mw[:3, 3]
            src.calc_loop_triangles()
            n = len(src.loop_triangles)
            tri, poly = np.empty(n * 3, np.int32), np.empty(n, np.int32)
            src.loop_triangles.foreach_get("vertices", tri)
            src.loop_triangles.foreach_get("polygon_index", poly)
            tri = tri.reshape(-1, 3)
            self.tris = tri[np.isin(poly, list(polygons))] if polygons is not None else tri
            self.paint, self.core = np.ones(len(self.tris)), np.ones(len(self.tris), bool)
            if groups:
                index = {ob.vertex_groups[g].index for g in groups}
                weight = np.array([sum(g.weight for g in v.groups if g.group in index) for v in src.vertices])
                inside = weight[self.tris]
                keep = (inside > 0.05).all(axis=1)  # fainter than that is leftovers, not paint
                self.tris, inside = self.tris[keep], inside[keep]
                if len(self.tris):
                    self.core = (inside >= 0.5 * inside.max()).all(axis=1)
                    self.paint = inside.mean(axis=1)
                    self.paint /= self.paint.max()
                    if not self.core.any():  # thinner than a face
                        self.core = self.paint >= 0.5
                else:
                    raise ValueError(f"{ob.name} has no faces in the picked part. Select the mesh that has it, "
                                     "such as the body")
        finally:
            ev.to_mesh_clear()
        if not len(self.tris):
            raise ValueError(f"{ob.name} has no faces to stick to")
        self._trees = {}

    def keep(self, mask):
        self.tris, self.paint, self.core = self.tris[mask], self.paint[mask], self.core[mask]
        if not self.core.any():
            self.core[:] = True
        self._trees = {}

    @property
    def corners(self):
        return self.co[self.tris]

    def nearest(self, p, core=False):
        """The closest place on it, or on its well painted part: (point, triangle, distance)."""
        if core not in self._trees:
            pick = np.nonzero(self.core)[0] if core else np.arange(len(self.tris))
            used, inv = np.unique(self.tris[pick], return_inverse=True)
            self._trees[core] = BVHTree.FromPolygons(self.co[used].tolist(), inv.reshape(-1, 3).tolist()), pick
        tree, pick = self._trees[core]
        co, _, i, d = tree.find_nearest(Vector(p))
        return co, int(pick[i]), d

    def weights(self, tri, p):
        a, b, c = self.co[self.tris[tri]].astype(np.float64)
        v0, v1, v2 = b - a, c - a, np.array(p) - a
        d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
        den = d00 * d11 - d01 * d01
        if abs(den) < 1e-20:
            return (1.0, 0.0, 0.0)
        v, w = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
        return (1.0 - v - w, v, w)


def _scatter(surf, tris, count, rng):
    """`count` random points on the given triangles, by area and paint: (triangle, point)."""
    c = surf.corners[tris]
    area = np.linalg.norm(np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), axis=1) * surf.paint[tris]
    pick = rng.choice(len(tris), count, p=area / area.sum()) if area.sum() > 0 else rng.integers(len(tris), size=count)
    r1, r2 = np.sqrt(rng.random(count)), rng.random(count)
    w = np.stack([1 - r1, r1 * (1 - r2), r1 * r2], axis=1)
    return np.asarray(tris)[pick], np.einsum('ij,ijk->ik', w, c[pick])


def _spread(points, paint, count):
    """Indices of `count` well-spaced points, in an order that is well spaced at every length.

    Closer together where there is more paint: spacing goes with 1 / sqrt(paint), so half the paint is half the
    strands on the same area."""
    points, pull = np.asarray(points), np.sqrt(paint)
    middle = np.linalg.norm(points - np.average(points, axis=0, weights=paint), axis=1)
    chosen = [int(np.argmin(np.where(paint >= 0.5 * paint.max(), middle, np.inf)))]
    d = np.linalg.norm(points - points[chosen[0]], axis=1)
    while len(chosen) < min(count, len(points)):
        i = int(np.argmax(d * pull))
        if d[i] <= 0:
            break
        chosen.append(i)
        d = np.minimum(d, np.linalg.norm(points - points[i], axis=1))
    return chosen


def _by_distance(s: Surface, other: Surface):
    """Triangles of `s`, nearest first: (index, middle, size, at least this far from `other`)."""
    c = s.corners
    mid = c.mean(axis=1)
    size = np.linalg.norm(c - mid[:, None], axis=2).max(axis=1)
    lo, hi = other.corners.min(axis=(0, 1)), other.corners.max(axis=(0, 1))
    box = np.linalg.norm(np.maximum(0, np.maximum(lo - mid, mid - hi)), axis=1) - size
    for i in np.argsort(box):
        yield i, mid[i], size[i], box[i]


def _pairs(s: Surface, other: Surface, closest, limit, reach, count, rng):
    """Random points on `s`, by paint, each with the closest place on `other`: [(tri, point, tri, point, distance)]."""
    cand = []
    for i, mid, size, least in _by_distance(s, other):
        if least > closest + limit:
            break
        if other.nearest(mid)[2] - size <= (reach or closest + limit):
            cand.append(i)
    if not cand:
        return []
    out = []
    for t, p in zip(*_scatter(s, np.array(cand), max(600, count * 30), rng)):
        co, tri, d = other.nearest(p)
        if not other.core[tri]:  # the closest place is barely painted: rather stretch to a well painted one
            co2, tri2, d2 = other.nearest(p, core=True)
            if d2 <= (reach or closest + limit):
                co, tri, d = co2, tri2, d2
        out.append((t, p, tri, co, d))
    return out


def find_strands(a: Surface, b: Surface, count: int, reach: float = 0.0, seed: int = 0, patches=False):
    """Pairs of points to join: [(tri on a, point, tri on b, point)], and the size of the sticky patch.

    Two objects: where they touch or come within `reach` (0 = work it out). patches: anywhere on both.
    How close they are is judged by the well painted places, so a faint fringe can't pull the goo to itself."""
    rng = np.random.default_rng(seed)
    if patches:
        ta, pa = _scatter(a, np.arange(len(a.tris)), count * 30, rng)
        hits = [(t, p, *b.nearest(p)[1::-1]) for t, p in zip(ta, pa)]
    else:
        limit = reach or 0.03 * min(np.linalg.norm(np.ptp(s.corners, axis=(0, 1))) for s in (a, b))
        closest = np.inf
        for i, mid, size, least in _by_distance(a, b):
            if least > closest:
                break
            if a.core[i]:
                closest = min(closest, b.nearest(mid, core=True)[2])
        found = _pairs(a, b, closest, limit, reach, count, rng)
        if min(a.paint.min(), b.paint.min()) < 1:
            # On round shapes the places closest to `a` are all in one spot of `b`. Also start from `b`, or its
            # paint further out is never found.
            found += [(t, p, bt, bp, d) for bt, bp, t, p, d in _pairs(b, a, closest, limit, reach, count, rng)]
        good = [h[4] for h in found if a.core[h[0]] and b.core[h[2]]] or [h[4] for h in found]
        hits = [h[:4] for h in found if h[4] <= (reach or min(good) + limit)]
        if not hits:
            raise ValueError("The two surfaces are too far apart. Go to the frame where they touch, or raise Reach")
    # Spread out over both surfaces at once: strands may share a spot on one and be far apart on the other.
    pts = np.array([[*h[1], *h[3]] for h in hits]) / np.sqrt(2)
    paint = a.paint[[h[0] for h in hits]] * b.paint[[h[2] for h in hits]]
    mid = np.average(pts, axis=0, weights=paint)
    patch = float(np.sqrt(np.average(((pts - mid) ** 2).sum(axis=1), weights=paint))) or 0.01
    out = []
    for i in _spread(pts, paint, count):
        t, p, bt, bp = hits[i]
        # Nudge the far end, so strands lean and cross a little instead of standing like a comb.
        bp2, bt2, _ = b.nearest(Vector(bp) + Vector(rng.normal(0, 0.18 * patch, 3)), core=bool(b.core[bt]))
        out.append((int(t), p, bt2, bp2))
    return out, patch


# --- making and baking the object ----------------------------------------------------------------

def set_input(md, name, value):
    for it in md.node_group.interface.items_tree:
        if it.item_type == 'SOCKET' and it.in_out == 'INPUT' and it.name == name:
            md[it.identifier] = value
            return
    raise KeyError(name)


def input_id(md, name):
    for it in md.node_group.interface.items_tree:
        if it.item_type == 'SOCKET' and it.in_out == 'INPUT' and it.name == name:
            return it.identifier
    return None


def sources(context):
    """The mesh objects to join, active one first (goo objects don't count)."""
    obs = [o for o in getattr(context, "selected_objects", []) if o.type == 'MESH' and TAG not in o]
    return sorted(obs, key=lambda o: o != context.active_object)


def surfaces(obs):
    """The two surfaces for the selected objects and the parts picked on them."""
    if len(obs) == 2:
        return tuple(Surface(o, groups=part_groups(o, o.physicssmith_parts.part, o.physicssmith_parts.children)
                             if o.physicssmith_parts.part else None) for o in obs)
    ob, pick = obs[0], obs[0].physicssmith_parts
    if not (pick.part and pick.part_2):
        raise ValueError("Pick two parts of this mesh, or select a second mesh")
    a, b = (Surface(ob, groups=part_groups(ob, p, pick.children)) for p in (pick.part, pick.part_2))
    # Weights fade into each other between neighbours: a shared face goes to the part that has more of it. Parts that
    # are both strong on the same faces, or leave nothing for the other, really overlap.
    def key(s):
        return {tuple(t): i for i, t in enumerate(s.tris.tolist())}
    ka, kb = key(a), key(b)
    ia, ib = (np.array([k[t] for t in ka.keys() & kb.keys()], int) for k in (ka, kb))
    clash = (a.core[ia] & b.core[ib]).any()
    more = a.paint[ia] >= b.paint[ib]
    for s, lost in ((a, ia[~more]), (b, ib[more])):
        s.keep(~np.isin(np.arange(len(s.tris)), lost))
    if clash or not len(a.tris) or not len(b.tris):
        raise ValueError(f"{pick.part!r} and {pick.part_2!r} overlap on the mesh. "
                         "Pick parts further apart" + (", or turn off With Child Bones" if pick.children else ""))
    return a, b


def modifier(ob):
    if ob is None or ob.type != 'MESH' or TAG not in ob:
        return None
    return next((m for m in ob.modifiers if m.type == 'NODES' and m.node_group
                 and m.node_group.name.startswith("PS Goo Strands")), None)


def create(context, a: Surface, b: Surface, count=24, reach=0.0, seed=0, patches=False):
    """Add a goo object joining the two surfaces as they are on the current frame."""
    pairs, patch = find_strands(a, b, count, reach, seed, patches)
    n = len(pairs)
    me = bpy.data.meshes.new("Goo Strands")
    me.vertices.add(n * 2)
    me.vertices.foreach_set("co", np.array([p for t, pa, tb, pb in pairs for p in (pa, pb)], np.float32).ravel())
    rnd = random.Random(seed)
    cols = {k: [] for k in ("a0", "a1", "a2", "b0", "b1", "b2", "aw", "bw", "side", "rnd", "fat", "order", "lead")}
    # The first strands are the best spread out (see _spread), so they lead: thick, with thin ones joining them.
    leaders = np.array([pa for _, pa, _, _ in pairs[:max(1, round(n / 4))]])
    for i, (ta, pa, tb, pb) in enumerate(pairs):
        r = rnd.random()
        lead = int(np.argmin(np.linalg.norm(leaders - np.asarray(pa), axis=1)))
        fat = 1.0 + 0.6 * r if i < len(leaders) else 0.3 + 0.5 * rnd.random() ** 2
        for side in (0, 1):
            for key, surf, tri, p in (("a", a, ta, pa), ("b", b, tb, pb)):
                for j in range(3):
                    cols[f"{key}{j}"].append(int(surf.tris[tri][j]))
                cols[f"{key}w"].extend(surf.weights(tri, p))
            cols["side"].append(float(side))
            cols["lead"].append(lead * 2 + side)
            cols["fat"].append(fat)
            cols["rnd"].append(r)
            cols["order"].append((i + 0.5) / n)
    for name, vals in cols.items():
        kind = 'INT' if name[-1] in "012" or name == "lead" else 'FLOAT_VECTOR' if name[-1] == "w" else 'FLOAT'
        me.attributes.new(name, kind, 'POINT').data.foreach_set("vector" if kind == 'FLOAT_VECTOR' else "value", vals)
    ob = bpy.data.objects.new("Goo Strands", me)
    (context.collection or context.scene.collection).objects.link(ob)
    ob[TAG] = True
    ob.visible_shadow = False  # thin clear liquid hardly casts one, and EEVEE redraws shadows every frame
    ob.lock_location = ob.lock_rotation = ob.lock_scale = (True, True, True)  # it lives where its surfaces are
    md = ob.modifiers.new(MODIFIER, 'NODES')
    md.node_group = node_group()
    if hasattr(md, "bake_target"):
        md.bake_target = 'PACKED'  # a few points per frame: keep it in the .blend, no cache folder to lose
    mat = material()
    set_input(md, "Surface A", a.ob)
    set_input(md, "Surface B", b.ob)
    set_input(md, "Material", mat)
    home = {"Stick Frame": context.scene.frame_current, **{k: patch * v for k, v in SIZES.items()},
            "Gravity": drops.gravity(context, (a.ob, b.ob))}
    ob[HOME] = home
    for name, value in home.items():
        set_input(md, name, value)
    drops.refresh(context, is_goo)
    ob.update_tag()
    return ob


def is_goo(ob):
    return TAG in ob


def update_nodes(context, ob):
    """Give older goo the sliders it lacks (Drips and Splash), keeping its settings and their keyframes."""
    md = modifier(ob)
    old, new = md.node_group, node_group()
    if old == new:
        return
    clear_bake(ob)
    names = [name for name, *_ in INPUTS if input_id(md, name)]
    was = {name: input_id(md, name) for name in names}
    values = {name: md.get(key) for name, key in was.items()}
    md.node_group = new
    for name, value in values.items():
        if value is not None:
            set_input(md, name, value)
    paths = {f'modifiers["{md.name}"]["{key}"]': f'modifiers["{md.name}"]["{input_id(md, name)}"]'
             for name, key in was.items()}
    for fc in _fcurves(ob) or []:
        fc.data_path = paths.get(fc.data_path, fc.data_path)
    fall = drops.gravity(context, [o for o in (values.get("Surface A"), values.get("Surface B")) if o])
    set_input(md, "Gravity", fall)
    if HOME in ob:
        ob[HOME] = {**dict(ob[HOME]), "Gravity": fall}
    if not old.users:
        bpy.data.node_groups.remove(old)
    restart(context, ob)


def bake(context, obs, frames=None):
    """Bake these goo objects in a single run through the frames, in place of their old bakes.
    `frames`: (first, last), or None for the scene's own range."""
    for ob in obs:
        clear_bake(ob)
    drops.refresh(context, is_goo)
    if not obs:
        return
    needed = {*obs, *(o for ob in obs for o in _inputs(ob, "Surface A", "Surface B"))}
    dry = not any(_drops(ob) for ob in obs)
    needed.update(() if dry else drops.lands_on(context, is_goo))
    with (geometry_off(context, needed), _not_drawn(obs), drops.nowhere_to_land() if dry else nullcontext(),
          _range(context.scene, frames),
          context.temp_override(object=obs[0], active_object=obs[0], selected_objects=obs,
                                selected_editable_objects=obs)):
        bpy.ops.object.simulation_nodes_cache_bake(selected=True)


def _inputs(ob, *names):
    md = modifier(ob)
    return [value for name in names if (key := input_id(md, name)) and (value := md.get(key))]


def _drops(ob):
    """Whether this goo can drip or splash at any time."""
    md = modifier(ob)
    keys = [f'["{key}"]' for name in ("Drips", "Splash") if (key := input_id(md, name))]
    ad = ob.animation_data
    moving = [*(_fcurves(ob) or []), *(ad.drivers if ad else []), *(ad.nla_tracks if ad else [])]
    return bool(_inputs(ob, "Drips", "Splash")) or any(
        not hasattr(x, "data_path") or x.data_path.endswith(tuple(keys)) for x in moving if keys)


@contextmanager
def _not_drawn(obs):
    """Leave out the tubes for a moment. A bake only stores the points that move, so drawing them is wasted work."""
    trees = {modifier(ob).node_group for ob in obs}
    trees |= {n.node_tree for t in trees for n in t.nodes if drops.is_drops(n)}
    undo = []
    try:
        for t in trees:
            out = next((n for n in t.nodes if n.type == 'GROUP_OUTPUT' and n.is_active_output), None)
            if t.library or out is None or not out.inputs[0].is_linked:
                continue
            join = t.nodes.new('GeometryNodeJoinGeometry')
            undo.append((t, join, out.inputs[0].links[0].from_socket, out.inputs[0]))
            for n in list(t.nodes):
                if n.type == 'SIMULATION_OUTPUT':
                    t.links.new(n.outputs["Geometry"], join.inputs[0])
                elif drops.is_drops(n):  # through the switch behind it, which is off without drops
                    after = [link.to_node for link in n.outputs[0].links if link.to_node.type == 'SWITCH']
                    t.links.new((after[0] if after else n).outputs[0], join.inputs[0])
            t.links.new(join.outputs[0], out.inputs[0])
        yield
    finally:
        for t, join, drawn, end in undo:
            t.links.new(drawn, end)
            t.nodes.remove(join)


@contextmanager
def _range(scene, frames):
    """Have Blender bake these frames instead of the scene's, for a moment."""
    if frames is None:
        yield
        return
    names = ("use_custom_simulation_range", "simulation_frame_start", "simulation_frame_end")
    was = [getattr(scene, n) for n in names]
    try:
        for n, value in zip(names, (True, *frames)):
            setattr(scene, n, value)
        yield
    finally:
        for n, value in zip(names, was):
            setattr(scene, n, value)


def clear_bake(ob):
    md = modifier(ob)
    mark(ob)
    for bk in md.bakes:
        bpy.ops.object.geometry_node_bake_delete_single(session_uid=ob.session_uid, modifier_name=md.name,
                                                        bake_id=bk.bake_id)


def restart(context, ob):
    """Forget the motion worked out so far, baked or played, and go back to the start.

    Blender keeps the frames it already played, so a motion setting changed halfway only shows from there on."""
    clear_bake(ob)
    drops.refresh(context, is_goo)
    with context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
        bpy.ops.object.simulation_nodes_cache_delete(selected=False)
    context.scene.frame_set(context.scene.frame_start)


def look(md):
    """The goo's material and its nodes. No nodes when it has been given a material of the user's own."""
    mat = md.get(input_id(md, "Material"))
    nodes = mat.node_tree.nodes if mat and mat.use_nodes else {}
    return mat, nodes if "Tint" in nodes and "Depth" in nodes else {}


def knob(nodes, name):
    """The socket that holds a setting of the look: "Tint", "Depth" (Tint Strength) or "Cloud" (Visibility)."""
    node = nodes[name]
    return node.inputs[0] if node.bl_idname == 'ShaderNodeMix' else node.outputs[0]


def dated(nodes):
    """What an older look needs: 'BODY' (it only tints), 'SLIDERS' (theirs have no useful range) or None."""
    if "Cloud" not in nodes:
        return 'BODY'
    return 'SLIDERS' if any(nodes[n].bl_idname == 'ShaderNodeValue' for n in ("Depth", "Cloud")) else None


def update_look(md):
    """Bring the material of older goo up to date, keeping its tint, settings and their keyframes."""
    mat, nodes = look(md)
    why = dated(nodes) if nodes else None
    if why == 'BODY':
        material(tuple(knob(nodes, "Tint").default_value)[:3], mat, knob(nodes, "Depth").default_value)
    elif why == 'SLIDERS':
        for name in ("Depth", "Cloud"):
            if nodes[name].bl_idname == 'ShaderNodeValue':
                _replace_value(mat.node_tree, name)


def _replace_value(tree, name):
    old, new = tree.nodes[name], tree.nodes.new('ShaderNodeMix')
    new.location = old.location
    old.name = "Old " + name  # its keyframes follow the name, and would be deleted with it
    out = _slider(new, name, old.outputs[0].default_value)
    for fc in _fcurves(tree) or []:
        if fc.data_path == old.outputs[0].path_from_id("default_value"):
            fc.data_path = new.inputs[0].path_from_id("default_value")
            for k in fc.keyframe_points:
                for point in (k.handle_left, k.co, k.handle_right):
                    point[1] = min(max(point[1], 0.0), 1.0)
            fc.update()
    for link in list(old.outputs[0].links):
        tree.links.new(out, link.to_socket)
    tree.nodes.remove(old)


def _home(ob, md):
    """The scene-dependent settings the goo was made with. Goo from before they were stored: worked out again."""
    if HOME in ob:
        return dict(ob[HOME])
    thick, snap = (md[input_id(md, k)] for k in SIZES)
    if abs(snap * SIZES["Thickness"] - thick * SIZES["Snap Distance"]) < 1e-3 * snap:
        return {}  # still in the proportion they were made with: never changed
    co = np.array([v.co for v in ob.data.vertices])[0::2]  # where the strands stick on the first surface
    patch = float(np.sqrt(((co - co.mean(axis=0)) ** 2).sum(axis=1).mean())) or 0.01
    return {k: patch * v for k, v in SIZES.items()}


def reset(context, ob):
    """Every setting and the tint back to how the goo was made, without keyframes. The strands stay stuck."""
    md = modifier(ob)
    home = _home(ob, md)
    unkey(ob, f'modifiers["{md.name}"]')
    for name, _, default, *_ in INPUTS:
        if default is not None and (name in home or name not in ("Stick Frame", "Gravity", *SIZES)):
            set_input(md, name, home.get(name, default))
    mat, nodes = look(md)
    if nodes:
        update_look(md)
        nodes = mat.node_tree.nodes
        for node, value in (("Tint", (*COLOR, 1.0)), ("Depth", 1.0), ("Cloud", CLOUD)):
            unkey(mat.node_tree, f'nodes["{node}"]')
            knob(nodes, node).default_value = value
    ob.update_tag()
    restart(context, ob)


def unkey(owner, start):
    """Remove the keyframes on the properties whose path begins with `start`."""
    fcs = _fcurves(owner)
    for fc in [f for f in fcs or [] if f.data_path.startswith(start)]:
        fcs.remove(fc)
