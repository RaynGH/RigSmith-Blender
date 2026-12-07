"""Face control board: knobs beside the head that drive expressions.

Layout, as seen from the front (the board mirrors the face, so it reads without labels):

        brow.R   brow.L          2D: up/down, squeeze inward
        blink.R  blink.L         1D: down = blink, up = wide
       corner.R  mouth  corner.L 2D: up = smile, down = frown, out = stretch, in = pucker
                  jaw            2D: down = open, sideways = jaw left/right

Each knob position becomes 0..1 "channels" (ARKit-style names) stored on RS_board. Channels drive:
  * bones: every face dot has a hidden expr bone under it; its location/rotation is a driven sum of
    channel x offset. Offsets are guessed from bone names/positions, or recorded by the animator.
  * the jaw, through a pivot under the jaw control.
  * shape keys on the character's meshes, matched by name (Blink_L, eyeBlinkLeft, smile, あ...).
"""
from __future__ import annotations

import json
import re

import bpy
from mathutils import Vector

from .core import parse_name
from .rig.common import add_driver, bone_var, mapping_of, prop_var, save_state

BOARD = "RS_board"
CURVE = "^2"  # auto_expressions key suffix: offsets scaled by the channel squared
EXPR_KEY = "rigsmith_expr"  # on the object: {"recorded": {channel: {bone: [lx, ly, lz, rx, ry, rz]}}}
JAW = "__jaw__"

# knob: (kind, x, z, label) in board cells; x > 0 = character's left (viewer's right).
KNOBS = {
    "brow.R": ("2d", -1.6, 2.3, "BROW R"), "brow.L": ("2d", 1.6, 2.3, "BROW L"),
    "blink.R": ("1d", -1.6, 1.0, "BLINK R"), "blink.L": ("1d", 1.6, 1.0, "BLINK L"),
    "pupils": ("1d", 0.0, 1.0, "PUPILS"),  # down = shrink (shock), up = dilate
    "corner.R": ("2d", -1.6, -0.5, "MOUTH R"), "corner.L": ("2d", 1.6, -0.5, "MOUTH L"),
    "mouth": ("2d", 0.0, -0.5, "MOUTH"), "jaw": ("2d", 0.0, -1.9, "JAW"),
    # Only on models with teeth bones.
    "teeth.upper": ("2d", -1.6, -1.9, "TEETH UP"), "teeth.lower": ("2d", 1.6, -1.9, "TEETH LOW"),
}
TEETH_KNOBS = ("teeth.upper", "teeth.lower")
# channel: (knob, local axis, sign). Knob local X points to the character's RIGHT, Z up.
CHANNELS = {
    "browUp_L": ("brow.L", "z", 1), "browDown_L": ("brow.L", "z", -1), "browSqueeze_L": ("brow.L", "x", 1),
    "browUp_R": ("brow.R", "z", 1), "browDown_R": ("brow.R", "z", -1), "browSqueeze_R": ("brow.R", "x", -1),
    "eyeWide_L": ("blink.L", "z", 1), "eyeBlink_L": ("blink.L", "z", -1),
    "eyeWide_R": ("blink.R", "z", 1), "eyeBlink_R": ("blink.R", "z", -1),
    "pupilShrink": ("pupils", "z", -1), "pupilDilate": ("pupils", "z", 1),
    "mouthSmile_L": ("corner.L", "z", 1), "mouthFrown_L": ("corner.L", "z", -1),
    "mouthStretch_L": ("corner.L", "x", -1), "mouthPucker_L": ("corner.L", "x", 1),
    "mouthSmile_R": ("corner.R", "z", 1), "mouthFrown_R": ("corner.R", "z", -1),
    "mouthStretch_R": ("corner.R", "x", 1), "mouthPucker_R": ("corner.R", "x", -1),
    "mouthUp": ("mouth", "z", 1), "mouthDown": ("mouth", "z", -1),
    "mouthLeft": ("mouth", "x", -1), "mouthRight": ("mouth", "x", 1),
    "jawOpen": ("jaw", "z", -1), "jawLeft": ("jaw", "x", -1), "jawRight": ("jaw", "x", 1),
    "teethUpperUp": ("teeth.upper", "z", 1), "teethUpperDown": ("teeth.upper", "z", -1),
    "teethUpperLeft": ("teeth.upper", "x", -1), "teethUpperRight": ("teeth.upper", "x", 1),
    "teethLowerUp": ("teeth.lower", "z", 1), "teethLowerDown": ("teeth.lower", "z", -1),
    "teethLowerLeft": ("teeth.lower", "x", -1), "teethLowerRight": ("teeth.lower", "x", 1),
}

