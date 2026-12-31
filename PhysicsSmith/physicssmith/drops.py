"""Drips and splashes: loose drops of goo that fall, land on whatever is there, stick and slide down.

Also nothing but Geometry Nodes, next to the strands (see goo.py):
  * The strands say when one lets go: a torn end or a sagging middle drips now and then, and two surfaces
    that smack together throw some out sideways.
  * A second simulation zone holds the loose drops. In the air they fall, checking the path of each step for a
    hit so they can't jump through an arm. Landed, they remember the face they are on and their place on it, so
    they ride along with a deforming character, creep downhill, and let go again under an overhang.
  * What they can land on is a list of the scene's visible meshes, one group node each. Each is asked on its own:
    joining the meshes first copies all their data every frame and is several times slower. Meshes with no drop
    near them are skipped, and with no drops at all this costs nothing.
"""
from __future__ import annotations

from contextlib import contextmanager

import bpy

from .nodes import Nodes

WORLD = "PS Goo Lands On"
MOST = 500  # loose drops at a time, for one goo object
HUMAN = 1.7  # the body height that real-world gravity and speeds belong to
NOWHERE = 1e6

_CORNERS = [(f"Corner {i}", 'VECTOR') for i in range(3)]
# What is asked of every mesh in turn: {question: (asked, answered)}. Each passes the answer so far on to the next.
_ASK = {
    "Held": ([("On", 'INT'), ("Face", 'INT')], _CORNERS),  # where are the corners of the face I'm on now?
    "Hit": ([("Falling", 'FLOAT'), ("From", 'VECTOR'), ("To", 'VECTOR')],  # what is first in my way?
            [("Distance", 'FLOAT'), ("Position", 'VECTOR'), ("Which", 'INT')]),
    "Near": ([("On", 'INT'), ("At", 'VECTOR')],  # which place on it is closest?
             [("Position", 'VECTOR'), ("Face", 'INT')] + _CORNERS),
}
_SOCKET = {'INT': 'NodeSocketInt', 'FLOAT': 'NodeSocketFloat', 'VECTOR': 'NodeSocketVector',
           'GEOMETRY': 'NodeSocketGeometry'}


def _group(name, inputs, outputs):
    """A new node group. Small ones: Blender goes through all of a group again for every node and link added to it."""
    t = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    for way, sockets in (('INPUT', inputs), ('OUTPUT', outputs)):
        for n, kind in sockets:
            t.interface.new_socket(n, in_out=way, socket_type=_SOCKET.get(kind, kind))
    return t


_OBJECT = [("Object", 'NodeSocketObject'), ("Number", 'INT'), ("Drops", 'GEOMETRY')]


