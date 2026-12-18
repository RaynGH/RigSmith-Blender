"""Control rig generation, in place on the model's own armature.

How it works
------------
* New control bones (RS_*) and mechanism bones (RS_MCH_*) are added to the armature.
* Each mapped original bone gets a "Copy Transforms" constraint to its control, so the mesh, its
  weights and any unmapped bones (hair, breasts, twist, accessories) are untouched and simply follow.
* Hair, tail and breast physics live in the separate PhysicsSmith add-on; Rigsmith leaves those bones be.
* Arms and legs have an FK chain and an IK chain. The original copies FK ("RS FK"), then IK
  ("RS IK") with an influence driven by the IK/FK slider on RS_root.
* When a control can't share the original bone's exact rest transform (IK chain bones go joint to
  joint; torso is upright; face dots face forward), the original copies an offset child of it
  instead, so nothing moves at rest.
* Everything added is tagged; remove() takes it all back out and restores the original state.

Modules: common (constants, records, drivers), builder (edit-mode core + body), limbs, face (dots, pupils, board placement), lifecycle (generate/remove/update/reset/snap).
"""
from .common import (COLLECTIONS, LIMBS, ROOT, STATE_KEY, TAG, armature_bones, has_rig, ik_prop,
                     legacy_physics, mapping_of, physics_bones, refresh, save_state, state_of)
from .lifecycle import generate, remove, reset_pose, snap, update