# Shape-key names each channel picks up (after _norm). A tuple drives the key with the average.
_ALIASES = {
    "eyeBlink_L": ["eyeblinkl", "blinkl", "winkl", "eyeclosel", "eyeclosedl", "closeeyel"],
    "eyeBlink_R": ["eyeblinkr", "blinkr", "winkr", "eyecloser", "eyeclosedr", "closeeyer"],
    ("eyeBlink_L", "eyeBlink_R"): ["blink", "eyeblink", "eyesclosed", "eyeclose", "closeeyes", "まばたき"],
    "eyeWide_L": ["eyewidel", "widel", "eyeopenl"], "eyeWide_R": ["eyewider", "wider", "eyeopenr"],
    ("eyeWide_L", "eyeWide_R"): ["eyewide", "eyeswide", "wide", "surprised"],
    "mouthSmile_L": ["mouthsmilel", "smilel"], "mouthSmile_R": ["mouthsmiler", "smiler"],
    ("mouthSmile_L", "mouthSmile_R"): ["smile", "mouthsmile", "happy", "にっこり", "にやり"],
    "mouthFrown_L": ["mouthfrownl", "frownl"], "mouthFrown_R": ["mouthfrownr", "frownr"],
    ("mouthFrown_L", "mouthFrown_R"): ["frown", "mouthfrown", "sad"],
    "mouthStretch_L": ["mouthstretchl", "stretchl"], "mouthStretch_R": ["mouthstretchr", "stretchr"],
    ("mouthPucker_L", "mouthPucker_R"): ["mouthpucker", "pucker", "kiss", "mouthfunnel", "funnel", "う"],
    "browUp_L": ["browupl", "browouterupl", "browraisel"], "browUp_R": ["browupr", "browouterupr", "browraiser"],
    ("browUp_L", "browUp_R"): ["browup", "browsup", "browraise", "browinnerup", "上"],
    "browDown_L": ["browdownl", "browlowerl"], "browDown_R": ["browdownr", "browlowerr"],
    ("browDown_L", "browDown_R"): ["browdown", "browsdown", "angry", "怒り", "下"],
    "jawOpen": ["jawopen", "mouthopen", "open", "aa", "a", "ah", "あ"],
    "jawLeft": ["jawl"], "jawRight": ["jawr"], "mouthLeft": ["mouthl"], "mouthRight": ["mouthr"],
    "pupilShrink": ["pupilshrink", "pupilsmall", "smallpupil", "pupilssmall", "pupilsshrink", "pupilcontract",
                    "irissmall", "瞳小", "瞳縮小", "hitomishou"],
    "pupilDilate": ["pupildilate", "pupilbig", "bigpupil", "pupilsbig", "pupilslarge", "pupillarge",
                    "irisbig", "瞳大", "瞳拡大"],
}
# Pupil size at the ends of the PUPILS slider (scale of the pupil bones).
PUPIL_MIN, PUPIL_MAX = 0.5, 1.5
PUPIL_WORDS = {"pupil", "pupils", "iris", "hitomi"}
_MATCH = {alias: ch for ch, names in _ALIASES.items() for alias in names}


def _norm(name: str) -> str:
    s = name.lower().replace("left", "l").replace("right", "r")
    return "".join(c for c in s if c.isalnum())


