from .addons.MHW_Model_Editor import register as addon_register, unregister as addon_unregister
from . import addon_updater_ops

bl_info = {
    "name": "MHW Model Editor - ShapeKeys",
    "author": "诸葛不太亮, NSACloud, 明月别枝(moon) / moon135246",
    "blender": (3, 0, 0),
    "version": (1, 0, 0),
    "description": "Import and export Monster Hunter World MOD3 meshes with shape keys and optional morph normals.",
    "warning": "",
    "wiki_url": "https://github.com/moon135246/MHW-Model-Editor-ShapeKeys#readme",
    "tracker_url": "https://github.com/moon135246/MHW-Model-Editor-ShapeKeys/issues",
    "category": "Import-Export"
}

def register():
    addon_updater_ops.register(bl_info)
    addon_register()

def unregister():
    addon_updater_ops.unregister()
    addon_unregister()
