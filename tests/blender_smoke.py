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
    settings.width = 128.0
    settings.depth = 128.0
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
    assert obj.data.attributes.get("RBLX_BaseElevation") is not None
    assert obj.data.attributes.get("RBLX_Slope") is not None
    paint = obj.data.attributes.get("RBLX_MaterialPaint")
    assert paint is not None and paint.data_type == "FLOAT_COLOR"
    original_base = obj.data.attributes.get("RBLX_BaseElevation").data[0].value
    obj.data.vertices[0].co.z += 12.5
    paint.data[0].color = (0.1, 0.2, 0.3, 1.0)
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.context.view_layer.objects.active
    base = obj.data.attributes.get("RBLX_BaseElevation").data[0].value
    assert abs((obj.data.vertices[0].co.z - base) - 12.5) < 1e-4
    paint = obj.data.attributes.get("RBLX_MaterialPaint")
    assert all(abs(paint.data[0].color[i] - (0.1, 0.2, 0.3, 1.0)[i]) < 1e-4 for i in range(4))

    # Check 4-stud preview, slope overlay and character scale reference operators.
    result = bpy.ops.rblx_terrain.create_voxel_preview()
    assert "FINISHED" in result, result
    preview = bpy.data.objects.get("RBLX_4StudPreview_Surface")
    assert preview is not None and preview.type == "MESH"
    assert preview.get("sample_spacing_studs") == 4
    assert preview.data.attributes.get("RBLX_PreviewColor") is not None

    result = bpy.ops.rblx_terrain.toggle_slope_overlay()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_Terrain_SlopeOverlay") is not None

    result = bpy.ops.rblx_terrain.create_scale_dummy()
    assert "FINISHED" in result, result
    dummy = bpy.data.objects.get("RBLX_CharacterScaleDummy")
    assert dummy is not None and abs(dummy.dimensions.z - 4.82) < 0.1
    print("RBLX Terrain Studio Blender smoke test passed:", bpy.app.version_string)
finally:
    addon.unregister()
