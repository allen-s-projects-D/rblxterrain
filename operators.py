# SPDX-License-Identifier: MIT
"""Blender operators and scene settings."""
import math
import os

import bpy
from bpy.props import IntProperty, FloatProperty, EnumProperty, StringProperty, BoolProperty
from .rblxterrain import TerrainConfig, generate_heightfield, apply_hydraulic_erosion, apply_thermal_erosion, apply_river_carving
from .rblxterrain.export import write_heightmap_png, write_heightmap_metadata
from .rblxterrain.roblox_package import export_roblox_tiles, MAX_TILE_STUDS
from .rblxterrain.mesh_chunks import plan_grid_chunks, triangle_count, preflight_mesh_metrics
from .rblxterrain.mesh_export import grid_lod_indices, write_mesh_binary
from .rblxterrain.mesh_volume import build_collision_volume
from .rblxterrain.limits import (
    MAX_ENVIRONMENT_INSTANCES_PER_TILE, MAX_MESH_CHUNKS,
    MAX_COLLISION_PIECES_PER_CHUNK, normalize_environment_instance_limit,
)
from .rblxterrain.caves import build_geology_features, clip_cave_segments_to_rect
from .rblxterrain.mesh_chunks import MAX_MESH_TRIANGLES, MAX_MESH_SIDE_STUDS
from .blender_compat import create_point_float_attribute, copy_point_float_attribute, create_point_color_attribute, copy_point_attribute
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from .rblxterrain.overrides import apply_sculpt_delta, resample_color_grid
from .rblxterrain.materials import load_palette, classify_material_name, palette_color_linear, paint_color_grid_to_material_names
from .rblxterrain.biomes import (
    build_biome_fields, paint_colors_from_material_grid, BIOME_IDS, BIOME_PAINT_COLORS,
    biome_paint_color, biome_paint_grid_to_ids,
)

_PAINT_ITEM_CACHE = []


def _terrain_config_signature(cfg, sea_level_y):
    """Stable signature for every setting that changes the generated elevation field."""
    import hashlib
    import json
    from dataclasses import asdict
    payload = asdict(cfg)
    payload["sea_level_y_studs"] = float(sea_level_y)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _terrain_field_signature(cfg, sea_level_y):
    """Signature for generation parameters shared by adjacent authoring tiles."""
    import hashlib
    import json
    from dataclasses import asdict
    payload = asdict(cfg)
    # These vary by tile, mesh tessellation or erosion pass configuration.
    # Erosion controls may be changed when deliberately running a new connected pass.
    for key in (
        "width", "depth", "origin_x", "origin_y", "resolution", "sample_spacing",
        "erosion_iterations", "erosion_rain", "erosion_capacity",
        "erosion_deposition", "river_strength", "river_threshold",
        "thermal_iterations", "thermal_talus", "thermal_strength",
        "erosion_inertia", "erosion_evaporation", "erosion_min_slope",
    ):
        payload.pop(key, None)
    payload["sea_level_y_studs"] = float(sea_level_y)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _paint_material_enum_items(settings, context):
    global _PAINT_ITEM_CACHE
    try:
        palette_path = bpy.path.abspath(settings.palette_file) if settings.palette_file else None
        palette = load_palette(palette_path)
        ordered = sorted(
            [entry for entry in palette["materials"] if entry["name"] != "Air"],
            key=lambda entry: (entry["name"] != "Grass", entry["name"])
        )
        _PAINT_ITEM_CACHE = [
            (entry["name"], entry["name"], "Paint with Roblox terrain material: " + entry["name"])
            for entry in ordered
        ]
    except (OSError, ValueError, AttributeError):
        _PAINT_ITEM_CACHE = [
            ("Grass", "Grass", "Paint with Roblox Grass"),
            ("Rock", "Rock", "Paint with Roblox Rock"),
            ("Sand", "Sand", "Paint with Roblox Sand"),
            ("Snow", "Snow", "Paint with Roblox Snow"),
            ("Water", "Water", "Paint with Roblox Water")
        ]
    return _PAINT_ITEM_CACHE

