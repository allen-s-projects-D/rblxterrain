# SPDX-License-Identifier: MIT
"""Run with: blender --background --python tests/blender_smoke.py"""
import bpy
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "rblx_terrain_studio", ROOT / "__init__.py",
    submodule_search_locations=[str(ROOT)]
)
addon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = addon
spec.loader.exec_module(addon)

addon.register()
try:
    scene = bpy.context.scene
    settings = scene.rblx_terrain
    settings.resolution = 33
    settings.erosion_iterations = 0
    settings.thermal_iterations = 0
    settings.river_strength = 0.0
    settings.origin_x = 128.0
    settings.origin_y = -256.0
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.context.view_layer.objects.active
    assert obj is not None and obj.type == "MESH"
    assert len(obj.data.vertices) == 33 * 33
    assert obj.location.x == 128.0 and obj.location.y == -256.0
    assert obj.data.attributes.get("RBLX_Elevation") is not None
    assert obj.data.attributes.get("RBLX_Slope") is not None
    print("RBLX Terrain Studio Blender smoke test passed:", bpy.app.version_string)
finally:
    addon.unregister()
