"""Run every PhysicsSmith test with Blender, headless:

    blender --background --factory-startup --python tests/run_tests.py

Tests live in test_physics (on a plain armature), test_goo (sticky strands) and test_with_rigsmith (both add-ons together).
Exits with code 1 on failure.
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from helpers import failures  # noqa: E402
import test_goo  # noqa: E402
import test_physics  # noqa: E402
import test_with_rigsmith  # noqa: E402

TESTS = (
    test_physics.test_detection,
    test_physics.test_controls,
    test_physics.test_bake,
    test_physics.test_idle_motion,
    test_physics.test_breasts,
    test_physics.test_old_rigsmith,
    test_physics.test_no_motion,
    test_physics.test_long_strand,
    test_goo.test_sticks,
    test_goo.test_life,
    test_goo.test_stable,
    test_goo.test_patches,
    test_goo.test_parts,
    test_goo.test_paint,
    test_goo.test_bake,
    test_goo.test_restart,
    test_goo.test_reset,
    test_goo.test_visible,
    test_with_rigsmith.test_shared_files,
    test_with_rigsmith.test_with_rigsmith,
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
