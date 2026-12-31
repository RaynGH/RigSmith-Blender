"""Body collision for the bake: simple shapes that keep hair and breasts out of the body.

Each bone that carries skin gets one rounded shape, fitted to the vertices it moves the most: a capsule with
an oval cross-section, so it suits an arm, a flat chest and a head alike. Shapes are fitted once per bake, in
the rest pose, and follow their bones from there on, so a frame costs a little matrix math and no mesh at all.

Every character in view has them, so one character's hand also pushes another's hair.

How deep a point is in a shape is a ratio: 0 on its axis, 1 on its surface. Hair starts inside the head and lies
on the shoulders, so nothing is ever pushed further out than where it sits in the rest pose.
"""
from __future__ import annotations

import bpy
import numpy as np
from mathutils import Quaternion, Vector

from .core import find_chains
from .rig import armature_bones, chains_of

SAMPLES = 6000        # vertices read per mesh at most
FEWEST = 8            # vertices a shape needs
SMALLEST = 0.0025     # thinner shapes than this part of the character's size are left out
HAIR_MESH = 0.35      # a mesh with this much hair is hair: its vertices on the head are no part of the skull
PARKED = 0.5          # a mesh this far from its bones (in parts of the skeleton's size) is a copy put aside
BURIED = 0.35         # hair this deep in a shape in the rest pose belongs in there, like its root in the skull
BESIDE = 1.25         # a breast ignores what it sits this close to in the rest pose: the chest it grows from
TOUCH = 1e-6          # how deep counts as touching, in parts of the character's size
TRIES = 4             # pushes per strand bone and frame, for where shapes meet
FURTHEST = {"hair": 1.9, "breast": 0.7}  # radians a push may turn a bone; past that it's better to go through
CENTER = 0.4          # a shape through the middle of a breast (a ratio below this) pushes it less, to no side at 0
HEAD_ON = 0.15        # the more a push goes straight into a breast, the less it can turn it out of the way
FOLLOW = 0.6          # how much of the way a pushed breast goes in one frame


class Shape:
    """`frame`: the shape's own axes (x along it) in armature space, in the rest pose."""

    def __init__(self, bone, frame, half, radii):
        self.bone, self.frame, self.half, self.radii = bone, frame, half, radii


def _positions(o):
    """The mesh as it is modelled, with its shape keys as they're set now."""
    me = o.data
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("co", co)
    keys = me.shape_keys
    if keys and keys.use_relative and not o.show_only_shape_key:
        base = np.empty(n * 3, np.float32)
        shaped = np.empty(n * 3, np.float32)
        for k in keys.key_blocks:
            if k.mute or abs(k.value) < 1e-4 or k == k.relative_key:
                continue
            k.data.foreach_get("co", shaped)
            k.relative_key.data.foreach_get("co", base)
            co += (shaped - base) * k.value
    return co.reshape(-1, 3)


