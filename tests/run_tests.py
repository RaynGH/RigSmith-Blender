"""Run every Rigsmith test with Blender, headless:

    blender --background --factory-startup --python tests/run_tests.py

Tests live in test_detection, test_rig, test_dynamics, test_face and test_effects; shared helpers in helpers.py.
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
import test_dynamics  # noqa: E402
import test_effects  # noqa: E402
import test_face  # noqa: E402
import test_rig  # noqa: E402

TESTS = (
    test_detection.test_conventions,
    test_detection.test_in_blender,
    test_rig.test_rig,
    test_dynamics.test_dynamics,
    test_dynamics.test_idle_motion,
    test_dynamics.test_breasts,
    test_face.test_face_board,
    test_effects.test_effects,
)

for t in TESTS:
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
print("ALL TESTS PASSED")
sys.exit(0)