def _one(question):
    """The group that asks one mesh."""
    name = f"PS Goo {question} v2"
    if name in bpy.data.node_groups:
        return bpy.data.node_groups[name]
    asked, answered = _ASK[question]
    t = _group(name, _OBJECT + asked + [("So Far " + n, k) for n, k in answered], answered)
    b = Nodes(t)
    I = t.nodes.new('NodeGroupInput').outputs
    info = t.nodes.new('GeometryNodeObjectInfo')
    info.transform_space = 'ORIGINAL'
    b.put(info.inputs["Object"], I["Object"])
    mesh, world = info.outputs["Geometry"], info.outputs["Transform"]
    inverse = b.add('FunctionNodeInvertMatrix', world)

    def local(p):
        return b.add('FunctionNodeTransformPoint', p, inverse)

    def only_if(mask):
        """The mesh, or nothing when no drop needs it: then nothing has to be prepared for searching it."""
        return b.switch(b.m('GREATER_THAN', b.most(I["Drops"], mask), 0.5), None, mesh, 'GEOMETRY')

    def corners(geo, face):
        out = []
        for i in range(3):
            of_face = t.nodes.new('GeometryNodeCornersOfFace')
            b.put(of_face.inputs["Sort Index"], i)
            corner = b.add('GeometryNodeSampleIndex', geo, of_face.outputs["Corner Index"], face, data_type='INT',
                           domain='FACE')
            p = b.add('GeometryNodeSampleIndex', geo, b.add('GeometryNodeInputPosition'), corner,
                      data_type='FLOAT_VECTOR', domain='CORNER')
            out.append(b.add('FunctionNodeTransformPoint', p, world))
        return out

    if question == "Hit":
        start, end = local(I["From"]), local(I["To"])
        box = t.nodes.new('GeometryNodeBoundBox')
        t.links.new(mesh, box.inputs[0])
        step = b.v('SUBTRACT', end, start)
        far = b.length(step)
        lo, hi = b.v('MINIMUM', start, end), b.v('MAXIMUM', start, end)
        apart = b.v('MAXIMUM', b.v('SUBTRACT', box.outputs["Min"], hi), b.v('SUBTRACT', lo, box.outputs["Max"]))
        x, y, z = b.add('ShaderNodeSeparateXYZ', apart).node.outputs
        beside = b.m('GREATER_THAN', b.m('MAXIMUM', b.m('MAXIMUM', x, y), z), 0.0)
        ray = t.nodes.new('GeometryNodeRaycast')
        needed = b.m('MULTIPLY', I["Falling"], b.m('SUBTRACT', 1.0, beside))
        for key, value in (("Target Geometry", only_if(needed)), ("Source Position", start), ("Ray Direction", step),
                           ("Ray Length", b.m('MULTIPLY', far, needed))):
            b.put(ray.inputs[key], value)
        at = b.add('FunctionNodeTransformPoint', ray.outputs["Hit Position"], world)
        gone = b.length(b.v('SUBTRACT', at, I["From"]))
        mine = b.m('MULTIPLY', b.m('MULTIPLY', ray.outputs["Is Hit"], I["Falling"]),
                   b.m('LESS_THAN', gone, I["So Far Distance"]))
        answers = [gone, at, I["Number"]]
    else:
        mine = b.add('FunctionNodeCompare', I["On"], I["Number"], data_type='INT', operation='EQUAL')
        geo = only_if(mine)
        if question == "Held":
            answers = corners(geo, I["Face"])
        else:
            # Blender searches for every drop, also those on another mesh or falling far below, and from far away that
            # means going through nearly the whole mesh. So those ask about a corner of the mesh itself: found at once.
            corner = b.add('GeometryNodeSampleIndex', geo, b.add('GeometryNodeInputPosition'), 0,
                           data_type='FLOAT_VECTOR', domain='POINT')
            at = b.switch(mine, corner, local(I["At"]), 'VECTOR')
            face = b.add('GeometryNodeSampleNearest', geo, at, domain='FACE')
            close = t.nodes.new('GeometryNodeProximity')
            close.target_element = 'FACES'
            t.links.new(geo, close.inputs[0])
            b.put(close.inputs["Sample Position"], at)
            answers = [b.add('FunctionNodeTransformPoint', close.outputs["Position"], world), face,
                       *corners(geo, face)]
    out = t.nodes.new('NodeGroupOutput')
    for (n, kind), value in zip(answered, answers):
        b.put(out.inputs[n], b.switch(mine, I["So Far " + n], value, kind))
    return t


def _world(question):
    """The group that asks all of them. Starts out empty: see `refresh`."""
    name = f"{WORLD}: {question}"
    old = bpy.data.node_groups.get(name)
    if old:
        return old
    asked, answered = _ASK[question]
    t = _group(name, _OBJECT[2:] + asked, answered)
    _chain(t, question, [])
    return t


def _chain(t, question, obs):
    t.nodes.clear()
    asked, answered = _ASK[question]
    I = t.nodes.new('NodeGroupInput').outputs
    b = Nodes(t)
    so_far = {n: NOWHERE if n == "Distance" else -1 if n in ("Which", "Face") else (0, 0, 0) for n, _ in answered}
    for i, ob in enumerate(obs):
        node = t.nodes.new('GeometryNodeGroup')
        node.node_tree = _one(question)
        node.inputs["Object"].default_value = ob
        node.inputs["Number"].default_value = i
        for n in ("Drops", *(n for n, _ in asked)):
            b.put(node.inputs[n], I[n])
        for n, value in so_far.items():
            b.put(node.inputs["So Far " + n], value)
        so_far = {n: node.outputs[n] for n in so_far}
    out = t.nodes.new('NodeGroupOutput')
    for n, value in so_far.items():
        b.put(out.inputs[n], value)


def lands_on(context, is_goo):
    """The meshes in this scene a drop can land on: all that show and render, apart from goo itself."""
    def follows_goo(o):
        return any(is_goo(x) for x in (o.parent, *(getattr(m, k, None) for m in o.modifiers
                                                   for k in ("object", "target"))) if x is not None)
    return [o for o in context.view_layer.objects if o and o.type == 'MESH' and not is_goo(o) and not o.hide_render
            and o.visible_get() and o.display_type not in {'WIRE', 'BOUNDS'} and len(o.data.polygons)
            and not follows_goo(o)]


def is_drops(node):
    """Whether this node is all of a goo's loose drops (see `add`)."""
    return node.type == 'GROUP' and node.node_tree is not None and node.node_tree.name.startswith("PS Goo Drops: All")


def refresh(context, is_goo):
    """Bring the list of what drops can land on up to date with the scene."""
    obs = lands_on(context, is_goo)
    for question in _ASK:
        t = _world(question)
        asks = [n for n in t.nodes if n.type == 'GROUP']
        if [n.inputs["Object"].default_value for n in asks] != obs or any(n.node_tree != _one(question) for n in asks):
            _chain(t, question, obs)


