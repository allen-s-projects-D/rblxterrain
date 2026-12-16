# SPDX-License-Identifier: MIT
"""RBLX Terrain Studio — Blender extension and legacy add-on entry point."""
bl_info = {
    "name": "RBLX Terrain Studio",
    "author": "RBLX Terrain Studio contributors",
    "version": (0, 8, 0),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar > RBLX Terrain",
    "description": "Procedural terrain, biome geology, erosion, connected shaping and Roblox terrain export",
    "category": "Add Mesh",
}

import bpy
from . import ui
from .blender_compat import require_supported_version

def register():
    require_supported_version()
    ui.register()

def unregister():
    ui.unregister()

if __name__ == "__main__":
    register()
