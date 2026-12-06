"""Rigsmith: animator rigs for imported characters (XPS, MMD, FBX, glTF, ...).

Layout:
    core/        pure Python, no bpy: skeleton recognition (testable anywhere)
    props.py     data stored on each armature (the bone mapping)
    operators.py Blender commands
    ui.py        sidebar panel (3D Viewport > N > Rigsmith)
"""
from . import props, operators, ui

_modules = (props, operators, ui)


def register():
    for m in _modules:
        m.register()


def unregister():
    for m in reversed(_modules):
        m.unregister()