@contextmanager
def nowhere_to_land():
    """Put empty lists in place of the real ones for a moment. Blender works out all that's on them on every frame, even
    when hidden and with no drops around."""
    real = {bpy.data.node_groups.get(f"{WORLD}: {question}"): question for question in _ASK}
    uses = [(n, n.node_tree) for t in bpy.data.node_groups if t.name.startswith("PS Goo Drops: ") and not t.library
            for n in t.nodes if n.type == 'GROUP' and n.node_tree and n.node_tree in real]
    empty = {}
    try:
        for n, t in uses:
            if t not in empty:
                asked, answered = _ASK[real[t]]
                empty[t] = _group(f"{t.name} (nothing)", _OBJECT[2:] + asked, answered)  # the same sockets: links stay
                _chain(empty[t], real[t], [])
            n.node_tree = empty[t]
        yield
    finally:
        for n, t in uses:
            n.node_tree = t
        for t in empty.values():
            bpy.data.node_groups.remove(t)


def gravity(context, obs):
    """How fast things fall in this scene. Characters come in all sizes, so go by the size of the body."""
    for ob in obs:
        arm = ob.find_armature()
        if arm and arm.data.bones:
            bones = [bone for bone in arm.data.bones if bone.use_deform] or arm.data.bones  # not the controls around it
            z = [(arm.matrix_world @ p).z for bone in bones for p in (bone.head_local, bone.tail_local)]
            if max(z) - min(z) > 1e-6:
                return 9.81 * (max(z) - min(z)) / HUMAN
    return 9.81 / (context.scene.unit_settings.scale_length or 1.0)


# --- the loose drops ----------------------------------------------------------------------------

def _frame(b, corners):
    """A rigid set of axes on a face: (origin, x, y, normal)."""
    o, p, q = corners
    x = b.v('NORMALIZE', b.v('SUBTRACT', p, o))
    n = b.v('NORMALIZE', b.v('CROSS_PRODUCT', x, b.v('SUBTRACT', q, o)))
    return o, x, b.v('CROSS_PRODUCT', n, x), n


def _to_face(b, frame, p):
    d = b.v('SUBTRACT', p, frame[0])
    return b.add('ShaderNodeCombineXYZ', *(b.dot(d, axis) for axis in frame[1:]))


def _from_face(b, frame, p):
    out = frame[0]
    for axis, k in zip(frame[1:], b.add('ShaderNodeSeparateXYZ', p).node.outputs):
        out = b.v('ADD', out, b.scale(axis, k))
    return out


def _ask(b, question, drops, **asked):
    n = b.t.nodes.new('GeometryNodeGroup')
    n.node_tree = _world(question)
    b.put(n.inputs["Drops"], drops)
    for key, value in asked.items():
        b.put(n.inputs[key], value)
    return n.outputs


_STATE = (("vel", 'VECTOR'), ("size", 'FLOAT'), ("seed", 'FLOAT'), ("life", 'FLOAT'), ("age", 'FLOAT'),
          ("since", 'FLOAT'), ("on", 'INT'), ("face", 'INT'), ("side", 'FLOAT'), ("spot", 'VECTOR'),
          ("tail", 'VECTOR'), ("up", 'VECTOR'))


def _write(b, geo, at, values):
    geo = b.add('GeometryNodeSetPosition', geo, None, at)
    for name, kind in _STATE:
        geo = b.store(geo, name, values[name], 'FLOAT_VECTOR' if kind == 'VECTOR' else kind)
    return geo


def _new(b, strands, count, seed_from, make):
    """Loose drops from the strands' points: `count` each, `make(value, which)` gives (position, state)."""
    geo, values = b.capture(strands, [("count", 'INT', count), *seed_from])
    geo = b.add('GeometryNodeDeleteGeometry', geo, b.m('LESS_THAN', values["count"], 0.5), domain='POINT', mode='ALL')
    geo = b.add('GeometryNodeMeshToPoints', geo)
    dup = b.add('GeometryNodeDuplicateElements', geo, None, values["count"], domain='POINT').node
    at, state = make(values, dup.outputs["Duplicate Index"])
    geo = dup.outputs["Geometry"]
    for letter in "abdfghlmorsv":  # what only the strands need; everything but the position
        strip = b.t.nodes.new('GeometryNodeRemoveAttribute')
        strip.pattern_mode = 'WILDCARD'
        b.put(strip.inputs["Geometry"], geo)
        b.put(strip.inputs["Name"], letter + "*")
        geo = strip.outputs[0]
    geo, held = b.capture(geo, [("at", 'VECTOR', at), *((n, k, state[n]) for n, k in _STATE)])
    return _write(b, geo, held.pop("at"), held)