class RBLXTerrainSettings(bpy.types.PropertyGroup):
    width: FloatProperty(name="World Width (studs)", default=8192, min=64, max=65536)
    depth: FloatProperty(name="World Depth (studs)", default=8192, min=64, max=65536)
    world_span: FloatProperty(name="World Envelope (studs)", default=8192, min=64, max=262144)
    origin_x: FloatProperty(name="Tile Origin X", default=0, min=-131072, max=131072)
    origin_y: FloatProperty(name="Tile Origin Y", default=0, min=-131072, max=131072)
    height: FloatProperty(name="Vertical Range (studs)", default=900, min=1, max=16384)
    ocean_depth: FloatProperty(name="Ocean Depth (fraction of range)", default=0.15, min=0.0, max=1.0)
    sea_level_y: FloatProperty(name="Sea Level Y (studs)", default=0, min=-16384, max=16384)
    tile_size_studs: IntProperty(name="Maximum Export Tile (studs)", default=8192, min=8, max=16384)
    palette_file: StringProperty(name="Material Palette JSON", subtype="FILE_PATH", default="")
    package_directory: StringProperty(name="Roblox Package Directory", subtype="DIR_PATH", default="//RBLX_Terrain_Package")
    pad_width_studs: FloatProperty(name="Building Pad Width", default=128, min=8, max=4096)
    pad_depth_studs: FloatProperty(name="Building Pad Depth", default=128, min=8, max=4096)
    pad_falloff_studs: FloatProperty(name="Pad Transition", default=24, min=0, max=1024)
    curve_kind: EnumProperty(name="Curve Type", items=[
        ("ROAD","Road","Road guide"),
        ("RIVER","River","River / water guide")], default="ROAD")
    curve_width_studs: FloatProperty(name="Curve Width", default=18, min=1, max=256)
    curve_surface_offset_studs: FloatProperty(name="Curve Surface Offset", default=0.25, min=-32, max=32)
    river_depth_studs: FloatProperty(name="River Channel Depth", default=6, min=0.25, max=128)
    road_shoulder_studs: FloatProperty(name="Road Shoulder", default=12, min=0, max=512)
    road_crown_studs: FloatProperty(name="Road Crown", default=0.5, min=-8, max=8)
    road_max_grade_percent: FloatProperty(name="Maximum Road Grade (%)", default=12.0, min=0.5, max=35.0)
    road_vertical_curve_length_studs: FloatProperty(name="Vertical Curve Length", default=64.0, min=0.0, max=2048.0)
    river_bank_studs: FloatProperty(name="River Bank Width", default=12, min=0, max=512)
    river_discharge_m3_s: FloatProperty(name="River Discharge (m³/s)", default=1.5, min=0.01, max=1000.0)
    river_manning_roughness: FloatProperty(name="Manning Roughness", default=0.035, min=0.005, max=0.2)
    river_time_step_seconds: FloatProperty(name="River Time Step (s)", default=1.0, min=0.01, max=60.0)
    river_simulation_steps: IntProperty(name="River Simulation Steps", default=128, min=1, max=4096)
    river_sediment_capacity: FloatProperty(name="Sediment Capacity", default=0.15, min=0.0, max=2.0)
    river_erosion_rate_m_per_hour: FloatProperty(name="Bed Erosion (m/hour)", default=2.0, min=0.0, max=100.0)
    river_deposition_rate_m_per_hour: FloatProperty(name="Sediment Deposition (m/hour)", default=2.0, min=0.0, max=100.0)
    deform_mode: EnumProperty(name="Brush Mode", items=[
        ("RAISE", "Raise", "Raise terrain"),
        ("LOWER", "Lower", "Lower terrain"),
        ("SMOOTH", "Smooth", "Smooth local elevation variation"),
        ("FLATTEN", "Flatten", "Blend terrain toward the height under the cursor")], default="RAISE")
    deform_radius_studs: FloatProperty(name="Brush Radius", default=64, min=4, max=4096)
    deform_strength_studs: FloatProperty(name="Brush Strength", default=12, min=0.01, max=512)
    deform_falloff: FloatProperty(name="Brush Falloff", default=0.25, min=0, max=0.95)
    deform_smooth_factor: FloatProperty(name="Smooth Amount", default=0.35, min=0, max=1)
    resolution: IntProperty(name="Grid Resolution", default=257, min=17, max=1025)
    seed: IntProperty(name="Random Seed", default=42, min=0, max=2147483647)
    landmass: FloatProperty(name="Land Coverage", default=0.48, min=0.05, max=1.0)
    continent_scale: FloatProperty(name="Continent Scale", default=1.25, min=0.1, max=8)
    continent_power: FloatProperty(name="Continent Shape", default=1.7, min=0.2, max=4)
    warp_strength: FloatProperty(name="Domain Warp", default=0.18, min=0, max=1.5)
    macro_amplitude: FloatProperty(name="Macro Relief", default=0.42, min=0, max=1.5)
    hills_amplitude: FloatProperty(name="Hill Relief", default=0.11, min=0, max=0.8)
    detail_amplitude: FloatProperty(name="Surface Detail", default=0.018, min=0, max=0.2)
    mountain_amplitude: FloatProperty(name="Mountain Height", default=0.68, min=0, max=2)
    mountain_scale: FloatProperty(name="Ridge Scale", default=2.8, min=0.2, max=12)
    mountain_ridge_width: FloatProperty(name="Ridge Sharpness", default=0.58, min=0.25, max=1.5)
    range_angle: FloatProperty(name="Range Direction", default=28, min=-180, max=180)
    range_frequency: FloatProperty(name="Range Frequency", default=2.4, min=0.2, max=10)
    valley_strength: FloatProperty(name="Valley Definition", default=0.32, min=0, max=1)
    plateau_strength: FloatProperty(name="Plateau Blend", default=0, min=0, max=1)
    terrace_steps: IntProperty(name="Terrace Steps (0=off)", default=0, min=0, max=64)
    coastal_shelf: FloatProperty(name="Coastal Shelf", default=0.12, min=0.01, max=0.5)
    erosion_iterations: IntProperty(name="Hydraulic Droplets", default=0, min=0, max=200000)
    erosion_rain: FloatProperty(name="Erosion Rain", default=0.035, min=0.001, max=0.2)
    erosion_inertia: FloatProperty(name="Droplet Inertia", default=0.32, min=0.0, max=0.95)
    erosion_evaporation: FloatProperty(name="Water Evaporation", default=0.015, min=0.0, max=0.95)
    erosion_min_slope: FloatProperty(name="Minimum Droplet Slope", default=0.01, min=0.0001, max=0.25)
    erosion_capacity: FloatProperty(name="Sediment Capacity", default=3.0, min=0.1, max=10)
    erosion_deposition: FloatProperty(name="Deposition", default=0.3, min=0, max=1)
    biome_temperature_offset: FloatProperty(name="Temperature Bias", default=0.0, min=-0.5, max=0.5)
    biome_moisture_offset: FloatProperty(name="Moisture Bias", default=0.0, min=-0.5, max=0.5)
    topsoil_depth_studs: FloatProperty(name="Topsoil Depth (studs)", default=8.0, min=4.0, max=256.0)
    subsoil_depth_studs: FloatProperty(name="Subsoil Depth (studs)", default=32.0, min=4.0, max=512.0)
    cave_count: IntProperty(name="Cave Networks", default=2, min=0, max=8)
    cave_radius_studs: FloatProperty(name="Cave Radius (studs)", default=12.0, min=4.0, max=64.0)
    overhang_density: FloatProperty(name="Overhang Density", default=0.22, min=0.0, max=1.0)
    overhang_length_studs: FloatProperty(name="Overhang Length (studs)", default=48.0, min=8.0, max=128.0)
    environment_enabled: BoolProperty(name="Generate Environmental Instances", default=True)
    tree_density: FloatProperty(name="Tree Density", default=0.12, min=0.0, max=0.45)
    rock_density: FloatProperty(name="Rock Density", default=0.055, min=0.0, max=0.45)
    vegetation_density: FloatProperty(name="Ground Vegetation Density", default=0.012, min=0.0, max=0.25)
    tree_spacing_studs: FloatProperty(name="Tree Scatter Spacing", default=88.0, min=16.0, max=512.0)
    rock_spacing_studs: FloatProperty(name="Rock Scatter Spacing", default=64.0, min=16.0, max=512.0)
    vegetation_spacing_studs: FloatProperty(name="Vegetation Scatter Spacing", default=28.0, min=8.0, max=256.0)
    environment_min_scale: FloatProperty(name="Minimum Instance Scale", default=0.78, min=0.25, max=2.5)
    environment_max_scale: FloatProperty(name="Maximum Instance Scale", default=1.28, min=0.25, max=2.5)
    environment_max_instances_per_tile: IntProperty(name="Maximum Instances per Tile (0 = Studio maximum)", default=12000, min=0, max=MAX_ENVIRONMENT_INSTANCES_PER_TILE)
    environment_collision_enabled: BoolProperty(name="Avoid Environment Collisions", default=True)
    environment_collision_margin_studs: FloatProperty(name="Collision Clearance (studs)", default=1.0, min=0.0, max=8.0)
    environment_ecology_enabled: BoolProperty(name="Simulate Ecological Growth", default=True)
    environment_ecology_years: IntProperty(name="Ecological Age (years)", default=30, min=0, max=300)
    environment_lod_enabled: BoolProperty(name="Use Roblox Model LOD", default=True)
    mesh_lod_enabled: BoolProperty(name="Export custom three-tier LOD meshes (higher memory)", default=False)
    mesh_texture_asset_id: StringProperty(name="Texture Image Asset ID (blank = none)", default="")
    mesh_texture_tile_size_studs: FloatProperty(name="Texture Repeat Size (studs)", default=64.0, min=1.0, max=4096.0)
    mesh_collision_enabled: BoolProperty(name="Export watertight volumetric collision", default=True)
    mesh_collision_stride: IntProperty(name="Collision Grid Stride", default=4, min=2, max=8, step=2)
    mesh_collision_voxel_size: IntProperty(name="Collision Volume Voxel Size", default=16, min=8, max=32, step=4)
    mesh_collision_bottom_depth: FloatProperty(name="Collision Volume Bottom Depth", default=256.0, min=32.0, max=2048.0)
    mesh_lod_medium_distance: FloatProperty(name="LOD High → Medium Distance", default=600.0, min=100.0, max=5000.0)
    mesh_lod_low_distance: FloatProperty(name="LOD Medium → Low Distance", default=1600.0, min=200.0, max=10000.0)
    mesh_lod_hysteresis: FloatProperty(name="LOD Distance Hysteresis", default=100.0, min=10.0, max=500.0)
    mesh_collision_fidelity: EnumProperty(name="Collision Fidelity", items=[
        ("BOX", "Box", "Lowest-cost bounding box"),
        ("HULL", "Hull", "Convex hull collision"),
        ("DEFAULT", "Default", "Roblox default approximate collision"),
        ("PRECISE_CONVEX_DECOMPOSITION", "Precise Convex", "Highest-cost approximate collision")
    ], default="DEFAULT")
    mesh_render_fidelity: EnumProperty(name="Render Fidelity", items=[
        ("PERFORMANCE", "Performance", "Prefer lower render cost for large terrain chunks"),
        ("AUTOMATIC", "Automatic", "Use Roblox distance-based mesh render fidelity")
    ], default="AUTOMATIC")
    mesh_cast_shadows: BoolProperty(name="Terrain Meshes Cast Shadows", default=True)
    thermal_iterations: IntProperty(name="Thermal Passes", default=0, min=0, max=100)
    thermal_talus: FloatProperty(name="Talus Threshold", default=0.035, min=0, max=0.5)
    thermal_strength: FloatProperty(name="Thermal Strength", default=0.18, min=0, max=1)
    river_strength: FloatProperty(name="River Carving", default=0.025, min=0, max=0.2)
    river_threshold: FloatProperty(name="Drainage Accumulation Threshold", default=0.002, min=0.0001, max=0.1)
    edge_falloff: FloatProperty(name="Edge Falloff", default=0.10, min=0.01, max=0.8)
    region_profile: EnumProperty(name="Landform Profile", items=[
        ("CUSTOM","Custom","Use the climate and individual controls without a regional multiplier"),
        ("SNOWY_MOUNTAINS","Snowy Mountains","High alpine relief and connected mountain chains"),
        ("HIGHLANDS","Highlands","Rolling elevated terrain with broad shoulders"),
        ("RIVER_VALLEY","River Valley","Broad lowland basin with stronger drainage"),
        ("PLAINS","Plains","Low-relief grasslands and subdued mountain influence"),
        ("SWAMPLANDS","Swamplands","Very low relief with soft surface variation"),
        ("SOUTHERN_COAST","Southern Coast","Coastal shelves, cliffs and rolling coastal uplands"),
        ("VOLCANIC_RANGES","Volcanic Ranges","Strong rugged relief and pronounced ridgelines")], default="CUSTOM")
    biome: EnumProperty(name="Climate Profile", items=[
        ("TEMPERATE","Temperate","Balanced hills, forests and mountains"),
        ("ALPINE","Alpine","Sharper high relief and broad mountain systems"),
        ("ARID","Arid","Broad dry basins and subdued surface detail"),
        ("TROPICAL","Tropical","Rolling humid lowlands and rugged uplands"),
        ("VOLCANIC","Volcanic","High-contrast ridges and volcanic massifs")], default="TEMPERATE")
    paint_material: EnumProperty(name="Paint Material", items=_paint_material_enum_items)
    paint_biome: EnumProperty(name="Paint Biome", items=[
        ("GRASSLAND", "Grassland", "Paint temperate grassland"),
        ("TEMPERATE_FOREST", "Temperate Forest", "Paint temperate forest"),
        ("WETLAND", "Wetland", "Paint wetlands"),
        ("DESERT", "Desert", "Paint dry desert"),
        ("TROPICAL_FOREST", "Tropical Forest", "Paint tropical forest"),
        ("ALPINE", "Alpine", "Paint alpine terrain"),
        ("TUNDRA", "Tundra", "Paint tundra"),
        ("VOLCANIC", "Volcanic", "Paint volcanic terrain"),
        ("COASTAL", "Coastal", "Paint coastal terrain"),
    ], default="GRASSLAND")
    cave_path_radius_studs: FloatProperty(name="Authored Cave Radius", default=12.0, min=4.0, max=64.0)
    output_name: StringProperty(name="Object Name", default="RBLX_Terrain")
    smooth_shading: BoolProperty(name="Smooth Shading", default=True)

def _region_river_scale(s):
    return {"CUSTOM":1,"SNOWY_MOUNTAINS":0.8,"HIGHLANDS":0.9,"RIVER_VALLEY":1.8,
            "PLAINS":0.8,"SWAMPLANDS":1.4,"SOUTHERN_COAST":1.3,"VOLCANIC_RANGES":1.1}[s.region_profile]

def _config(s):
    climate = {"TEMPERATE":(1,1,1),"ALPINE":(1.22,1.15,1.0),"ARID":(0.62,0.8,0.65),
               "TROPICAL":(0.78,1.0,1.25),"VOLCANIC":(1.35,1.2,0.8)}[s.biome]
    region = {
        "CUSTOM":(1,1,1,1,1),
        "SNOWY_MOUNTAINS":(1.05,0.9,1.0,1.55,0.8),
        "HIGHLANDS":(0.9,1.35,0.95,0.9,0.9),
        "RIVER_VALLEY":(0.55,0.8,0.7,0.35,1.8),
        "PLAINS":(0.35,1.0,0.55,0.12,0.8),
        "SWAMPLANDS":(0.22,0.55,0.45,0.04,1.4),
        "SOUTHERN_COAST":(0.8,0.85,0.7,0.7,1.3),
        "VOLCANIC_RANGES":(1.15,0.8,0.9,1.7,1.1)
    }[s.region_profile]
    return TerrainConfig(width=s.width, depth=s.depth, world_span=s.world_span, origin_x=s.origin_x, origin_y=s.origin_y, height=s.height, resolution=s.resolution,
        seed=s.seed, landmass=s.landmass, continent_scale=s.continent_scale,
        continent_power=s.continent_power, warp_strength=s.warp_strength,
        macro_amplitude=s.macro_amplitude*climate[0]*region[0], hills_amplitude=s.hills_amplitude*climate[1]*region[1],
        detail_amplitude=s.detail_amplitude*climate[2]*region[2], mountain_amplitude=s.mountain_amplitude*climate[0]*region[3],
        mountain_scale=s.mountain_scale, mountain_ridge_width=s.mountain_ridge_width,
        range_angle=s.range_angle, range_frequency=s.range_frequency, valley_strength=s.valley_strength,
        plateau_strength=s.plateau_strength, terrace_steps=s.terrace_steps,
        coastal_shelf=s.coastal_shelf, ocean_depth=s.ocean_depth, erosion_iterations=s.erosion_iterations,
        erosion_rain=s.erosion_rain, erosion_capacity=s.erosion_capacity,
        erosion_deposition=s.erosion_deposition, thermal_iterations=s.thermal_iterations,
        thermal_talus=s.thermal_talus, thermal_strength=s.thermal_strength, edge_falloff=s.edge_falloff,
        river_strength=s.river_strength*_region_river_scale(s), river_threshold=s.river_threshold,
        biome=s.biome, biome_temperature_offset=s.biome_temperature_offset,
        biome_moisture_offset=s.biome_moisture_offset,
        erosion_inertia=s.erosion_inertia, erosion_evaporation=s.erosion_evaporation,
        erosion_min_slope=s.erosion_min_slope)


def _palette_for_settings(settings):
    palette_path = bpy.path.abspath(settings.palette_file) if settings.palette_file else None
    return load_palette(palette_path)

