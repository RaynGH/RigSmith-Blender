"""Plain-Python view of an armature.

Nothing in core/ imports bpy, so the detection logic can be fed any skeleton
(a real armature or a synthetic one built in a test).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class BoneInfo:
    name: str
    parent: str | None
    head: tuple[float, float, float]  # world space, Blender convention: Z up, character faces -Y
    tail: tuple[float, float, float]
    deform: bool = True


class Skeleton:
    def __init__(self, bones: list[BoneInfo]):
        self.bones: dict[str, BoneInfo] = {b.name: b for b in bones}
        self.children: dict[str, list[str]] = {n: [] for n in self.bones}
        for b in self.bones.values():
            if b.parent in self.bones:
                self.children[b.parent].append(b.name)

    def parent(self, name: str) -> str | None:
        p = self.bones[name].parent
        return p if p in self.bones else None

    def ancestors(self, name: str) -> list[str]:
        """Nearest first."""
        out = []
        p = self.parent(name)
        while p is not None:
            out.append(p)
            p = self.parent(p)
        return out

    def depth(self, name: str) -> int:
        return len(self.ancestors(name))

    def is_ancestor(self, anc: str, name: str) -> bool:
        return anc in self.ancestors(name)

    def descendants(self, name: str) -> list[str]:
        out = []
        stack = list(self.children[name])
        while stack:
            n = stack.pop()
            out.append(n)
            stack.extend(self.children[n])
        return out

    def path(self, anc: str, desc: str) -> list[str] | None:
        """Bones strictly between anc and desc, top-down. None if anc isn't an ancestor."""
        chain = []
        p = self.parent(desc)
        while p is not None and p != anc:
            chain.append(p)
            p = self.parent(p)
        if p != anc:
            return None
        return list(reversed(chain))

    def lca(self, names: list[str]) -> str | None:
        names = [n for n in names if n]
        if not names:
            return None
        common = [names[0]] + self.ancestors(names[0])
        for n in names[1:]:
            line = {n, *self.ancestors(n)}
            common = [c for c in common if c in line]
        return common[0] if common else None
