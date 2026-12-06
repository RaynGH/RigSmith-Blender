"""Map any humanoid skeleton onto Rigsmith's canonical roles.

Two sources of evidence are combined:
  * names   -- naming.classify() suggests a role per bone, across conventions
  * structure -- the hierarchy decides what names can't: which bones form the
                 spine (everything between the body root and the neck), which
                 candidate is the real one when several match, and fills gaps
                 (e.g. a forearm with an unrecognized name between upper arm and hand).

Output role names:
  body_root, hips, spine_01.., neck_01.., head, jaw, eye.L/R,
  shoulder/upper_arm/forearm/hand.L/R, <finger>_01..03.L/R,
  thigh/shin/foot/toe.L/R
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field

from .naming import FINGERS, NameInfo, classify, finger_digit, finger_type, parse_name
from .skeleton import BoneInfo, Skeleton

SIDES = ("L", "R")
ARM_ROLES = ("shoulder", "upper_arm", "forearm", "hand")
LEG_ROLES = ("thigh", "shin", "foot", "toe")
_SIDED = set(ARM_ROLES) | set(LEG_ROLES) | {"leg", "eye"}

REQUIRED = ("hips", "spine_01", "neck_01", "head") + tuple(
    f"{r}.{s}" for s in SIDES for r in ("upper_arm", "forearm", "hand", "thigh", "shin", "foot")
)


@dataclass
class MapResult:
    roles: dict[str, str | None]
    convention: str
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def missing(self) -> list[str]:
        return [r for r in REQUIRED if not self.roles.get(r)]

    @property
    def confidence(self) -> float:
        return 1.0 - len(self.missing) / len(REQUIRED)


def role_group(role: str) -> str:
    """UI grouping: torso, arm.L, hand.L, leg.L, ..."""
    base, _, side = role.partition(".")
    if base.split("_")[0] in FINGERS:
        return f"hand.{side}"
    if base in ARM_ROLES:
        return f"arm.{side}"
    if base in LEG_ROLES:
        return f"leg.{side}"
    return "torso"


_JP_CHARS = re.compile(r"[぀-ヿ一-鿿]")


def detect_convention(names: list[str]) -> str:
    low = [n.lower() for n in names]
    joined = "\n".join(low)
    if "mixamorig" in joined:
        return "Mixamo"
    if "valvebiped" in joined:
        return "Source Engine (ValveBiped)"
    if any(re.match(r"bip0?0?1[ _]", n) for n in low):
        return "3ds Max Biped"
    if any(_JP_CHARS.search(n) for n in names):
        return "MMD"
    if "upper body" in joined and "lower body" in joined:
        return "MMD (English names)"
    if "j_bip_" in joined:
        return "VRoid"
    if "cc_base_" in joined:
        return "Character Creator"
    if "arm left shoulder" in joined or "leg left thigh" in joined or "root hips" in joined:
        return "XPS / XNALara"
    if "lshldrbend" in joined or "lforearmbend" in joined:
        return "DAZ Genesis"
    if any(n in ("left arm", "left elbow", "left wrist", "left knee") for n in low):
        return "VRChat (CATS)"
    if any(n.startswith("def-") for n in low):
        return "Rigify"
    if "upperarm_l" in low and "lowerarm_l" in low:
        return "Unreal Mannequin"
    return "Unknown (generic matching)"


class _Mapper:
    def __init__(self, bones: list[BoneInfo]):
        self.sk = Skeleton(bones)
        self.info: dict[str, NameInfo] = {n: parse_name(n) for n in self.sk.bones}
        self.warnings: list[str] = []
        self.notes: list[str] = []
        self.cands: dict[tuple[str, str | None], list[str]] = defaultdict(list)
        for n, inf in self.info.items():
            role = classify(inf)
            if role is None:
                continue
            side = None
            if role in _SIDED:
                side = inf.side or self._side_from_x(n)
                if side is None:
                    continue
            self.cands[(role, side)].append(n)
        # "Leg" is the thigh in MMD/VRChat naming, but the shin when an UpLeg/Thigh exists (Mixamo).
        for s in SIDES:
            legs = self.cands.pop(("leg", s), [])
            target = "shin" if self.cands.get(("thigh", s)) else "thigh"
            self.cands[(target, s)].extend(legs)

    # --- helpers -------------------------------------------------------------
    def _side_from_x(self, name: str) -> str | None:
        x = self.sk.bones[name].head[0]
        if abs(x) < 1e-4:
            return None
        return "L" if x > 0 else "R"

    def _ok(self, name: str | None) -> bool:
        return bool(name) and not self.info[name].excluded

    def rank(self, name: str):
        return (not self.sk.bones[name].deform, self.sk.depth(name), len(name))

    def pick(self, names, below: str | None = None) -> str | None:
        for n in sorted(names, key=self.rank):
            if below is None or self.sk.is_ancestor(below, n):
                return n
        return None

    def guess(self, role: str, bone: str, how: str, quiet: bool = False):
        """quiet: an expected, reliable inference (XPS has no "head" bone, many rigs no "pelvis")."""
        (self.notes if quiet else self.warnings).append(f"{role}: '{bone}' {how}" if quiet
                                                         else f"{role}: guessed '{bone}' {how}")

    # --- limbs ---------------------------------------------------------------
    def limb(self, roles: tuple[str, ...], side: str) -> dict[str, str | None]:
        chosen: dict[str, str | None] = {}
        prev = None
        for r in roles:
            n = self.pick(self.cands.get((r, side), []), below=prev)
            chosen[r] = n
            if n:
                prev = n

        # Fill unrecognized bones that sit between two recognized ones.
        found = [r for r in roles if chosen[r]]
        for a, b in zip(found, found[1:]):
            gap = roles[roles.index(a) + 1: roles.index(b)]
            if not gap:
                continue
            between = [p for p in (self.sk.path(chosen[a], chosen[b]) or []) if self._ok(p)]
            for r, p in zip(gap, between):
                chosen[r] = p
                self.guess(f"{r}.{side}", p, "from its place in the chain")

        # Upper arm / thigh missing: the parent of the next bone down.
        first_main = roles[1] if roles[0] == "shoulder" else roles[0]
        nxt = roles[roles.index(first_main) + 1]
        if not chosen[first_main] and chosen[nxt]:
            p = self.sk.parent(chosen[nxt])
            if self._ok(p) and p != chosen.get("shoulder"):
                chosen[first_main] = p
                self.guess(f"{first_main}.{side}", p, "as the parent of the next bone")

        # Forearm/hand or shin/foot missing at the end: follow the main child.
        # (Never for toes: a heel or helper child would be a wrong guess.)
        for i, r in enumerate(roles[1:], 1):
            prev_bone = chosen[roles[i - 1]]
            if chosen[r] or not prev_bone or r not in ("forearm", "hand", "shin", "foot"):
                continue
            kids = [c for c in self.sk.children[prev_bone] if self._ok(c)]
            if kids:
                kid = max(kids, key=lambda c: len(self.sk.descendants(c)))
                chosen[r] = kid
                self.guess(f"{r}.{side}", kid, "as the main child of the bone above")
        return chosen

    def fingers(self, hand: str, side: str) -> dict[str, list[str]]:
        desc = [n for n in self.sk.descendants(hand) if self._ok(n)]
        digits = [finger_digit(self.info[n]) for n in desc]
        base = 0 if 0 in digits else 1
        typed = {n: finger_type(self.info[n], base) for n in desc}
        out: dict[str, list[str]] = {}
        for f in FINGERS:
            members = [n for n in desc if typed[n] == f and not self.info[n].is_metacarpal]
            roots = [n for n in members if not any(self.sk.is_ancestor(m, n) for m in members)]
            if not roots:
                continue
            chain = [min(roots, key=self.rank)]
            while len(chain) < 3:
                kids = [c for c in self.sk.children[chain[-1]] if c in typed]
                same = [c for c in kids if typed[c] == f]
                if same:
                    chain.append(min(same, key=self.rank))
                elif len(kids) == 1 and typed[kids[0]] is None:
                    chain.append(kids[0])
                else:
                    break
            out[f] = chain
        if out:
            return out

        # No finger names at all: 5 chains off the hand, ordered front (-Y, thumb) to back.
        chains = []
        for k in (c for c in self.sk.children[hand] if self._ok(c)):
            chain = [k]
            while len(chain) < 3:
                kids = [c for c in self.sk.children[chain[-1]] if self._ok(c)]
                if len(kids) != 1:
                    break
                chain.append(kids[0])
            chains.append(chain)
        if len(chains) == 5:
            chains.sort(key=lambda c: self.sk.bones[c[0]].head[1])
            self.warnings.append(f"Fingers.{side}: no finger names, ordered by position (thumb = front)")
            return dict(zip(FINGERS, chains))
        return {}

    # --- whole body -------------------------------------------------------------
    def run(self) -> MapResult:
        sk = self.sk
        arms = {s: self.limb(ARM_ROLES, s) for s in SIDES}
        legs = {s: self.limb(LEG_ROLES, s) for s in SIDES}

        head = self.pick(self.cands[("head", None)])
        if not head:
            head = self._head_without_name()
        necks = [n for n in self.cands[("neck", None)] if head and sk.is_ancestor(n, head)]
        neck0 = min(necks, key=sk.depth) if necks else None
        if not neck0 and head and self._ok(sk.parent(head)):
            neck0 = sk.parent(head)
            self.guess("neck_01", neck0, "as the parent of the head")

        thighs = [legs[s]["thigh"] for s in SIDES if legs[s]["thigh"]]
        body_root = sk.lca(([neck0] if neck0 else []) + thighs)

        hips_c = [n for n in self.cands[("hips", None)] if all(sk.is_ancestor(n, t) for t in thighs)]
        hips = max(hips_c, key=sk.depth) if hips_c else None
        if not hips and thighs:
            p = sk.parent(thighs[0])
            if p and p != body_root and not (neck0 and sk.is_ancestor(p, neck0)):
                hips = p  # MMD-style split: lower body is a sibling of the spine
            else:
                hips = body_root
            if hips:
                self.guess("hips", hips, "(where the legs attach)", quiet=True)

        spine: list[str] = []
        top = body_root or hips
        if top and neck0:
            spine = [p for p in (sk.path(top, neck0) or []) if self._ok(p) and p != hips]
        if neck0 and not spine:
            self.warnings.append("No spine bones found between the hips and the neck")

        neck = []
        if neck0:
            neck = [neck0] + [p for p in (sk.path(neck0, head) or []) if self._ok(p)] if head else [neck0]

        # Clavicle with an unrecognized name: parent of the upper arm, if it isn't a torso bone.
        torso = {body_root, hips, *spine, *neck}
        for s in SIDES:
            ua = arms[s]["upper_arm"]
            if ua and not arms[s]["shoulder"]:
                p = sk.parent(ua)
                if self._ok(p) and p not in torso:
                    arms[s]["shoulder"] = p
                    self.guess(f"shoulder.{s}", p, "as the parent of the upper arm")

        roles: dict[str, str | None] = {"body_root": body_root, "hips": hips}
        for i, b in enumerate(spine or [None], 1):
            roles[f"spine_{i:02d}"] = b
        for i, b in enumerate(neck or [None], 1):
            roles[f"neck_{i:02d}"] = b
        roles["head"] = head
        in_head = (lambda n: not head or sk.is_ancestor(head, n))
        roles["jaw"] = self.pick([n for n in self.cands[("jaw", None)] if in_head(n)])
        for s in SIDES:
            roles[f"eye.{s}"] = self.pick([n for n in self.cands[("eye", s)] if in_head(n)])
        for s in SIDES:
            for r in ARM_ROLES:
                roles[f"{r}.{s}"] = arms[s][r]
            fingers = self.fingers(arms[s]["hand"], s) if arms[s]["hand"] else {}
            for f in FINGERS:
                chain = fingers.get(f, [])
                for i in range(3):
                    roles[f"{f}_{i + 1:02d}.{s}"] = chain[i] if i < len(chain) else None
        for s in SIDES:
            for r in LEG_ROLES:
                roles[f"{r}.{s}"] = legs[s][r]

        self._check_orientation(roles)
        return MapResult(
            roles=roles,
            convention=detect_convention(list(sk.bones)),
            warnings=self.warnings,
            notes=self.notes,
        )

    def _head_without_name(self) -> str | None:
        """No bone is called "head" (XPS: "head neck upper" is the head).
        The head is the bone the eyes and jaw hang from; failing that, the last neck bone."""
        face = [self.pick(self.cands[("eye", s)]) for s in SIDES] + [self.pick(self.cands[("jaw", None)])]
        face = [n for n in face if n]
        head = None
        if len(face) >= 2:
            head = self.sk.lca(face)
        elif face:
            head = self.sk.parent(face[0])
        if head and not self._ok(head):
            head = None
        # Game rips often put the face under a helper ("unused bone") that is a sibling of the
        # bone carrying the head mesh. The last neck-named bone above the face is the real head.
        necks = self.cands[("neck", None)]
        above_face = [n for n in necks if head and (n == head or self.sk.is_ancestor(n, head))]
        chained = [n for n in (above_face or necks) if any(self.sk.is_ancestor(m, n) for m in necks)]
        if chained:
            head = max(chained, key=self.sk.depth)
        if head:
            self.guess("head", head, "(the bone the face hangs from)", quiet=True)
        return head

    def _check_orientation(self, roles):
        b = self.sk.bones
        hl, hr = roles.get("hand.L"), roles.get("hand.R")
        if hl and hr and b[hl].head[0] < b[hr].head[0]:
            self.warnings.append(
                "Left-side bones are on -X: the model probably faces +Y. "
                "Rotate it 180° on Z so it faces the front view (-Y)."
            )
        hips, head = roles.get("hips"), roles.get("head")
        if hips and head and b[head].head[2] <= b[hips].head[2]:
            self.warnings.append("The head is not above the hips: the model may not be Z-up.")
        ua = roles.get("upper_arm.L")
        if ua:
            v = [t - h for h, t in zip(b[ua].head, b[ua].tail)]
            drop = round(math.degrees(math.atan2(-v[2], math.hypot(v[0], v[1])))) + 0  # +0 turns -0 into 0
            pose = "T-pose" if drop < 15 else "A-pose" if drop < 60 else "arms down"
            self.notes.append(f"Rest pose: {pose} (arms {drop:.0f}° below horizontal)")


def map_skeleton(bones: list[BoneInfo]) -> MapResult:
    return _Mapper(bones).run()
