"""The character's own shape keys on the face board.

They're found by name, in the styles models come in: plain (Blink_L), ARKit, MMD, VRoid and VRChat. Each expression
gets one key per mesh: models often have several for the same thing (Blink, Blink_L, vrc.blink), and together they'd
move the face twice as far. Link… in the panel connects any other key by hand.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

import bpy
import numpy as np
from mathutils import Vector

from . import face_board
from .rig.common import action_curves, add_driver, prop_var, save_state

# Names as _norm writes them, the best match first. These are for keys that move both sides; the same name with a side
# (smile -> Smile_L, Left Smile, smileRight, 左...) is the key for that side only.
_TWO_SIDED = {
    "eyeBlink": ("eyeblink", "blink", "eyesclosed", "eyeclosed", "eyeclose", "closeeyes", "closeeye", "まばたき",
                 "fcleyeclose"),
    "eyeWide": ("eyewide", "eyeswide", "wide", "fcleyespread", "びっくり", "surprised", "fcleyesurprised"),
    "mouthSmile": ("mouthsmile", "smile", "口角上げ", "にっこり", "fclmthfun", "happy", "にやり", "grin"),
    "mouthFrown": ("mouthfrown", "frown", "口角下げ", "sad", "fclmthsorrow"),
    "mouthStretch": ("mouthstretch", "stretch", "口横広げ", "い", "fclmthi", "vih", "i"),
    "mouthPucker": ("mouthpucker", "pucker", "kiss", "mouthfunnel", "funnel", "う", "fclmthu", "vou", "u"),
    "browUp": ("browup", "browsup", "browouterup", "browraise", "上", "fclbrwsurprised"),
    "browDown": ("browdown", "browsdown", "browlower", "下", "怒り", "angry", "fclbrwangry"),
    # An angry key goes here when the model also has one that just lowers the brows.
    "browSqueeze": ("browsqueeze", "怒り", "angry", "fclbrwangry"),
}
# Only ever one side. Without a side in the name it's the left eye (MMD: ウィンク = left, ウィンク右 = right).
_WINKS = ("ウィンク2", "wink", "ウィンク")
_ONE_SIDED = {"eyeWide": ("eyeopen",)}
_MIDDLE = {
    "jawOpen": ("jawopen", "mouthopen", "open", "あ", "fclmtha", "vaa", "aa", "ah", "a"),
    "pupilShrink": ("pupilshrink", "pupilsmall", "smallpupil", "pupilssmall", "pupilsshrink", "pupilcontract",
                    "irissmall", "瞳小", "瞳縮小", "hitomishou"),
    "pupilDilate": ("pupildilate", "pupilbig", "bigpupil", "pupilsbig", "pupilslarge", "pupillarge", "irisbig",
                    "瞳大", "瞳拡大"),
}
_INNER_BROWS = "browinnerup"  # ARKit: its outer halves are keys of their own, so it joins them

_SIDES = {"l": "l", "left": "l", "左": "l", "r": "r", "right": "r", "右": "r"}
_PREFIX = re.compile(r"^(?:vrc\.|.*blend_?shapes?\w*[.:]|.*(?=Fcl_))", re.IGNORECASE)  # blendShape1.jawOpen


def _norm(name: str) -> str:
    s = name.lower().replace("left", "l").replace("right", "r").replace("eyebrow", "brow")
    return "".join(c for c in s if c.isalnum())


def _spellings(name: str):
    """Ways to read a key's name: as it is, without an exporter's prefix, and with the side at the end."""
    name = unicodedata.normalize("NFKC", name)  # MMD's half-width ｳｨﾝｸ and full-width ２
    for s in dict.fromkeys((name, _PREFIX.sub("", name))):
        yield _norm(s)
        words = [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+|[左右]|[^\W\d_a-zA-Z左右]+", s)]
        sides = [w for w in words if w in _SIDES]
        if len(sides) == 1:
            yield _norm("".join(w for w in words if w not in _SIDES)) + _SIDES[sides[0]]


@lru_cache(maxsize=None)
def _names() -> dict:
    """name -> [(place in the order of preference, channels)]"""
    out = {}

    def add(name, *channels):
        out.setdefault(name, []).append((len(out), channels))
    for base, names in _TWO_SIDED.items():
        left, right = f"{base}_L", f"{base}_R"
        winks = _WINKS if base == "eyeBlink" else ()
        for name in names + _ONE_SIDED.get(base, ()) + winks:
            add(name + "l", left)
            add(name + "r", right)
            if name in winks:
                add(name, left)
            elif name in names:
                add(name, left, right)
    add(_INNER_BROWS, "browUp_L", "browUp_R")
    for ch in face_board.CHANNELS:
        if ch[-2:] not in ("_L", "_R"):
            for name in _MIDDLE.get(ch, (_norm(ch),)):
                add(name, ch)
    return out


def match(key_name: str) -> list:
    """What a key could be, going by its name: [(place in the order of preference, channels)], or []."""
    return next((_names()[s] for s in _spellings(key_name) if s in _names()), [])


def choose(names, taken=(), side_moved=lambda name: None) -> dict:
    """{key name: the channels it follows (two = their average)}, one key per expression.

    taken: channels that have a key already. side_moved(name): "L" or "R" if the key only moves that side."""
    found = []
    for name in names:
        for place, chans in match(name):
            if len(chans) == 1 and chans[0][-2:] in ("_L", "_R"):
                chans = (chans[0][:-1] + (side_moved(name) or chans[0][-1]),)
            found.append((place, chans, name))
    single = {chans[0] for _, chans, _ in found if len(chans) == 1}

    def order(item):  # a key for each side, then one for both, then a side whose other side has none
        place, chans, _ = item
        if len(chans) == 2:
            return 1, place
        base, side = chans[0][:-1], chans[0][-2:]
        return 2 if side in ("_L", "_R") and not {base + "L", base + "R"} <= single else 0, place
    out, covered = {}, set(taken)
    for _, chans, name in sorted(found, key=order):
        joins = _INNER_BROWS in _spellings(name)
        if name not in out and (joins or not covered.issuperset(chans)):
            out[name] = chans
            if not joins:
                covered.update(chans)
    return out


def _side_moved(ob, state, mesh, name):
    """The side of the face this key moves, if it's only one: some models name their left and right the other way
    round."""
    key = mesh.data.shape_keys.key_blocks[name]
    if "up" not in state or "RS_head" not in ob.data.bones:
        return None
    rest, moved = (np.empty(3 * len(key.data), np.float32) for _ in range(2))
    key.relative_key.data.foreach_get("co", rest)
    key.data.foreach_get("co", moved)
    by = np.abs(moved - rest).reshape(-1, 3).sum(1)
    if not by.any():
        return None
    left = Vector(state["up"]).cross(Vector(state["fwd"])).normalized()
    to_rig = np.array(ob.matrix_world.inverted() @ mesh.matrix_world)
    where = (rest.reshape(-1, 3) @ to_rig[:3, :3].T + to_rig[:3, 3]) @ np.array(left)
    share = by[where > ob.data.bones["RS_head"].head_local.dot(left)].sum() / by.sum()
    return "L" if share > 0.9 else "R" if share < 0.1 else None


# --- links ------------------------------------------------------------------------------------

def meshes(ob):
    return [m for m in bpy.data.objects if m.type == 'MESH' and m.data.shape_keys
            and any(mod.type == 'ARMATURE' and mod.object == ob for mod in m.modifiers)]


def _path(key: str) -> str:
    return f'key_blocks["{bpy.utils.escape_identifier(key)}"].value'  # safe for names with quotes


def _animated(sk) -> set[str]:
    """Paths of the keys with keyframes of their own. Ones that stay at 0 don't count: importers add those."""
    ad = sk.animation_data
    if ad is None:
        return set()
    curves = [*action_curves(ad), *(fc for t in ad.nla_tracks for s in t.strips for fc in action_curves(s))]
    return {fc.data_path for fc in curves if any(abs(k.co.y) > 1e-4 for k in fc.keyframe_points)}


