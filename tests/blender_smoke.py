# SPDX-License-Identifier: MIT
"""Run with: blender --background --python tests/blender_smoke.py"""
import bpy
import importlib
import importlib.util
import json
import math
import os
import re
import runpy
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Smoke-test the actual installable extension ZIP, not the source checkout.
# This catches packaging omissions that source-tree imports cannot detect.
runpy.run_path(str(ROOT / "scripts" / "build_extension.py"))
manifest = (ROOT / "blender_manifest.toml").read_text(encoding="utf-8")
version_match = re.search(r'^version\s*=\s*"([^"]+)"', manifest, re.M)
assert version_match, "Blender extension manifest version is missing"
extension_archive = ROOT / "dist" / f"rblx_terrain_studio-{version_match.group(1)}.zip"
assert extension_archive.is_file(), extension_archive

installed_addon = tempfile.TemporaryDirectory(prefix="rblx-terrain-studio-installed-")
installed_root = Path(installed_addon.name)
with zipfile.ZipFile(extension_archive, "r") as archive:
    archive.extractall(installed_root)

spec = importlib.util.spec_from_file_location(
    "rblx_terrain_studio", installed_root / "__init__.py",
    submodule_search_locations=[str(installed_root)]
)
assert spec and spec.loader, "Unable to load the packaged Blender extension"
addon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = addon
spec.loader.exec_module(addon)

