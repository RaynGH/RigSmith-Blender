"""PhysicsSmith: baked hair, tail and breast physics for rigged characters.

Works on any armature (rigged with Rigsmith or not): finds the chains by name, adds controls on the
character's own armature, and bakes follow-through onto hidden bones so the animator's keys are kept.

Layout:
    core/          pure Python, no bpy: chain recognition by bone name
    props.py       data stored on each armature (chain bones, bake settings)
    rig.py         build / remove the controls
    dynamics.py    the simulation and bake
    goo.py         sticky strands between two surfaces (geometry nodes) and their material
    operators.py   Blender commands
    ui.py          sidebar panel (3D Viewport > N > PhysicsSmith)
"""
from . import props, operators, ui

_modules = (props, operators, ui)


def register():
    for m in _modules:
        m.register()


def unregister():
    for m in reversed(_modules):
        m.unregister()