def match_channel(key_name: str):
    """Channel (or tuple of channels to average) a shape key name belongs to, or None."""
    return _MATCH.get(_norm(key_name))


# --- building (edit mode) ----------------------------------------------------------

def build(b, face_center: Vector, half_width: float, has_teeth: bool = False):
    """Board bones, next to the face. `b` is the rig builder (edit mode)."""
    H, up, fwd = b.H, b.up, b.fwd
    left = up.cross(fwd)
    g = 0.035 * H  # one board cell
    r = 0.5 * g    # knob travel
    pos = face_center + left * (half_width + 2.6 * g) + fwd * (0.5 * g)
    b.oriented(BOARD, pos, fwd, 0.03 * H, "RS_head")
    b.show(BOARD, "text:square:FACE:0.16", 3.3 * g, "board", "face_board", False)
    for knob, (kind, x, z, label) in KNOBS.items():
        if knob in TEETH_KNOBS and not has_teeth:
            continue
        p = pos + left * (x * g) + up * (z * g)
        frame = f"RS_board_frame_{knob}"
        b.oriented(frame, p, fwd, 0.02 * H, BOARD)
        shape = f"text:{'square' if kind == '2d' else 'slider'}:{label}"
        b.show(frame, shape, r, "board", "face_board", True)
        b.frames.append(frame)
        name = f"RS_board_{knob}"
        b.oriented(name, p, fwd, 0.02 * H, BOARD)
        side = knob[-1] if knob[-2:] in (".L", ".R") else None
        b.show(name, "circle", 0.3 * r, side, "face_board", False)
        b.knobs[name] = [kind, r]


# --- automatic expressions ----------------------------------------------------------

def category(name: str):
    w = set(parse_name(name).words)
    if w & {"frown", "socket", "eyesocket", "tongue"}:
        return None, None
    vert = "upper" if w & {"upper", "up", "top"} else "lower" if w & {"lower", "low", "bottom", "bot"} else None
    if w & {"teeth", "tooth", "ha"}:
        return "teeth", vert
    if w & {"eyelid", "lid", "lids", "mabuta"}:
        return "lid", vert
    if w & {"brow", "eyebrow", "brows", "mayu", "miken"}:
        return "brow", vert
    if w & {"lip", "lips", "mouth", "kuchi"}:
        return "lip", vert
    if w & {"cheek", "cheeks", "hoho"}:
        return "cheek", vert
    return None, None


def _eye_centers(ob, lids, pos, fwd) -> dict:
    """side -> eyeball center (the mapped eye bone's pivot), when that side's lids sit around it like
    a shell: all in front of it and about equally far. Otherwise the lids move in straight lines."""
    R, B = mapping_of(ob), ob.data.bones
    out = {}
    for s in "LR":
        bones = lids[s]["upper"] + lids[s]["lower"]
        if f"eye.{s}" not in R or not bones:
            continue
        c = B[R[f"eye.{s}"]].head_local
        rad = [(pos[o] - c).length for o in bones]
        if min(rad) < 1e-5 or max(rad) > 1.5 * min(rad) or any((pos[o] - c).dot(fwd) <= 0 for o in bones):
            continue
        out[s] = c.copy()
    return out