def _capture_vertex_paint_grid(source, samples_x, samples_z, attribute_name="RBLX_MaterialPaint"):
    """Read a master terrain or its chunk meshes into a complete RGBA attribute grid."""
    if source is None or source.type != "MESH" or samples_x < 2 or samples_z < 2:
        return None
    collection = bpy.data.collections.get(source.name + "_RobloxChunks")
    candidates = list(collection.objects) if collection else [source]
    try:
        import numpy as np
        values = np.zeros((samples_z, samples_x, 4), dtype=np.float64)
        counts = np.zeros((samples_z, samples_x), dtype=np.uint16)
        for obj in candidates:
            if obj.type != "MESH":
                continue
            attr = obj.data.attributes.get(attribute_name)
            if attr is None or attr.domain != "POINT" or attr.data_type != "FLOAT_COLOR":
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                    x_start + nx > samples_x or z_start + nz > samples_z or
                    len(obj.data.vertices) != nx * nz or len(attr.data) != nx * nz):
                continue
            flat = np.empty(nx * nz * 4, dtype=np.float64)
            attr.data.foreach_get("color", flat)
            block = flat.reshape((nz, nx, 4))
            if not np.isfinite(block[:, :, :3]).all():
                raise ValueError("Paint layer contains non-finite color components")
            values[z_start:z_start+nz, x_start:x_start+nx, :] += block
            counts[z_start:z_start+nz, x_start:x_start+nx] += 1
        if not counts.any():
            return None
        if np.any(counts == 0):
            raise ValueError("Paint layer coverage is incomplete across the master terrain/chunks")
        result = values / counts[:, :, None]
        if not np.isfinite(result[:, :, :3]).all():
            raise ValueError("Paint layer contains non-finite color components")
        return result
    except ImportError:
        values = [[[0.0, 0.0, 0.0, 0.0] for _ in range(samples_x)] for _ in range(samples_z)]
        counts = [[0 for _ in range(samples_x)] for _ in range(samples_z)]
        for obj in candidates:
            if obj.type != "MESH":
                continue
            attr = obj.data.attributes.get(attribute_name)
            if attr is None or attr.domain != "POINT" or attr.data_type != "FLOAT_COLOR":
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                    x_start + nx > samples_x or z_start + nz > samples_z or
                    len(obj.data.vertices) != nx * nz or len(attr.data) != nx * nz):
                continue
            for z in range(nz):
                for x in range(nx):
                    color = attr.data[z * nx + x].color
                    if any(not math.isfinite(float(channel)) for channel in color[:3]):
                        raise ValueError("Paint layer contains non-finite color components")
                    slot = values[z_start + z][x_start + x]
                    for channel in range(4):
                        slot[channel] += float(color[channel])
                    counts[z_start + z][x_start + x] += 1
        if not any(count for row in counts for count in row):
            return None
        if any(count == 0 for row in counts for count in row):
            raise ValueError("Paint layer coverage is incomplete across the master terrain/chunks")
        result = [
            [
                tuple(channel / counts[z][x] for channel in range(4))
                for x in range(samples_x)
            ]
            for z in range(samples_z)
        ]
        return result


def _capture_sculpt_delta_grid(source, samples_x, samples_z):
    """Capture edited local-Z offsets from the master mesh or its Roblox chunks.

    The result is a row-major field in world studs relative to
    RBLX_BaseElevation. Shared chunk-border samples are averaged.
    """
    if source is None or source.type != "MESH" or samples_x < 2 or samples_z < 2:
        return None
    collection = bpy.data.collections.get(source.name + "_RobloxChunks")
    candidates = list(collection.objects) if collection else [source]
    try:
        import numpy as np
        values = np.zeros((samples_z, samples_x), dtype=np.float64)
        counts = np.zeros((samples_z, samples_x), dtype=np.uint16)
        for obj in candidates:
            if obj.type != "MESH":
                continue
            base_attr = obj.data.attributes.get("RBLX_BaseElevation")
            if (base_attr is None or base_attr.domain != "POINT" or
                    base_attr.data_type != "FLOAT"):
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                    x_start + nx > samples_x or z_start + nz > samples_z or
                    len(obj.data.vertices) != nx * nz or len(base_attr.data) != nx * nz):
                continue
            coordinates = np.empty(nx * nz * 3, dtype=np.float64)
            baseline = np.empty(nx * nz, dtype=np.float64)
            obj.data.vertices.foreach_get("co", coordinates)
            base_attr.data.foreach_get("value", baseline)
            delta = coordinates.reshape((nz, nx, 3))[:, :, 2] - baseline.reshape((nz, nx))
            if not np.isfinite(delta).all():
                raise ValueError("Sculpt edits contain non-finite vertex elevations")
            values[z_start:z_start+nz, x_start:x_start+nx] += delta
            counts[z_start:z_start+nz, x_start:x_start+nx] += 1
        if not counts.any():
            return None
        if np.any(counts == 0):
            raise ValueError("Sculpt data is incomplete: some terrain vertices have no RBLX_BaseElevation")
        result = values / counts
        if not np.isfinite(result).all():
            raise ValueError("Sculpt edits contain non-finite vertex elevations")
        return result
    except ImportError:
        values = [[0.0 for _ in range(samples_x)] for _ in range(samples_z)]
        counts = [[0 for _ in range(samples_x)] for _ in range(samples_z)]
        for obj in candidates:
            if obj.type != "MESH":
                continue
            base_attr = obj.data.attributes.get("RBLX_BaseElevation")
            if (base_attr is None or base_attr.domain != "POINT" or
                    base_attr.data_type != "FLOAT"):
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                    x_start + nx > samples_x or z_start + nz > samples_z or
                    len(obj.data.vertices) != nx * nz or len(base_attr.data) != nx * nz):
                continue
            for z in range(nz):
                for x in range(nx):
                    global_x, global_z = x_start + x, z_start + z
                    index = z * nx + x
                    delta = float(obj.data.vertices[index].co.z) - float(base_attr.data[index].value)
                    if not math.isfinite(delta):
                        raise ValueError("Sculpt edits contain non-finite vertex elevations")
                    values[global_z][global_x] += delta
                    counts[global_z][global_x] += 1
        if not any(count for row in counts for count in row):
            return None
        if any(count == 0 for row in counts for count in row):
            raise ValueError("Sculpt data is incomplete: some terrain vertices have no RBLX_BaseElevation")
        result = [
            [values[z][x] / counts[z][x] for x in range(samples_x)]
            for z in range(samples_z)
        ]
        if any(not math.isfinite(value) for row in result for value in row):
            raise ValueError("Sculpt edits contain non-finite vertex elevations")
        return result


def _automatic_paint_colors(height_grid, slope_grid, palette):
    materials = {entry["name"]: palette_color_linear(entry) for entry in palette["materials"]}
    fallback = materials.get("Grass") or materials.get("Ground") or next(iter(materials.values()))
    try:
        import numpy as np
        heights = np.asarray(height_grid, dtype=np.float32)
        slopes = np.asarray(slope_grid, dtype=np.float32)
        rgba = np.empty((heights.shape[0], heights.shape[1], 4), dtype=np.float32)
        rgba[:] = (fallback[0], fallback[1], fallback[2], 1.0)
        rules = palette["rules"]
        def assign(mask, name):
            color = materials.get(name, fallback)
            rgba[mask] = (color[0], color[1], color[2], 1.0)
        assign(heights <= float(rules.get("sand_below", 0.10)), "Sand")
        assign(heights >= float(rules.get("rock_height_above", 0.70)), "Basalt")
        assign(slopes >= float(rules.get("rock_slope_above", 0.56)), "Rock")
        assign(heights >= float(rules.get("snow_above", 0.84)), "Snow")
        assign(heights <= float(rules.get("water_below", -1.0)), "Water")
        return rgba
    except ImportError:
        result = []
        for y, row in enumerate(height_grid):
            out_row = []
            for x, height in enumerate(row):
                name = classify_material_name(float(height), float(slope_grid[y][x]), palette["rules"])
                rgb = materials.get(name, fallback)
                out_row.append((rgb[0], rgb[1], rgb[2], 1.0))
            result.append(out_row)
        return result


def _flat_rgba(color_grid):
    try:
        import numpy as np
        return np.ascontiguousarray(np.asarray(color_grid, dtype=np.float32).reshape((-1, 4)))
    except ImportError:
        return [channel for row in color_grid for color in row for channel in color]


def _flat_numeric(grid):
    try:
        import numpy as np
        return np.ascontiguousarray(np.asarray(grid, dtype=np.float32).reshape(-1))
    except ImportError:
        return [float(value) for row in grid for value in row]

