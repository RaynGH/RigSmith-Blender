"""Run every Rigsmith test with Blender, headless:

    blender --background --factory-startup --python tests/run_tests.py
    blender --background --factory-startup --python tests/run_tests.py -- 1/2    (only the first half)

Tests live in test_detection, test_rig, test_physics_bones, test_face, test_shape_keys and test_effects;
shared helpers in helpers.py.
Exits with code 1 if anything fails.
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from helpers import failures  # noqa: E402
import test_detection  # noqa: E402
import test_physics_bones  # noqa: E402
import test_effects  # noqa: E402
import test_face  # noqa: E402
import test_rig  # noqa: E402
import test_shape_keys  # noqa: E402

TESTS = (
    test_detection.test_conventions,
    test_detection.test_in_blender,
    test_rig.test_rig,
    test_physics_bones.test_physics_left_alone,
    test_face.test_face_board,
    test_shape_keys.test_names,
    test_shape_keys.test_links,
    test_effects.test_effects,
)

part, parts = map(int, sys.argv[-1].split("/")) if "--" in sys.argv else (1, 1)
for t in TESTS[part - 1::parts]:
    try:
        t()
    except Exception:
        failures.append(f"{t.__name__} crashed:\n{traceback.format_exc()}")

print()
if failures:
    print(f"FAILED ({len(failures)})")
    for f in failures:
        print(" -", f)
    sys.exit(1)
print(f"{len(TESTS[part - 1::parts])} OF {len(TESTS)} TESTS PASSED")
sys.exit(0)
