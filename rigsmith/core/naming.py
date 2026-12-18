"""Bone-name parsing that works across naming conventions.

A name is normalized into: side (L/R/None), the remaining words, a joined
"key" (letters only), the digit groups, and whether it's a helper bone we
should never map (twist, IK, end, hair, physics, ...).

Examples (raw -> side, key):
    mixamorig:LeftForeArm        -> L, "forearm"
    ValveBiped.Bip01_L_Clavicle  -> L, "clavicle"
    arm left shoulder 2  (XPS)   -> L, "armshoulder" + digits ["2"]
    左ひじ (MMD)                  -> L, "elbow"
    J_Bip_R_UpperArm  (VRoid)    -> R, "upperarm"
    lShldrBend  (DAZ)            -> L, "shldr"
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# MMD (Japanese) bone vocabulary. Longer strings first: they're replaced in order.
_JP = [
    ("全ての親", " root "), ("センター", " center "), ("グルーブ", " groove "),
    ("上半身", " upperbody "), ("下半身", " lowerbody "),
    ("手首", " wrist "), ("足首", " ankle "), ("足先", " toe "), ("つま先", " toe "),
    ("親指", " thumb "), ("人差指", " index "), ("人指", " index "), ("中指", " middle "),
    ("薬指", " ring "), ("小指", " pinky "),
    ("尻尾", " tail "), ("しっぽ", " tail "), ("前髪", " bangs "), ("髪", " hair "),
    ("おっぱい", " breast "), ("胸", " breast "), ("乳", " breast "),
    ("瞳", " pupil "), ("両目", " eyes "), ("ひじ", " elbow "), ("肘", " elbow "), ("ひざ", " knee "), ("膝", " knee "),
    ("捩", " twist "), ("左", " left "), ("右", " right "),
    ("腕", " arm "), ("手", " hand "), ("足", " leg "), ("肩", " shoulder "), ("首", " neck "),
    ("頭", " head "), ("目", " eye "), ("腰", " waist "), ("顎", " jaw "), ("親", " parent "), ("先", " tip "),
]

SIDE_L = {"l", "left", "lf", "lft"}
SIDE_R = {"r", "right", "rt", "rgt"}

# Prefix tokens that carry no meaning (rig/exporter namespaces).
_LEADING_NOISE = {
    "mixamorig", "valve", "biped", "valvebiped", "bip", "bip01", "bip001", "def", "cc", "base",
    "j", "c", "jnt", "joint", "bone", "bn", "sk", "rig", "armature", "g", "b",
}
# Tokens dropped wherever they appear.
_ANYWHERE_NOISE = {"bend", "jnt", "joint"}

# A bone containing any of these is a helper, not a main deform bone.
EXCLUDE = {
    "twist", "roll", "helper", "ik", "target", "pole", "end", "nub", "tip", "ctrl", "control",
    "mch", "org", "wgt", "hair", "skirt", "breast", "boob", "bust", "cloth", "cape", "dress",
    "tail", "ear", "weapon", "prop", "dummy", "socket", "attach", "d", "share", "corrective",
    "correct", "dynamic", "phys", "physics", "jiggle", "eyebrow", "brow", "lid", "eyelid", "lash",
    "lip", "tongue", "teeth", "tooth", "cheek", "nose", "mouth", "sec", "spring", "cancel",
}

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
_FINGER_WORDS = {
    "thumb": "thumb",
    "index": "index", "fore": "index", "pointer": "index",
    "middle": "middle", "mid": "middle",
    "ring": "ring", "third": "ring",
    "pinky": "pinky", "pinkie": "pinky", "little": "pinky", "small": "pinky",
}
_METACARPAL = {"metacarpal", "carpal", "meta", "palm"}


@dataclass
class NameInfo:
    raw: str
    side: str | None
    words: list[str]
    digits: list[str]
    excluded: bool

    @property
    def key(self) -> str:
        return "".join(self.words)

    @property
    def is_metacarpal(self) -> bool:
        return any(w in _METACARPAL for w in self.words)


def _tokenize(raw: str) -> list[str]:
    s = unicodedata.normalize("NFKC", raw)  # full-width ＩＫ／０ -> IK/0
    if ":" in s:  # namespaces such as "mixamorig:"
        s = s.rsplit(":", 1)[1]
    for jp, en in _JP:
        s = s.replace(jp, en)
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    s = re.sub(r"([A-Za-z])(\d)", r"\1 \2", s)
    s = re.sub(r"(\d)([A-Za-z])", r"\1 \2", s)
    return [t.lower() for t in re.split(r"[^A-Za-z0-9]+", s) if t]


def parse_name(raw: str) -> NameInfo:
    side = None
    rest: list[str] = []
    for t in _tokenize(raw):
        if t in SIDE_L or t in SIDE_R:
            side = side or ("L" if t in SIDE_L else "R")
            continue
        for word, s in (("left", "L"), ("right", "R")):
            if len(t) > len(word) and t.isalpha():
                if t.startswith(word):
                    side, t = side or s, t[len(word):]
                elif t.endswith(word):
                    side, t = side or s, t[: -len(word)]
        if t in _ANYWHERE_NOISE:
            continue
        rest.append(t)
    while rest and (rest[0] in _LEADING_NOISE or rest[0].isdigit()):
        rest.pop(0)
    return NameInfo(
        raw=raw,
        side=side,
        words=[t for t in rest if not t.isdigit()],
        digits=[t for t in rest if t.isdigit()],
        excluded=any(t in EXCLUDE for t in rest),
    )


# Order matters: the first matching rule wins.
_RULES = [
    ("eye", re.compile(r"eye(ball)?$")),
    ("jaw", re.compile(r"jaw")),
    ("neck", re.compile(r"neck")),
    ("head", re.compile(r"^head$")),
    ("hips", re.compile(r"^(hips?|pelvis|lowerbody)$")),
    ("shoulder", re.compile(r"^(clavicle|shoulder|collar|collarbone)$")),
    ("upper_arm", re.compile(r"^(upperarm|uparm|arm|shldr|armupper)$")),
    ("forearm", re.compile(r"^(forearm|lowerarm|elbow|armelbow|loarm)$")),
    ("hand", re.compile(r"^(hand|wrist|armwrist|armhand)$")),
    ("thigh", re.compile(r"^(thigh|upleg|upperleg|legthigh|legupper)$")),
    ("leg", re.compile(r"^leg$")),  # thigh or shin depending on what else exists
    ("shin", re.compile(r"^(shin|calf|lowerleg|knee|legknee|leglower|loleg)$")),
    ("foot", re.compile(r"^(foot|ankle|legankle|legfoot)$")),
    ("toe", re.compile(r"^(toes?|toebase|ball|legtoes?|toeex)$")),
]


def classify(info: NameInfo) -> str | None:
    """Body role suggested by the name alone, or None."""
    if info.excluded or not info.words:
        return None
    key = info.key
    if key == "armshoulder":  # XPS: "shoulder 1" is the clavicle, "shoulder 2" the upper arm
        return "upper_arm" if info.digits[:1] == ["2"] else "shoulder"
    for role, rx in _RULES:
        if rx.search(key):
            return role
    return None


def finger_digit(info: NameInfo) -> int | None:
    """For names like Finger0 / Finger12 / "finger 1a": the finger's number."""
    if "finger" in info.words and info.digits:
        return int(info.digits[0][0])
    return None


def finger_type(info: NameInfo, digit_base: int) -> str | None:
    for w in info.words:
        if w in _FINGER_WORDS:
            return _FINGER_WORDS[w]
    d = finger_digit(info)
    if d is not None and 0 <= d - digit_base < 5:
        return FINGERS[d - digit_base]
    return None