def auto_expressions(ob, state) -> dict:
    """channel -> {original bone or JAW: [lx, ly, lz, rx, ry, rz]} in the expr bones' local space.
    A channel + CURVE entry holds offsets that scale with the channel squared (curved paths)."""
    B = ob.data.bones
    face = {o: v for o, v in state.get("face", {}).items() if o in B}
    up, fwd = Vector(state["up"]), Vector(state["fwd"])
    left = up.cross(fwd).normalized()
    right = -left  # expr bones' local X
    out: dict[str, dict] = {ch: {} for ch in CHANNELS}
    if state.get("jaw_expr"):
        out["jawOpen"][JAW] = [0, 0, 0, -0.42, 0, 0]
        out["jawLeft"][JAW] = [0, 0, 0, 0, 0, 0.12]
        out["jawRight"][JAW] = [0, 0, 0, 0, 0, -0.12]
    if not face:
        return out

    pos = {o: B[o].head_local.copy() for o in face}
    cat = {o: category(o) for o in face}
    # The head bone sits on the character's midline; face rigs themselves aren't always symmetric.
    if "RS_head" in B:
        c_lat = B["RS_head"].head_local.dot(left)
    else:
        lat_all = [p.dot(left) for p in pos.values()]
        c_lat = (max(lat_all) + min(lat_all)) / 2
    lat = {o: pos[o].dot(left) - c_lat for o in face}
    ref = [abs(lat[o]) for o in face if cat[o][0] in ("brow", "lid")] or [abs(v) for v in lat.values()]
    k = max(2 * max(ref), 1e-4)  # face width
    lips = [abs(lat[o]) for o in face if cat[o][0] == "lip"]
    mw = max(lips) if lips and max(lips) > 1e-6 else 0.25 * k

    def side_of(o):
        s = parse_name(o).side
        if s:
            return s
        return "L" if lat[o] > 0.03 * k else "R" if lat[o] < -0.03 * k else "C"

    def add(ch, o, v: Vector):
        if v.length < 1e-7:
            return
        cur = out.setdefault(ch, {}).setdefault(o, [0.0] * 6)
        local = (v.dot(right), v.dot(fwd), v.dot(up))
        for i in range(3):
            cur[i] += local[i]

    lids = {s: {"upper": [], "lower": []} for s in "LR"}
    for o in face:
        kind, vert = cat[o]
        s = side_of(o)
        if kind == "lid" and s in "LR":
            if vert is None:
                eye = [pos[x] for x in face if cat[x][0] == "lid" and side_of(x) == s]
                vert = "upper" if pos[o].dot(up) >= sum((p.dot(up) for p in eye), 0.0) / len(eye) else "lower"
            lids[s][vert].append(o)
    eye_center = _eye_centers(ob, lids, pos, fwd)

    def add_lid(ch, s, o, move: Vector):
        """A lid slides over the eyeball, not through it. A plain driver moves the bone in a straight
        line, which cuts into the ball and lets the iris poke through a closed lid. So the path is a
        curve, start + c*A + c*c*B, through the start, the middle of the arc and its end, kept 1% above
        the ball (the c*c part goes in the channel's CURVE entry)."""
        c = eye_center.get(s)
        start = pos[o] - c if c is not None else None
        if start is None or (start + move).length < 1e-7 or start.angle(start + move, 0.0) < 1e-3:
            add(ch, o, move)
            return
        lift = 1.01 * start.length
        end = (start + move).normalized() * lift - start
        mid = (start.normalized() + (start + move).normalized()).normalized() * lift - start
        add(ch, o, 4 * mid - end)
        add(ch + CURVE, o, 2 * end - 4 * mid)

    for o in face:
        kind, vert = cat[o]
        s = side_of(o)
        out_dir = left if s == "L" else right if s == "R" else Vector()
        if kind == "lip":
            w = min(abs(lat[o]) / mw, 1.0)
            for S in "LR":
                if s == S:
                    od = out_dir
                    # Lip bones often carry only part of the lip skin, so these are on the strong side.
                    add(f"mouthSmile_{S}", o, (up * 0.12 + od * 0.06 - fwd * 0.02) * (k * w * w))
                    add(f"mouthFrown_{S}", o, (-up * 0.08 + od * 0.01) * (k * w * w))
                    add(f"mouthStretch_{S}", o, (od * 0.09 - up * 0.015) * (k * w))
                    add(f"mouthPucker_{S}", o, (-od * 0.10 * w + fwd * 0.05 * (1 - 0.5 * w)) * k)
                elif s == "C":
                    add(f"mouthPucker_{S}", o, fwd * 0.025 * k)
            add("mouthLeft", o, left * 0.05 * k)
            add("mouthRight", o, right * 0.05 * k)
            add("mouthUp", o, up * 0.03 * k)
            add("mouthDown", o, -up * 0.03 * k)
        elif kind == "teeth" and vert in ("upper", "lower"):
            row = "Upper" if vert == "upper" else "Lower"
            add(f"teeth{row}Up", o, up * 0.025 * k)
            add(f"teeth{row}Down", o, -up * 0.025 * k)
            add(f"teeth{row}Left", o, left * 0.015 * k)
            add(f"teeth{row}Right", o, right * 0.015 * k)
        elif kind == "cheek" and s in "LR":
            add(f"mouthSmile_{s}", o, (up * 0.03 + out_dir * 0.01) * k)
        elif kind == "brow":
            inner = 1.0 - min(abs(lat[o]) / (0.5 * k), 1.0)
            for S in "LR":
                if s not in (S, "C"):
                    continue
                share = 0.5 if s == "C" else 1.0
                inward = (right if S == "L" else left)
                add(f"browUp_{S}", o, up * 0.06 * k * share)
                add(f"browDown_{S}", o, (-up * 0.04 + inward * 0.01) * k * share)
                add(f"browSqueeze_{S}", o, (inward * 0.035 - up * 0.01) * k * inner * share)
        elif kind == "lid" and s in "LR":
            role = "upper" if o in lids[s]["upper"] else "lower"
            other = lids[s]["lower" if role == "upper" else "upper"]
            if other:
                near = min(other, key=lambda x: abs(lat[x] - lat[o]))
                gap = pos[near] - pos[o]
                add_lid(f"eyeBlink_{s}", s, o, gap * (0.85 if role == "upper" else 0.15))
            elif role == "upper":
                add_lid(f"eyeBlink_{s}", s, o, -up * 0.04 * k)
            add_lid(f"eyeWide_{s}", s, o, up * (0.02 if role == "upper" else -0.01) * k)
            if role == "lower":  # a real smile pushes the cheeks up into the lower lids
                add(f"mouthSmile_{s}", o, up * 0.012 * k)
    return out


