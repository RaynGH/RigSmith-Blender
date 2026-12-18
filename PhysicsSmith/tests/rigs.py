"""Synthetic humanoid skeletons in the naming conventions found on downloaded models.

Each convention returns (bones, expected) where expected maps body roles to
the bone that should be found. Skeletons are Z-up, facing -Y, T-pose, and carry
the clutter real rips have: twist/IK/end/D bones, hair, breasts, metacarpals.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from physicssmith.core import BoneInfo  # noqa: E402

FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def template(spine_n=3, neck_n=1, finger_segs=3):
    """role -> (parent_role, head, tail)"""
    T = {"hips": (None, (0, 0, 1.0), (0, 0, 1.1))}
    prev, z0, z1 = "hips", 1.1, 1.5
    for i in range(spine_n):
        r = f"spine_{i + 1:02d}"
        T[r] = (prev, (0, 0, z0 + i * (z1 - z0) / spine_n), (0, 0, z0 + (i + 1) * (z1 - z0) / spine_n))
        prev = r
    top_spine = prev
    for i in range(neck_n):
        r = f"neck_{i + 1:02d}"
        T[r] = (prev, (0, 0, 1.5 + i * 0.1 / neck_n), (0, 0, 1.5 + (i + 1) * 0.1 / neck_n))
        prev = r
    T["head"] = (prev, (0, 0, 1.6), (0, 0, 1.8))
    T["jaw"] = ("head", (0, -0.03, 1.63), (0, -0.09, 1.6))
    for s, k in (("L", 1), ("R", -1)):
        T[f"eye.{s}"] = ("head", (0.03 * k, -0.08, 1.7), (0.03 * k, -0.1, 1.7))
        T[f"shoulder.{s}"] = (top_spine, (0.02 * k, 0, 1.45), (0.15 * k, 0, 1.45))
        T[f"upper_arm.{s}"] = (f"shoulder.{s}", (0.15 * k, 0, 1.45), (0.42 * k, 0, 1.45))
        T[f"forearm.{s}"] = (f"upper_arm.{s}", (0.42 * k, 0, 1.45), (0.68 * k, 0, 1.45))
        T[f"hand.{s}"] = (f"forearm.{s}", (0.68 * k, 0, 1.45), (0.76 * k, 0, 1.45))
        for f, y in zip(FINGERS, (-0.04, -0.02, 0.0, 0.02, 0.04)):
            x = 0.70 if f == "thumb" else 0.76
            parent = f"hand.{s}"
            for seg in range(finger_segs):
                r = f"{f}_{seg + 1:02d}.{s}"
                T[r] = (parent, ((x + 0.03 * seg) * k, y, 1.45), ((x + 0.03 * (seg + 1)) * k, y, 1.45))
                parent = r
        T[f"thigh.{s}"] = ("hips", (0.1 * k, 0, 1.0), (0.1 * k, 0, 0.55))
        T[f"shin.{s}"] = (f"thigh.{s}", (0.1 * k, 0, 0.55), (0.1 * k, 0, 0.1))
        T[f"foot.{s}"] = (f"shin.{s}", (0.1 * k, 0, 0.1), (0.1 * k, -0.12, 0.03))
        T[f"toe.{s}"] = (f"foot.{s}", (0.1 * k, -0.12, 0.03), (0.1 * k, -0.18, 0.03))
    return T


def build(name, spine_n=3, neck_n=1, finger_segs=3, parent_override=None, extras=()):
    """name(role) -> bone name or None. parent_override: role -> bone name.
    extras: (name, parent_bone_name, head, tail, deform)."""
    T = template(spine_n, neck_n, finger_segs)
    parent_override = parent_override or {}
    names = {r: name(r) for r in T}
    bones, expected = [], {}
    for role, (prole, h, t) in T.items():
        n = names[role]
        if n is None:
            continue
        p = parent_override.get(role)
        if p is None:
            while prole is not None and names.get(prole) is None:
                prole = T[prole][0]
            p = names.get(prole) if prole else None
        bones.append(BoneInfo(n, p, h, t, True))
        expected[role] = n
    for n, p, h, t, d in extras:
        bones.append(BoneInfo(n, p, h, t, d))
    return bones, expected


def _side(role):
    base, _, s = role.partition(".")
    return base, s


# --- conventions -----------------------------------------------------------

def mixamo():
    fing = {"thumb": "Thumb", "index": "Index", "middle": "Middle", "ring": "Ring", "pinky": "Pinky"}
    simple = {"hips": "Hips", "head": "Head", "neck_01": "Neck", "spine_01": "Spine",
              "spine_02": "Spine1", "spine_03": "Spine2"}
    limb = {"shoulder": "Shoulder", "upper_arm": "Arm", "forearm": "ForeArm", "hand": "Hand",
            "thigh": "UpLeg", "shin": "Leg", "foot": "Foot", "toe": "ToeBase", "eye": "Eye"}

    def name(role):
        if role in simple:
            return "mixamorig:" + simple[role]
        base, s = _side(role)
        side = "Left" if s == "L" else "Right"
        if base in limb:
            return f"mixamorig:{side}{limb[base]}"
        f, _, seg = base.partition("_")
        if f in fing:
            return f"mixamorig:{side}Hand{fing[f]}{int(seg)}"
        return None
    extras = [("mixamorig:HeadTop_End", "mixamorig:Head", (0, 0, 1.8), (0, 0, 1.9), False),
              ("mixamorig:LeftToe_End", "mixamorig:LeftToeBase", (0.1, -0.18, 0.03), (0.1, -0.22, 0.03), False),
              ("mixamorig:LeftHandIndex4", "mixamorig:LeftHandIndex3", (0.85, -0.02, 1.45), (0.87, -0.02, 1.45), False),
              ("mixamorig:LeftHandThumb4", "mixamorig:LeftHandThumb3", (0.79, -0.04, 1.45), (0.81, -0.04, 1.45), False)]
    return build(name, extras=extras)


def unreal():
    simple = {"hips": "pelvis", "head": "head", "neck_01": "neck_01", "neck_02": "neck_02"}
    limb = {"shoulder": "clavicle", "upper_arm": "upperarm", "forearm": "lowerarm", "hand": "hand",
            "thigh": "thigh", "shin": "calf", "foot": "foot", "toe": "ball"}

    def name(role):
        if role in simple:
            return simple[role]
        if role.startswith("spine_"):
            return role
        base, s = _side(role)
        if base in limb:
            return f"{limb[base]}_{s.lower()}"
        f, _, seg = base.partition("_")
        if f in FINGERS:
            return f"{f}_{seg}_{s.lower()}"
        return None
    extras = [("root", None, (0, 0, 0), (0, 0, 0.2), False),
              ("upperarm_twist_01_l", "upperarm_l", (0.3, 0, 1.45), (0.35, 0, 1.45), True),
              ("lowerarm_twist_01_l", "lowerarm_l", (0.6, 0, 1.45), (0.65, 0, 1.45), True),
              ("thigh_twist_01_l", "thigh_l", (0.1, 0, 0.8), (0.1, 0, 0.7), True),
              ("index_metacarpal_l", "hand_l", (0.70, -0.02, 1.45), (0.76, -0.02, 1.45), True),
              ("ik_foot_root", "root", (0, 0, 0), (0, 0, 0.1), False),
              ("ik_foot_l", "ik_foot_root", (0.1, 0, 0.1), (0.1, -0.1, 0.1), False)]
    bones, exp = build(name, spine_n=5, neck_n=2, parent_override={"hips": "root", "index_01.L": "index_metacarpal_l"},
                       extras=extras)
    return bones, exp


def xps(pelvis=True):
    """Real XNALara generic layout: there is no "head" bone, "head neck upper" is the head.
    Some models have a "pelvis" under "root hips"; many attach the legs straight to "root hips"."""
    fnum = {f: str(i + 1) for i, f in enumerate(FINGERS)}
    simple = {"hips": "pelvis" if pelvis else "root hips", "spine_01": "spine lower", "spine_02": "spine middle",
              "spine_03": "spine upper", "neck_01": "head neck lower", "head": "head neck upper", "jaw": "head jaw"}
    limb = {"shoulder": "arm {s} shoulder 1", "upper_arm": "arm {s} shoulder 2", "forearm": "arm {s} elbow",
            "hand": "arm {s} wrist", "thigh": "leg {s} thigh", "shin": "leg {s} knee", "foot": "leg {s} ankle",
            "toe": "leg {s} toes", "eye": "head eyeball {s}"}

    def name(role):
        if role in simple:
            return simple[role]
        base, s = _side(role)
        side = "left" if s == "L" else "right"
        if base in limb:
            return limb[base].format(s=side)
        f, _, seg = base.partition("_")
        if f in FINGERS:
            return f"arm {side} finger {fnum[f]}{'abc'[int(seg) - 1]}"
        return None
    extras = [("root ground", None, (0, 0, 0), (0, 0, 0.1), False),
              ("arm left elbow twist", "arm left shoulder 2", (0.4, 0, 1.45), (0.42, 0, 1.45), True),
              ("boob left 1", "spine upper", (0.08, -0.1, 1.35), (0.08, -0.15, 1.35), True),
              ("boob left 2", "boob left 1", (0.08, -0.15, 1.35), (0.08, -0.17, 1.34), True),
              ("boob right 1", "spine upper", (-0.08, -0.1, 1.35), (-0.08, -0.15, 1.35), True),
              ("boob right 2", "boob right 1", (-0.08, -0.15, 1.35), (-0.08, -0.17, 1.34), True),
              ("head hair 1", "head neck upper", (0, 0.05, 1.8), (0, 0.1, 1.7), True),
              ("head eyebrow left", "head neck upper", (0.03, -0.09, 1.73), (0.05, -0.09, 1.73), True),
              ("head lip upper", "head neck upper", (0, -0.1, 1.62), (0, -0.11, 1.62), True)]
    if pelvis:
        extras.append(("root hips", "root ground", (0, 0, 1.0), (0, 0, 1.05), True))
        po = {"hips": "root hips", "spine_01": "root hips"}
    else:
        po = {"hips": "root ground"}
    return build(name, parent_override=po, extras=extras)


def xps_game_rip():
    """Layout of a real DBFZ rip: the head mesh is weighted to "unused gd head def", a sibling of
    "unused bone" which holds the face and hair. Hair hangs from a "hair base" hub; tail off the hips."""
    bones, expected = xps(pelvis=False)
    for b in bones:
        if b.name in ("head jaw", "head eyeball left", "head eyeball right", "head hair 1",
                      "head eyebrow left", "head lip upper"):
            b.parent = "unused bone"
    up = (0.0, 0.0, 1.6)
    hair = [
        ("unused gd head def", "head neck upper", up, (0, 0, 1.605)),
        ("unused bone", "head neck upper", up, (0, 0, 1.7)),
        ("hair base", "unused bone", (0, 0, 1.78), (0, 0, 1.8)),
        ("gdu hair front l1", "hair base", (0.03, -0.08, 1.78), (0.03, -0.12, 1.82)),
        ("gdu hair front l2", "gdu hair front l1", (0.03, -0.12, 1.82), (0.02, -0.16, 1.78)),
        ("gdu hair front l3", "gdu hair front l2", (0.02, -0.16, 1.78), (0.0, -0.18, 1.72)),
        ("gdu hair back low1", "hair base", (0, 0.08, 1.75), (0, 0.14, 1.62)),
        ("gdu hair back low2", "gdu hair back low1", (0, 0.14, 1.62), (0, 0.2, 1.5)),
        ("gdu hair side l", "hair base", (0.09, 0.0, 1.72), (0.13, 0.02, 1.62)),
        ("head lip lower", "head jaw", (0, -0.09, 1.6), (0, -0.1, 1.6)),
        ("head lip upper left 3", "unused bone", (0.025, -0.095, 1.615), (0.025, -0.1, 1.615)),
        ("head lip upper right 3", "unused bone", (-0.025, -0.095, 1.615), (-0.025, -0.1, 1.615)),
        ("head lip lower left 3", "head jaw", (0.024, -0.093, 1.605), (0.024, -0.098, 1.605)),
        ("head lip lower right 3", "head jaw", (-0.024, -0.093, 1.605), (-0.024, -0.098, 1.605)),
        # Lids sit on the eyeball (center (0.03, -0.08, 1.7), radius 0.014), 40° above and 35° below its front.
        ("head eyelid lower left", "unused bone", (0.03, -0.0915, 1.692), (0.03, -0.0965, 1.692)),
        ("head eyebrow right", "unused bone", (-0.03, -0.09, 1.73), (-0.05, -0.09, 1.73)),
        ("head cheek left", "unused bone", (0.05, -0.08, 1.65), (0.05, -0.085, 1.65)),
        ("head teeth upper", "unused bone", (0.0, -0.085, 1.612), (0.0, -0.09, 1.612)),
        ("head teeth lower", "head jaw", (0.0, -0.085, 1.603), (0.0, -0.09, 1.603)),
        ("head eyelid upper left", "unused bone", (0.03, -0.0907, 1.709), (0.03, -0.0957, 1.709)),
        ("unused gdu eyelid upin l", "head eyelid upper left", (0.03, -0.0907, 1.709), (0.03, -0.0957, 1.709)),
        ("head pupil left", "head eyeball left", (0.03, -0.1, 1.7), (0.03, -0.11, 1.7)),
        ("tail 1", "root hips", (0, 0.1, 1.0), (0, 0.25, 0.95)),
        ("tail 2", "tail 1", (0, 0.25, 0.95), (0, 0.4, 0.85)),
        ("tail 3", "tail 2", (0, 0.4, 0.85), (0, 0.5, 0.7)),
        ("tail 4", "tail 3", (0, 0.5, 0.7), (0, 0.55, 0.55)),
    ]
    bones += [BoneInfo(n, p, h, t, True) for n, p, h, t in hair]
    return bones, expected


def mmd():
    W = str.maketrans("0123456789", "０１２３４５６７８９")
    fing = {"thumb": ("親指", 0), "index": ("人指", 1), "middle": ("中指", 1), "ring": ("薬指", 1), "pinky": ("小指", 1)}
    simple = {"hips": "下半身", "spine_01": "上半身", "spine_02": "上半身2", "neck_01": "首", "head": "頭"}
    limb = {"shoulder": "肩", "upper_arm": "腕", "forearm": "ひじ", "hand": "手首", "thigh": "足", "shin": "ひざ",
            "foot": "足首", "toe": "足先EX", "eye": "目"}

    def name(role):
        if role in simple:
            return simple[role]
        base, s = _side(role)
        side = "左" if s == "L" else "右"
        if base in limb:
            return side + limb[base]
        f, _, seg = base.partition("_")
        if f in fing:
            jp, start = fing[f]
            return side + jp + str(int(seg) - 1 + start).translate(W)
        return None
    extras = [("全ての親", None, (0, 0, 0), (0, 0, 0.2), False),
              ("センター", "全ての親", (0, 0, 0.9), (0, 0, 1.0), False),
              ("左足ＩＫ", "全ての親", (0.1, 0, 0.1), (0.1, 0.1, 0.1), False),
              ("左つま先ＩＫ", "左足ＩＫ", (0.1, -0.12, 0.03), (0.1, -0.12, -0.05), False),
              ("左足D", "下半身", (0.1, 0, 1.0), (0.1, 0, 0.55), True),
              ("左ひざD", "左足D", (0.1, 0, 0.55), (0.1, 0, 0.1), True),
              ("左つま先", "左足首", (0.1, -0.12, 0.03), (0.1, -0.15, 0.0), False),
              ("左腕捩", "左腕", (0.3, 0, 1.45), (0.4, 0, 1.45), True),
              ("左肩P", "上半身2", (0.02, 0, 1.45), (0.02, 0, 1.5), False),
              ("両目", "頭", (0, -0.08, 1.75), (0, -0.1, 1.75), False)]
    return build(name, spine_n=2, parent_override={"hips": "センター", "spine_01": "センター"}, extras=extras)


def valve():
    simple = {"hips": "Pelvis", "spine_01": "Spine", "spine_02": "Spine1", "spine_03": "Spine2", "spine_04": "Spine4",
              "neck_01": "Neck1", "head": "Head1"}
    limb = {"shoulder": "Clavicle", "upper_arm": "UpperArm", "forearm": "Forearm", "hand": "Hand",
            "thigh": "Thigh", "shin": "Calf", "foot": "Foot", "toe": "Toe0"}

    def name(role):
        if role in simple:
            return "ValveBiped.Bip01_" + simple[role]
        base, s = _side(role)
        if base in limb:
            return f"ValveBiped.Bip01_{s}_{limb[base]}"
        f, _, seg = base.partition("_")
        if f in FINGERS:
            n = FINGERS.index(f)
            return f"ValveBiped.Bip01_{s}_Finger{n}{'' if seg == '01' else int(seg) - 1}"
        return None
    return build(name, spine_n=4)


def vroid():
    fing = {"thumb": "Thumb", "index": "Index", "middle": "Middle", "ring": "Ring", "pinky": "Little"}
    simple = {"hips": "Hips", "spine_01": "Spine", "spine_02": "Chest", "spine_03": "UpperChest", "neck_01": "Neck",
              "head": "Head"}
    limb = {"shoulder": "Shoulder", "upper_arm": "UpperArm", "forearm": "LowerArm", "hand": "Hand",
            "thigh": "UpperLeg", "shin": "LowerLeg", "foot": "Foot", "toe": "ToeBase"}

    def name(role):
        if role in simple:
            return "J_Bip_C_" + simple[role]
        base, s = _side(role)
        if base == "eye":
            return f"J_Adj_{s}_FaceEye"
        if base in limb:
            return f"J_Bip_{s}_{limb[base]}"
        f, _, seg = base.partition("_")
        if f in fing:
            return f"J_Bip_{s}_{fing[f]}{int(seg)}"
        return None
    extras = [("Root", None, (0, 0, 0), (0, 0, 0.1), False),
              ("J_Sec_Hair1_01", "J_Bip_C_Head", (0, 0.05, 1.8), (0, 0.1, 1.6), True)]
    return build(name, parent_override={"hips": "Root"}, extras=extras)


def daz():
    fing = {"thumb": "Thumb", "index": "Index", "middle": "Mid", "ring": "Ring", "pinky": "Pinky"}
    simple = {"hips": "pelvis", "spine_01": "abdomenLower", "spine_02": "abdomenUpper", "spine_03": "chestLower",
              "spine_04": "chestUpper", "neck_01": "neckLower", "neck_02": "neckUpper", "head": "head", "jaw": "lowerJaw"}
    limb = {"shoulder": "Collar", "upper_arm": "ShldrBend", "forearm": "ForearmBend", "hand": "Hand",
            "thigh": "ThighBend", "shin": "Shin", "foot": "Foot", "toe": "Toe", "eye": "Eye"}

    def name(role):
        if role in simple:
            return simple[role]
        base, s = _side(role)
        if base in limb:
            return s.lower() + limb[base]
        f, _, seg = base.partition("_")
        if f in fing:
            return f"{s.lower()}{fing[f]}{int(seg)}"
        return None
    po = {"hips": "hip", "spine_01": "hip"}
    extras = [("hip", None, (0, 0, 1.0), (0, 0, 1.05), True)]
    for s, k in (("l", 1), ("r", -1)):
        po[f"forearm.{s.upper()}"] = f"{s}ShldrTwist"
        po[f"hand.{s.upper()}"] = f"{s}ForearmTwist"
        po[f"shin.{s.upper()}"] = f"{s}ThighTwist"
        po[f"index_01.{s.upper()}"] = f"{s}Carpal1"
        po[f"middle_01.{s.upper()}"] = f"{s}Carpal1"
        po[f"ring_01.{s.upper()}"] = f"{s}Carpal2"
        po[f"pinky_01.{s.upper()}"] = f"{s}Carpal2"
        extras += [(f"{s}ShldrTwist", f"{s}ShldrBend", (0.3 * k, 0, 1.45), (0.42 * k, 0, 1.45), True),
                   (f"{s}ForearmTwist", f"{s}ForearmBend", (0.55 * k, 0, 1.45), (0.68 * k, 0, 1.45), True),
                   (f"{s}ThighTwist", f"{s}ThighBend", (0.1 * k, 0, 0.8), (0.1 * k, 0, 0.55), True),
                   (f"{s}Carpal1", f"{s}Hand", (0.70 * k, -0.01, 1.45), (0.76 * k, -0.01, 1.45), True),
                   (f"{s}Carpal2", f"{s}Hand", (0.70 * k, 0.03, 1.45), (0.76 * k, 0.03, 1.45), True)]
    return build(name, spine_n=4, neck_n=2, parent_override=po, extras=extras)


def vrchat():
    fing = {"thumb": "Thumb", "index": "IndexFinger", "middle": "MiddleFinger", "ring": "RingFinger",
            "pinky": "LittleFinger"}
    simple = {"hips": "Hips", "spine_01": "Spine", "spine_02": "Chest", "neck_01": "Neck", "head": "Head"}
    limb = {"shoulder": "shoulder", "upper_arm": "arm", "forearm": "elbow", "hand": "wrist",
            "thigh": "leg", "shin": "knee", "foot": "ankle", "toe": "toe"}

    def name(role):
        if role in simple:
            return simple[role]
        base, s = _side(role)
        if base == "eye":
            return f"Eye_{s}"
        if base in limb:
            return f"{'Left' if s == 'L' else 'Right'} {limb[base]}"
        f, _, seg = base.partition("_")
        if f in fing:
            n = int(seg) - (1 if f == "thumb" else 0)
            return f"{fing[f]}{n}_{s}"
        return None
    return build(name, spine_n=2)


def unnamed():
    """Custom rig with meaningless names: nothing can be recognized by name yet."""
    counter = iter(range(1000))
    return build(lambda role: "Bone" if (i := next(counter)) == 0 else f"Bone.{i:03d}")


CONVENTIONS = {
    "Mixamo": mixamo, "Unreal": unreal, "XPS": xps, "XPS no pelvis": lambda: xps(pelvis=False),
    "XPS game rip": xps_game_rip, "MMD": mmd,
    "Valve": valve,
    "VRoid": vroid, "DAZ": daz, "VRChat/CATS": vrchat, "Unnamed": unnamed,
}