class RBLX_OT_generate(bpy.types.Operator):
    bl_idname = "rblx_terrain.generate"
    bl_label = "Generate Terrain"
    bl_description = "Generate a deterministic terrain mesh from the current settings"
    bl_options = {"REGISTER", "UNDO"}
    def execute(self, context):
        s = context.scene.rblx_terrain
        n = s.resolution + (1 if s.resolution % 2 == 0 else 0)
        if n*n > 1100000:
            self.report({"ERROR"}, "Resolution exceeds the safe 1.1-million-vertex mesh budget")
            return {"CANCELLED"}

        # A generated mesh stores its unsculpted base elevations. The difference
        # between current vertex Z and that attribute is the user's persistent edit.
        existing = bpy.data.objects.get(s.output_name)
        sculpt_delta = None
        previous_paint_grid = None
        previous_biome_paint_grid = None
        if existing and existing.type == "MESH":
            old_nx = int(existing.get("rblxterrain_resolution", 0))
            old_nz = int(existing.get("rblxterrain_resolution_z", old_nx))
            compatible_region = (
                abs(float(existing.get("rblxterrain_width_studs", -1)) - s.width) < 1e-4 and
                abs(float(existing.get("rblxterrain_depth_studs", -1)) - s.depth) < 1e-4 and
                abs(float(existing.get("rblxterrain_origin_x_studs", 1e30)) - s.origin_x) < 1e-4 and
                abs(float(existing.get("rblxterrain_origin_y_studs", 1e30)) - s.origin_y) < 1e-4
            )
            if compatible_region and old_nx > 1 and old_nz > 1:
                previous_paint_grid = _capture_vertex_paint_grid(existing, old_nx, old_nz)
                previous_biome_paint_grid = _capture_vertex_paint_grid(
                    existing, old_nx, old_nz, "RBLX_BiomePaint"
                )
                # Prefer edited chunk meshes when the user sculpted after splitting.
                chunk_collection = bpy.data.collections.get(existing.name + "_RobloxChunks")
                if chunk_collection:
                    delta_sum = [[0.0] * old_nx for _ in range(old_nz)]
                    delta_count = [[0] * old_nx for _ in range(old_nz)]
                    for chunk in chunk_collection.objects:
                        if chunk.type != "MESH":
                            continue
                        base_attr = chunk.data.attributes.get("RBLX_BaseElevation")
                        x_start = int(chunk.get("rblxterrain_chunk_x_vertex_start", -1))
                        z_start = int(chunk.get("rblxterrain_chunk_z_vertex_start", -1))
                        chunk_nx = int(chunk.get("rblxterrain_chunk_samples_x", 0))
                        chunk_nz = int(chunk.get("rblxterrain_chunk_samples_z", 0))
                        if (base_attr is None or base_attr.domain != "POINT" or
                                base_attr.data_type != "FLOAT" or x_start < 0 or z_start < 0 or
                                len(chunk.data.vertices) != chunk_nx * chunk_nz or
                                len(base_attr.data) != len(chunk.data.vertices)):
                            continue
                        for local_z in range(chunk_nz):
                            global_z = z_start + local_z
                            if global_z >= old_nz:
                                continue
                            for local_x in range(chunk_nx):
                                global_x = x_start + local_x
                                if global_x >= old_nx:
                                    continue
                                local_index = local_z * chunk_nx + local_x
                                delta_sum[global_z][global_x] += (
                                    chunk.data.vertices[local_index].co.z - base_attr.data[local_index].value
                                )
                                delta_count[global_z][global_x] += 1
                    if any(value for row in delta_count for value in row):
                        sculpt_delta = []
                        for z in range(old_nz):
                            row = []
                            for x in range(old_nx):
                                count = delta_count[z][x]
                                row.append(delta_sum[z][x] / count if count else 0.0)
                            sculpt_delta.append(row)
                if sculpt_delta is None:
                    base_attr = existing.data.attributes.get("RBLX_BaseElevation")
                    if (base_attr and base_attr.domain == "POINT" and
                            base_attr.data_type == "FLOAT" and
                            len(existing.data.vertices) == old_nx * old_nz and
                            len(base_attr.data) == len(existing.data.vertices)):
                        sculpt_delta = []
                        for z in range(old_nz):
                            row = []
                            for x in range(old_nx):
                                index = z * old_nx + x
                                row.append(existing.data.vertices[index].co.z - base_attr.data[index].value)
                            sculpt_delta.append(row)

        cfg = _config(s)
        grid = generate_heightfield(cfg)
        if s.erosion_iterations:
            apply_hydraulic_erosion(
                grid, s.erosion_iterations, s.erosion_rain,
                s.erosion_capacity, s.erosion_deposition, s.seed,
                s.erosion_inertia, s.erosion_evaporation, s.erosion_min_slope,
            )
        if s.river_strength:
            apply_river_carving(grid, s.river_strength*_region_river_scale(s), s.river_threshold)
        if s.thermal_iterations:
            apply_thermal_erosion(grid, s.thermal_iterations, s.thermal_talus, s.thermal_strength)

        # Capture the raw procedural base before applying any preserved sculpt edits.
        base_elevations = [s.sea_level_y + float(value) * s.height for row in grid for value in row]
        if sculpt_delta is not None:
            apply_sculpt_delta(grid, sculpt_delta, s.height)

        n = len(grid)
        verts = []
        faces = []
        for y,row in enumerate(grid):
            py = (y/(n-1)-0.5)*s.depth
            for x,value in enumerate(row):
                px = (x/(n-1)-0.5)*s.width
                verts.append((px, py, s.sea_level_y + float(value)*s.height))
        for y in range(n-1):
            base = y*n
            for x in range(n-1):
                a=base+x
                faces.append((a,a+1,a+n+1,a+n))
        mesh = bpy.data.meshes.new(s.output_name+"_Mesh")
        mesh.from_pydata(verts, [], faces)
        mesh.update()

        if existing and existing.type == "MESH":
            obj = existing
            chunk_collection = bpy.data.collections.get(existing.name + "_RobloxChunks")
            if chunk_collection:
                for chunk in list(chunk_collection.objects):
                    bpy.data.objects.remove(chunk, do_unlink=True)
                bpy.data.collections.remove(chunk_collection)
            old_mesh = obj.data
            obj.data = mesh
            if old_mesh.users == 0:
                bpy.data.meshes.remove(old_mesh)
        else:
            obj = bpy.data.objects.new(s.output_name, mesh)
            context.collection.objects.link(obj)
        obj.hide_set(False)
        obj.location = (s.origin_x, s.origin_y, 0.0)
        obj.rotation_mode = "XYZ"
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        if s.smooth_shading:
            for poly in mesh.polygons:
                poly.use_smooth = True
        obj["rblxterrain_version"] = "0.8.0"
        obj["rblxterrain_config_signature"] = _terrain_config_signature(cfg, s.sea_level_y)
        obj["rblxterrain_field_signature"] = _terrain_field_signature(cfg, s.sea_level_y)
        obj["rblxterrain_seed"] = s.seed
        obj["rblxterrain_region_profile"] = s.region_profile
        obj["rblxterrain_climate_profile"] = s.biome
        obj["rblxterrain_biome_model"] = "temperature-moisture-elevation-slope-v1"
        obj["rblxterrain_width_studs"] = s.width
        obj["rblxterrain_depth_studs"] = s.depth
        obj["rblxterrain_world_span_studs"] = s.world_span
        obj["rblxterrain_origin_x_studs"] = s.origin_x
        obj["rblxterrain_origin_y_studs"] = s.origin_y
        obj["rblxterrain_height_studs"] = s.height
        obj["rblxterrain_ocean_depth_fraction"] = s.ocean_depth
        obj["rblxterrain_sea_level_y_studs"] = s.sea_level_y
        obj["rblxterrain_resolution"] = n
        obj["rblxterrain_resolution_z"] = n

        elevations = [s.sea_level_y + float(value) * s.height for row in grid for value in row]
        slopes = []
        import math
        dx = max(1e-9, s.width / (n - 1))
        dy = max(1e-9, s.depth / (n - 1))
        for y in range(n):
            for x in range(n):
                left = float(grid[y][max(0, x-1)]) * s.height
                right = float(grid[y][min(n-1, x+1)]) * s.height
                down = float(grid[max(0, y-1)][x]) * s.height
                up = float(grid[min(n-1, y+1)][x]) * s.height
                gx = (right-left) / (dx * (2 if 0 < x < n-1 else 1))
                gy = (up-down) / (dy * (2 if 0 < y < n-1 else 1))
                slopes.append(min(1.0, math.atan(math.sqrt(gx*gx+gy*gy)) / (math.pi*0.5)))
        slope_grid = [slopes[row * n:(row + 1) * n] for row in range(n)]
        palette = _palette_for_settings(s)
        biome_fields = build_biome_fields(
            grid, slope_grid, seed=s.seed, world_span=s.world_span,
            origin_x=s.origin_x, origin_z=s.origin_y,
            width_studs=s.width, depth_studs=s.depth,
            climate_profile=s.biome,
            temperature_offset=s.biome_temperature_offset,
            moisture_offset=s.biome_moisture_offset,
            palette=palette,
        )
        automatic_paint = paint_colors_from_material_grid(biome_fields["materials"], palette)
        if previous_paint_grid is not None:
            paint_colors = resample_color_grid(previous_paint_grid, n, n)
        else:
            paint_colors = automatic_paint
        if previous_biome_paint_grid is not None:
            biome_paint_colors = resample_color_grid(previous_biome_paint_grid, n, n)
        else:
            automatic_biome_color = BIOME_PAINT_COLORS[0]
            biome_paint_colors = [[automatic_biome_color for _ in range(n)] for _ in range(n)]
        create_point_float_attribute(mesh, "RBLX_Elevation", elevations)
        create_point_float_attribute(mesh, "RBLX_BaseElevation", base_elevations)
        create_point_float_attribute(mesh, "RBLX_Slope", slopes)
        create_point_float_attribute(mesh, "RBLX_BiomeId", _flat_numeric(biome_fields["biome_ids"]))
        create_point_float_attribute(mesh, "RBLX_Temperature", _flat_numeric(biome_fields["temperature"]))
        create_point_float_attribute(mesh, "RBLX_Moisture", _flat_numeric(biome_fields["moisture"]))
        create_point_color_attribute(mesh, "RBLX_MaterialPaint", _flat_rgba(paint_colors))
        create_point_color_attribute(mesh, "RBLX_BiomePaint", _flat_rgba(biome_paint_colors))
        mesh.color_attributes.active_color = mesh.color_attributes.get("RBLX_MaterialPaint")
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        context.view_layer.objects.active = obj
        if sculpt_delta is not None:
            self.report({"INFO"}, "Regenerated %s x %s terrain and preserved sculpt edits" % (n,n))
        else:
            self.report({"INFO"}, "Generated %s x %s terrain grid" % (n,n))
        return {"FINISHED"}

class RBLX_OT_export_heightmap(bpy.types.Operator):
    bl_idname = "rblx_terrain.export_heightmap"
    bl_label = "Export 16-bit Heightmap"
    bl_description = "Export a 16-bit grayscale PNG heightmap"
    bl_options = {"REGISTER"}
    filepath: StringProperty(subtype="FILE_PATH")
    def invoke(self, context, event):
        self.filepath = bpy.path.abspath("//terrain_heightmap.png")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self, context):
        s = context.scene.rblx_terrain
        cfg = _config(s)
        grid = generate_heightfield(cfg)
        if s.erosion_iterations:
            apply_hydraulic_erosion(
                grid, s.erosion_iterations, s.erosion_rain,
                s.erosion_capacity, s.erosion_deposition, s.seed,
                s.erosion_inertia, s.erosion_evaporation, s.erosion_min_slope,
            )
        if s.river_strength:
            apply_river_carving(grid,s.river_strength*_region_river_scale(s),s.river_threshold)
        if s.thermal_iterations:
            apply_thermal_erosion(grid,s.thermal_iterations,s.thermal_talus,s.thermal_strength)
        try:
            write_heightmap_png(self.filepath,grid,minimum=s.sea_level_y-s.ocean_depth*s.height,maximum=s.sea_level_y+s.height,value_scale=s.height,value_offset=s.sea_level_y)
            write_heightmap_metadata(self.filepath,grid,s.width,s.depth,s.height,s.seed,s.world_span,s.origin_x,s.origin_y,s.sea_level_y,s.sea_level_y-s.ocean_depth*s.height,s.sea_level_y+s.height,value_scale=s.height,value_offset=s.sea_level_y,studs_per_pixel=None,sample_spacing_x_studs=s.width/max(1,len(grid[0])-1),sample_spacing_z_studs=s.depth/max(1,len(grid)-1))
        except (OSError,ValueError) as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}
        self.report({"INFO"},"16-bit heightmap exported")
        return {"FINISHED"}