# --- setup (object mode) -----------------------------------------------------------

def _recorded(ob) -> dict:
    return json.loads(ob.get(EXPR_KEY, "{}")).get("recorded", {})


def _save_recorded(ob, rec):
    ob[EXPR_KEY] = json.dumps({"recorded": rec})


def is_recorded(ob, channel) -> bool:
    return channel in _recorded(ob)


def _prop_path(ch):
    return f'pose.bones["{BOARD}"]["{ch}"]'


def setup(ob, state):
    """Limits, channel drivers, expression drivers and shape-key links. Needs the rig's state saved."""
    P, B = ob.pose.bones, ob.data.bones
    if BOARD not in P:
        return
    for frame in state.get("frames", []):
        B[frame].hide_select = True
    knobs = state.get("knobs", {})
    for name, (kind, r) in knobs.items():
        pb = P[name]
        pb.lock_location = (kind == "1d", True, False)
        pb.lock_rotation = (True, True, True)
        pb.lock_rotation_w = True
        pb.lock_scale = (True, True, True)
        c = pb.constraints.new('LIMIT_LOCATION')
        c.name = "RS Limit"
        c.owner_space = 'LOCAL'
        c.use_min_x = c.use_max_x = c.use_min_y = c.use_max_y = c.use_min_z = c.use_max_z = True
        c.min_x, c.max_x = (0.0, 0.0) if kind == "1d" else (-r, r)
        c.min_z, c.max_z = -r, r
        c.use_transform_limit = True
    board = P[BOARD]
    for ch, (knob, axis, sign) in CHANNELS.items():
        if f"RS_board_{knob}" not in knobs:
            continue
        board[ch] = 0.0
        board.id_properties_ui(ch).update(min=0.0, max=1.0, description="Driven by the face board")
        r = knobs[f"RS_board_{knob}"][1]
        # A 0.05% dead zone at both ends absorbs float noise in bone matrices, so a centered knob reads
        # exactly 0 (no faint shape-key bleed) and a fully pushed one exactly 1.
        add_driver(ob, _prop_path(ch), f"max(0.0, min(1.0, ({sign}*v/{r!r} - 0.0005)*1.001001))",
                   [bone_var("v", ob, f"RS_board_{knob}", 'LOC_' + axis.upper())])
    # Pupils: the PUPILS slider scales the pupil bones (down = small, shocked; up = big).
    pk = "RS_board_pupils"
    for name in state.get("pupils", []):
        if pk not in knobs or name not in P:
            continue
        r = knobs[pk][1]
        c = P[name].constraints.new('TRANSFORM')
        c.name = "RS Pupil"
        c.target, c.subtarget = ob, pk
        c.owner_space = c.target_space = 'LOCAL'
        c.map_from, c.map_to = 'LOCATION', 'SCALE'
        c.from_min_z, c.from_max_z = -r, r
        c.map_to_x_from = c.map_to_y_from = c.map_to_z_from = 'Z'
        c.to_min_x_scale = c.to_min_y_scale = c.to_min_z_scale = PUPIL_MIN
        c.to_max_x_scale = c.to_max_y_scale = c.to_max_z_scale = PUPIL_MAX
        c.mix_mode_scale = 'MULTIPLY'  # keeps any scaling the animator gives the pupil itself
    for orig, (dot, expr) in state.get("face", {}).items():
        P[dot].rotation_mode = 'XYZ'
        P[expr].rotation_mode = 'XYZ'
    if state.get("jaw_expr"):
        P[state["jaw_expr"]].rotation_mode = 'XYZ'
    apply_expressions(ob, state)
    link_shape_keys(ob, state)