# What each half of a strand keeps to tell when it lets go: how full the next drip is, how many it has let go, whether
# it does now, the gap last frame, how fast that was closing, and how hard the two hit just now (0 = not).
WHEN = ("drip", "dripped", "let", "gap", "rush", "hit")


def when(b, stuck, broken, age, gap, side, thick, I):
    """Work those out for this frame, inside the strands' simulation: {name: value}."""
    name = "PS Goo Drops: When v1"
    given = {"Stuck": stuck, "Broken": broken, "Age": age, "Gap": gap, "Side": side, "Thick": thick, "Delta Time": None,
             **{k: I[k] for k in ("Amount", "Snap Distance", "Drips", "Gravity")}}
    given["Delta Time"] = next(n for n in b.t.nodes if n.type == 'SIMULATION_INPUT').outputs["Delta Time"]
    t = bpy.data.node_groups.get(name)
    if t is None:
        t = _group(name, [(k, 'FLOAT') for k in given], [(k, 'FLOAT') for k in WHEN])
        _when(Nodes(t), t.nodes.new('NodeGroupInput').outputs, t.nodes.new('NodeGroupOutput').inputs)
    n = b.t.nodes.new('GeometryNodeGroup')
    n.node_tree = t
    for key, value in given.items():
        b.put(n.inputs[key], value)
    return n.outputs


def _when(b, I, out):
    stuck, broken, gap, dt = I["Stuck"], I["Broken"], I["Gap"], I["Delta Time"]
    # A torn end drips, again and again but ever slower; so does the middle of a strand that hangs between the two.
    each = b.random(0.0, 1.0, b.add('GeometryNodeInputIndex'), 7)
    phase, dripped = b.attr("drip"), b.attr("dripped")
    hangs = b.m('MULTIPLY', b.m('MULTIPLY', b.m('SUBTRACT', 1.0, I["Side"]), 0.45),
                b.m('GREATER_THAN', gap, b.m('MULTIPLY', I["Thick"], 6.0)))
    torn = b.m('MULTIPLY', broken, b.m('GREATER_THAN', I["Age"], 0.15))
    rate = b.m('DIVIDE', b.m('MULTIPLY_ADD', I["Drips"], 0.6, 0.6),
               b.m('MULTIPLY', b.m('MULTIPLY_ADD', each, 1.4, 0.5), b.m('MULTIPLY_ADD', dripped, 0.7, 1.0)))
    may = [stuck, b.m('GREATER_THAN', I["Drips"], 0.0), b.m('LESS_THAN', b.attr("order"), I["Amount"]),
           b.m('LESS_THAN', each, b.m('MULTIPLY_ADD', I["Drips"], 0.8, 0.2)),
           b.m('LESS_THAN', dripped, b.m('MULTIPLY_ADD', I["Drips"], 5.0, 1.5))]
    phase = b.m('ADD', phase, b.m('MULTIPLY', b.m('MULTIPLY', dt, rate), b.m('MAXIMUM', torn, hangs)))
    for yes in may:
        phase = b.m('MULTIPLY', phase, yes)
    let = b.m('GREATER_THAN', phase, 1.0)
    # A smack: the two were closing in fast and now, close together, they stop.
    closing = b.m('MULTIPLY', b.m('GREATER_THAN', dt, 0.0),
                  b.m('DIVIDE', b.m('SUBTRACT', b.attr("gap"), gap), b.m('MAXIMUM', dt, 1e-5)))
    rush = b.m('MAXIMUM', closing, b.m('MULTIPLY', b.attr("rush"), b.m('EXPONENT', b.m('MULTIPLY', dt, -9.0))))
    smack = stuck
    for yes in (b.m('GREATER_THAN', rush, b.m('MULTIPLY', I["Gravity"], 0.06)),
                b.m('LESS_THAN', closing, b.m('MULTIPLY', rush, 0.35)),
                b.m('LESS_THAN', gap, b.m('MULTIPLY', I["Snap Distance"], 0.3))):
        smack = b.m('MULTIPLY', smack, yes)
    for name, value in (("drip", b.m('MULTIPLY', phase, b.m('SUBTRACT', 1.0, let))), ("dripped", b.m('ADD', dripped, let)),
                        ("let", let), ("gap", gap), ("rush", b.m('MULTIPLY', rush, b.m('SUBTRACT', 1.0, smack))),
                        ("hit", b.m('MULTIPLY', smack, rush))):
        b.put(out[name], value)


def _part(name, inputs, build):
    """One step of the work as a group of its own: `build(b, I)` gives the geometry that comes out."""
    name = f"PS Goo Drops: {name} v1"
    t = bpy.data.node_groups.get(name)
    if t is None:
        t = _group(name, inputs, [("Geometry", 'GEOMETRY')])
        out = build(Nodes(t), t.nodes.new('NodeGroupInput').outputs)
        t.links.new(out, t.nodes.new('NodeGroupOutput').inputs[0])
    return t