class RBLX_OT_export_roblox_package(bpy.types.Operator):
    bl_idname = "rblx_terrain.export_roblox_package"
    bl_label = "Export Roblox Terrain Package"
    bl_description = "Generate 4-stud-per-pixel heightmap and exact-key colormap tiles for Roblox Studio"
    bl_options = {"REGISTER"}
    directory: StringProperty(name="Output Directory", subtype="DIR_PATH")
    def invoke(self, context, event):
        s = context.scene.rblx_terrain
        self.directory = bpy.path.abspath(s.package_directory or "//RBLX_Terrain_Package")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self, context):
        s = context.scene.rblx_terrain
        wm = context.window_manager
        try:
            cfg = _config(s)
            if s.mesh_lod_enabled and s.mesh_lod_low_distance <= s.mesh_lod_medium_distance:
                raise ValueError("LOD Medium → Low Distance must be greater than High → Medium Distance")
            texture_asset_text = str(s.mesh_texture_asset_id).strip()
            if texture_asset_text and (
                not texture_asset_text.isdigit() or int(texture_asset_text) <= 0 or
                int(texture_asset_text) > 9007199254740991
            ):
                raise ValueError("Texture Image Asset ID must be a positive integer no larger than 9007199254740991")
            palette = _palette_for_settings(s)
            source = bpy.data.objects.get(s.output_name)
            painted_material_grid = None
            biome_paint_grid = None
            sculpt_delta_grid = None
            if source is not None:
                if source.type != "MESH":
                    raise ValueError("The configured RBLX terrain object is not a mesh")
                samples_x = int(source.get("rblxterrain_resolution", 0))
                samples_z = int(source.get("rblxterrain_resolution_z", samples_x))
                if samples_x < 2 or samples_z < 2 or len(source.data.vertices) != samples_x * samples_z:
                    raise ValueError("The configured source is not a regular generated RBLX terrain mesh")
                expected = (
                    ("width", "rblxterrain_width_studs", cfg.width),
                    ("depth", "rblxterrain_depth_studs", cfg.depth),
                    ("world span", "rblxterrain_world_span_studs", cfg.world_span),
                    ("origin X", "rblxterrain_origin_x_studs", cfg.origin_x),
                    ("origin Y", "rblxterrain_origin_y_studs", cfg.origin_y),
                    ("vertical range", "rblxterrain_height_studs", cfg.height),
                )
                for label, key, value in expected:
                    if abs(float(source.get(key, float("inf"))) - float(value)) > 1e-4:
                        raise ValueError(
                            "Generated terrain %s no longer matches the current settings; regenerate before exporting" % label
                        )
                if int(source.get("rblxterrain_seed", -1)) != int(cfg.seed):
                    raise ValueError("Generated terrain seed differs from current settings; regenerate before exporting")
                if abs(float(source.get("rblxterrain_sea_level_y_studs", float("inf"))) - s.sea_level_y) > 1e-4:
                    raise ValueError("Generated terrain sea level differs from current settings; regenerate before exporting")
                if source.get("rblxterrain_config_signature", "") != _terrain_config_signature(cfg, s.sea_level_y):
                    raise ValueError("Terrain generation settings have changed since the source mesh was generated; regenerate before exporting")
                if (source.get("rblxterrain_region_profile", "") != s.region_profile or
                        source.get("rblxterrain_climate_profile", "") != s.biome):
                    raise ValueError("Generated terrain profile differs from current settings; regenerate before exporting")
                if (abs(float(source.location.x) - cfg.origin_x) > 1e-4 or
                        abs(float(source.location.y) - cfg.origin_y) > 1e-4 or
                        abs(float(source.location.z)) > 1e-4 or
                        any(abs(float(value)) > 1e-5 for value in source.rotation_euler) or
                        any(abs(float(source.scale[i]) - 1.0) > 1e-5 for i in range(3))):
                    raise ValueError("Apply no object transforms to the generated terrain before Roblox export")
                chunk_collection = bpy.data.collections.get(source.name + "_RobloxChunks")
                if chunk_collection:
                    for chunk in chunk_collection.objects:
                        if (chunk.type == "MESH" and
                                (abs(float(chunk.location.x) - cfg.origin_x) > 1e-4 or
                                 abs(float(chunk.location.y) - cfg.origin_y) > 1e-4 or
                                 abs(float(chunk.location.z)) > 1e-4 or
                                 any(abs(float(value)) > 1e-5 for value in chunk.rotation_euler) or
                                 any(abs(float(chunk.scale[i]) - 1.0) > 1e-5 for i in range(3)))):
                            raise ValueError("A Roblox terrain chunk has unapplied object transforms; restore its generated transform before exporting")
                sculpt_delta_grid = _capture_sculpt_delta_grid(source, samples_x, samples_z)
                if sculpt_delta_grid is None:
                    raise ValueError("Generated terrain is missing valid RBLX_BaseElevation data; regenerate before exporting")
                paint_attribute = source.data.attributes.get("RBLX_MaterialPaint")
                if (paint_attribute is None or paint_attribute.domain != "POINT" or
                        paint_attribute.data_type != "FLOAT_COLOR"):
                    raise ValueError("Generated terrain is missing the RBLX_MaterialPaint layer; regenerate before exporting")
                paint_grid = _capture_vertex_paint_grid(source, samples_x, samples_z)
                if paint_grid is None:
                    raise ValueError("No valid material-paint samples were found; regenerate or repair the terrain/chunks")
                painted_material_grid = paint_color_grid_to_material_names(paint_grid, palette)
                biome_paint_attribute = source.data.attributes.get("RBLX_BiomePaint")
                if biome_paint_attribute is not None:
                    if (biome_paint_attribute.domain != "POINT" or
                            biome_paint_attribute.data_type != "FLOAT_COLOR"):
                        raise ValueError("Generated terrain has an invalid RBLX_BiomePaint layer")
                    biome_paint_colors = _capture_vertex_paint_grid(
                        source, samples_x, samples_z, "RBLX_BiomePaint"
                    )
                    if biome_paint_colors is None:
                        raise ValueError("Biome paint coverage is incomplete across the master terrain/chunks")
                    biome_paint_grid = biome_paint_grid_to_ids(biome_paint_colors)
                else:
                    biome_paint_grid = None
            else:
                biome_paint_grid = None

            wm.progress_begin(0.0, 1.0)
            try:
                def update_progress(value, message):
                    wm.progress_update(float(value))
                manifest = export_roblox_tiles(
                    cfg, bpy.path.abspath(self.directory), s.tile_size_studs,
                    s.sea_level_y, (bpy.path.abspath(s.palette_file) if s.palette_file else None),
                    update_progress, True, painted_material_grid,
                    sculpt_delta_grid=sculpt_delta_grid,
                    biome_temperature_offset=s.biome_temperature_offset,
                    biome_moisture_offset=s.biome_moisture_offset,
                    cave_count=s.cave_count,
                    cave_radius_studs=s.cave_radius_studs,
                    overhang_density=s.overhang_density,
                    overhang_length_studs=s.overhang_length_studs,
                    topsoil_depth_studs=s.topsoil_depth_studs,
                    subsoil_depth_studs=s.subsoil_depth_studs,
                    environment_enabled=s.environment_enabled,
                    tree_density=s.tree_density,
                    rock_density=s.rock_density,
                    vegetation_density=s.vegetation_density,
                    tree_spacing_studs=s.tree_spacing_studs,
                    rock_spacing_studs=s.rock_spacing_studs,
                    vegetation_spacing_studs=s.vegetation_spacing_studs,
                    environment_min_scale=s.environment_min_scale,
                    environment_max_scale=s.environment_max_scale,
                    environment_max_instances_per_tile=s.environment_max_instances_per_tile,
                    environment_collision_enabled=s.environment_collision_enabled,
                    environment_collision_margin_studs=s.environment_collision_margin_studs,
                    environment_ecology_enabled=s.environment_ecology_enabled,
                    environment_ecology_years=s.environment_ecology_years,
                    environment_lod_enabled=s.environment_lod_enabled,
                    biome_paint_grid=biome_paint_grid,
                    manual_cave_segments=_collect_manual_cave_segments(
                        context.scene, context.evaluated_depsgraph_get()
                    ),
                )
                s.package_directory = self.directory
                self.report({"INFO"}, "Exported %s Roblox terrain tiles to %s" % (
                    manifest["tile_count"], bpy.path.abspath(self.directory)
                ))
                return {"FINISHED"}
            finally:
                wm.progress_end()
        except (OSError, ValueError, MemoryError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}



