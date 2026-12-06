"""Secondary chains: bones that should swing and lag behind the body (hair, tails).

Found by name; the user can add or remove bones in the panel for anything else
(capes, skirts, ears, accessories).
"""
from __future__ import annotations

from .naming import parse_name
from .skeleton import BoneInfo, Skeleton

GROUPS = {
    "hair": {"hair", "bang", "bangs", "fringe", "ponytail", "pony", "braid", "ahoge", "twintail", "pigtail",
             "sideburn", "kami"},
    "tail": {"tail"},
}
# Leaf helpers at the end of chains carry no weights; controlling them only adds clutter.
_SKIP = {"end", "nub", "tip", "ik", "target", "pole", "ctrl", "mch", "wgt"}


def _words(name: str) -> set[str]:
    info = parse_name(name)
    words = set(info.words)
    # glued forms like "hair01"/"ponytail" are split already; catch "hairfront" too
    for w in list(words):
        for g in GROUPS.values():
            for k in g:
                if w.startswith(k) and len(w) > len(k):
                    words.add(k)
    return words


def find_secondary(bones: list[BoneInfo], mapped: set[str]) -> dict[str, list[str]]:
    """group -> bone names, in hierarchy order (parents before children)."""
    sk = Skeleton(bones)
    out: dict[str, list[str]] = {g: [] for g in GROUPS}
    for name in sorted(sk.bones, key=sk.depth):
        if name in mapped:
            continue
        words = _words(name)
        if words & _SKIP:
            continue
        for g, keys in GROUPS.items():
            if words & keys:
                out[g].append(name)
                break
    return {g: names for g, names in out.items() if names}