def _use(b, tree, **inputs):
    n = b.t.nodes.new('GeometryNodeGroup')
    n.node_tree = tree
    for key, value in inputs.items():
        b.put(n.inputs[key], value)
    return n.outputs[0]


def add(b, strands, I, thick):
    """Everything about loose drops: their simulation and their shape. Returns the mesh."""
    tree = _part("All", [("Strands", 'GEOMETRY'), ("Splash", 'FLOAT'), ("Thick", 'FLOAT'), ("Gravity", 'FLOAT'),
                         ("Sides", 'INT'), ("Material", 'NodeSocketMaterial')], _all)
    return _use(b, tree, Strands=strands, Thick=thick, **{k: I[k] for k in ("Splash", "Gravity", "Sides", "Material")})


def _all(b, I):
    t = b.t
    born = [("Strands", 'GEOMETRY'), ("Room", 'FLOAT'), ("Thick", 'FLOAT'), ("Unit", 'FLOAT')]
    step = _part("Move", [("Drops", 'GEOMETRY'), ("Delta Time", 'FLOAT'), ("Gravity", 'FLOAT')], _move)
    drips = _part("Drips", born, _drips)
    splash = _part("Splash", [*born, ("Splash", 'FLOAT')], _splash)
    shape = _part("Shape", [("Drops", 'GEOMETRY'), ("Unit", 'FLOAT'), ("Sides", 'INT'),
                            ("Material", 'NodeSocketMaterial')], _draw)
    unit = b.m('DIVIDE', I["Gravity"], 9.81)  # what one metre is in this scene
    sin_, sout = t.nodes.new('GeometryNodeSimulationInput'), t.nodes.new('GeometryNodeSimulationOutput')
    sin_.pair_with_output(sout)
    old = sin_.outputs["Geometry"]
    count = t.nodes.new('GeometryNodeAttributeDomainSize')
    count.component = 'POINTCLOUD'
    t.links.new(old, count.inputs[0])
    room = b.m('LESS_THAN', count.outputs["Point Count"], MOST)
    new = {"Strands": I["Strands"], "Room": room, "Thick": I["Thick"], "Unit": unit}
    join = t.nodes.new('GeometryNodeJoinGeometry')
    for geo in (_use(b, step, Drops=old, Gravity=I["Gravity"], **{"Delta Time": sin_.outputs["Delta Time"]}),
                _use(b, drips, **new), _use(b, splash, **new, Splash=I["Splash"])):
        t.links.new(geo, join.inputs[0])
    t.links.new(join.outputs[0], sout.inputs["Geometry"])
    return _use(b, shape, Drops=sout.outputs["Geometry"], Unit=unit, Sides=I["Sides"], Material=I["Material"])


