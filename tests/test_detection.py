"""Skeleton detection across naming conventions, and the detect operator in Blender."""
import math  # noqa: F401
import traceback  # noqa: F401

import bpy  # noqa: F401
from mathutils import Matrix, Vector  # noqa: F401

import rigs  # noqa: F401
import rigsmith  # noqa: F401
from rigsmith.core import REQUIRED, map_skeleton  # noqa: F401
from helpers import _drift, _reset, check, failures, make_armature  # noqa: F401


def test_conventions():
    print(f"\n{'Convention':<14}{'Detected as':<30}{'Core':>7}{'All roles':>12}  Wrong")
    for label, fn in rigs.CONVENTIONS.items():
        bones, expected = fn()
        res = map_skeleton(bones)
        wrong = [f"{r}: got {res.roles.get(r)!r}, want {b!r}"
                 for r, b in expected.items() if res.roles.get(r) not in (b, None)]
        wrong += [f"{r}: got {b!r}, want nothing"
                  for r, b in res.roles.items() if b and r != "body_root" and r not in expected]
        missed = [r for r in expected if not res.roles.get(r)]
        core = sum(bool(res.roles.get(r)) for r in REQUIRED)
        hit = len(expected) - len(missed)
        print(f"{label:<14}{res.convention:<30}{core:>4}/{len(REQUIRED)}{hit:>6}/{len(expected):<5}  {len(wrong)}")
        for w in wrong:
            print("    WRONG", w)
        if label != "Unnamed":
            for m in missed:
                print("    missed", m)
            check(not missed, f"{label}: missed {missed}")
        for w in res.warnings:
            print("    warn:", w)
        check(not wrong, f"{label}: wrong mappings {wrong}")



def test_in_blender():
    rigsmith.register()
    try:
        # An FBX-style import: Y-up bones inside an object rotated 90° on X.
        bones, expected = rigs.mixamo()
        rot = Matrix.Rotation(math.radians(90), 4, 'X')
        ob = make_armature("FBXImport", bones, rot)
        res = bpy.ops.rigsmith.detect_skeleton()
        check(res == {'FINISHED'}, f"detect_skeleton returned {res}")
        st = ob.data.rigsmith
        got = {it.role: it.bone for it in st.mapping}
        bad = {r: (got.get(r), b) for r, b in expected.items() if got.get(r) != b}
        check(not bad, f"rotated armature mapping differs: {bad}")
        check(not [w.text for w in st.warnings], f"unexpected warnings: {[w.text for w in st.warnings]}")
        check(st.convention == "Mixamo", f"convention {st.convention}")

        bpy.ops.rigsmith.select_bone(bone="mixamorig:LeftForeArm")
        check(ob.mode == 'POSE' and ob.data.bones.active.name == "mixamorig:LeftForeArm", "select_bone")
        bpy.ops.rigsmith.select_mapped()
        sel = {b.name for b in ob.data.bones if b.select}
        check(sel == {b for b in got.values() if b}, "select_mapped selects exactly the mapped bones")
        bpy.ops.object.mode_set(mode='OBJECT')

        # A model facing +Y (left bones on -X) should be flagged.
        ob2 = make_armature("Backwards", rigs.vroid()[0])
        ob2.matrix_world = Matrix.Rotation(math.radians(180), 4, 'Z')
        bpy.context.view_layer.update()
        bpy.ops.rigsmith.detect_skeleton()
        check(any("+Y" in w.text for w in ob2.data.rigsmith.warnings), "facing +Y warning missing")
        print("\nBlender integration: operators ran, notes:", [n.text for n in st.notes])
    finally:
        rigsmith.unregister()
    check(not hasattr(bpy.types.Armature, "rigsmith"), "unregister left the property behind")