def _expr_bones(state):
    out = {o: expr for o, (dot, expr) in state.get("face", {}).items()}
    if state.get("jaw_expr"):
        out[JAW] = state["jaw_expr"]
    return out


def apply_expressions(ob, state):
    """(Re)build the expr-bone drivers from automatic + recorded expressions."""
    bones = _expr_bones(state)
    targets = set(bones.values())
    if ob.animation_data:
        for fc in list(ob.animation_data.drivers):
            m = re.match(r'pose\.bones\["([^"]+)"\]\.(location|rotation_euler)$', fc.data_path)
            if m and m.group(1) in targets:
                ob.animation_data.drivers.remove(fc)
    exprs = auto_expressions(ob, state)
    recorded = _recorded(ob)
    for ch in recorded:  # a recorded expression replaces the automatic one, curve included
        exprs.pop(ch + CURVE, None)
    exprs.update(recorded)
    terms: dict[tuple[str, int], list[tuple[str, float, bool]]] = {}
    knobs = state.get("knobs", {})
    for key, per_bone in exprs.items():
        ch = key.removesuffix(CURVE)
        if ch not in CHANNELS or f"RS_board_{CHANNELS[ch][0]}" not in knobs:
            continue
        for o, vals in per_bone.items():
            if o not in bones:
                continue
            for i, val in enumerate(vals):
                if abs(val) > 1e-7:
                    terms.setdefault((bones[o], i), []).append((ch, val, key != ch))
    P = ob.pose.bones
    for name in targets:
        P[name].location = (0, 0, 0)
        P[name].rotation_euler = (0, 0, 0)
    for (name, i), parts in terms.items():
        path = "location" if i < 3 else "rotation_euler"
        expression = "+".join(f"c{j}*{f'c{j}*' if curve else ''}{val:.6g}"
                              for j, (_, val, curve) in enumerate(parts)).replace("+-", "-")
        add_driver(ob, f'pose.bones["{name}"].{path}', expression,
                   [prop_var(f"c{j}", ob, _prop_path(ch)) for j, (ch, _, _) in enumerate(parts)], i % 3)