def _move(b, I):
    t = b.t
    old, dt, g = I["Drops"], I["Delta Time"], I["Gravity"]
    unit = b.m('DIVIDE', g, 9.81)
    down = (0.0, 0.0, -1.0)
    a = {n: b.attr(n, 'FLOAT_VECTOR' if k == 'VECTOR' else k) for n, k in _STATE}
    pos = b.add('GeometryNodeInputPosition')

    # Where it is now, before it moves: carried along by the face it is on.
    held = _ask(b, "Held", old, On=a["on"], Face=a["face"])
    was = _frame(b, [held[f"Corner {i}"] for i in range(3)])
    landed = b.m('GREATER_THAN', a["on"], -0.5)
    fall = b.v('ADD', b.scale(a["vel"], b.m('EXPONENT', b.m('MULTIPLY', dt, -0.4))), b.scale(down, b.m('MULTIPLY', g, dt)))
    to = b.v('ADD', pos, b.scale(b.v('ADD', a["vel"], fall), b.m('MULTIPLY', dt, 0.5)))
    # Creep downhill, by fits and starts, slower as it leaves itself behind on the way.
    n0 = b.scale(was[3], a["side"])
    slope = b.v('SUBTRACT', down, b.scale(n0, b.dot(down, n0)))
    slope = b.scale(slope, b.m('DIVIDE', 1.0, b.m('SQRT', b.m('MAXIMUM', b.length(slope), 1e-4))))  # gentle ones count too
    wobble = t.nodes.new('ShaderNodeTexNoise')
    wobble.noise_dimensions = '1D'
    wobble.inputs["Scale"].default_value, wobble.inputs["Detail"].default_value = 1.0, 0.0
    b.put(wobble.inputs["W"], b.m('MULTIPLY_ADD', a["since"], 1.3, b.m('MULTIPLY', a["seed"], 91.0)))
    speed = b.m('MULTIPLY', b.m('MULTIPLY', unit, 0.16), b.m('MULTIPLY_ADD', a["seed"], 0.8, 0.4))
    speed = b.m('MULTIPLY', speed, b.m('MULTIPLY', b.smooth(wobble.outputs[0], 0.35, 0.7), b.smooth(a["since"], 0.1, 0.7)))
    speed = b.m('MULTIPLY', speed, b.m('EXPONENT', b.m('MULTIPLY', a["since"], -0.15)))
    here = _from_face(b, was, a["spot"])
    slid = b.v('ADD', here, b.scale(slope, b.m('MULTIPLY', speed, dt)))
    geo, v = b.capture(old, [
        ("landed", 'FLOAT', landed), ("vel", 'VECTOR', fall), ("to", 'VECTOR', to), ("slid", 'VECTOR', slid),
        ("tail", 'VECTOR', _from_face(b, was, a["tail"])),
        ("falling", 'FLOAT', b.m('MULTIPLY', b.m('SUBTRACT', 1.0, landed), b.m('GREATER_THAN', a["since"], 0.05)))])

    hit = _ask(b, "Hit", geo, Falling=v["falling"], From=pos, To=v["to"])
    struck = b.m('LESS_THAN', hit["Distance"], NOWHERE * 0.5)
    geo, h = b.capture(geo, [("struck", 'FLOAT', struck), ("on", 'INT', b.switch(struck, a["on"], hit["Which"], 'INT')),
                             ("at", 'VECTOR', b.switch(struck, v["slid"], hit["Position"], 'VECTOR'))])

    near = _ask(b, "Near", geo, On=h["on"], At=h["at"])
    face = _frame(b, [near[f"Corner {i}"] for i in range(3)])
    # The side of the surface it came from is its outside, whichever way the mesh's faces point.
    side = b.switch(h["struck"], a["side"], b.m('SUBTRACT', 1.0, b.m('MULTIPLY', 2.0, b.m(
        'GREATER_THAN', b.dot(face[3], v["vel"]), 0.0))))
    up = b.scale(face[3], side)
    stays = b.m('GREATER_THAN', h["on"], -0.5)
    since = b.switch(h["struck"], b.m('ADD', a["since"], dt), 0.0)
    # Under an overhang it gathers for a moment, then lets go.
    drops_off = b.m('MULTIPLY', b.m('MULTIPLY', stays, b.m('GREATER_THAN', b.dot(up, down), 0.55)),
                    b.m('GREATER_THAN', since, b.m('MULTIPLY_ADD', a["seed"], 1.6, 0.5)))
    stays = b.m('MULTIPLY', stays, b.m('SUBTRACT', 1.0, drops_off))
    at = b.switch(b.m('MAXIMUM', stays, drops_off), v["to"], near["Position"], 'VECTOR')
    tail = b.switch(h["struck"], v["tail"], near["Position"], 'VECTOR')
    trail = b.scale(b.v('SUBTRACT', tail, near["Position"]), b.m('EXPONENT', b.m('MULTIPLY', dt, -0.9)))
    long = b.length(trail)
    trail = b.scale(trail, b.m('DIVIDE', b.m('MINIMUM', long, b.m('MULTIPLY', a["size"], 7.0)), b.m('MAXIMUM', long, 1e-9)))
    geo, w = b.capture(geo, [
        ("at", 'VECTOR', at), ("vel", 'VECTOR', b.switch(b.m('MAXIMUM', stays, drops_off), v["vel"], (0, 0, 0), 'VECTOR')),
        ("size", 'FLOAT', a["size"]), ("seed", 'FLOAT', a["seed"]), ("life", 'FLOAT', a["life"]),
        ("age", 'FLOAT', b.m('ADD', a["age"], dt)), ("since", 'FLOAT', b.switch(drops_off, since, 0.0)),
        ("on", 'INT', b.switch(b.m('GREATER_THAN', stays, 0.5), -1, h["on"], 'INT')), ("face", 'INT', near["Face"]),
        ("side", 'FLOAT', side), ("spot", 'VECTOR', _to_face(b, face, near["Position"])),
        ("tail", 'VECTOR', _to_face(b, face, b.v('ADD', near["Position"], trail))),
        ("up", 'VECTOR', b.scale(up, stays))])
    geo = _write(b, geo, w.pop("at"), w)
    # Dried up, or fell past everything.
    lost = b.m('MULTIPLY', b.m('LESS_THAN', a["on"], -0.5), b.m('GREATER_THAN', a["since"], 3.0))
    return b.add('GeometryNodeDeleteGeometry', geo, b.m('MAXIMUM', lost, b.m('GREATER_THAN', a["age"], a["life"])),
                 domain='POINT', mode='ALL')


