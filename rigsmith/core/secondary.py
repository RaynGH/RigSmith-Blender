"""Hair, tail and breast bones, found by name.

Rigsmith doesn't rig these: their physics and controls live in the PhysicsSmith add-on. Rigsmith only
needs to know them so it gives no face dots on or under them (hair hangs from the head).
"""
from __future__ import annotations

from .naming import parse_name
from .skeleton import BoneInfo, Skeleton

GROUPS = {
    "hair": {"hair", "bang", "bangs", "fringe", "ponytail", "pony", "braid", "ahoge", "twintail", "pigtail",
             "sideburn", "kami"},
    "tail": {"tail"},
    # XPS "boob left 1", VRoid "J_Sec_L_Bust1", CC "CC_Base_L_Breast", DAZ "lPectoral", MMD 左胸 / おっぱい.
    "breast": {"breast", "boob", "bust", "oppai", "mune", "pectoral", "pecs", "tit", "tits"},
}
# Leaf helpers at the end of chains carry no weights; controlling them only adds clutter.
_SKIP = {"end", "nub", "tip", "ik", "target", "pole", "ctrl", "mch", "wgt"}
# Groups whose bones must carry a side: a middle "chest"/"bust" bone usually is the upper body itself.
_SIDED = {"breast"}
# Short keys that would match inside unrelated words ("title", "tilt") if glued forms were split on them.
_EXACT = {"tit", "tits", "mune", "pecs"}


def _words(name: str) -> tuple[set[str], str | None]:
    info = parse_name(name)
    words = set(info.words)
    # glued forms like "hair01"/"ponytail" are split already; catch "hairfront" too
    for w in list(words):
        for g in GROUPS.values():
            for k in g:
                if k not in _EXACT and w.startswith(k) and len(w) > len(k):
                    words.add(k)
    return words, info.side


def find_secondary(bones: list[BoneInfo], mapped: set[str]) -> dict[str, list[str]]:
    """group -> bone names, in hierarchy order (parents before children)."""
    sk = Skeleton(bones)
    out: dict[str, list[str]] = {g: [] for g in GROUPS}
    for name in sorted(sk.bones, key=sk.depth):
        if name in mapped:
            continue
        words, side = _words(name)
        if words & _SKIP:
            continue
        for g, keys in GROUPS.items():
            if words & keys:
                if g not in _SIDED or side:
                    out[g].append(name)
                break
    return {g: names for g, names in out.items() if names}