addon.register()
try:
    scene = bpy.context.scene
    settings = scene.rblx_terrain
    assert settings.width == 2048.0
    assert settings.depth == 2048.0
    assert settings.world_span == 2048.0
    assert settings.height == 512.0
    assert settings.resolution == 129
    assert 0 <= settings.seed <= 2147483647
    assert settings.generation_memory_limit_mb == 512
    assert settings.auto_regenerate is False
    assert abs(settings.auto_regenerate_delay - 0.8) < 1e-6
    assert settings.measurement_style == "STUDS"
    terrain_ops = importlib.import_module("rblx_terrain_studio.operators")
    units_module = importlib.import_module("rblx_terrain_studio.rblxterrain.units")
    restricted_data_probe = type("RestrictedDataProbe", (), {})()
    assert terrain_ops._scene_collection_from_data(restricted_data_probe) is None
    # Simulate Blender's restricted startup API and verify registration,
    # load synchronization and auto-regeneration defer all scene iteration.
    actual_bpy = terrain_ops.bpy
    restricted_bpy = type(
        "RestrictedBpyProbe", (),
        {"data": restricted_data_probe, "app": actual_bpy.app},
    )()
    terrain_ops.bpy = restricted_bpy
    try:
        terrain_ops.register_auto_regeneration_handlers()
        assert terrain_ops._apply_saved_measurement_styles_timer() == 0.1
        terrain_ops._AUTOREGEN_PENDING[-1] = (0.0, "restricted startup scene")
        assert terrain_ops._auto_regeneration_timer() == 0.15
        assert -1 in terrain_ops._AUTOREGEN_PENDING
        terrain_ops._AUTOREGEN_PENDING.pop(-1, None)
        terrain_ops._apply_saved_measurement_styles(None)
    finally:
        terrain_ops.bpy = actual_bpy
    assert terrain_ops._apply_saved_measurement_styles_timer() is None
    assert scene.unit_settings.system == "NONE"
    assert abs(scene.unit_settings.scale_length - 1.0) < 1e-9
    stored_width = settings.width
    base_signature = terrain_ops._terrain_generation_field_signature(settings, scene)
    settings.measurement_style = "METERS"
    assert scene.unit_settings.system == "METRIC"
    assert scene.unit_settings.length_unit == "METERS"
    assert abs(scene.unit_settings.scale_length - units_module.ROBLOX_STUD_METERS) < 1e-6
    assert settings.width == stored_width
    assert terrain_ops._terrain_generation_field_signature(settings, scene) == base_signature
    settings.measurement_style = "FEET"
    assert scene.unit_settings.system == "IMPERIAL"
    assert scene.unit_settings.length_unit == "FEET"
    assert abs(scene.unit_settings.scale_length - units_module.ROBLOX_STUD_METERS) < 1e-6
    settings.measurement_style = "STUDS"
    assert scene.unit_settings.system == "NONE"
    assert settings.width == stored_width
    test_scene = bpy.data.scenes.new("RBLX_MeasurementStyleSmoke")
    test_scene.unit_settings.system = "METRIC"
    test_scene.unit_settings.length_unit = "METERS"
    test_scene.unit_settings.scale_length = units_module.ROBLOX_STUD_METERS
    terrain_ops._auto_regeneration_depsgraph_update(
        test_scene, type("DepsgraphProbe", (), {"updates": []})()
    )
    assert test_scene.unit_settings.system == "NONE"
    assert abs(test_scene.unit_settings.scale_length - 1.0) < 1e-9
    bpy.data.scenes.remove(test_scene)
    terrain_ops.schedule_auto_regeneration_for_scene(scene)
    assert not terrain_ops._AUTOREGEN_PENDING
    assert getattr(
        terrain_ops.RBLXTerrainSettings.__annotations__["width"].keywords["update"],
        "_rblxterrain_auto_regenerate_wrapper", False,
    )
    layer_ops = importlib.import_module("rblx_terrain_studio.layer_ops")
    assert getattr(
        layer_ops.RBLX_PG_TerrainLayer.__annotations__["enabled"].keywords["update"],
        "_rblxterrain_auto_regenerate_wrapper", False,
    )
    world_designer_module = importlib.import_module("rblx_terrain_studio.world_designer")
    assert getattr(
        world_designer_module.RBLX_PG_WorldRegion.__annotations__["priority"].keywords["update"],
        "_rblxterrain_auto_regenerate_wrapper", False,
    )
    ui_module = importlib.import_module("rblx_terrain_studio.ui")
    analysis_ops = importlib.import_module("rblx_terrain_studio.analysis_ops")
    # Versioned JSON presets are applied through the existing authoring systems.
    preset_ops = importlib.import_module("rblx_terrain_studio.preset_ops")
    preset_settings = scene.rblx_terrain_presets
    assert len(preset_ops._presets_for_ui()) >= 20

    # Exercise the preset panel with a strict operator-properties proxy. Blender
    # operator properties do not expose layout-only state such as enabled.
    _layout_probes = []

    class _OperatorPropsProbe:
        __slots__ = ("use_active_asset",)

    class _UILayoutProbe:
        def __init__(self):
            self.enabled = True
            self.scale_y = 1.0
            self.operator_calls = []
            self.property_calls = []
            self.panel_calls = []
            _layout_probes.append(self)

        def box(self):
            return _UILayoutProbe()

        def column(self, **_kwargs):
            return _UILayoutProbe()

        def row(self, **_kwargs):
            return _UILayoutProbe()

        def panel(self, panel_id, **_kwargs):
            self.panel_calls.append(panel_id)
            return _UILayoutProbe(), _UILayoutProbe()

        def label(self, **_kwargs):
            return None

        def prop(self, _data, identifier, **_kwargs):
            self.property_calls.append(identifier)
            return None

        def operator(self, operator_id, **_kwargs):
            self.operator_calls.append(operator_id)
            return _OperatorPropsProbe()

        def separator(self, **_kwargs):
            return None

    preset_settings.category = "BIOME_CONFIGURATION"
    preset_settings.selected_preset = "builtin_biome_alpine"
    preset_ops.draw_terrain_preset_panel(_UILayoutProbe(), bpy.context)
    assert not preset_ops._preset_is_user_owned(
        preset_ops._selected_preset(preset_settings)
    )
    builtin_delete_rows = [
        layout for layout in _layout_probes
        if "rblx_terrain.delete_terrain_preset" in layout.operator_calls
    ]
    assert builtin_delete_rows and all(not row.enabled for row in builtin_delete_rows)
    _layout_probes.clear()
    assert preset_ops._preset_is_user_owned({"id": "user_smoke"})
    assert not preset_ops._preset_is_user_owned(None)

    # Every sidebar section belongs to one workspace, and every long-section
    # setting is assigned to a real nested group.
    assert ui_module._validate_workspace_layout()
    assert not any(
        getattr(cls, "bl_idname", "") == "RBLX_PT_terrain_analysis"
        for cls in analysis_ops.CLASSES
    ), "Interactive analysis must not register as a separate sidebar panel"

    # The common generation actions and high-frequency world settings stay
    # visible in the pinned Quick Access block.
    quick_start = len(_layout_probes)
    ui_module._draw_quick_access(_UILayoutProbe(), bpy.context)
    quick_layouts = _layout_probes[quick_start:]
    quick_properties = {
        identifier for probe in quick_layouts for identifier in probe.property_calls
    }
    quick_operators = {
        operator for probe in quick_layouts for operator in probe.operator_calls
    }
    assert set(ui_module._QUICK_SETUP_PROPERTIES).issubset(quick_properties)
    assert {
        "rblx_terrain.generate", "rblx_terrain.estimate_generation",
        "rblx_terrain.randomize_seed",
    }.issubset(quick_operators)

    settings.seed = 12345
    result = bpy.ops.rblx_terrain.randomize_seed()
    assert "FINISHED" in result, result
    assert 0 <= settings.seed <= 2147483647
    assert settings.seed != 12345

    # Keep later terrain-generation smoke tests deterministic after exercising
    # the randomizer above.
    settings.seed = 42

    # Analysis tools render as native nested panels inside the Export workspace.
    analysis_start = len(_layout_probes)
    analysis_ops.draw_terrain_analysis_controls(_UILayoutProbe(), bpy.context)
    analysis_layouts = _layout_probes[analysis_start:]
    analysis_panels = {
        panel_id for probe in analysis_layouts for panel_id in probe.panel_calls
    }
    assert {
        "rblx_terrain_analysis_overlay",
        "rblx_terrain_analysis_contours",
        "rblx_terrain_analysis_statistics",
    }.issubset(analysis_panels)

    # Search metadata is built once per Blender RNA settings schema and reused
    # for each query rather than resolving every label during every keystroke.
    ui_module.clear_search_caches()
    search_index = ui_module._search_index_for(settings)
    assert ui_module._search_index_for(settings) is search_index
    assert ui_module._query_terms("RIVER Discharge") == ("river", "discharge")
    river_section = next(
        section for section in ui_module._SECTIONS
        if section["id"] == "site_shaping"
    )
    river_properties, _, _ = ui_module._matching_section_entries(
        settings, river_section, "river discharge",
        search_index=search_index,
        query_terms=ui_module._query_terms("river discharge"),
    )
    assert "river_discharge_m3_s" in river_properties

    # Search results bypass the nested settings groups and show the matching
    # control directly instead of hiding it behind a collapsed subpanel.
    probe_start = len(_layout_probes)
    world_dimensions = next(
        section for section in ui_module._SECTIONS
        if section["id"] == "world_dimensions"
    )
    ui_module._draw_section_contents(
        _UILayoutProbe(), settings, world_dimensions,
        properties=["width"], actions=[], show_notes=False,
    )
    search_layouts = _layout_probes[probe_start:]
    assert any("width" in layout.property_calls for layout in search_layouts)
    assert not any(layout.panel_calls for layout in search_layouts)
    _layout_probes.clear()

    for section in ui_module._SECTIONS:
        group_labels = ui_module._SECTION_GROUP_LABELS.get(section["id"])
        if not group_labels:
            continue
        valid_groups = {key for key, _label, _icon in group_labels}
        for identifier in section.get("properties", ()):
            group_key = ui_module._property_group_key(section["id"], identifier)
            assert group_key in valid_groups, (
                section["id"], identifier, group_key,
            )
    result = bpy.ops.rblx_terrain.refresh_terrain_presets()
    assert "FINISHED" in result, result
    asset_library_path = preset_ops.preset_asset_library_path()
    assert (Path(asset_library_path) / "blender_assets.cats.txt").is_file()
    assert len([
        path for path in Path(asset_library_path).glob("rblx_preset_*.blend")
    ]) >= 20
    registered_asset_library = any(
        os.path.realpath(bpy.path.abspath(library.path)) == os.path.realpath(asset_library_path)
        for library in bpy.context.preferences.filepaths.asset_libraries
    )
    assert registered_asset_library

    # Exercise the NumPy DEM path with NaN-marked NoData samples. Blender
    # bundles NumPy, while the pure suite also verifies the scalar fallback.
    from rblx_terrain_studio.rblxterrain import TerrainConfig, generate_heightfield
    from rblx_terrain_studio.rblxterrain.workers import generate_heightfield_process_steps

    worker_config = TerrainConfig(resolution=17, seed=43)
    synchronous_field = generate_heightfield(worker_config)
    worker_steps = generate_heightfield_process_steps(worker_config, poll_seconds=0.02)
    worker_updates = []
    while True:
        try:
            worker_updates.append(next(worker_steps))
        except StopIteration as completed:
            worker_field = completed.value
            break
    if hasattr(synchronous_field, "tolist"):
        synchronous_field = synchronous_field.tolist()
        worker_field = worker_field.tolist()
    assert worker_field == synchronous_field
    assert worker_updates and all(
        update.get("stage") == "base"
        and 0.0 <= update.get("progress", -1.0) <= 1.0
        for update in worker_updates
    )
    worker_progress = [update["progress"] for update in worker_updates]
    assert worker_progress == sorted(worker_progress)

    from rblx_terrain_studio.rblxterrain.engine import iter_thermal_erosion
    from rblx_terrain_studio.rblxterrain.geology import iter_scree_transport
    from rblx_terrain_studio.rblxterrain.workers import generate_grid_process_steps

    source_grid = [
        [float(20 + 0.35 * x + 0.18 * y + ((x * y) % 5) * 0.07)
         for x in range(17)]
        for y in range(17)
    ]
    thermal_scree_settings = {
        "iterations": 2,
        "scree_iterations": 2,
        "talus": 0.035,
        "strength": 0.18,
        "scree_angle": 32.0,
        "scree_strength": 0.14,
        "height_scale": 180.0,
        "spacing_x": 2.0,
        "spacing_y": 2.5,
    }
    expected_grid = [row[:] for row in source_grid]
    thermal_steps = iter_thermal_erosion(expected_grid, 2, 0.035, 0.18)
    while True:
        try:
            next(thermal_steps)
        except StopIteration as completed:
            expected_grid = completed.value
            break
    scree_steps = iter_scree_transport(
        expected_grid, 2.0, 2.5, talus_angle_degrees=32.0,
        strength=0.14, iterations=2, height_scale=180.0,
    )
    while True:
        try:
            next(scree_steps)
        except StopIteration as completed:
            expected_grid = completed.value
            break
    grid_worker = generate_grid_process_steps(
        "thermal_scree", [row[:] for row in source_grid],
        thermal_scree_settings, poll_seconds=0.02,
    )
    grid_worker_updates = []
    while True:
        try:
            grid_worker_updates.append(next(grid_worker))
        except StopIteration as completed:
            isolated_grid = completed.value
            break
    if hasattr(isolated_grid, "tolist"):
        isolated_grid = isolated_grid.tolist()
    assert isolated_grid == expected_grid
    assert grid_worker_updates
    grid_worker_progress = [update["progress"] for update in grid_worker_updates]
    assert grid_worker_progress == sorted(grid_worker_progress)
    assert grid_worker_progress[-1] == 1.0

    import numpy as np
    from rblx_terrain_studio.rblxterrain.reference import (
        downsample_reference_grid,
        sample_reference_to_target,
    )
    nodata_values = np.asarray([
        [0.0, 0.25, 0.5, 0.75],
        [0.1, float("nan"), 0.6, 0.8],
        [0.2, 0.4, 0.7, 0.9],
        [0.3, 0.5, 0.8, 1.0],
    ], dtype=np.float64)
    nodata_mask = np.ones((4, 4), dtype=np.float64)
    nodata_mask[1, 1] = 0.0
    reduced_dem, reduced_mask = downsample_reference_grid(
        nodata_values, nodata_mask, max_dimension=3
    )
    assert np.isfinite(reduced_dem).all()
    assert np.isfinite(reduced_mask).all()
    sampled_dem, sample_coverage = sample_reference_to_target(
        nodata_values, nodata_mask,
        source_origin_x=0.0, source_origin_z=0.0,
        source_width_studs=30.0, source_depth_studs=30.0,
        target_rows=4, target_columns=4,
        target_origin_x=0.0, target_origin_z=0.0,
        target_width_studs=30.0, target_depth_studs=30.0,
    )
    assert np.isfinite(sampled_dem).all()
    assert float(sample_coverage[1, 1]) == 0.0

    # A .blend asset-browser proxy retains its JSON preset identity when appended.
    alpine_asset_file = Path(asset_library_path) / "rblx_preset_builtin_biome_alpine.blend"
    assert alpine_asset_file.is_file()
    with bpy.data.libraries.load(str(alpine_asset_file), link=False) as (data_from, data_to):
        data_to.objects = list(data_from.objects)
    proxy_objects = [obj for obj in data_to.objects if obj is not None]
    assert len(proxy_objects) == 1
    preset_proxy = proxy_objects[0]
    scene.collection.objects.link(preset_proxy)
    bpy.ops.object.select_all(action="DESELECT")
    preset_proxy.select_set(True)
    bpy.context.view_layer.objects.active = preset_proxy
    original_climate = settings.biome
    result = bpy.ops.rblx_terrain.apply_terrain_preset(use_active_asset=True)
    assert "FINISHED" in result, result
    assert settings.biome == "ALPINE"
    proxy_mesh = preset_proxy.data
    proxy_type = preset_proxy.type
    bpy.data.objects.remove(preset_proxy, do_unlink=True)
    if proxy_mesh.users == 0:
        if proxy_type == "MESH":
            bpy.data.meshes.remove(proxy_mesh)
        elif proxy_type == "CURVE":
            bpy.data.curves.remove(proxy_mesh)
    settings.biome = original_climate

    original_climate = settings.biome
    preset_settings.category = "BIOME_CONFIGURATION"
    preset_settings.selected_preset = "builtin_biome_alpine"
    result = bpy.ops.rblx_terrain.apply_terrain_preset()
    assert "FINISHED" in result, result
    assert settings.biome == "ALPINE"
    settings.biome = original_climate

    original_environment_keys = settings.environment_asset_keys
    preset_settings.category = "ENVIRONMENT_COLLECTION"
    preset_settings.selected_preset = "builtin_environment_alpine"
    result = bpy.ops.rblx_terrain.apply_terrain_preset()
    assert "FINISHED" in result, result
    assert set(settings.environment_asset_keys.split(",")) == {
        "tree_pine", "rock_scree", "rock_boulder", "vegetation_alpine", "vegetation_grass"
    }
    settings.environment_asset_keys = original_environment_keys

    original_cave_count = settings.cave_count
    preset_settings.category = "CAVE_CONFIGURATION"
    preset_settings.selected_preset = "builtin_cave_extensive"
    result = bpy.ops.rblx_terrain.apply_terrain_preset()
    assert "FINISHED" in result, result
    assert settings.cave_count == 6
    settings.cave_count = original_cave_count

    original_river_width = settings.hydrology_channel_width_studs
    preset_settings.category = "RIVER_CONFIGURATION"
    preset_settings.selected_preset = "builtin_river_major"
    result = bpy.ops.rblx_terrain.apply_terrain_preset()
    assert "FINISHED" in result, result
    assert settings.hydrology_channel_width_studs == 38.0
    captured_river = preset_ops._capture_current_preset(
        bpy.context, "RIVER_CONFIGURATION"
    )
    preset_ops.create_preset("RIVER_CONFIGURATION", "Smoke River", captured_river)
    settings.hydrology_channel_width_studs = original_river_width

    original_palette_path = settings.palette_file
    preset_settings.category = "MATERIAL_PROFILE"
    preset_settings.selected_preset = "builtin_material_alpine"
    result = bpy.ops.rblx_terrain.apply_terrain_preset()
    assert "FINISHED" in result, result
    assert settings.palette_file and Path(bpy.path.abspath(settings.palette_file)).is_file()
    settings.palette_file = original_palette_path

    preset_settings.category = "MOUNTAIN_FORMATION"
    preset_settings.selected_preset = "builtin_mountain_massif"
    result = bpy.ops.rblx_terrain.apply_terrain_preset()
    assert "FINISHED" in result, result
    mountain_guide = bpy.context.view_layer.objects.active
    assert mountain_guide is not None and mountain_guide.get("rblxterrain_landform_guide", False)
    assert mountain_guide.rblx_landform.kind == "MASSIF"
    captured_mountain = preset_ops._capture_current_preset(
        bpy.context, "MOUNTAIN_FORMATION"
    )
    normalized_mountain = preset_ops.create_preset(
        "MOUNTAIN_FORMATION", "Smoke Massif", captured_mountain
    )
    assert normalized_mountain["payload"]["geometry"]["cyclic"]
    mountain_curve = mountain_guide.data
    bpy.data.objects.remove(mountain_guide, do_unlink=True)
    if mountain_curve.users == 0:
        bpy.data.curves.remove(mountain_curve)

    preset_settings.category = "LAKE_CONFIGURATION"
    preset_settings.selected_preset = "builtin_lake_alpine"
    result = bpy.ops.rblx_terrain.apply_terrain_preset()
    assert "FINISHED" in result, result
    lake_region = bpy.context.view_layer.objects.active
    assert lake_region is not None and lake_region.rblx_world_region.is_region
    assert lake_region.rblx_world_region.feature_type == "LAKE"
    captured_lake = preset_ops._capture_current_preset(
        bpy.context, "LAKE_CONFIGURATION"
    )
    normalized_lake = preset_ops.create_preset(
        "LAKE_CONFIGURATION", "Smoke Lake", captured_lake
    )
    assert normalized_lake["payload"]["region_parameters"]["feature_type"] == "LAKE"
    captured_region = preset_ops._capture_current_preset(
        bpy.context, "REGIONAL_TERRAIN"
    )
    normalized_region = preset_ops.create_preset(
        "REGIONAL_TERRAIN", "Smoke Region", captured_region
    )
    assert normalized_region["payload"]["geometry"]["cyclic"]
    assert abs(
        normalized_region["payload"]["region_parameters"]["range_direction"] - 30.0
    ) < 1e-5
    lake_curve = lake_region.data
    bpy.data.objects.remove(lake_region, do_unlink=True)
    if lake_curve.users == 0:
        bpy.data.curves.remove(lake_curve)

    preset_settings.category = "BIOME_CONFIGURATION"
    preset_settings.preset_name = "Smoke User Preset"
    preset_settings.preset_description = "Preset JSON round-trip smoke fixture"
    preset_settings.preset_author = "CI"
    result = bpy.ops.rblx_terrain.save_current_terrain_preset()
    assert "FINISHED" in result, result
    saved_preset_id = preset_settings.selected_preset
    assert saved_preset_id.startswith("user_")
    preset_ops.draw_terrain_preset_panel(_UILayoutProbe(), bpy.context)
    assert preset_ops._preset_is_user_owned(
        preset_ops._selected_preset(preset_settings)
    )
    user_delete_rows = [
        layout for layout in _layout_probes
        if "rblx_terrain.delete_terrain_preset" in layout.operator_calls
    ]
    assert user_delete_rows and all(row.enabled for row in user_delete_rows)
    _layout_probes.clear()
    custom_path = preset_ops.find_user_preset_path(
        preset_ops.preset_storage_root(), saved_preset_id
    )
    assert custom_path and Path(custom_path).is_file()
    with tempfile.TemporaryDirectory() as preset_directory:
        exported_preset = Path(preset_directory) / "smoke_preset.json"
        result = bpy.ops.rblx_terrain.export_terrain_preset(filepath=str(exported_preset))
        assert "FINISHED" in result, result
        imported = preset_ops.load_preset_json(str(exported_preset))
        assert imported["id"] == saved_preset_id
        result = bpy.ops.rblx_terrain.import_terrain_preset(filepath=str(exported_preset))
        assert "FINISHED" in result, result
        imported_id = preset_settings.selected_preset
        assert imported_id.startswith("user_") and imported_id != saved_preset_id
        preset_ops.delete_user_preset(preset_ops.preset_storage_root(), imported_id)
    preset_ops.delete_user_preset(preset_ops.preset_storage_root(), saved_preset_id)

    assert hasattr(scene, "rblx_terrain_search")
    assert ui_module._matches_query("river flow", "River Flow")
    assert ui_module._property_matches(settings, "river_discharge_m3_s", "river discharge")
    assert ui_module._conditions_met(settings, "tree_density")
    settings.environment_enabled = False
    assert not ui_module._conditions_met(settings, "tree_density")
    settings.environment_enabled = True
    settings.deform_mode = "RAISE"
    assert not ui_module._conditions_met(settings, "deform_smooth_factor")
    settings.deform_mode = "SMOOTH"
    assert ui_module._conditions_met(settings, "deform_smooth_factor")
    settings.deform_mode = "RAISE"
    scene.rblx_terrain_search = "river"
    assert "FINISHED" in bpy.ops.rblx_terrain.clear_ui_search()
    assert scene.rblx_terrain_search == ""
    settings.width = 128.0
    settings.depth = 128.0
    # Keep the smoke-test noise envelope proportional to its small tile so
    # the low-resolution grid still samples a meaningful mountain field.
    settings.world_span = 1024.0
    settings.mountain_amplitude = 1.2
    settings.mountain_scale = 5.0
    settings.range_frequency = 4.0
    settings.resolution = 33
    settings.erosion_iterations = 0
    settings.thermal_iterations = 0
    settings.river_strength = 0.0
    settings.origin_x = 128.0
    settings.origin_y = -256.0
    settings.pad_width_studs = 32.0
    settings.pad_depth_studs = 32.0
    settings.pad_falloff_studs = 8.0
    settings.curve_kind = "ROAD"
    settings.curve_width_studs = 12.0
    settings.cryosphere_enabled = True
    settings.cryosphere_years = 8
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.context.view_layer.objects.active
    assert obj is not None and obj.type == "MESH"
    assert len(obj.data.vertices) == 33 * 33
    assert obj.location.x == 128.0 and obj.location.y == -256.0
    assert obj.data.attributes.get("RBLX_Elevation") is not None
    assert obj.data.attributes.get("RBLX_BaseElevation") is not None
    assert obj.data.attributes.get("RBLX_Slope") is not None
    for attribute_name in (
        "RBLX_SlopeDegrees", "RBLX_AspectDegrees", "RBLX_CurvatureIndex",
        "RBLX_SnowCover", "RBLX_GlacierIce",
    ):
        attribute = obj.data.attributes.get(attribute_name)
        assert attribute is not None and attribute.data_type == "FLOAT"
        assert len(attribute.data) == len(obj.data.vertices)
        assert all(math.isfinite(item.value) for item in attribute.data)
    for attribute_name in ("RBLX_BiomeId", "RBLX_Temperature", "RBLX_Moisture"):
        attribute = obj.data.attributes.get(attribute_name)
        assert attribute is not None and attribute.data_type == "FLOAT"
        assert len(attribute.data) == len(obj.data.vertices)
        assert all(math.isfinite(item.value) for item in attribute.data)
    paint = obj.data.attributes.get("RBLX_MaterialPaint")
    assert paint is not None and paint.data_type == "FLOAT_COLOR"
    assert obj.get("rblxterrain_cryosphere_enabled") is True
    for attribute_name in (
        "RBLX_SnowDepthMeters", "RBLX_SnowWaterEquivalentMeters",
        "RBLX_GlacierThicknessMeters", "RBLX_SnowCoverSuitability",
        "RBLX_GlacierIceSuitability",
    ):
        attribute = obj.data.attributes.get(attribute_name)
        assert attribute is not None and attribute.data_type == "FLOAT"
        assert len(attribute.data) == len(obj.data.vertices)
        assert all(math.isfinite(item.value) for item in attribute.data)

    # A synthetic steep source verifies the standalone fan-object workflow
    # without depending on the random mountain profile selected for this smoke test.
    slope_attribute = obj.data.attributes.get("RBLX_SlopeDegrees")
    aspect_attribute = obj.data.attributes.get("RBLX_AspectDegrees")
    synthetic_slopes = [0.0] * len(obj.data.vertices)
    synthetic_slopes[16 * 33 + 16] = 72.0
    slope_attribute.data.foreach_set("value", synthetic_slopes)
    aspect_attribute.data.foreach_set("value", [90.0] * len(obj.data.vertices))
    settings.scree_fan_min_source_slope_degrees = 42.0
    settings.scree_fan_max_count = 1
    settings.scree_fan_length_studs = 256.0
    settings.scree_fan_width_studs = 192.0
    settings.scree_fan_coarse_grain_mm = 128.0
    settings.scree_fan_fine_grain_mm = 0.25
    result = bpy.ops.rblx_terrain.generate_scree_fans()
    assert "FINISHED" in result, result
    fan_collection = bpy.data.collections.get(obj.name + "_ScreeFans")
    assert fan_collection is not None and len(fan_collection.objects) == 1
    fan_object = fan_collection.objects[0]
    assert fan_object.get("rblxterrain_generated_scree_fan") is True
    for attribute_name in (
        "RBLX_GrainSizeMm", "RBLX_GrainClass",
        "RBLX_DepositThicknessStuds", "RBLX_FanDistanceRatio",
    ):
        attribute = fan_object.data.attributes.get(attribute_name)
        assert attribute is not None and len(attribute.data) == len(fan_object.data.vertices)
    grain_sizes = [item.value for item in fan_object.data.attributes["RBLX_GrainSizeMm"].data]
    assert max(grain_sizes) > min(grain_sizes)
    settings.cryosphere_enabled = False
    bpy.data.collections.remove(fan_collection, do_unlink=True)
    del obj["rblxterrain_scree_fan_collection"]
    del obj["rblxterrain_scree_fan_count"]

    # Import a tiny reference DEM, blend it before procedural shaping, and
    # confirm its content and placement participate in deterministic generation.
    reference_mountain_index = next(
        index for index, layer in enumerate(settings.layers)
        if layer.kind == "CONTINENTAL_MOUNTAINS"
    )
    with tempfile.TemporaryDirectory() as reference_directory:
        reference_path = Path(reference_directory) / "reference.asc"
        reference_path.write_text(
            "ncols 3\n"
            "nrows 3\n"
            "xllcorner 0\n"
            "yllcorner 0\n"
            "cellsize 64\n"
            "NODATA_value -9999\n"
            "0 50 100\n"
            "25 50 75\n"
            "0 50 100\n",
            encoding="utf-8",
        )
        result = bpy.ops.rblx_terrain.import_reference_dem(
            filepath=str(reference_path),
            horizontal_units_to_studs=1.0,
            vertical_units_to_studs=1.0,
            center_x=128.0,
            center_z=-256.0,
        )
        assert "FINISHED" in result, result
    reference_image = settings.reference_image
    assert reference_image is not None
    assert reference_image.get("rblxterrain_reference_format") == "ESRI ASCII Grid"
    assert reference_image.get("rblxterrain_reference_width_studs") == 128.0
    assert reference_image.get("rblxterrain_reference_depth_studs") == 128.0
    assert reference_image.get("rblxterrain_reference_sha256")
    assert len(reference_image.pixels) == 3 * 3 * 4
    settings.reference_blend_strength = 1.0
    settings.reference_height_scale = 1.0
    settings.reference_elevation_offset_studs = 0.0
    settings.layers[reference_mountain_index].enabled = False
    settings.scree_enabled = False
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get(settings.output_name)
    center_index = 16 * 33 + 16
    world_base = obj.data.attributes.get("RBLX_WorldBaseElevation")
    reference_center_elevation = world_base.data[center_index].value
    # The source grid spans 0..100 and its midpoint sample is 50; the
    # reference importer preserves physical altitude relative to sea level.
    assert abs(reference_center_elevation - 50.0) < 1e-2, reference_center_elevation
    reference_signature = obj.get("rblxterrain_field_signature")
    assert reference_signature
    settings.reference_image = None
    settings.reference_blend_strength = 0.0
    settings.scree_enabled = False
    settings.layers[reference_mountain_index].enabled = True
    bpy.data.images.remove(reference_image, do_unlink=True)
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get(settings.output_name)
    assert obj.get("rblxterrain_field_signature") != reference_signature

    # The RAM preflight and decimated preview are additive authoring tools.
    result = bpy.ops.rblx_terrain.estimate_generation()
    assert "FINISHED" in result, result
    original_source_mesh = obj.data
    source_nx = int(obj.get("rblxterrain_resolution", settings.resolution))
    source_nz = int(obj.get("rblxterrain_resolution_z", source_nx))
    source_center_index = (source_nz // 2) * source_nx + source_nx // 2
    original_source_center = tuple(obj.data.vertices[source_center_index].co)
    analysis_settings = scene.rblx_terrain_analysis
    analysis_settings.world_preview_samples = 96
    analysis_settings.world_preview_tile_boundaries = True
    analysis_settings.world_preview_contours = True
    analysis_settings.contour_interval = 10.0
    for visualization in ("MATERIAL", "BIOME", "ELEVATION", "SLOPE", "HYDROLOGY", "GEOLOGY"):
        analysis_settings.world_preview_visualization = visualization
        result = bpy.ops.rblx_terrain.create_lightweight_preview()
        assert "FINISHED" in result, (visualization, result)
        preview = bpy.data.objects.get("RBLX_LargeWorldPreview")
        assert preview is not None and preview.type == "MESH"
        assert preview["source_object"] == settings.output_name
        assert preview["visualization"] == visualization
        assert len(preview.data.vertices) <= len(original_source_mesh.vertices)
        assert bpy.data.objects.get("RBLX_Preview_SelectedTiles") is not None
        assert preview["contour_segments"] >= 0
        assert obj.data is original_source_mesh
        assert tuple(obj.data.vertices[source_center_index].co) == original_source_center
    result = bpy.ops.rblx_terrain.clear_lightweight_preview()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_LargeWorldPreview") is None
    analysis_settings.world_preview_visualization = "MATERIAL"
    analysis_settings.world_preview_contours = False

    # An over-budget preflight refuses generation without replacing the current mesh.

    settings.resolution = 1025
    settings.resolution_mode = "MANUAL"
    settings.generation_memory_limit_mb = 256
    try:
        result = bpy.ops.rblx_terrain.generate()
    except RuntimeError as exc:
        # Blender raises RuntimeError for an operator that reports ERROR and
        # returns CANCELLED in background mode.
        assert "Calibrated peak estimate" in str(exc), str(exc)
    else:
        assert "CANCELLED" in result, result
    assert bpy.data.objects[settings.output_name].data is original_source_mesh
    settings.resolution = 33
    settings.generation_memory_limit_mb = 4096

    # The procedural stack is real generation input and remains separate from
    # the manual sculpt-delta capture below.
    assert len(settings.layers) == 8
    assert settings.layers[0].kind == "BASE_LANDMASS"
    assert settings.layers[0].enabled
    original_layer_surface = [vertex.co.z for vertex in obj.data.vertices]
    original_layer_hash = obj.get("rblxterrain_layer_stack_sha256")
    original_field_signature = obj.get("rblxterrain_field_signature")
    assert original_layer_hash and original_field_signature
    mountain_index = next(
        index for index, layer in enumerate(settings.layers)
        if layer.kind == "CONTINENTAL_MOUNTAINS"
    )
    settings.layers[mountain_index].enabled = False
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get(settings.output_name)
    without_mountains = [vertex.co.z for vertex in obj.data.vertices]
    assert obj.get("rblxterrain_layer_stack_sha256") != original_layer_hash
    assert obj.get("rblxterrain_field_signature") != original_field_signature
    assert any(
        abs(a - b) > 1e-4
        for a, b in zip(original_layer_surface, without_mountains)
    )
    settings.layers[mountain_index].enabled = True
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get(settings.output_name)
    restored_layer_surface = [vertex.co.z for vertex in obj.data.vertices]
    assert obj.get("rblxterrain_layer_stack_sha256") == original_layer_hash
    assert obj.get("rblxterrain_field_signature") == original_field_signature
    assert all(
        abs(a - b) < 1e-4
        for a, b in zip(original_layer_surface, restored_layer_surface)
    )

    # Duplicate, reorder and remove are persistent collection operations.
    settings.layer_active_index = mountain_index
    original_layer_id = settings.layers[mountain_index].layer_id
    original_count = len(settings.layers)
    result = bpy.ops.rblx_terrain.duplicate_terrain_layer()
    assert "FINISHED" in result, result
    duplicate_index = settings.layer_active_index
    assert len(settings.layers) == original_count + 1
    assert settings.layers[duplicate_index].layer_id != original_layer_id
    result = bpy.ops.rblx_terrain.remove_terrain_layer()
    assert "FINISHED" in result, result
    assert len(settings.layers) == original_count

    thermal_index = next(
        index for index, layer in enumerate(settings.layers)
        if layer.kind == "THERMAL_EROSION"
    )
    settings.layer_active_index = thermal_index
    original_order = [layer.layer_id for layer in settings.layers]
    result = bpy.ops.rblx_terrain.move_terrain_layer(direction="UP")
    assert "FINISHED" in result, result
    assert [layer.layer_id for layer in settings.layers] != original_order
    result = bpy.ops.rblx_terrain.move_terrain_layer(direction="DOWN")
    assert "FINISHED" in result, result
    assert [layer.layer_id for layer in settings.layers] == original_order

    # A named snapshot stores the stack and scene-generation controls in the
    # Blender file; restoring it puts the procedural stack back exactly.
    settings.layer_version_name = "baseline-smoke-test"
    saved_landmass = settings.landmass
    result = bpy.ops.rblx_terrain.save_layer_version()
    assert "FINISHED" in result, result
    settings.landmass = min(1.0, saved_landmass + 0.1)
    settings.layers[mountain_index].enabled = False
    result = bpy.ops.rblx_terrain.restore_layer_version()
    assert "FINISHED" in result, result
    assert abs(settings.landmass - saved_landmass) < 1e-6
    assert settings.layers[mountain_index].enabled
    assert settings.layer_active_index == thermal_index
    version_text = bpy.data.texts.get("RBLX_TerrainLayerVersion_baseline-smoke-test")
    assert version_text is not None
    version_snapshot = json.loads(version_text.as_string())
    assert version_snapshot["schema_version"] == 1
    assert version_snapshot["layers"][0]["layer_id"] == settings.layers[0].layer_id
    assert version_snapshot["active_index"] == thermal_index
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get(settings.output_name)
    paint = obj.data.attributes.get("RBLX_MaterialPaint")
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
    assert obj.data.attributes.get("RBLX_WorldBaseElevation") is not None

    # World Designer: editable polygon regions layer over the immutable world
    # base, carry regional climate/biome settings, and update locally.
    scene.cursor.location = (128.0, -256.0, 0.0)
    result = bpy.ops.rblx_terrain.add_world_region(
        shape="POLYGON", width_studs=48.0, depth_studs=48.0
    )
    assert "FINISHED" in result, result
    region = bpy.context.view_layer.objects.active
    assert region.type == "CURVE"
    assert region.rblx_world_region.is_region
    region_collection = bpy.data.collections.get("RBLX World Regions")
    assert region_collection is not None and region in region_collection.objects[:]
    listed_regions = list(world_designer_module.iter_world_region_objects(scene))
    assert region in listed_regions
    assert all(item.type == "CURVE" and item.rblx_world_region.is_region for item in listed_regions)
    collected_names = {
        item["name"] for item in world_designer_module.collect_world_region_specs(scene)
    }
    assert region.name in collected_names
    assert "feature_type" in region.rblx_world_region.bl_rna.properties
    assert "lake_depth_studs" in region.rblx_world_region.bl_rna.properties
    assert "lake_outlet_mode" in region.rblx_world_region.bl_rna.properties
    region_properties = ui_module._matching_region_properties(
        region.rblx_world_region, "lake depth"
    )
    assert "lake_depth_studs" in region_properties
    assert "lake_outlet_mode" in ui_module._matching_region_properties(
        region.rblx_world_region, "outlet placement"
    )
    region.rblx_world_region.region_profile = "SNOWY_MOUNTAINS"
    region.rblx_world_region.climate_profile = "ALPINE"
    region.rblx_world_region.biome = "ALPINE"
    region.rblx_world_region.elevation_offset_studs = 12.0
    region.rblx_world_region.noise_amplitude_studs = 0.0
    region.rblx_world_region.transition_distance_studs = 8.0
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get("RBLX_Terrain")
    base_attr = obj.data.attributes.get("RBLX_BaseElevation")
    world_base_attr = obj.data.attributes.get("RBLX_WorldBaseElevation")
    region_center = 16 * 33 + 16
    initial_world_base = world_base_attr.data[region_center].value
    self_region_base = base_attr.data[region_center].value
    assert abs((self_region_base - initial_world_base) - 12.0) < 1e-3
    region_override = obj.data.attributes.get("RBLX_BiomeOverride")
    assert region_override.data[region_center].value == 6

    # Regeneration must not accumulate the same region offset twice.
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get("RBLX_Terrain")
    base_attr = obj.data.attributes.get("RBLX_BaseElevation")
    world_base_attr = obj.data.attributes.get("RBLX_WorldBaseElevation")
    self_region_base = base_attr.data[region_center].value
    assert abs((self_region_base - world_base_attr.data[region_center].value) - 12.0) < 1e-3

    # Local region updates preserve a hand-sculpted offset and only replace
    # the regional layer above the stored base.
    obj.data.vertices[region_center].co.z += 2.0
    region.rblx_world_region.elevation_offset_studs = 20.0
    bpy.ops.object.select_all(action="DESELECT")
    region.select_set(True)
    bpy.context.view_layer.objects.active = region
    result = bpy.ops.rblx_terrain.update_world_region()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get("RBLX_Terrain")
    base_attr = obj.data.attributes.get("RBLX_BaseElevation")
    world_base_attr = obj.data.attributes.get("RBLX_WorldBaseElevation")
    self_region_base = base_attr.data[region_center].value
    assert abs((self_region_base - world_base_attr.data[region_center].value) - 20.0) < 1e-3
    assert abs((obj.data.vertices[region_center].co.z - self_region_base) - 2.0) < 1e-3

    # The explicit fast path bypasses the global layer stack and keeps
    # elevations outside the changed region window untouched.
    outside_index = 0
    outside_elevation = float(obj.data.vertices[outside_index].co.z)
    outside_biome = float(obj.data.attributes.get("RBLX_BiomeId").data[outside_index].value)
    outside_temperature = float(obj.data.attributes.get("RBLX_Temperature").data[outside_index].value)
    outside_material_id = float(obj.data.attributes.get("RBLX_SurfacePrimaryMaterialId").data[outside_index].value)
    region_mesh = obj.data
    region.rblx_world_region.erosion_strength = 0.5
    region.rblx_world_region.snow_coverage_bias = 0.25
    bpy.ops.object.select_all(action="DESELECT")
    region.select_set(True)
    bpy.context.view_layer.objects.active = region
    result = bpy.ops.rblx_terrain.update_world_region_local()
    assert "FINISHED" in result, result
    assert obj.data is region_mesh
    assert abs(float(obj.data.vertices[outside_index].co.z) - outside_elevation) < 1e-6
    assert abs(float(obj.data.attributes.get("RBLX_BiomeId").data[outside_index].value) - outside_biome) < 1e-7
    assert abs(float(obj.data.attributes.get("RBLX_Temperature").data[outside_index].value) - outside_temperature) < 1e-7
    assert abs(float(obj.data.attributes.get("RBLX_SurfacePrimaryMaterialId").data[outside_index].value) - outside_material_id) < 1e-7

    bpy.ops.object.select_all(action="DESELECT")
    region.select_set(True)
    bpy.context.view_layer.objects.active = region
    result = bpy.ops.rblx_terrain.delete_world_region()
    assert "FINISHED" in result, result
    obj = bpy.data.objects.get("RBLX_Terrain")
    base_attr = obj.data.attributes.get("RBLX_BaseElevation")
    world_base_attr = obj.data.attributes.get("RBLX_WorldBaseElevation")
    assert abs(base_attr.data[region_center].value - world_base_attr.data[region_center].value) < 1e-3
    assert abs((obj.data.vertices[region_center].co.z - base_attr.data[region_center].value) - 2.0) < 1e-3

    # Bezier boundaries are also sampled as editable region geometry.
    result = bpy.ops.rblx_terrain.add_world_region(
        shape="BEZIER", width_studs=32.0, depth_studs=32.0
    )
    assert "FINISHED" in result, result
    bezier_region = bpy.context.view_layer.objects.active
    world_designer_module = importlib.import_module("rblx_terrain_studio.world_designer")
    assert len(world_designer_module._curve_world_polygon(bezier_region)) >= 24
    result = bpy.ops.rblx_terrain.select_world_region(object_name=bezier_region.name)
    assert "FINISHED" in result
    assert bpy.context.view_layer.objects.active == bezier_region
    bpy.data.objects.remove(bezier_region, do_unlink=True)

    # Lake regions carve a basin, create a separate Blender water surface,
    # and remove that water surface when the region is deleted.
    result = bpy.ops.rblx_terrain.add_world_region(
        shape="POLYGON", width_studs=32.0, depth_studs=32.0
    )
    assert "FINISHED" in result, result
    lake_region = bpy.context.view_layer.objects.active
    lake_region_name = lake_region.name
    lake_region.rblx_world_region.feature_type = "LAKE"
    lake_region.rblx_world_region.lake_level_offset_studs = 20.0
    lake_region.rblx_world_region.lake_depth_studs = 30.0
    lake_region.rblx_world_region.lake_outlet_mode = "CURSOR"
    lake_region.rblx_world_region.lake_shoreline_inset_studs = 2.0
    lake_region.rblx_world_region.lake_island_count = 1
    lake_region.rblx_world_region.lake_island_radius_studs = 3.0
    lake_region.rblx_world_region.lake_island_height_studs = 5.0
    lake_region.rblx_world_region.flatten_strength = 1.0
    lake_region.rblx_world_region.noise_amplitude_studs = 0.0
    lake_region.rblx_world_region.transition_distance_studs = 8.0
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    water_surface = bpy.data.objects.get("RBLX_WaterSurface_" + lake_region_name)
    assert water_surface is not None and water_surface.type == "MESH"
    assert len(water_surface.data.polygons) >= 2
    assert abs(float(water_surface.data.vertices[0].co.z) - 20.0) < 1e-5
    assert len(water_surface.data.vertices) >= 8
    assert len(water_surface.data.polygons) == 3 * (len(water_surface.data.vertices) // 2) - 4
    lake_islands = bpy.data.objects.get("RBLX_LakeIslands_" + lake_region_name)
    assert lake_islands is not None and len(lake_islands.data.polygons) > 0
    water_collection = scene.collection.children.get("RBLX World Designer Water")
    assert water_collection is not None
    managed_water_names = {item.name for item in water_collection.all_objects}
    assert water_surface.name in managed_water_names
    assert lake_islands.name in managed_water_names
    lake_edge_counts = {}
    for polygon_face in water_surface.data.polygons:
        vertices = list(polygon_face.vertices)
        for first, second in zip(vertices, vertices[1:] + vertices[:1]):
            edge = tuple(sorted((first, second)))
            lake_edge_counts[edge] = lake_edge_counts.get(edge, 0) + 1
    assert lake_edge_counts and all(count == 2 for count in lake_edge_counts.values())

    # The Lake Basin layer controls both the basin elevation contribution and
    # the companion Blender lake water/island surfaces.
    lake_layer = next(
        layer for layer in settings.layers if layer.kind == "LAKE_BASIN"
    )
    lake_layer.mask_mode = "EXCLUDE"
    lake_layer.mask_regions = lake_region_name
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_WaterSurface_" + lake_region_name) is None
    assert bpy.data.objects.get("RBLX_LakeIslands_" + lake_region_name) is None
    lake_layer.mask_mode = "NONE"
    lake_layer.mask_regions = ""
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_WaterSurface_" + lake_region_name) is not None
    lake_layer.enabled = False
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_WaterSurface_" + lake_region_name) is None
    assert bpy.data.objects.get("RBLX_LakeIslands_" + lake_region_name) is None
    lake_layer.enabled = True
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    water_surface = bpy.data.objects.get("RBLX_WaterSurface_" + lake_region_name)
    assert water_surface is not None

    obj = bpy.data.objects.get("RBLX_Terrain")
    lake_probe = 16 * 33 + 16
    assert obj.data.attributes.get("RBLX_BiomeOverride").data[lake_probe].value == 9

    bpy.ops.object.select_all(action="DESELECT")
    lake_region.select_set(True)
    bpy.context.view_layer.objects.active = lake_region
    result = bpy.ops.rblx_terrain.delete_world_region()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_WaterSurface_" + lake_region_name) is None
    assert bpy.data.objects.get("RBLX_LakeIslands_" + lake_region_name) is None

    # Export capture must read the same edit field used by regeneration.
    operator_module = importlib.import_module("rblx_terrain_studio.operators")
    signature_array = np.arange(16, dtype=np.float32).reshape((2, 2, 4))
    signature = operator_module._stable_json_digest(signature_array)
    assert signature == operator_module._stable_json_digest(signature_array.copy())
    changed_signature_array = signature_array.copy()
    changed_signature_array[0, 0, 0] += 1.0
    assert signature != operator_module._stable_json_digest(changed_signature_array)
    material_names = np.asarray(
        [["Grass", "Rock"], ["Sand", "Mud"]], dtype=object
    )
    material_signature = operator_module._stable_json_digest(material_names)
    assert material_signature == operator_module._stable_json_digest(material_names.copy())
    changed_material_names = material_names.copy()
    changed_material_names[0, 0] = "Snow"
    assert material_signature != operator_module._stable_json_digest(changed_material_names)
    captured = operator_module._capture_sculpt_delta_grid(obj, 33, 33)
    assert abs(float(captured[0][0]) - 12.5) < 1e-4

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

    # Interactive analysis fields reuse the generated point attributes.
    analysis_settings = bpy.context.scene.rblx_terrain_analysis
    result = bpy.ops.rblx_terrain.update_analysis_statistics()
    assert "FINISHED" in result, result
    assert "Average slope:" in analysis_settings.statistics_text
    assert "Estimated raster payload:" in analysis_settings.statistics_text
    for mode, expected_name in (
        ("ELEVATION", "RBLX_Elevation_Analysis"),
        ("SLOPE", "RBLX_Slope_Analysis"),
        ("BIOME", "RBLX_Biome_Analysis"),
        ("MATERIAL", "RBLX_Material_Analysis"),
    ):
        analysis_settings.visualization = mode
        result = bpy.ops.rblx_terrain.create_analysis_overlay()
        assert "FINISHED" in result, (mode, result)
        assert bpy.data.objects.get(expected_name) is not None

    analysis_settings.contour_interval = 10.0
    result = bpy.ops.rblx_terrain.create_contour_overlay()
    assert "FINISHED" in result, result
    contour_object = bpy.data.objects.get("RBLX_TerrainContours")
    assert contour_object is not None
    assert contour_object.get("rblxterrain_contour_segments", 0) > 0

    result = bpy.ops.rblx_terrain.create_scale_dummy()
    assert "FINISHED" in result, result
    dummy = bpy.data.objects.get("RBLX_CharacterScaleDummy")
    assert dummy is not None and abs(dummy.dimensions.z - 4.82) < 0.1

    # Flattened pads are stored as a delta against RBLX_BaseElevation.
    source = bpy.data.objects.get("RBLX_Terrain")
    base_before = source.data.attributes.get("RBLX_BaseElevation").data[0].value
    pad_probe_index = (16 - 4) * 33 + (16 - 4)
    context_scene = bpy.context.scene
    context_scene.cursor.location = (128.0, -256.0, 0.0)
    result = bpy.ops.rblx_terrain.flatten_building_pad()
    assert "FINISHED" in result, result
    assert source.get("rblxterrain_building_pad_count") == 1
    # Compare against the post-pad surface, not the pre-edit terrain.
    pad_height_before_regen = source.data.vertices[pad_probe_index].co.z
    base_after = source.data.attributes.get("RBLX_BaseElevation").data[0].value
    assert abs(base_after - base_before) < 1e-5
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    source = bpy.data.objects.get("RBLX_Terrain")
    assert abs(source.data.vertices[pad_probe_index].co.z - pad_height_before_regen) < 1e-4

    # A hand-drawn poly curve can be styled and conformed to the terrain.
    curve_data = bpy.data.curves.new("RBLX_SmokeRoad_Curve", "CURVE")
    curve_data.dimensions = "3D"
    spline = curve_data.splines.new("POLY")
    spline.points.add(1)
    spline.points[0].co = (-40.0, 0.0, 0.0, 1.0)
    spline.points[1].co = (40.0, 0.0, 0.0, 1.0)
    curve_obj = bpy.data.objects.new("RBLX_SmokeRoad", curve_data)
    bpy.context.collection.objects.link(curve_obj)
    curve_obj.location = (128.0, -256.0, 0.0)
    bpy.ops.object.select_all(action="DESELECT")
    curve_obj.select_set(True)
    bpy.context.view_layer.objects.active = curve_obj
    result = bpy.ops.rblx_terrain.style_curve()
    assert "FINISHED" in result, result
    result = bpy.ops.rblx_terrain.conform_curve()
    assert "FINISHED" in result, result
    assert curve_obj.get("rblxterrain_conformed_to") == "RBLX_Terrain"
    assert curve_data.bevel_depth == 6.0

    # The selected route is sampled into a vertical profile and separate
    # exported-strata depth guides without changing the source terrain.
    analysis_settings.cross_section_spacing = 8.0
    result = bpy.ops.rblx_terrain.create_terrain_cross_section()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_TerrainCrossSection") is not None
    assert bpy.data.objects.get("RBLX_CrossSection_TOPSOIL_BASE") is not None
    assert bpy.data.objects.get("RBLX_CrossSection_FRACTURED_ROCK_BASE") is not None

    # Build a second adjacent terrain mesh and exercise edits across their shared edge.
    settings.output_name = "RBLX_Terrain_East"
    settings.origin_x = 256.0
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    east = bpy.data.objects.get("RBLX_Terrain_East")
    assert east is not None and east.type == "MESH"
    settings.output_name = "RBLX_Terrain"
    settings.origin_x = 128.0

    bpy.ops.object.select_all(action="DESELECT")
    source = bpy.data.objects.get("RBLX_Terrain")
    source.select_set(True)
    east.select_set(True)
    bpy.context.view_layer.objects.active = source
    context_scene.cursor.location = (192.0, -256.0, 0.0)
    baseline_before_multi_edit = source.data.attributes.get("RBLX_BaseElevation").data[16 * 33 + 32].value
    settings.pad_width_studs = 32.0
    settings.pad_depth_studs = 32.0
    settings.pad_falloff_studs = 12.0
    result = bpy.ops.rblx_terrain.flatten_building_pad()
    assert "FINISHED" in result, result
    west_edge = source.data.vertices[16 * 33 + 32].co.z
    east_edge = east.data.vertices[16 * 33].co.z
    assert abs(west_edge - east_edge) < 1e-5
    baseline_after_pad = source.data.attributes.get("RBLX_BaseElevation").data[16 * 33 + 32].value
    assert abs(baseline_before_multi_edit - baseline_after_pad) < 1e-5

    # Large landforms remain editable and replace only their own stored
    # contribution across selected adjacent terrain tiles.
    source_probe = 16 * 33 + 32
    east_probe = 16 * 33
    source_before_landform = source.data.vertices[source_probe].co.z
    east_before_landform = east.data.vertices[east_probe].co.z
    assert ui_module._matches_query("mountain massif", "Mountain Massif")
    result = bpy.ops.rblx_terrain.add_landform_guide(kind="RIDGE")
    assert "FINISHED" in result, result
    landform_guide = bpy.context.view_layer.objects.active
    assert landform_guide.type == "CURVE"
    assert landform_guide.get("rblxterrain_landform_guide") is True
    landform_guide.rblx_landform.width_studs = 72.0
    landform_guide.rblx_landform.height_studs = 24.0
    landform_guide.rblx_landform.shoulder_studs = 24.0
    landform_guide.rblx_landform.branch_spurs = 2
    source.select_set(True)
    east.select_set(True)
    landform_guide.select_set(True)
    bpy.context.view_layer.objects.active = landform_guide
    result = bpy.ops.rblx_terrain.update_landform_from_guide()
    assert "FINISHED" in result, result
    landform_attribute = "RBLX_LF_" + landform_guide["rblxterrain_landform_guide_id"]
    source_layer = source.data.attributes.get(landform_attribute)
    east_layer = east.data.attributes.get(landform_attribute)
    assert source_layer is not None and east_layer is not None
    source_after_landform = source.data.vertices[source_probe].co.z
    east_after_landform = east.data.vertices[east_probe].co.z
    assert abs(source_after_landform - east_after_landform) < 1e-5
    assert abs(source_after_landform - source_before_landform) > 0.5

    # Authored face-corner UV seams survive chunking and regeneration.
    source_uv = source.data.uv_layers.new(name="SmokeAuthoredUV")
    for polygon in source.data.polygons:
        for loop_index in polygon.loop_indices:
            vertex_index = source.data.loops[loop_index].vertex_index
            row, column = divmod(vertex_index, 33)
            source_uv.data[loop_index].uv = (
                column / 32.0, 1.0 - row / 32.0
            )
    seam_polygon = source.data.polygons[5]
    seam_loop = seam_polygon.loop_indices[0]
    source_uv.data[seam_loop].uv = (0.875, 0.125)
    original_uv_grid, original_uv_name = operator_module._capture_grid_uv_face_data(
        source, 33, 33
    )
    assert original_uv_name == "SmokeAuthoredUV"
    assert original_uv_grid["faces"][5][0] == (0.875, 0.125)

    # Guide-owned layers and authored UV seams survive chunk creation and regeneration.
    bpy.ops.object.select_all(action="DESELECT")
    source.select_set(True)
    bpy.context.view_layer.objects.active = source
    result = bpy.ops.rblx_terrain.chunk_mesh()
    assert "FINISHED" in result, result
    chunk_collection = bpy.data.collections.get(source.name + "_RobloxChunks")
    assert chunk_collection is not None and len(chunk_collection.objects) > 0
    assert all(
        chunk.data.attributes.get(landform_attribute) is not None
        for chunk in chunk_collection.objects
        if chunk.type == "MESH"
    )
    chunk_uv_grid, chunk_uv_name = operator_module._capture_grid_uv_face_data(
        source, 33, 33
    )
    assert chunk_uv_name == original_uv_name
    assert chunk_uv_grid["faces"] == original_uv_grid["faces"]
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    assert source.data.attributes.get(landform_attribute) is not None
    restored_uv_grid, restored_uv_name = operator_module._capture_grid_uv_face_data(
        source, 33, 33
    )
    assert restored_uv_name == original_uv_name
    assert restored_uv_grid["faces"] == original_uv_grid["faces"]
    assert abs(source.data.vertices[source_probe].co.z - source_after_landform) < 1e-5
    source.select_set(True)
    east.select_set(True)
    landform_guide.select_set(True)
    bpy.context.view_layer.objects.active = landform_guide
    result = bpy.ops.rblx_terrain.update_landform_from_guide()
    assert "FINISHED" in result, result
    assert abs(source.data.vertices[source_probe].co.z - source_after_landform) < 1e-5
    result = bpy.ops.rblx_terrain.update_landform_from_guide()
    assert "FINISHED" in result, result
    assert abs(source.data.vertices[source_probe].co.z - source_after_landform) < 1e-5
    landform_guide.rblx_landform.height_studs += 12.0
    result = bpy.ops.rblx_terrain.update_landform_from_guide()
    assert "FINISHED" in result, result
    source_updated_landform = source.data.vertices[source_probe].co.z
    assert source_updated_landform > source_after_landform + 0.5
    assert abs(source_updated_landform - east.data.vertices[east_probe].co.z) < 1e-5
    landform_guide_name = landform_guide.name
    result = bpy.ops.rblx_terrain.remove_landform_guide()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get(landform_guide_name) is None
    assert source.data.attributes.get(landform_attribute) is None
    assert east.data.attributes.get(landform_attribute) is None
    assert abs(source.data.vertices[source_probe].co.z - source_before_landform) < 1e-4
    assert abs(east.data.vertices[east_probe].co.z - east_before_landform) < 1e-4
    bpy.ops.object.select_all(action="DESELECT")
    source.select_set(True)
    east.select_set(True)
    bpy.context.view_layer.objects.active = source

    # Use a deliberately low-relief, world-consistent profile for road/river
    # authoring so the straight cross-tile smoke route satisfies the default
    # 12% longitudinal grade constraint.
    settings.landmass = 1.0
    settings.continent_scale = 0.1
    settings.continent_power = 0.2
    settings.warp_strength = 0.0
    settings.macro_amplitude = 0.0
    settings.hills_amplitude = 0.0
    settings.detail_amplitude = 0.0
    settings.mountain_amplitude = 0.0
    settings.erosion_iterations = 0
    settings.thermal_iterations = 0
    settings.river_strength = 0.0
    settings.output_name = "RBLX_Terrain"
    settings.origin_x = 128.0
    bpy.ops.object.select_all(action="DESELECT")
    source.select_set(True)
    bpy.context.view_layer.objects.active = source
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    source = bpy.data.objects.get("RBLX_Terrain")
    settings.output_name = "RBLX_Terrain_East"
    settings.origin_x = 256.0
    bpy.ops.object.select_all(action="DESELECT")
    east.select_set(True)
    bpy.context.view_layer.objects.active = east
    result = bpy.ops.rblx_terrain.generate()
    assert "FINISHED" in result, result
    east = bpy.data.objects.get("RBLX_Terrain_East")
    settings.output_name = "RBLX_Terrain"
    settings.origin_x = 128.0
    bpy.ops.object.select_all(action="DESELECT")
    source.select_set(True)
    east.select_set(True)
    bpy.context.view_layer.objects.active = source

    # Apply an actual road and river channel from a shared world-space Poly path.
    cross_data = bpy.data.curves.new("RBLX_CrossTilePath_Curve", "CURVE")
    cross_data.dimensions = "3D"
    cross_spline = cross_data.splines.new("POLY")
    cross_spline.points.add(1)
    cross_spline.points[0].co = (-64.0, 0.0, 0.0, 1.0)
    cross_spline.points[1].co = (64.0, 0.0, 0.0, 1.0)
    cross_curve = bpy.data.objects.new("RBLX_CrossTilePath", cross_data)
    bpy.context.collection.objects.link(cross_curve)
    cross_curve.location = (192.0, -256.0, 0.0)
    bpy.ops.object.select_all(action="DESELECT")
    source.select_set(True)
    east.select_set(True)
    cross_curve.select_set(True)
    bpy.context.view_layer.objects.active = cross_curve
    settings.curve_kind = "ROAD"
    settings.curve_width_studs = 16.0
    result = bpy.ops.rblx_terrain.style_curve()
    assert "FINISHED" in result, result
    result = bpy.ops.rblx_terrain.conform_curve()
    assert "FINISHED" in result, result
    assert cross_curve.get("rblxterrain_conformed_tile_count") == 2
    result = bpy.ops.rblx_terrain.apply_path_shaping()
    assert "FINISHED" in result, result
    west_edge = source.data.vertices[16 * 33 + 32].co.z
    east_edge = east.data.vertices[16 * 33].co.z
    assert abs(west_edge - east_edge) < 1e-5

    settings.curve_kind = "RIVER"
    settings.river_depth_studs = 6.0
    result = bpy.ops.rblx_terrain.style_curve()
    assert "FINISHED" in result, result
    result = bpy.ops.rblx_terrain.apply_path_shaping()
    assert "FINISHED" in result, result
    assert cross_curve.get("rblxterrain_river_reach_count", 0) >= 2
    water_in = cross_curve.get("rblxterrain_river_water_in_m3", 0.0)
    water_out = cross_curve.get("rblxterrain_river_water_out_m3", 0.0)
    water_stored = cross_curve.get("rblxterrain_river_water_stored_m3", 0.0)
    assert abs(water_in - water_out - water_stored) < 1e-4
    sediment_balance = (
        cross_curve.get("rblxterrain_river_sediment_eroded_m3", 0.0)
        - cross_curve.get("rblxterrain_river_sediment_deposited_m3", 0.0)
    )
    sediment_accounted = (
        cross_curve.get("rblxterrain_river_sediment_exported_m3", 0.0)
        + cross_curve.get("rblxterrain_river_sediment_stored_m3", 0.0)
    )
    assert abs(sediment_balance - sediment_accounted) < 1e-4

    settings.deform_mode = "RAISE"
    settings.deform_radius_studs = 24.0
    settings.deform_strength_studs = 2.0
    result = bpy.ops.rblx_terrain.deform_terrain_brush()
    assert "FINISHED" in result, result

    settings.erosion_iterations = 8
    settings.river_strength = 0.025
    settings.thermal_iterations = 1
    # Connected erosion permits changing the erosion controls, but verifies
    # that the base terrain, procedural stack and region state still match.
    active_field_signature = operator_module._terrain_generation_field_signature(
        settings, context_scene
    )
    assert active_field_signature == source.get("rblxterrain_field_signature")
    assert active_field_signature == east.get("rblxterrain_field_signature")
    result = bpy.ops.rblx_terrain.connected_erosion()
    assert "FINISHED" in result, result
    settings.erosion_iterations = 0
    settings.river_strength = 0.0
    settings.thermal_iterations = 0

    # Restore the original export target and its generation settings.
    settings.output_name = "RBLX_Terrain"
    settings.origin_x = 128.0
    bpy.ops.object.select_all(action="DESELECT")
    source.select_set(True)
    bpy.context.view_layer.objects.active = source

    # Connected hydrology: basin attributes, automatic stream hierarchy,
    # order-scaled valley carving, closed water meshes and Studio package export.
    settings.hydrology_channel_threshold_cells = 4.0
    settings.hydrology_minimum_stream_order = 1
    settings.hydrology_channel_width_studs = 8.0
    settings.hydrology_channel_depth_studs = 2.0
    settings.hydrology_valley_width_studs = 24.0
    settings.hydrology_valley_depth_studs = 2.0
    settings.hydrology_waterfall_drop_threshold_studs = 0.5
    settings.hydrology_create_water_geometry = True
    result = bpy.ops.rblx_terrain.analyze_watersheds()
    assert "FINISHED" in result, result
    assert source.data.attributes.get("RBLX_FlowAccumulation") is not None
    assert source.data.attributes.get("RBLX_MFDFlowAccumulation") is not None
    assert source.data.attributes.get("RBLX_StreamOrder") is not None
    assert source.data.attributes.get("RBLX_WatershedId") is not None
    analysis_settings.visualization = "FLOW"
    result = bpy.ops.rblx_terrain.create_analysis_overlay()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_Flow_Analysis") is not None
    analysis_settings.visualization = "WATERSHED"
    result = bpy.ops.rblx_terrain.create_analysis_overlay()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_Watershed_Analysis") is not None
    if source.get("rblxterrain_watershed_count", 0) > 1:
        assert bpy.data.objects.get("RBLX_WatershedBoundaryLines") is not None
    result = bpy.ops.rblx_terrain.generate_river_network()
    assert "FINISHED" in result, result
    guide_collection = bpy.data.collections.get("RBLX Hydrology Guides")
    water_collection = bpy.data.collections.get("RBLX Hydrology Water")
    assert guide_collection is not None and len(guide_collection.objects) > 0
    assert water_collection is not None and len(water_collection.objects) > 0
    analysis_settings.visualization = "WATER_DEPTH"
    result = bpy.ops.rblx_terrain.create_analysis_overlay()
    assert "FINISHED" in result, result
    assert bpy.data.objects.get("RBLX_Water_Depth_Analysis") is not None
    assert all(
        obj.get("rblxterrain_water_volume", False)
        for obj in water_collection.objects
        if obj.type == "MESH"
    )
    assert source.get("rblxterrain_river_network_revision", 0) >= 1
    with tempfile.TemporaryDirectory() as water_export_directory:
        result = bpy.ops.rblx_terrain.export_hydrology_package(
            directory=water_export_directory
        )
        assert "FINISHED" in result, result
        water_manifest_path = Path(water_export_directory) / "MeshPackage.json"
        assert water_manifest_path.is_file()
        with open(water_manifest_path, encoding="utf-8") as stream:
            water_package = json.load(stream)
        assert water_package["format"] == "RBLX Terrain Studio Mesh Chunk Package"
        assert water_package["format_version"] == 2
        assert water_package["lod"]["enabled"] is False
        assert water_package["collision"]["enabled"] is False
        assert water_package["chunk_count"] == len(water_package["chunks"])
        assert water_package["chunks"]
        for chunk in water_package["chunks"]:
            assert chunk["water"]["is_water"] is True
            mesh_file = Path(water_export_directory) / chunk["lods"]["0"]["file"]
            assert mesh_file.is_file()
            assert mesh_file.stat().st_size < 2_000_000
    result = bpy.ops.rblx_terrain.shape_coastal_systems()
    assert "FINISHED" in result, result
    assert source.get("rblxterrain_coastal_shaping_revision", 0) >= 1

    # Capture edits after chunking; adjacent chunk borders are merged by global sample index.
    source = bpy.data.objects.get("RBLX_Terrain")
    sculpt_probe = 16 * 33 + 16
    source.data.vertices[sculpt_probe].co.z += 7.25
    expected_delta = (
        source.data.vertices[sculpt_probe].co.z -
        source.data.attributes.get("RBLX_BaseElevation").data[sculpt_probe].value
    )
    bpy.ops.object.select_all(action="DESELECT")
    source.select_set(True)
    bpy.context.view_layer.objects.active = source
    result = bpy.ops.rblx_terrain.chunk_mesh()
    assert "FINISHED" in result, result
    captured_chunks = operator_module._capture_sculpt_delta_grid(source, 33, 33)
    assert abs(float(captured_chunks[16][16]) - expected_delta) < 1e-4

    # Exercise the full Blender-to-Roblox package handoff with the edited chunks.
    with tempfile.TemporaryDirectory() as export_directory:
        result = bpy.ops.rblx_terrain.export_roblox_package(directory=export_directory)
        assert "FINISHED" in result, result
        with open(Path(export_directory) / "package.json", encoding="utf-8") as stream:
            package = json.load(stream)
        assert package["sculpted_elevation_applied"] is True
        assert package["tile_count"] == 1
        tile = package["tiles"][0]
        assert (Path(export_directory) / tile["height_raw16"]).is_file()
        assert (Path(export_directory) / tile["colormap_raw24"]).is_file()
        assert (Path(export_directory) / tile["biome_raw8"]).is_file()
        assert (Path(export_directory) / tile["geology_json"]).is_file()
        with open(Path(export_directory) / tile["geology_json"], encoding="utf-8") as stream:
            geology = json.load(stream)
        assert geology["format_version"] == 1
        assert "GRASSLAND" in geology["strata_profiles"]
        assert "cave_segments" in geology and "overhangs" in geology

    print("RBLX Terrain Studio Blender smoke test passed:", bpy.app.version_string)
finally:
    addon.unregister()
    installed_addon.cleanup()