class RBLX_OT_set_paint_brush(bpy.types.Operator):
    bl_idname = "rblx_terrain.set_paint_brush"
    bl_label = "Use Selected Terrain Material"
    bl_description = "Set the Vertex Paint brush to an exact palette material and activate the terrain paint layer"
    bl_options = {"REGISTER", "UNDO"}
    def execute(self, context):
        s = context.scene.rblx_terrain
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            obj = bpy.data.objects.get(s.output_name)
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before painting")
            return {"CANCELLED"}
        attribute = obj.data.attributes.get("RBLX_MaterialPaint")
        if attribute is None or attribute.domain != "POINT" or attribute.data_type != "FLOAT_COLOR":
            self.report({"ERROR"}, "Selected mesh has no RBLX material paint layer")
            return {"CANCELLED"}
        try:
            palette = _palette_for_settings(s)
            entry = next((item for item in palette["materials"] if item["name"] == s.paint_material), None)
            if entry is None:
                raise ValueError("Selected material is not present in the active palette")
            if context.view_layer.objects.active is not obj:
                bpy.ops.object.select_all(action="DESELECT")
                obj.select_set(True)
                context.view_layer.objects.active = obj
            if obj.mode != "VERTEX_PAINT":
                bpy.ops.object.mode_set(mode="VERTEX_PAINT")
            # Paint.brush is read-only in Blender's RNA API; select the active
            # vertex draw brush through the operator after entering paint mode.
            vertex_paint = context.tool_settings.vertex_paint
            brush = vertex_paint.brush
            if brush is None:
                bpy.ops.paint.brush_select(vertex_tool="DRAW", create_missing=True)
                brush = vertex_paint.brush
            if brush is None:
                raise ValueError("Blender could not activate a Vertex Paint brush")
            brush.color = palette_color_linear(entry)
            brush.blend = "MIX"
            obj.data.color_attributes.active_color = obj.data.color_attributes.get("RBLX_MaterialPaint")
            self.report({"INFO"}, "Vertex Paint uses %s; the paint layer is preserved when regenerating" % entry["name"])
            return {"FINISHED"}
        except (ValueError, RuntimeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

def _resample_mesh_to_regular_top_grid(world_positions, polygons, samples_x, samples_z):
    """Resample a horizontally sculpted surface to the regular SDF input grid.

    The render mesh keeps its edited vertices. Collision uses the upper envelope
    sampled by vertical rays, so X/Z vertex displacement is supported without
    assuming the original regular-grid world coordinates.
    """
    if samples_x < 2 or samples_z < 2:
        raise ValueError("Collision resampling needs at least a 2x2 source grid")
    minimum = tuple(min(point[axis] for point in world_positions) for axis in range(3))
    maximum = tuple(max(point[axis] for point in world_positions) for axis in range(3))
    width = maximum[0] - minimum[0]
    depth = maximum[2] - minimum[2]
    if width <= 1e-4 or depth <= 1e-4:
        raise ValueError("Horizontally sculpted mesh has a degenerate X/Z footprint")
    if len(polygons) == 0:
        raise ValueError("Collision resampling needs a mesh with faces")
    tree = BVHTree.FromPolygons(
        [Vector(point) for point in world_positions],
        [tuple(int(index) for index in polygon.vertices) for polygon in polygons],
        all_triangles=False,
        epsilon=1e-6,
    )
    y_span = maximum[1] - minimum[1]
    ray_origin_y = maximum[1] + max(8.0, y_span * 0.05 + 1.0)
    ray_distance = ray_origin_y - minimum[1] + max(width, depth, 1.0)
    epsilon_x = min(0.01, width / max(1000.0, samples_x * 100.0))
    epsilon_z = min(0.01, depth / max(1000.0, samples_z * 100.0))
    grid = []
    ray_direction = Vector((0.0, -1.0, 0.0))
    for z_index in range(samples_z):
        z = minimum[2] + epsilon_z + (depth - 2.0 * epsilon_z) * z_index / (samples_z - 1)
        row = []
        for x_index in range(samples_x):
            x = minimum[0] + epsilon_x + (width - 2.0 * epsilon_x) * x_index / (samples_x - 1)
            origin = Vector((x, ray_origin_y, z))
            location, normal, face_index, distance = tree.ray_cast(
                origin, ray_direction, ray_distance
            )
            if location is None or face_index is None:
                raise ValueError(
                    "Could not sample the deformed mesh surface for volumetric collision. "
                    "Collision export requires a continuous upper surface without vertical holes."
                )
            row.append(float(location.y))
        grid.append(row)
    return grid, width, depth, (minimum[0] + width * 0.5, (minimum[1] + maximum[1]) * 0.5, minimum[2] + depth * 0.5)


def _collect_manual_cave_segments(scene, depsgraph):
    """Read marked Blender 3D curves as world-space Roblox cave centerlines."""
    segments = []
    for obj in scene.objects:
        if obj.type != "CURVE" or not bool(obj.get("rblxterrain_cave_graph", False)):
            continue
        evaluated = obj.evaluated_get(depsgraph)
        curve = evaluated.data
        radius = float(obj.get("rblxterrain_cave_radius_studs", 12.0))
        if not math.isfinite(radius) or not 4.0 <= radius <= 64.0:
            raise ValueError("Authored cave curve %s has an invalid radius" % obj.name)
        for spline_index, spline in enumerate(curve.splines):
            evaluated_points = list(spline.evaluated_points)
            if len(evaluated_points) < 2:
                continue
            points = []
            for point in evaluated_points:
                local = Vector((float(point.co.x), float(point.co.y), float(point.co.z)))
                world = evaluated.matrix_world @ local
                position = (float(world.x), float(world.z), float(world.y))
                if not all(math.isfinite(value) for value in position):
                    raise ValueError("Authored cave curve %s contains non-finite points" % obj.name)
                points.append(position)
            pairs = list(zip(points, points[1:]))
            if spline.use_cyclic_u and len(points) > 2:
                pairs.append((points[-1], points[0]))
            network = "%s:%d" % (obj.name, spline_index)
            for start, end in pairs:
                if sum((end[i] - start[i]) ** 2 for i in range(3)) <= 1e-6:
                    continue
                segments.append({
                    "start": list(start), "end": list(end), "radius": radius,
                    "network": network, "source": obj.name, "authored": True,
                })
    return segments


class RBLX_OT_mark_cave_paths(bpy.types.Operator):
    bl_idname = "rblx_terrain.mark_cave_paths"
    bl_label = "Use Selected Curves as Cave Paths"
    bl_description = "Include selected 3D curve centerlines as authored cave tunnels in terrain and mesh exports"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        curves = [obj for obj in context.selected_objects if obj.type == "CURVE"]
        if not curves:
            self.report({"ERROR"}, "Select one or more Blender Curve objects to author cave paths")
            return {"CANCELLED"}
        count = 0
        for obj in curves:
            obj.data.dimensions = "3D"
            obj["rblxterrain_cave_graph"] = True
            obj["rblxterrain_cave_radius_studs"] = float(context.scene.rblx_terrain.cave_path_radius_studs)
            count += 1
        self.report({"INFO"}, "Marked %d curve object(s) as cave paths; regenerate/export to apply them" % count)
        return {"FINISHED"}


class RBLX_OT_set_biome_paint_brush(bpy.types.Operator):
    bl_idname = "rblx_terrain.set_biome_paint_brush"
    bl_label = "Use Selected Biome Paint"
    bl_description = "Set a discrete biome paint color and activate the separate biome override layer"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            obj = bpy.data.objects.get(settings.output_name)
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before painting biome transitions")
            return {"CANCELLED"}
        attribute = obj.data.attributes.get("RBLX_BiomePaint")
        if attribute is None or attribute.domain != "POINT" or attribute.data_type != "FLOAT_COLOR":
            self.report({"ERROR"}, "Selected mesh has no RBLX_BiomePaint layer; regenerate the terrain")
            return {"CANCELLED"}
        try:
            biome_id = BIOME_IDS[settings.paint_biome]
            color = biome_paint_color(biome_id)
            if context.view_layer.objects.active is not obj:
                bpy.ops.object.select_all(action="DESELECT")
                obj.select_set(True)
                context.view_layer.objects.active = obj
            if obj.mode != "VERTEX_PAINT":
                bpy.ops.object.mode_set(mode="VERTEX_PAINT")
            vertex_paint = context.tool_settings.vertex_paint
            brush = vertex_paint.brush
            if brush is None:
                bpy.ops.paint.brush_select(vertex_tool="DRAW", create_missing=True)
                brush = vertex_paint.brush
            if brush is None:
                raise ValueError("Blender could not activate a Vertex Paint brush")
            brush.color = color[:3]
            brush.blend = "MIX"
            obj.data.color_attributes.active_color = obj.data.color_attributes.get("RBLX_BiomePaint")
            self.report({"INFO"}, "Vertex Paint now assigns %s biome; export applies the paint to biome and material maps" % settings.paint_biome.replace("_", " ").title())
            return {"FINISHED"}
        except (KeyError, ValueError, RuntimeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_chunk_mesh(bpy.types.Operator):
    bl_idname = "rblx_terrain.chunk_mesh"
    bl_label = "Create Roblox Mesh Chunks"
    bl_description = "Split the active generated heightfield into crack-free chunks under Roblox triangle and size limits"
    bl_options = {"REGISTER", "UNDO"}
    def execute(self, context):
        source = context.active_object
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Select a generated RBLX terrain mesh")
            return {"CANCELLED"}
        try:
            if len(source.data.materials) > 1:
                raise ValueError("Reduce the source mesh to one material slot before chunking; retain biome detail in RBLX_MaterialPaint")
            nx = int(source.get("rblxterrain_resolution", 0))
            nz = int(source.get("rblxterrain_resolution_z", nx))
            width = float(source.get("rblxterrain_width_studs", 0))
            depth = float(source.get("rblxterrain_depth_studs", 0))
            if nx < 2 or nz < 2 or len(source.data.vertices) != nx * nz:
                raise ValueError("Active mesh is not a supported generated regular heightfield")
            chunks = plan_grid_chunks(nx, nz, width, depth, max_chunks=MAX_MESH_CHUNKS)
            collection_name = source.name + "_RobloxChunks"
            collection = bpy.data.collections.get(collection_name)
            if collection is None:
                collection = bpy.data.collections.new(collection_name)
                context.scene.collection.children.link(collection)
            else:
                for obj in list(collection.objects):
                    bpy.data.objects.remove(obj, do_unlink=True)
            created = []
            for index, spec in enumerate(chunks):
                x0, x1 = spec["x_vertex_start"], spec["x_vertex_end"]
                z0, z1 = spec["z_vertex_start"], spec["z_vertex_end"]
                local_verts = []
                for z in range(z0, z1 + 1):
                    for x in range(x0, x1 + 1):
                        local_verts.append(tuple(source.data.vertices[z * nx + x].co))
                row_width = x1 - x0 + 1
                faces = []
                for z in range(z1 - z0):
                    base = z * row_width
                    for x in range(x1 - x0):
                        a = base + x
                        faces.append((a, a + 1, a + row_width + 1, a + row_width))
                mesh = bpy.data.meshes.new("%s_Chunk_%04d_Mesh" % (source.name, index))
                mesh.from_pydata(local_verts, [], faces)
                mesh.update()
                for material in source.data.materials:
                    mesh.materials.append(material)
                for attr_name in ("RBLX_Elevation", "RBLX_BaseElevation", "RBLX_Slope", "RBLX_MaterialPaint", "RBLX_BiomePaint"):
                    indices = [z * nx + x for z in range(z0, z1 + 1) for x in range(x0, x1 + 1)]
                    copy_point_attribute(source.data, mesh, attr_name, indices)
                paint_attr = mesh.color_attributes.get("RBLX_MaterialPaint")
                if paint_attr is not None:
                    mesh.color_attributes.active_color = paint_attr
                obj = bpy.data.objects.new("%s_Chunk_%04d" % (source.name, index), mesh)
                collection.objects.link(obj)
                obj.location = source.location.copy()
                obj.rotation_mode = source.rotation_mode
                obj.rotation_euler = source.rotation_euler.copy()
                obj.rotation_quaternion = source.rotation_quaternion.copy()
                obj.scale = source.scale.copy()
                for key in source.keys():
                    if key != "_RNA_UI":
                        try:
                            obj[key] = source[key]
                        except (TypeError, ValueError):
                            pass
                obj["rblxterrain_chunk_index"] = index
                obj["rblxterrain_chunk_x_vertex_start"] = x0
                obj["rblxterrain_chunk_z_vertex_start"] = z0
                obj["rblxterrain_chunk_samples_x"] = x1 - x0 + 1
                obj["rblxterrain_chunk_samples_z"] = z1 - z0 + 1
                obj["rblxterrain_chunk_triangles"] = spec["triangles"]
                obj["rblxterrain_chunk_width_studs"] = spec["width_studs"]
                obj["rblxterrain_chunk_depth_studs"] = spec["depth_studs"]
                created.append(obj)
            source.hide_set(True)
            self.report({"INFO"}, "Created %d Roblox-safe mesh chunks" % len(created))
            return {"FINISHED"}
        except (ValueError, KeyError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

class RBLX_OT_export_mesh_package(bpy.types.Operator):
    bl_idname = "rblx_terrain.export_mesh_package"
    bl_label = "Export Roblox Mesh Package"
    bl_description = "Export actual chunk geometry, optional three-tier LOD and simplified collision meshes for Studio placement"
    bl_options = {"REGISTER"}
    directory: StringProperty(name="Mesh Package Directory", subtype="DIR_PATH")

    def invoke(self, context, event):
        s = context.scene.rblx_terrain
        base = bpy.path.abspath(s.package_directory or "//RBLX_Terrain_Package")
        self.directory = os.path.join(base, "MeshChunks")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        s = context.scene.rblx_terrain
        source = bpy.data.objects.get(s.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate the terrain mesh before exporting Roblox mesh chunks")
            return {"CANCELLED"}
        collection = bpy.data.collections.get(source.name + "_RobloxChunks")
        if collection is None:
            self.report({"ERROR"}, "Create Roblox Mesh Chunks before exporting the mesh package")
            return {"CANCELLED"}
        chunks = sorted(
            [obj for obj in collection.objects if obj.type == "MESH"],
            key=lambda obj: int(obj.get("rblxterrain_chunk_index", -1))
        )
        if not chunks:
            self.report({"ERROR"}, "The Roblox chunk collection contains no mesh objects")
            return {"CANCELLED"}
        if len(chunks) > MAX_MESH_CHUNKS:
            self.report({"ERROR"}, "Mesh package has %d chunks; the Studio importer limit is %d" % (len(chunks), MAX_MESH_CHUNKS))
            return {"CANCELLED"}

        try:
            import json
            import os
            import math
            from .rblxterrain.materials import nearest_palette_material_name

            normalize_environment_instance_limit(s.environment_max_instances_per_tile)
            palette = _palette_for_settings(s)
            palette_rgb = {entry["name"]: tuple(int(channel) for channel in entry["rgb"])
                           for entry in palette["materials"]}
            fallback_entry = next(
                (entry for entry in palette["materials"] if entry["name"] == "Grass"),
                next((entry for entry in palette["materials"] if entry["name"] not in ("Air", "Water")), None)
            )
            if fallback_entry is None:
                raise ValueError("The palette does not contain a solid surface color")
            fallback_rgb = tuple(int(channel) for channel in fallback_entry["rgb"])
            safe_prefix = "".join(
                character if character.isascii() and (character.isalnum() or character in "_-") else "_"
                for character in source.name
            ).strip("_") or "Terrain"
            os.makedirs(self.directory, exist_ok=True)

            package_chunks = []
            expected_index = 0
            manual_cave_segments = _collect_manual_cave_segments(
                context.scene, context.evaluated_depsgraph_get()
            )
            for chunk in chunks:
                index = int(chunk.get("rblxterrain_chunk_index", -1))
                if index != expected_index:
                    raise ValueError("Chunk indices must be contiguous and start at zero; recreate the chunk collection")
                expected_index += 1

                nx = int(chunk.get("rblxterrain_chunk_samples_x", 0))
                nz = int(chunk.get("rblxterrain_chunk_samples_z", 0))
                width = float(chunk.get("rblxterrain_chunk_width_studs", 0.0))
                depth = float(chunk.get("rblxterrain_chunk_depth_studs", 0.0))
                if nx < 2 or nz < 2 or len(chunk.data.vertices) != nx * nz:
                    raise ValueError("%s is not a regular-grid Roblox terrain chunk" % chunk.name)
                if len(chunk.data.polygons) != (nx - 1) * (nz - 1):
                    raise ValueError("%s has been topologically edited; recreate chunks before exporting" % chunk.name)
                if any(len(poly.vertices) != 4 for poly in chunk.data.polygons):
                    raise ValueError("%s must contain only regular grid quads" % chunk.name)
                if width <= 0 or depth <= 0 or width > MAX_MESH_SIDE_STUDS + 1e-4 or depth > MAX_MESH_SIDE_STUDS + 1e-4:
                    raise ValueError("%s exceeds the %.0f-stud mesh chunk side limit" % (chunk.name, MAX_MESH_SIDE_STUDS))
                if any(abs(float(chunk.scale[axis]) - 1.0) > 1e-5 for axis in range(3)) or any(
                    abs(float(value)) > 1e-5 for value in chunk.rotation_euler
                ):
                    raise ValueError("%s has unapplied scale or rotation" % chunk.name)

                expected_faces = set()
                for z in range(nz - 1):
                    for x in range(nx - 1):
                        a = z * nx + x
                        expected_faces.add(tuple(sorted((a, a + 1, a + nx + 1, a + nx))))
                actual_faces = {tuple(sorted(poly.vertices)) for poly in chunk.data.polygons}
                if actual_faces != expected_faces:
                    raise ValueError("%s no longer has its original regular grid connectivity" % chunk.name)

                world_positions = []
                for vertex in chunk.data.vertices:
                    world = chunk.matrix_world @ vertex.co
                    world_positions.append((float(world.x), float(world.z), float(world.y)))
                if not all(math.isfinite(value) for position in world_positions for value in position):
                    raise ValueError("%s contains non-finite world-space vertices" % chunk.name)
                minima = tuple(min(position[axis] for position in world_positions) for axis in range(3))
                maxima = tuple(max(position[axis] for position in world_positions) for axis in range(3))
                origin = tuple((minima[axis] + maxima[axis]) * 0.5 for axis in range(3))
                if s.mesh_collision_enabled:
                    width = maxima[0] - minima[0]
                    depth = maxima[2] - minima[2]
                    if (width <= 1e-4 or depth <= 1e-4 or
                            width > MAX_MESH_SIDE_STUDS + 1e-4 or
                            depth > MAX_MESH_SIDE_STUDS + 1e-4):
                        raise ValueError(
                            "%s has a horizontally sculpted footprint outside the %.0f-stud collision chunk limit"
                            % (chunk.name, MAX_MESH_SIDE_STUDS)
                        )
                local_positions = [
                    tuple(position[axis] - origin[axis] for axis in range(3))
                    for position in world_positions
                ]

                paint = chunk.data.color_attributes.get("RBLX_MaterialPaint")
                if paint is not None and (paint.domain != "POINT" or paint.data_type != "FLOAT_COLOR" or len(paint.data) != len(world_positions)):
                    raise ValueError("%s has an invalid RBLX_MaterialPaint attribute" % chunk.name)
                biome_paint = chunk.data.color_attributes.get("RBLX_BiomePaint")
                if biome_paint is not None and (
                    biome_paint.domain != "POINT" or biome_paint.data_type != "FLOAT_COLOR" or
                    len(biome_paint.data) != len(world_positions)
                ):
                    raise ValueError("%s has an invalid RBLX_BiomePaint attribute" % chunk.name)
                biome_ids = None
                if biome_paint is not None:
                    biome_colors = [
                        [biome_paint.data[z * nx + x].color for x in range(nx)]
                        for z in range(nz)
                    ]
                    biome_ids = biome_paint_grid_to_ids(biome_colors)
                biome_materials = {
                    BIOME_IDS["GRASSLAND"]: "Grass",
                    BIOME_IDS["TEMPERATE_FOREST"]: "LeafyGrass",
                    BIOME_IDS["WETLAND"]: "Mud",
                    BIOME_IDS["DESERT"]: "Sand",
                    BIOME_IDS["TROPICAL_FOREST"]: "LeafyGrass",
                    BIOME_IDS["ALPINE"]: "Snow",
                    BIOME_IDS["TUNDRA"]: "Ground",
                    BIOME_IDS["VOLCANIC"]: "Basalt",
                    BIOME_IDS["COASTAL"]: "Sand",
                }
                colors = []
                for vertex_index in range(len(world_positions)):
                    row, column = divmod(vertex_index, nx)
                    biome_id = biome_ids[row][column] if biome_ids is not None else 0
                    if biome_id:
                        material_name = biome_materials[biome_id]
                        if biome_id == BIOME_IDS["COASTAL"] and world_positions[vertex_index][1] <= float(s.sea_level_y):
                            material_name = "Water"
                        rgb = palette_rgb.get(material_name, fallback_rgb)
                    elif paint is None:
                        rgb = fallback_rgb
                    else:
                        color = paint.data[vertex_index].color
                        material_name = nearest_palette_material_name(color, palette)
                        rgb = palette_rgb[material_name]
                    colors.append(rgb)

                chunk_record = {
                    "id": index,
                    "name": chunk.name,
                    "origin": list(origin),
                    "bounds": list(minima + maxima),
                    "samples_x": nx,
                    "samples_z": nz,
                    "lods": {},
                }
                lod_specs = ((0, 1, "High"), (1, 2, "Medium"), (2, 4, "Low"))
                selected_tiers = lod_specs if s.mesh_lod_enabled else lod_specs[:1]
                for tier, stride, label in selected_tiers:
                    lod = grid_lod_indices(nx, nz, stride)
                    selected_positions = [local_positions[source_index] for source_index in lod["source_indices"]]
                    selected_colors = [colors[source_index] for source_index in lod["source_indices"]]
                    texture_repeat = float(s.mesh_texture_tile_size_studs)
                    selected_uvs = [
                        (world_positions[source_index][0] / texture_repeat,
                         world_positions[source_index][2] / texture_repeat)
                        for source_index in lod["source_indices"]
                    ]
                    if len(lod["triangles"]) > MAX_MESH_TRIANGLES:
                        raise ValueError("%s LOD%d exceeds the %d-triangle limit" % (
                            chunk.name, tier, MAX_MESH_TRIANGLES
                        ))
                    filename = "%s_Chunk_%04d_LOD%d.meshbin" % (safe_prefix, index, tier)
                    stats = write_mesh_binary(
                        os.path.join(self.directory, filename),
                        selected_positions, lod["triangles"], selected_colors, selected_uvs
                    )
                    chunk_record["lods"][str(tier)] = {
                        "file": filename,
                        "label": label,
                        "stride": stride,
                        "vertex_count": stats["vertex_count"],
                        "triangle_count": stats["triangle_count"],
                        "bytes": stats["bytes"],
                    }

                if s.mesh_collision_enabled:
                    top_grid, width, depth, collision_origin = _resample_mesh_to_regular_top_grid(
                        world_positions, chunk.data.polygons, nx, nz
                    )
                    collision_origin = (
                        collision_origin[0], origin[1], collision_origin[2]
                    )
                    normalized_grid = [
                        [(value - float(s.sea_level_y)) / max(1e-6, float(s.height)) for value in row]
                        for row in top_grid
                    ]
                    sample_x = width / (nx - 1)
                    sample_z = depth / (nz - 1)
                    collision_voxel_size = min(
                        128.0,
                        max(float(s.mesh_collision_voxel_size), sample_x, sample_z),
                    )
                    slope_grid = []
                    for z in range(nz):
                        row = []
                        for x in range(nx):
                            left = top_grid[z][max(0, x - 1)]
                            right = top_grid[z][min(nx - 1, x + 1)]
                            down = top_grid[max(0, z - 1)][x]
                            up = top_grid[min(nz - 1, z + 1)][x]
                            gx = (right - left) / (sample_x * (2 if 0 < x < nx - 1 else 1))
                            gz = (up - down) / (sample_z * (2 if 0 < z < nz - 1 else 1))
                            row.append(min(1.0, math.atan(math.sqrt(gx * gx + gz * gz)) / (math.pi * 0.5)))
                        slope_grid.append(row)
                    geology = build_geology_features(
                        normalized_grid, slope_grid, width, depth, collision_origin[0], collision_origin[2],
                        float(s.height), sea_level_y=float(s.sea_level_y), seed=int(s.seed),
                        cave_count=int(s.cave_count), cave_radius_studs=float(s.cave_radius_studs),
                        overhang_density=float(s.overhang_density), overhang_length_studs=float(s.overhang_length_studs), pixel_centers=False,
                    )
                    cave_segments = list(geology.get("cave_segments", []))
                    chunk_manual_caves = clip_cave_segments_to_rect(
                        manual_cave_segments,
                        collision_origin[0] - width * 0.5, collision_origin[2] - depth * 0.5,
                        collision_origin[0] + width * 0.5, collision_origin[2] + depth * 0.5,
                    )
                    if len(cave_segments) + len(chunk_manual_caves) > 96:
                        raise ValueError(
                            "%s has too many cave segments; simplify authored curves or reduce generated cave count"
                            % chunk.name
                        )
                    cave_segments.extend(chunk_manual_caves)
                    # Open one vertical entrance from the surface to the first node of each
                    # network. The same signed-volume extraction carves the entrance and tunnels.
                    first_nodes = {}
                    for segment in cave_segments:
                        network = segment.get("network")
                        if network not in first_nodes:
                            first_nodes[network] = segment["start"]
                    minimum_x = collision_origin[0] - width * 0.5
                    minimum_z = collision_origin[2] - depth * 0.5
                    for network, start in first_nodes.items():
                        gx = max(0.0, min(nx - 1.0, (float(start[0]) - minimum_x) / sample_x))
                        gz = max(0.0, min(nz - 1.0, (float(start[2]) - minimum_z) / sample_z))
                        x0, z0 = int(math.floor(gx)), int(math.floor(gz))
                        x1, z1 = min(nx - 1, x0 + 1), min(nz - 1, z0 + 1)
                        tx, tz = gx - x0, gz - z0
                        top = top_grid[z0][x0] * (1.0 - tx) + top_grid[z0][x1] * tx
                        bottom = top_grid[z1][x0] * (1.0 - tx) + top_grid[z1][x1] * tx
                        surface_y = top * (1.0 - tz) + bottom * tz
                        if surface_y > float(start[1]) + 2.0:
                            cave_segments.append({
                                "start": [float(start[0]), surface_y + collision_voxel_size * 0.5, float(start[2])],
                                "end": list(start),
                                "radius": max(4.0, float(s.cave_radius_studs)),
                                "network": network,
                            })
                    volume_pieces, collision_voxel_size = build_collision_volume(
                        top_grid, width, depth, collision_origin,
                        bottom_depth_studs=float(s.mesh_collision_bottom_depth),
                        voxel_size_studs=collision_voxel_size,
                        cave_segments=cave_segments,
                        cave_chambers=geology.get("cave_chambers", []),
                        overhangs=geology.get("overhangs", []),
                        return_metadata=True,
                    )
                    if len(volume_pieces) > MAX_COLLISION_PIECES_PER_CHUNK:
                        raise ValueError(
                            "%s produced %d collision pieces; the Studio limit is %d" %
                            (chunk.name, len(volume_pieces), MAX_COLLISION_PIECES_PER_CHUNK)
                        )
                    collision_records = []
                    for piece_index, piece in enumerate(volume_pieces):
                        filename = "%s_Chunk_%04d_Collision_%03d.meshbin" % (safe_prefix, index, piece_index)
                        stats = write_mesh_binary(
                            os.path.join(self.directory, filename),
                            piece["vertices"], piece["triangles"], piece["colors"]
                        )
                        collision_records.append({
                            "file": filename,
                            "piece_index": piece_index,
                            "vertex_count": stats["vertex_count"],
                            "triangle_count": stats["triangle_count"],
                            "bytes": stats["bytes"],
                        })
                    chunk_record["collision"] = {
                        "stride": int(s.mesh_collision_stride),
                        "voxel_size_studs": collision_voxel_size,
                        "bottom_depth_studs": float(s.mesh_collision_bottom_depth),
                        "caves_enabled": bool(cave_segments),
                        "authored_cave_segment_count": len(chunk_manual_caves),
                        "representation": "watertight signed-distance terrain volume with carved generated and authored cave centerlines, chambers and cliff shelves",
                        "piece_count": len(collision_records),
                        "pieces": collision_records,
                    }
                package_chunks.append(chunk_record)

            package = {
                "format": "RBLX Terrain Studio Mesh Chunk Package",
                "format_version": 2,
                "source_name": source.name,
                "coordinate_system": "Roblox XYZ studs; Blender X/Z/Y mapped to Roblox X/Y/Z",
                "binary_format": {
                    "magic": "RBLXMESH",
                    "version": 2,
                    "header_bytes": 20,
                    "vertex_record_bytes": 23,
                    "triangle_record_bytes": 12,
                    "position_encoding": "little-endian float32 local XYZ",
                    "color_encoding": "sRGB uint8 RGB per vertex",
                    "uv_encoding": "two little-endian float32 world-aligned X/Z coordinates per vertex",
                    "triangle_encoding": "little-endian uint32 zero-based indices; front faces point toward positive Roblox Y",
                },
                "limits": {
                    "maximum_triangles_per_mesh": MAX_MESH_TRIANGLES,
                    "maximum_horizontal_side_studs": MAX_MESH_SIDE_STUDS,
                    "maximum_mesh_chunks": MAX_MESH_CHUNKS,
                    "maximum_collision_pieces_per_chunk": MAX_COLLISION_PIECES_PER_CHUNK,
                    "maximum_environment_instances_per_tile": MAX_ENVIRONMENT_INSTANCES_PER_TILE,
                },
                "lod": {
                    "enabled": bool(s.mesh_lod_enabled),
                    "distance_tiers": [
                        {"id": 0, "name": "High", "stride": 1},
                        {"id": 1, "name": "Medium", "stride": 2},
                        {"id": 2, "name": "Low", "stride": 4},
                    ] if s.mesh_lod_enabled else [{"id": 0, "name": "High", "stride": 1}],
                    "selection": (
                        "Client-side camera-distance switching with per-chunk bounding-sphere distance and hysteresis"
                        if s.mesh_lod_enabled else
                        "Single High mesh per chunk; Roblox Automatic MeshPart render fidelity and engine SLIM/atomic streaming when enabled"
                    ),
                    "distance_switching": {
                        "medium_distance_studs": float(s.mesh_lod_medium_distance),
                        "low_distance_studs": float(s.mesh_lod_low_distance),
                        "hysteresis_studs": float(s.mesh_lod_hysteresis),
                        "update_interval_seconds": 0.20,
                    },
                },
                "collision": {
                    "enabled": bool(s.mesh_collision_enabled),
                    "stride": int(s.mesh_collision_stride),
                    "fidelity": s.mesh_collision_fidelity,
                    "representation": "watertight signed-distance terrain volume with carved cave capsules/chambers and unioned cliff shelves" if s.mesh_collision_enabled else "disabled",
                    "requested_voxel_size_studs": int(s.mesh_collision_voxel_size),
                    "adaptive_source_spacing": True,
                    "bottom_depth_studs": float(s.mesh_collision_bottom_depth),
                },
                "render": {
                    "fidelity": s.mesh_render_fidelity,
                    "cast_shadows": bool(s.mesh_cast_shadows),
                    "texture_asset_id": int(s.mesh_texture_asset_id.strip()) if s.mesh_texture_asset_id.strip() else None,
                    "texture_tile_size_studs": float(s.mesh_texture_tile_size_studs),
                    "uv_projection": "world-aligned X/Z planar projection",
                    "streaming_model_lod": "Atomic model streaming with engine SLIM when place streaming is enabled",
                },
                "chunk_count": len(package_chunks),
                "chunks": package_chunks,
            }
            with open(os.path.join(self.directory, "MeshPackage.json"), "w", encoding="utf-8") as stream:
                json.dump(package, stream, indent=2, allow_nan=False)
                stream.write("\n")
            self.report({"INFO"}, "Exported %d mesh chunks with %s LOD and %s collision to %s" % (
                len(package_chunks),
                "three-tier" if s.mesh_lod_enabled else "single-tier",
                "volumetric" if s.mesh_collision_enabled else "disabled",
                self.directory
            ))
            return {"FINISHED"}
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            self.report({"ERROR"}, "Roblox mesh export failed: %s" % exc)
            return {"CANCELLED"}


class RBLX_OT_preflight(bpy.types.Operator):
    bl_idname = "rblx_terrain.preflight"
    bl_label = "Validate Roblox Export"
    bl_description = "Check selected meshes against Roblox triangle, size, transform and material limits"
    bl_options = {"REGISTER"}
    def execute(self, context):
        objects = [obj for obj in context.selected_objects if obj.type == "MESH"]
        if not objects and context.active_object and context.active_object.type == "MESH":
            objects = [context.active_object]
        if not objects:
            self.report({"ERROR"}, "Select at least one mesh to validate")
            return {"CANCELLED"}
        errors, warnings = [], []
        try:
            palette = _palette_for_settings(context.scene.rblx_terrain)
            known_names = {entry["name"] for entry in palette["materials"]}
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, "Invalid Roblox material palette: %s" % exc)
            return {"CANCELLED"}
        for obj in objects:
            metrics = preflight_mesh_metrics(
                obj.name, obj.dimensions, triangle_count(obj.data),
                len(obj.data.materials), obj.scale, obj.matrix_basis.to_quaternion().to_euler()
            )
            errors.extend("%s: %s" % (obj.name, item) for item in metrics["errors"])
            warnings.extend("%s: %s" % (obj.name, item) for item in metrics["warnings"])
            unknown_slots = [material.name for material in obj.data.materials if material.name not in known_names]
            if unknown_slots:
                errors.append("%s: unknown Roblox material palette names: %s" % (obj.name, ", ".join(unknown_slots)))
            if not obj.data.materials:
                warnings.append("%s: no Blender material slots; RBLX_MaterialPaint is used for colormap export" % obj.name)
            if abs(float(obj.dimensions.x) / 4.0 - round(float(obj.dimensions.x) / 4.0)) > 1e-4 or abs(float(obj.dimensions.y) / 4.0 - round(float(obj.dimensions.y) / 4.0)) > 1e-4:
                warnings.append("%s: horizontal dimensions are not multiples of the 4-stud Terrain voxel size" % obj.name)
            paint_attr = obj.data.attributes.get("RBLX_MaterialPaint")
            if paint_attr is not None and (paint_attr.domain != "POINT" or paint_attr.data_type != "FLOAT_COLOR"):
                errors.append("%s: RBLX_MaterialPaint has an unsupported attribute type" % obj.name)
            elif paint_attr is not None:
                palette_colors = [
                    palette_color_linear(entry)
                    for entry in palette["materials"]
                    if entry["name"] != "Air"
                ]
                step = max(1, len(paint_attr.data) // 50000)
                distant_colors = 0
                sampled = 0
                for index in range(0, len(paint_attr.data), step):
                    color = paint_attr.data[index].color
                    nearest = min(
                        sum((float(color[channel]) - candidate[channel]) ** 2 for channel in range(3))
                        for candidate in palette_colors
                    )
                    sampled += 1
                    if nearest > 0.12 * 0.12:
                        distant_colors += 1
                if distant_colors:
                    warnings.append(
                        "%s: %d/%d sampled paint vertices are not close to a palette color; export will quantize them to the nearest key"
                        % (obj.name, distant_colors, sampled)
                    )
        if errors:
            self.report({"ERROR"}, "Roblox preflight failed: %d error(s), %d warning(s)" % (len(errors), len(warnings)))
            print("RBLX Terrain Studio preflight errors:", *errors, sep="\\n- ")
            return {"CANCELLED"}
        if warnings:
            self.report({"WARNING"}, "Preflight passed with %d warning(s); see console" % len(warnings))
            print("RBLX Terrain Studio preflight warnings:", *warnings, sep="\\n- ")
        else:
            self.report({"INFO"}, "Roblox mesh preflight passed for %d mesh(es)" % len(objects))
        return {"FINISHED"}

from .preview_ops import CLASSES as PREVIEW_CLASSES
from .shaping_ops import CLASSES as SHAPING_CLASSES

CLASSES = (RBLXTerrainSettings, RBLX_OT_generate, RBLX_OT_export_heightmap, RBLX_OT_export_roblox_package, RBLX_OT_export_mesh_package, RBLX_OT_set_paint_brush, RBLX_OT_set_biome_paint_brush, RBLX_OT_mark_cave_paths, RBLX_OT_chunk_mesh, RBLX_OT_preflight) + PREVIEW_CLASSES + SHAPING_CLASSES
