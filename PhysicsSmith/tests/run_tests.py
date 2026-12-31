"""Run every PhysicsSmith test with Blender, headless:

    blender --background --factory-startup --python tests/run_tests.py
    blender --background --factory-startup --python tests/run_tests.py -- 2/4    (only the second quarter)

Tests live in test_physics (on a plain armature), test_goo (sticky strands), test_bake_all
(the whole scene at once), test_collision (Body Collision),
test_drops (drips and splashes), test_fast (skipping what a bake doesn't need, and Test Bake)
and test_with_rigsmith (both add-ons together).
Exits with code 1 on failure.
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from helpers import failures  # noqa: E402
import test_bake_all  # noqa: E402
import test_collision  # noqa: E402
import test_drops  # noqa: E402
import test_fast  # noqa: E402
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
    test_goo.test_sliders,
    test_bake_all.test_bake_all,
    test_bake_all.test_shrunk_bones,
    test_bake_all.test_bake_speed,
    test_collision.test_shapes,
    test_collision.test_breasts_touched,
    test_collision.test_hair_on_body,
    test_collision.test_someone_else,
    test_collision.test_odd_bodies,
    test_drops.test_drips,
    test_drops.test_off,
    test_drops.test_ride_along,
    test_drops.test_slide,
    test_drops.test_splash,
    test_drops.test_splash_strength,
    test_drops.test_drops_bake,
    test_drops.test_update,
    test_drops.test_drop_size,
    test_fast.test_meshes_off,
    test_fast.test_asked_together,
    test_fast.test_goo_not_drawn,
    test_fast.test_test_bake,
    test_with_rigsmith.test_shared_files,
    test_with_rigsmith.test_with_rigsmith,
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
print("ALL TESTS PASSED" if parts == 1 else f"PART {part} OF {parts}: {len(TESTS[part - 1::parts])} TESTS PASSED")
sys.exit(0)
