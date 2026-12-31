"""Shorthand for writing Geometry Nodes groups as formulas."""
import bpy


class Nodes:
    """Just enough shorthand to write the node group as formulas."""

    def __init__(self, tree):
        self.t = tree

    def add(self, idname, *inputs, out=0, **props):
        n = self.t.nodes.new(idname)
        for k, v in props.items():
            setattr(n, k, v)
        slots = [s for s in n.inputs if s.enabled]
        for s, v in zip(slots, inputs):
            self.put(s, v)
        return [s for s in n.outputs if s.enabled][out]

    def put(self, socket, v):
        if v is None:
            return
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, socket)
        else:
            socket.default_value = v

    def m(self, op, a, b=None, c=None, clamp=False):
        return self.add('ShaderNodeMath', a, b, c, operation=op, use_clamp=clamp)

    def v(self, op, a, b=None):
        return self.add('ShaderNodeVectorMath', a, b, operation=op)

    def scale(self, a, s):
        n = self.t.nodes.new('ShaderNodeVectorMath')
        n.operation = 'SCALE'
        self.put(n.inputs[0], a)
        self.put(n.inputs["Scale"], s)
        return n.outputs[0]

    def length(self, a):
        n = self.t.nodes.new('ShaderNodeVectorMath')
        n.operation = 'LENGTH'
        self.put(n.inputs[0], a)
        return n.outputs["Value"]

    def dot(self, a, b):
        n = self.t.nodes.new('ShaderNodeVectorMath')
        n.operation = 'DOT_PRODUCT'
        self.put(n.inputs[0], a)
        self.put(n.inputs[1], b)
        return n.outputs["Value"]

    def mixv(self, f, a, b):
        return self.v('ADD', a, self.scale(self.v('SUBTRACT', b, a), f))

    def switch(self, cond, a, b, kind='FLOAT'):
        return self.add('GeometryNodeSwitch', cond, a, b, input_type=kind)

    def smooth(self, x, lo, hi):
        n = self.t.nodes.new('ShaderNodeMapRange')
        n.interpolation_type = 'SMOOTHSTEP'
        self.put(n.inputs["Value"], x)
        self.put(n.inputs["From Min"], lo)
        self.put(n.inputs["From Max"], hi)
        return n.outputs["Result"]

    def attr(self, name, kind='FLOAT'):
        return self.add('GeometryNodeInputNamedAttribute', name, data_type=kind)

    def store(self, geo, name, value, kind='FLOAT'):
        n = self.t.nodes.new('GeometryNodeStoreNamedAttribute')
        n.data_type, n.domain = kind, 'POINT'
        self.put(n.inputs["Geometry"], geo)
        self.put(n.inputs["Name"], name)
        self.put([s for s in n.inputs if s.enabled and s.name == "Value"][0], value)
        return n.outputs[0]

    def random(self, lo, hi, id_, seed):
        n = self.t.nodes.new('FunctionNodeRandomValue')
        n.data_type = 'FLOAT_VECTOR' if isinstance(lo, tuple) else 'FLOAT'
        for key, value in (("Min", lo), ("Max", hi), ("ID", id_), ("Seed", seed)):
            self.put([s for s in n.inputs if s.enabled and s.name == key][0], value)
        return [s for s in n.outputs if s.enabled][0]

    def _statistic(self, geo, value, kind, out):
        n = self.t.nodes.new('GeometryNodeAttributeStatistic')
        n.data_type = kind
        self.put(n.inputs["Geometry"], geo)
        self.put([s for s in n.inputs if s.enabled and s.name == "Attribute"][0], value)
        return [s for s in n.outputs if s.enabled and s.name == out][0]

    def most(self, geo, value):
        return self._statistic(geo, value, 'FLOAT', "Max")

    def mean(self, geo, value):
        return self._statistic(geo, value, 'FLOAT_VECTOR', "Mean")

    def capture(self, geo, items):
        """Work these out now, for every point, and hold on to them: (geometry, {name: value})."""
        n = self.t.nodes.new('GeometryNodeCaptureAttribute')
        n.domain = 'POINT'
        self.t.links.new(geo, n.inputs["Geometry"])
        for name, kind, value in items:
            n.capture_items.new(kind, name)
            self.put(n.inputs[name], value)
        return n.outputs["Geometry"], {name: n.outputs[name] for name, _, _ in items}

    def frame(self):
        return self.add('GeometryNodeInputSceneTime').node.outputs["Frame"]