def record(ob, state, channel):
    """Save the current pose of the face dots (and the jaw control) as this channel's expression,
    then put the dots back to rest so the pose isn't applied twice."""
    P, B = ob.pose.bones, ob.data.bones
    data = {}
    for orig, (dot, expr) in state.get("face", {}).items():
        pb = P[dot]
        vals = list(pb.location) + list(pb.rotation_euler)
        if any(abs(x) > 1e-6 for x in vals):
            data[orig] = vals
    jaw_expr = state.get("jaw_expr")
    if jaw_expr and "RS_jaw" in P:
        q = P["RS_jaw"].matrix_basis.to_quaternion()
        if q.angle > 1e-5:
            rest_j = B["RS_jaw"].matrix_local.to_quaternion()
            rest_e = B[jaw_expr].matrix_local.to_quaternion()
            local = rest_e.inverted() @ rest_j @ q @ rest_j.inverted() @ rest_e
            data[JAW] = [0, 0, 0] + list(local.to_euler('XYZ'))
    rec = _recorded(ob)
    rec[channel] = data
    _save_recorded(ob, rec)
    for orig, (dot, expr) in state.get("face", {}).items():
        P[dot].location = (0, 0, 0)
        P[dot].rotation_euler = (0, 0, 0)
    if "RS_jaw" in P:
        P["RS_jaw"].matrix_basis.identity()
        P["RS_jaw"].rotation_quaternion = (1, 0, 0, 0)
    apply_expressions(ob, state)
    return len(data)


def reset(ob, state, channel):
    rec = _recorded(ob)
    rec.pop(channel, None)
    _save_recorded(ob, rec)
    apply_expressions(ob, state)


# --- shape keys ---------------------------------------------------------------------

def meshes(ob):
    return [m for m in bpy.data.objects if m.type == 'MESH' and m.data.shape_keys
            and any(mod.type == 'ARMATURE' and mod.object == ob for mod in m.modifiers)]


def _manual_links(ob) -> dict:
    out = {}
    for it in ob.data.rigsmith.face_links:
        mesh, _, key = it.bone.partition("\t")
        out[(mesh, key)] = it.role
    return out


def _key_path(key: str) -> str:
    return f'key_blocks["{bpy.utils.escape_identifier(key)}"].value'  # safe for names with quotes


def unlink_shape_keys(ob, state):
    for mesh, key, _ in state.get("shape_links", []):
        m = bpy.data.objects.get(mesh)
        sk = m.data.shape_keys if m and m.type == 'MESH' else None
        if sk and sk.animation_data:
            fc = sk.animation_data.drivers.find(_key_path(key))
            if fc:
                sk.animation_data.drivers.remove(fc)
    state["shape_links"] = []


def link_shape_keys(ob, state):
    """Drive matching shape keys from the board. Keys already driven by something else are left alone."""
    unlink_shape_keys(ob, state)
    manual = _manual_links(ob)
    links = []
    for m in meshes(ob):
        sk = m.data.shape_keys
        for kb in sk.key_blocks[1:]:
            ch = manual.get((m.name, kb.name))
            if ch is not None:
                ch = tuple(ch.split("+")) if "+" in ch else ch
            else:
                ch = match_channel(kb.name)
            if not ch:
                continue
            path = _key_path(kb.name)
            if sk.animation_data and sk.animation_data.drivers.find(path):
                continue
            chans = ch if isinstance(ch, tuple) else (ch,)
            if any(c not in ob.pose.bones[BOARD] for c in chans):  # e.g. teeth on a board without teeth
                continue
            n = len(chans)
            expression = "c0" if n == 1 else "(" + "+".join(f"c{j}" for j in range(n)) + f")/{n}"
            add_driver(sk, path, expression, [prop_var(f"c{j}", ob, _prop_path(c)) for j, c in enumerate(chans)])
            links.append([m.name, kb.name, "+".join(chans)])
    state["shape_links"] = links
    save_state(ob, state)
    return links
