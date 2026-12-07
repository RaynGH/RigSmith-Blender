"""Rigsmith: animator rigs for imported characters (XPS, MMD, FBX, glTF, ...).

Layout:
    core/        pure Python, no bpy: skeleton recognition (testable anywhere)
    props.py     data stored on each armature (the bone mapping)
    operators.py Blender commands
    ui.py        sidebar panel (3D Viewport > N > Rigsmith)
    effects.py   effects board (Properties > Object > Rigsmith Effects): rim glow, bloom
"""
from . import props, operators, ui, effects

_modules = (props, operators, ui, effects)


def register():
    for m in _modules:
        m.register()


def unregister():
    for m in reversed(_modules):
        m.unregister()