def unlink(ob, state):
    for mesh, key, _ in state.get("shape_links", []):
        m = bpy.data.objects.get(mesh)
        sk = m.data.shape_keys if m and m.type == 'MESH' else None
        if sk and sk.animation_data:
            fc = sk.animation_data.drivers.find(_path(key))
            if fc:
                sk.animation_data.drivers.remove(fc)
    state["shape_links"] = []


def link(ob, state, keep=True) -> list[str]:
    """Drive the matching shape keys from the board. keep: the links there already are stay as they are, and only
    expressions without a key get one. Without it, all but the hand-made links are chosen again.

    Keys with a driver or keyframes of their own are left alone, unless they were linked before or by hand.
    Returns the ones left alone because of their keyframes."""
    board = ob.pose.bones.get(face_board.BOARD)
    before = {(mesh, key): tuple(chans.split("+")) for mesh, key, chans in state.get("shape_links", [])}
    unlink(ob, state)
    by_hand = {tuple(it.bone.split("\t", 1)): tuple(it.role.split("+")) for it in ob.data.rigsmith.face_links}
    links, left_alone = [], []
    for m in meshes(ob) if board else ():
        sk = m.data.shape_keys
        animated = _animated(sk)
        fixed, free = {}, []
        for kb in sk.key_blocks[1:]:
            at, path = (m.name, kb.name), _path(kb.name)
            if sk.animation_data and sk.animation_data.drivers.find(path):
                continue
            if at in by_hand or keep and at in before:
                fixed[kb.name] = by_hand.get(at) or before[at]
            elif path in animated and at not in before:
                left_alone += [kb.name] if match(kb.name) else []
            else:
                free.append(kb.name)
        chosen = choose(free, {ch for chans in fixed.values() for ch in chans},
                        lambda name: _side_moved(ob, state, m, name))
        for name, chans in {**fixed, **chosen}.items():
            if any(ch not in board for ch in chans):  # e.g. teeth on a board without teeth
                continue
            expression = "c0" if len(chans) == 1 else "(c0+c1)/2"
            add_driver(sk, _path(name), expression,
                       [prop_var(f"c{j}", ob, face_board.prop_path(ch)) for j, ch in enumerate(chans)])
            links.append([m.name, name, "+".join(chans)])
    state["shape_links"] = links
    save_state(ob, state)
    return left_alone