def _skin(ob, groups):
    """{bone: its vertices, in armature space}. `groups`: {bone: "hair", "tail" or "breast"}."""
    out: dict[str, list] = {}
    bones = ob.data.bones
    heads = np.array([b.head_local for b in bones if b.use_deform] or [(0, 0, 0)])
    span = float(np.ptp(np.percentile(heads, (2, 98), axis=0), axis=0).max())
    for o in bpy.context.view_layer.objects:
        if o is None or o.type != 'MESH' or o.hide_render or not any(m.type == 'ARMATURE' and m.object == ob for m in o.modifiers):
            continue
        names = [g.name if g.name in bones and bones[g.name].use_deform else None for g in o.vertex_groups]
        verts = o.data.vertices
        picked: dict[str, list[int]] = {}
        for i in range(0, len(verts), max(1, len(verts) // SAMPLES)):
            best, name = 0.0, None
            for g in verts[i].groups:
                if g.weight > best and names[g.group]:
                    best, name = g.weight, names[g.group]
            if name:
                picked.setdefault(name, []).append(i)
        total = sum(map(len, picked.values()))
        if not total:
            continue
        hairy = sum(len(ids) for b, ids in picked.items() if groups.get(b) == "hair") > HAIR_MESH * total
        co = _positions(o)
        m = np.array(ob.matrix_world.inverted() @ o.matrix_world)
        placed = {b: co[ids] @ m[:3, :3].T + m[:3, 3] for b, ids in picked.items()}
        far = np.concatenate([np.linalg.norm(p - np.array(bones[b].head_local), axis=1) for b, p in placed.items()])
        if np.median(far) > PARKED * span:
            continue
        for name, points in placed.items():
            if not hairy or groups.get(name) == "hair":
                out.setdefault(name, []).append(points)
    return {b: np.concatenate(parts) for b, parts in out.items()}


def _fit(bone, points):
    """The rounded shape around these points, or None."""
    if len(points) < FEWEST:
        return None
    mid = points.mean(axis=0)
    _, axes = np.linalg.eigh(np.cov((points - mid).T))
    axes = axes[:, ::-1]  # longest first
    if np.linalg.det(axes) < 0:
        axes[:, 2] *= -1
    low, high = np.percentile((points - mid) @ axes, (4, 96), axis=0)  # a few strays don't count
    size = (high - low) / 2
    frame = np.eye(4)
    frame[:3, :3] = axes
    frame[:3, 3] = mid + axes @ ((low + high) / 2)
    cap = (size[1] + size[2]) / 2
    return Shape(bone, frame, max(size[0] - 0.8 * cap, 0.0), np.array((cap, size[1], size[2])))


class Body:
    """The shapes of one armature."""

    def __init__(self, ob):
        self.ob = ob
        bones = ob.data.bones
        chains = chains_of(ob) or find_chains(armature_bones(ob))
        groups = {b: g for g, names in chains.items() for b in names}
        skin = _skin(ob, groups)
        # A breast is one piece, whatever bones it's made of.
        whole: dict[str, list] = {}
        for b, points in skin.items():
            whole.setdefault(self._breast_root(bones[b], groups), []).append(points)
        shapes = {b: s for b, parts in whole.items() if (s := _fit(b, np.concatenate(parts)))}
        everything = np.concatenate(list(skin.values())) if skin else np.zeros((1, 3))
        self.size = float(np.ptp(everything, axis=0).max())
        self.strands = {b: s for b, s in shapes.items() if groups.get(b) in {"hair", "tail"}}
        self.breasts = {b: s for b, s in shapes.items() if groups.get(b) == "breast"}
        self.shapes = [s for b, s in shapes.items() if b not in self.strands
                       and s.radii.max() > SMALLEST * self.size]
        self.rest = np.array([s.frame for s in self.shapes]).reshape(-1, 4, 4)
        self.half = np.array([s.half for s in self.shapes])
        self.radii = np.array([s.radii for s in self.shapes]).reshape(-1, 3)
        index = {b.name: i for i, b in enumerate(ob.pose.bones)}
        self._bones = [index[s.bone] for s in self.shapes]
        # From where a bone is in the rest pose to where its shape is.
        self._offset = np.array([np.linalg.inv(np.array(bones[s.bone].matrix_local)) @ s.frame
                                 for s in self.shapes]).reshape(-1, 4, 4)
        self.world = self.rest
        self._buffer = np.empty(len(ob.pose.bones) * 16, np.float32)

    @staticmethod
    def _breast_root(bone, groups):
        root = bone
        while groups.get(bone.name) == "breast":
            root, bone = bone, bone.parent
            if bone is None:
                break
        return root.name

    def pose(self):
        """Follow the bones to this frame."""
        self.ob.pose.bones.foreach_get("matrix", self._buffer)
        posed = self._buffer.reshape(-1, 4, 4).transpose(0, 2, 1)[self._bones]  # Blender lists them by column
        self.world = np.array(self.ob.matrix_world) @ posed @ self._offset


def bodies(baked):
    """The shapes of the armatures being baked and of every other character in view."""
    return [Body(o) for o in bpy.context.view_layer.objects
            if o and o.type == 'ARMATURE' and (o in baked or o.visible_get())]


class Contacts:
    """What the hair and breasts of one armature can touch.

    Each of its bones has one or two balls: along a strand, or one in the middle of a breast. `need` is how far
    out of each shape a ball has to stay, as a ratio."""

    def __init__(self, ob, everyone, size, bones):
        """`bones`: [(group, dyn bone, control)]."""
        self.ob, self.everyone = ob, everyone
        own = next(b for b in everyone if b.ob == ob)
        self.size = own.size
        self.half = np.concatenate([b.half for b in everyone])
        self.radii = np.concatenate([b.radii for b in everyone]) * size
        first = 0
        for b in everyone:
            if b is own:
                break
            first += len(b.shapes)
        mine = slice(first, first + len(own.shapes))
        B = ob.data.bones
        original = {c.subtarget: pb.name for pb in ob.pose.bones for c in pb.constraints if c.name == "PS Copy"}
        self.balls = {}
        self.group = {}
        rest = np.linalg.inv(own.rest) if len(own.shapes) else own.rest
        for group, dyn, ctrl in bones:
            bone = B[original.get(dyn, ctrl)]
            found = self._balls(own, group, bone)
            if found is None:
                continue
            at, radius = found
            need = np.ones((len(self.half), len(at)))
            if len(own.shapes):
                ratio, *_ = self._ratio(at, radius, rest, self.half[mine], self.radii[mine], np.ones(len(own.shapes)))
                if group == "breast":
                    above = {p.name for p in bone.parent_recursive} | set(own.breasts)
                    skip = (ratio < BESIDE) | np.array([s.bone in above for s in own.shapes])[:, None]
                    need[mine] = np.where(skip, 0.0, 1.0)
                else:
                    need[mine] = np.where(ratio < BURIED, 0.0, np.minimum(ratio, 1.0))
            to_ctrl = np.linalg.inv(np.array(B[ctrl].matrix_local))
            local = at @ to_ctrl[:3, :3].T + to_ctrl[:3, 3]
            some = need.max(axis=1) > 0
            self.balls[dyn] = local, radius, need[some], np.flatnonzero(some)
            self.group[dyn] = group
        # The two breasts keep the distance they have in the rest pose, or less if they don't touch in it.
        self.partner = {}
        pair = [(d, c) for g, d, c in bones if g == "breast" and d in self.balls]
        for (d, c), (other, oc) in zip(pair, pair[::-1]):
            if len(pair) == 2:
                a, b = (np.array(B[x].matrix_local) @ np.append(self.balls[y][0][0], 1) for x, y in ((c, d), (oc, other)))
                apart = min(np.linalg.norm(a - b), self.balls[d][1][0] + self.balls[other][1][0])
                self.partner[d] = other, float(apart)
        self.together = {}  # see touching()
        self.frames = None
        self.turned: dict[str, Quaternion] = {}  # how far each breast is pushed out of its own swing

    @staticmethod
    def _balls(own, group, bone):
        """(centers in armature space, radii), or None."""
        shape = (own.breasts if group == "breast" else own.strands).get(bone.name)
        if group == "breast":
            if shape is None:
                return None
            return shape.frame[None, :3, 3], np.array([0.85 * (shape.half + shape.radii.sum()) / 3])
        if shape is None:  # no skin of its own
            return np.array([bone.tail_local]), np.zeros(1)
        ends = [shape.frame[:3, 3] + shape.frame[:3, 0] * shape.half * s for s in (-1, 1)]
        tip = max(ends, key=lambda e: np.linalg.norm(e - np.array(bone.head_local)))
        return np.array([tip, shape.frame[:3, 3]]), np.full(2, shape.radii[2] * 0.7)

    @staticmethod
    def _ratio(at, radius, inverse, half, radii, scale):
        """How deep each ball is in each shape: (ratios, offsets from the shape's axis, radii with the ball's added)."""
        q = at @ inverse[:, :3, :3].transpose(0, 2, 1) + inverse[:, None, :3, 3]
        q[..., 0] -= np.clip(q[..., 0], -half[:, None], half[:, None])
        wide = radii[:, None, :] + (radius[None, :] / scale[:, None])[..., None]
        return np.sqrt(((q / wide) ** 2).sum(axis=2)), q, wide

    def follow(self):
        """Take the shapes' places on this frame, once every Body has its pose."""
        before = self.frames
        self.frames = np.linalg.inv(np.array(self.ob.matrix_world)) @ np.concatenate([b.world for b in self.everyone])
        self.moved = self.frames - (self.frames if before is None else before)
        size = np.abs(np.linalg.det(self.frames[:, :3, :3]))
        gone = size < 1e-12  # its bone is scaled to nothing
        solid = np.where(gone[:, None, None], np.eye(4), self.frames)
        self.inverse = np.linalg.inv(solid)
        self.inverse[gone, :3, 3] = 1e9
        self.scale = np.where(gone, 1.0, np.cbrt(size))
        self.stretch = np.linalg.norm(self.frames[:, :3, :3], axis=(1, 2))  # no direction is stretched more than this

    def _depths(self, dyn, frame, swing):
        """Each of the bone's balls, posed as `frame` and swung, against each shape it can touch: (its places from the
        bone's head, how deep they are, offsets from the shape's axis, ratios, needed ratios, shape numbers)."""
        local, radius, need, which = self.balls[dyn]
        v = local @ frame[:3, :3].T @ np.array(swing.to_matrix()).T
        scale = self.scale[which]
        ratio, q, wide = self._ratio(frame[:3, 3] + v, radius, self.inverse[which], self.half[which],
                                     self.radii[which], scale)
        return v, (need - ratio) * wide.min(axis=2) * scale[:, None], q, ratio, need, which

    def touching(self, bones):
        """Which of these strand bones, {dyn: (pose, swing)}, may be in a shape. Asking for all of them in one go is
        much faster than bone by bone, and most of the time none is."""
        names = tuple(d for d in bones if d in self.balls)
        if not names:
            return set()
        if names not in self.together:
            balls = [self.balls[d] for d in names]
            need = np.zeros((len(self.half), sum(len(b[1]) for b in balls)))
            last = 0
            for _, radius, depth, which in balls:
                need[which, last:last + len(radius)] = depth
                last += len(radius)
            some = np.flatnonzero(need.max(axis=1) > 0) if need.size else np.zeros(0, int)
            self.together[names] = (np.concatenate([b[1] for b in balls]), need[some], some,
                                    [(d, [Vector(p) for p in b[0]]) for d, b in zip(names, balls)])
        radius, need, some, places = self.together[names]
        if not len(some):
            return set()
        at, whose = [], []
        for d, points in places:
            m, swing = bones[d]
            head, turn = m.translation, m.to_3x3()
            for p in points:
                at.append((head + swing @ (turn @ p))[:])
                whose.append(d)
        at = np.array(at)
        middle = (at.min(axis=0) + at.max(axis=0)) / 2
        reach = np.linalg.norm(at - middle, axis=1).max()
        big = self.half[some] + self.radii[some].max(axis=1) + radius.max() / self.scale[some]
        near = np.linalg.norm(self.frames[some, :3, 3] - middle, axis=1) < reach + self.stretch[some] * big
        some, need = some[near], need[near]
        ratio, _, wide = self._ratio(at, radius, self.inverse[some], self.half[some], self.radii[some],
                                     self.scale[some])
        i, k = np.nonzero(ratio < need)
        deep = (need[i, k] - ratio[i, k]) * wide[i, k].min(axis=1) * self.scale[some[i]]
        return {whose[n] for n in k[deep > 0.5 * TOUCH * self.size]}  # push() has the last word

    def push(self, dyn, m, swing):
        """`swing` of a strand bone posed as `m`, turned further until it's out of every shape, and how far what it
        touches moved since the last frame. None: it was out."""
        if dyn not in self.balls:
            return None
        frame, before = np.array(m), swing
        for _ in range(TRIES):
            v, deep, q, ratio, need, which = self._depths(dyn, frame, swing)
            if not deep.size:
                break
            i, k = np.unravel_index(np.argmax(deep), deep.shape)
            if deep[i, k] <= TOUCH * self.size:
                break
            out = q[i, k] * (need[i, k] / max(ratio[i, k], 1e-3) - 1.0)
            swing = self._turn(v[k], self.frames[which[i], :3, :3] @ out) @ swing
            touched = which[i], frame[:3, 3] + v[k]
        if swing is before:
            return None
        if swing.angle > FURTHEST["hair"]:
            swing = Quaternion(swing.axis, FURTHEST["hair"])
        i, at = touched
        moved = self.moved[i] @ self.inverse[i] @ np.append(at, 1.0)
        return swing, Vector(moved[:3])

    def give_way(self, swings):
        """Breasts: {dyn: (pose, swing)} -> {dyn: (swing, state)}. The state is 'FREE', 'HELD' or, on the frame
        nothing holds it any more, 'LET_GO'; the swing is then the last one it was held in.

        Where a breast goes depends on where the hand is now and not on how it got there, so it's calm under a
        still hand, and passes smoothly to the other side when an arm goes right through."""
        moves = {d: self._aside(d, np.array(m), swing) for d, (m, swing) in swings.items()}
        for d, (other, apart) in self.partner.items():
            if d < other and d in swings and other in swings:
                self._part(d, other, apart, swings, moves)
        out = {}
        for d, (m, swing) in swings.items():
            v, move = moves[d]
            was = self.turned.get(d)
            if move is None:
                self.turned.pop(d, None)
                out[d] = (swing, 'FREE') if was is None else (was @ swing, 'LET_GO')
                continue
            turn = self._turn(v, move)
            turn = Quaternion(turn.axis, FURTHEST["breast"] * float(np.tanh(turn.angle / FURTHEST["breast"])))
            self.turned[d] = (was or Quaternion()).slerp(turn, FOLLOW)
            out[d] = self.turned[d] @ swing, 'HELD'
        return out

    def _aside(self, dyn, frame, swing):
        """(the breast's middle from its bone's head, how far to move it or None)."""
        v, deep, q, ratio, need, which = self._depths(dyn, frame, swing)
        v, deep, ratio = v[0], deep[:, 0], ratio[:, 0]
        touching = np.flatnonzero(deep > TOUCH * self.size)
        if not len(touching):
            return v, None
        axis = v / np.linalg.norm(v)
        move = np.zeros(3)
        for i in touching:
            normal = self.frames[which[i], :3, :3] @ q[i, 0]
            normal /= max(np.linalg.norm(normal), 1e-12)
            side = normal - axis * (normal @ axis)  # its bone can only turn it, not press it flat
            grip = min(1.0, ratio[i] / CENTER)
            move += deep[i] * deep[i] * grip * side / (side @ side + HEAD_ON)
        return v, move / deep[touching].sum()

    def _part(self, a, b, apart, swings, moves):
        """Keep two breasts apart. Each gives way by half."""
        (va, ma), (vb, mb) = moves[a], moves[b]
        poses = swings[a][0], swings[b][0]
        gap = (np.array(poses[0].translation) + va + (0 if ma is None else ma)
               - np.array(poses[1].translation) - vb - (0 if mb is None else mb))
        wide = np.linalg.norm(gap)
        short = apart * poses[0].to_scale()[0] - wide
        if short > 1e-3 * apart and wide > 1e-9:
            half = gap / wide * short / 2
            moves[a] = va, half if ma is None else ma + half
            moves[b] = vb, -half if mb is None else mb - half

    @staticmethod
    def _turn(v, move):
        v = Vector(v)
        return v.rotation_difference(v + Vector(move))