def _state(b, vel, size, seed, life):
    return {"vel": vel, "size": size, "seed": seed, "life": life, "age": 0.0, "since": 0.0, "on": -1, "face": -1,
            "side": 1.0, "spot": (0, 0, 0), "tail": (0, 0, 0), "up": (0, 0, 0)}


def _drips(b, I):
    thick, unit, frame = I["Thick"], I["Unit"], b.frame()
    fat = b.m('MINIMUM', b.m('MAXIMUM', b.attr("fat"), 0.65), 1.3)

    def make(v, which):
        r = b.random(0.0, 1.0, v["id"], frame)
        size = b.m('MULTIPLY', b.m('MULTIPLY', thick, v["fat"]), b.m('MULTIPLY_ADD', r, 0.9, 1.4))
        slow = b.scale(v["vel"], 0.3)
        fast = b.length(slow)
        slow = b.scale(slow, b.m('DIVIDE', b.m('MINIMUM', fast, unit), b.m('MAXIMUM', fast, 1e-9)))
        return v["mid"], _state(b, slow, size, r, b.m('MULTIPLY_ADD', r, 6.0, 10.0))
    return _new(b, I["Strands"], b.m('MULTIPLY', b.attr("let"), I["Room"]),
                [("id", 'INT', b.add('GeometryNodeInputIndex')), ("fat", 'FLOAT', fat),
                 ("mid", 'VECTOR', b.attr("mid", 'FLOAT_VECTOR')), ("vel", 'VECTOR', b.attr("vel", 'FLOAT_VECTOR'))], make)


def _splash(b, I):
    strands, thick, unit, frame = I["Strands"], I["Thick"], I["Unit"], b.frame()
    index = b.add('GeometryNodeInputIndex')
    hard = b.m('DIVIDE', b.attr("hit"), unit)  # in human metres per second
    many = b.m('MULTIPLY', I["Splash"], b.m('MINIMUM', b.m('MULTIPLY', hard, 1.6), 6.0))
    many = b.m('FLOOR', b.m('ADD', many, b.random(0.0, 1.0, index, frame)))
    many = b.m('MULTIPLY', b.m('MULTIPLY', many, b.m('GREATER_THAN', hard, 0.01)),
               b.m('MULTIPLY', I["Room"], b.m('GREATER_THAN', I["Splash"], 0.0)))
    # Out from the middle of the patch, along the surface: the only way out from between the two.
    at, n = b.attr("spot", 'FLOAT_VECTOR'), b.attr("out", 'FLOAT_VECTOR')
    away = b.v('SUBTRACT', at, b.mean(strands, at))
    away = b.v('NORMALIZE', b.v('SUBTRACT', away, b.scale(n, b.dot(away, n))))

    def make(v, which):
        key = b.m('MULTIPLY_ADD', v["id"], 16.0, which)
        r, r2 = b.random(0.0, 1.0, key, frame), b.random(0.0, 1.0, key, b.m('ADD', frame, 5000.0))
        loose = b.random((-1, -1, -1), (1, 1, 1), key, frame)
        way = b.v('NORMALIZE', b.v('ADD', b.v('ADD', v["away"], b.scale(loose, 0.6)), (0.0, 0.0, 0.35)))
        speed = b.m('MULTIPLY', b.m('MULTIPLY', b.m('MINIMUM', v["hard"], 5.0), unit), b.m('MULTIPLY_ADD', r, 0.8, 0.25))
        size = b.m('MULTIPLY', thick, b.m('MULTIPLY_ADD', b.m('POWER', r2, 3.0), 1.5, 0.45))
        start = b.v('ADD', v["at"], b.scale(way, b.m('MULTIPLY', thick, 2.0)))
        return start, _state(b, b.scale(way, speed), size, r2, b.m('MULTIPLY_ADD', r2, 5.0, 3.0))
    return _new(b, strands, many, [("id", 'INT', index), ("away", 'VECTOR', away), ("at", 'VECTOR', at),
                                   ("hard", 'FLOAT', hard)], make)


