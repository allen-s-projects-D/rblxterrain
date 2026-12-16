# SPDX-License-Identifier: MIT
"""RBLX Terrain Studio — Blender extension and legacy add-on entry point."""
bl_info = {
    "name": "RBLX Terrain Studio",
    "author": "RBLX Terrain Studio contributors",
    "version": (0, 1, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > RBLX Terrain",
    "description": "Procedural terrain generation and Roblox-oriented heightmap export",
    "category": "Add Mesh",
}

import bpy
from . import ui

def register():
    ui.register()

def unregister():
    ui.unregister()

if __name__ == "__main__":
    register()