def _draw(b, I):
    """Each drop is a short tube: round in front, drawn out behind; flattened where it lies on something."""
    t, geo, unit = b.t, I["Drops"], I["Unit"]
    pos = b.add('GeometryNodeInputPosition')
    a = {n: b.attr(n, 'FLOAT_VECTOR' if k == 'VECTOR' else k) for n, k in _STATE}
    on = b.m('GREATER_THAN', a["on"], -0.5)
    settle = b.m('MULTIPLY', on, b.smooth(a["since"], -0.04, 0.2))
    floor = b.m('MULTIPLY', settle, b.smooth(b.dot(a["up"], (0, 0, 1)), 0.75, 0.98))
    size = b.m('MULTIPLY', a["size"], b.smooth(b.m('SUBTRACT', a["life"], a["age"]), 0.0, 1.5))
    size = b.m('MULTIPLY', size, b.m('MULTIPLY_ADD', floor, 0.6, b.m('MULTIPLY_ADD', settle, 0.15, 1.0)))
    fast = b.length(a["vel"])
    flying = b.scale(a["vel"], b.m('DIVIDE', b.m('MULTIPLY', size, b.m('MINIMUM', b.m('MULTIPLY', b.m(
        'DIVIDE', fast, unit), 0.6), 2.2)), b.m('MAXIMUM', fast, 1e-9)))
    held = _ask(b, "Held", geo, On=a["on"], Face=a["face"])
    behind = b.switch(on, flying, b.v('SUBTRACT', pos, _from_face(b, _frame(
        b, [held[f"Corner {i}"] for i in range(3)]), a["tail"])), 'VECTOR')
    long = b.length(behind)
    nudge = b.scale(b.v('ADD', b.v('CROSS_PRODUCT', a["up"], (0.6, 0.8, 0.0)), b.scale((0, 0, -1), b.m(
        'SUBTRACT', 1.0, on))), b.m('MULTIPLY', size, 1e-3))
    along = b.v('NORMALIZE', b.v('ADD', behind, nudge))
    geo, c = b.capture(geo, [("at", 'VECTOR', pos), ("along", 'VECTOR', along), ("long", 'FLOAT', long),
                             ("size", 'FLOAT', b.m('MAXIMUM', size, 1e-7)), ("id", 'INT', b.add('GeometryNodeInputIndex')),
                             ("flat", 'VECTOR', b.scale(a["up"], b.m('MULTIPLY', settle, b.m(
                                 'MULTIPLY_ADD', floor, 0.25, 0.45))))])
    points = 11
    dup = b.add('GeometryNodeDuplicateElements', geo, None, points, domain='POINT').node
    even = b.m('DIVIDE', dup.outputs["Duplicate Index"], points - 1.0)
    # x: how far behind the front tip, in radii of the drop. The front half is round, the rest runs out to the tail.
    front = b.m('SUBTRACT', 1.0, b.m('COSINE', b.m('MULTIPLY', even, 3.14159265)))
    q = b.m('SINE', b.m('MULTIPLY', b.m('SUBTRACT', even, 0.5), 3.14159265))
    longer = b.m('DIVIDE', c["long"], c["size"])
    is_front = b.m('LESS_THAN', even, 0.5)
    x = b.switch(is_front, b.m('MULTIPLY_ADD', q, b.m('ADD', longer, 1.0), 1.0), front)
    y = b.m('SUBTRACT', 1.0, x)
    round_ = b.m('SQRT', b.m('SUBTRACT', 1.0, b.m('MULTIPLY', y, y), clamp=True))
    drawn = b.m('DIVIDE', longer, b.m('ADD', longer, 2.0))
    thin = b.m('MULTIPLY', b.m('SQRT', b.m('SUBTRACT', 1.0, b.m('MULTIPLY', q, q), clamp=True)), b.m(
        'POWER', b.m('SUBTRACT', 1.0, b.m('MULTIPLY', q, 0.85)), b.m('MULTIPLY', drawn, 1.6)))
    radius = b.m('MULTIPLY', c["size"], b.switch(is_front, thin, round_))
    centre = b.v('ADD', c["at"], b.scale(c["along"], b.m('MULTIPLY', c["size"], y)))
    geo = b.add('GeometryNodeSetPosition', dup.outputs["Geometry"], None, centre)
    geo, m = b.capture(geo, [("centre", 'VECTOR', centre), ("radius", 'FLOAT', radius), ("flat", 'VECTOR', c["flat"]),
                             ("at", 'VECTOR', c["at"])])
    curves = b.add('GeometryNodePointsToCurves', geo, c["id"], even)
    circle = t.nodes.new('GeometryNodeCurvePrimitiveCircle')
    b.put(circle.inputs["Resolution"], I["Sides"])
    [s for s in circle.inputs if s.name == "Radius" and s.enabled][0].default_value = 1.0
    tube = t.nodes.new('GeometryNodeCurveToMesh')
    t.links.new(curves, tube.inputs["Curve"])
    t.links.new(circle.outputs["Curve"], tube.inputs["Profile Curve"])
    b.put(tube.inputs["Scale"], m["radius"])
    high = b.dot(b.v('SUBTRACT', pos, m["at"]), b.v('NORMALIZE', m["flat"]))
    geo = b.add('GeometryNodeSetPosition', tube.outputs["Mesh"], None, None, b.scale(m["flat"], b.m('MULTIPLY', high, -1.0)))
    geo = b.add('GeometryNodeSetShadeSmooth', geo, None, True)
    return b.add('GeometryNodeSetMaterial', geo, None, I["Material"])
