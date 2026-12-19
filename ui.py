# SPDX-License-Identifier: MIT
"""Searchable, collapsible sidebar interface for RBLX Terrain Studio."""

from functools import lru_cache

import bpy

from .operators import (
    CLASSES,
    prepare_auto_regeneration_callbacks,
    register_auto_regeneration_handlers,
    unregister_auto_regeneration_handlers,
)
from .blender_compat import register_classes, unregister_classes
from .world_designer import (
    CLASSES as WORLD_DESIGNER_CLASSES,
    RBLX_PG_WorldRegion,
    iter_world_region_objects,
)
from .hydrology_ops import CLASSES as HYDROLOGY_CLASSES
from .layer_ops import CLASSES as LAYER_CLASSES, ensure_default_layer_stack, RBLX_PG_TerrainLayer
from .landform_ops import CLASSES as LANDFORM_CLASSES, RBLX_PG_LandformGuide
from .analysis_ops import (
    CLASSES as ANALYSIS_CLASSES,
    RBLX_PG_AnalysisSettings,
    draw_terrain_analysis_controls,
)
from .preset_ops import CLASSES as PRESET_CLASSES, RBLX_PG_TerrainPresetSettings, draw_terrain_preset_panel


# Each feature group is a native Blender layout panel. Keeping the descriptions
# and aliases alongside the controls makes the search index easy to maintain.
_SECTIONS = (
    {
        "id": "terrain_presets",
        "title": "Terrain Presets & Asset Library",
        "icon": "ASSET_MANAGER",
        "keywords": (
            "preset", "presets", "asset library", "asset browser", "mountain formation",
            "river configuration", "lake configuration", "regional terrain",
            "biome configuration", "environment collection", "cave configuration",
            "material profile", "import json", "export json", "share preset",
        ),
        "notes": (
            "JSON presets are portable between users. The local Asset Browser library stores reusable .blend proxy objects linked to the JSON preset IDs.",
        ),
    },
    {
        "id": "procedural_layers",
        "title": "Procedural Layer Stack",
        "icon": "NODETREE",
        "keywords": (
            "layer", "layers", "stack", "non destructive", "procedural",
            "enable disable", "reorder", "duplicate", "blend", "opacity",
            "region mask", "version history", "save version", "restore version",
            "base landmass", "continental mountains", "river valleys",
            "lake basin", "thermal erosion", "biome distribution",
        ),
        "notes": (
            "The Base Landmass layer is required. Reorder the remaining layers to change their evaluation order.",
            "Sculpt offsets remain separate from the procedural stack and are reapplied after generation.",
        ),
    },
    {
        "id": "world_designer",
        "title": "World Designer",
        "icon": "WORLD",
        "keywords": (
            "world designer", "region", "regions", "boundary", "polygon",
            "bezier", "freehand", "priority", "elevation offset",
            "transition distance", "region climate", "regional biome",
            "regional noise", "region profile",
        ),
        "actions": (
            ("rblx_terrain.add_world_region", "Add Polygon Region", "MESH_CIRCLE",
             ("polygon", "boundary", "region", "create")),
            ("rblx_terrain.add_world_region", "Add Bezier Region", "CURVE_BEZCURVE",
             ("bezier", "curve", "boundary", "region", "create")),
            ("rblx_terrain.draw_freehand_world_region", "Draw Freehand Region", "GREASEPENCIL",
             ("freehand", "draw", "boundary", "region")),
            ("rblx_terrain.update_world_region", "Update Selected Region", "FILE_REFRESH",
             ("update", "regenerate", "selected", "region", "local")),
            ("rblx_terrain.delete_world_region", "Delete Selected Region", "TRASH",
             ("delete", "remove", "region", "restore")),
        ),
    },
    {
        "id": "world_dimensions",
        "title": "World Dimensions",
        "icon": "WORLD",
        "keywords": ("world", "size", "scale", "coordinates", "tile", "origin"),
        "properties": (
            "width", "depth", "world_span", "origin_x", "origin_y",
            "height", "sea_level_y", "ocean_depth", "resolution_mode",
            "resolution", "generation_memory_limit_mb", "generation_use_process_worker",
            "generation_memory_calibration_ratio", "generation_last_estimated_peak_mb",
            "generation_last_observed_growth_mb", "generation_last_elapsed_seconds",
            "generation_last_cache_summary", "seed",
            "measurement_style", "auto_regenerate", "auto_regenerate_delay",
        ),
    },
    {
        "id": "reference_elevation",
        "title": "Reference Elevation",
        "icon": "IMAGE_DATA",
        "keywords": (
            "reference terrain", "dem", "heightmap reference", "real world elevation",
            "srtm", "hgt", "ascii grid", "asc", "geotiff", "tif", "tiff",
            "cog", "cloud optimized geotiff", "reproject", "reprojection",
            "coordinate reference system", "crs", "mosaic", "multi tile", "georeferenced terrain",
        ),
        "properties": (
            "reference_image", "reference_blend_strength",
            "reference_height_scale", "reference_elevation_offset_studs",
        ),
        "actions": (
            ("rblx_terrain.import_reference_dem", "Import Reference DEM", "IMAGE_DATA",
             ("dem", "reference heightmap", "srtm", "hgt", "ascii grid", "asc", "real world terrain")),
        ),
        "notes": (
            "Import HGT, ESRI ASCII Grid, GeoTIFF or Cloud Optimized GeoTIFF. Select multiple files in the file browser to reproject and mosaic them into one reference image.",
            "GeoTIFF/COG and multi-source reprojection require rasterio/GDAL in Blender's Python. Set Source CRS for unreferenced rasters (including many ASCII grids); leave Target CRS blank for automatic local projected CRS selection.",
        ),
    },
    {
        "id": "cryosphere",
        "title": "Snowpack & Glacier Simulation",
        "icon": "MOD_FLUIDSIM",
        "keywords": (
            "snow", "snowpack", "snowfall", "snow melt", "degree day", "firn",
            "glacier", "ice flow", "mass balance", "cryosphere", "seasonal accumulation",
        ),
        "properties": (
            "cryosphere_enabled", "cryosphere_years",
            "cryosphere_annual_precipitation_m",
            "cryosphere_temperature_min_c", "cryosphere_temperature_max_c",
            "cryosphere_seasonal_amplitude_c",
            "cryosphere_degree_day_factor_mm_c_day",
            "cryosphere_firn_storage_mwe", "cryosphere_ice_flow_scale",
        ),
        "notes": (
            "Generation runs a monthly snowfall/melt balance, compacts persistent firn into ice, and moves ice downslope with a conservative shallow-ice flow approximation. Snow and ice are added to the visible terrain surface.",
            "This is a deterministic terrain-authoring model, not a calibrated weather forecast or a full three-dimensional Stokes glacier solver. Snow and ice depths and model mass-balance totals are written to mesh attributes and object metadata.",
        ),
    },
    {
        "id": "scree_fans",
        "title": "Editable Scree & Talus Fans",
        "icon": "MESH_CONE",
        "keywords": (
            "scree", "talus", "debris fan", "alluvial fan", "grain size",
            "sorting", "sediment", "clasts", "boulder", "gravel",
        ),
        "properties": (
            "scree_fan_min_source_slope_degrees", "scree_fan_max_count",
            "scree_fan_length_studs", "scree_fan_width_studs",
            "scree_fan_deposit_depth_studs", "scree_fan_coarse_grain_mm",
            "scree_fan_fine_grain_mm",
        ),
        "actions": (
            ("rblx_terrain.generate_scree_fans", "Generate Editable Scree Fans", "MESH_CONE",
             ("scree", "talus", "debris fan", "generate", "grain sorting")),
        ),
        "notes": (
            "Select an unchunked generated terrain mesh and generate fans. Each fan is a separate mesh inside a <Terrain>_ScreeFans collection, with editable geometry and per-point grain-size, grain-class, deposit-depth and down-fan-distance attributes.",
            "Regenerating the collection replaces its generated fan objects. Move or duplicate any fan out of the collection first to retain a custom variant.",
        ),
    },
    {
        "id": "landmass_climate",
        "title": "Landmass & Climate",
        "icon": "IMAGE_DATA",
        "keywords": ("land", "continent", "coast", "climate", "biome", "temperature", "moisture"),
        "properties": (
            "region_profile", "biome", "landmass", "continent_scale",
            "continent_power", "coastal_shelf", "edge_falloff",
            "biome_temperature_offset", "biome_moisture_offset",
            "paint_biome", "biome_paint_radius_studs", "biome_paint_strength",
        ),
        "actions": (
            ("rblx_terrain.paint_biome_transition", "Paint Biome Transition", "BRUSH_DATA",
             ("biome", "paint", "transition")),
        ),
    },
    {
        "id": "terrain_structure",
        "title": "Terrain Structure",
        "icon": "MESH_DATA",
        "keywords": ("terrain", "noise", "surface", "relief", "hills", "detail", "plateau"),
        "properties": (
            "macro_amplitude", "hills_amplitude", "detail_amplitude",
            "warp_strength", "plateau_strength", "terrace_steps",
        ),
    },
    {
        "id": "mountain_systems",
        "title": "Mountain Systems",
        "icon": "MOD_DISPLACE",
        "keywords": ("mountain", "ridge", "range", "peak", "summit", "valley", "alpine"),
        "properties": (
            "mountain_amplitude", "mountain_scale", "mountain_ridge_width",
            "range_angle", "range_frequency", "valley_strength",
        ),
    },
    {
        "id": "landform_sculpting",
        "title": "Advanced Landform Sculpting",
        "icon": "MOD_DISPLACE",
        "keywords": (
            "landform", "large scale sculpt", "ridge generator", "mountain ridge",
            "branching spurs", "mountain massif", "peaks", "saddles", "valley generator",
            "plateau generator", "cliff generator", "escarpment", "glacier", "ice field", "ice-field", "cirque",
            "moraine", "volcano", "crater", "lava field", "barrier", "mountain wall",
            "editable guide", "landform guide",
        ),
        "actions": (
            ("rblx_terrain.add_landform_guide", "Add Landform Guide", "CURVE_BEZCURVE",
             ("create", "ridge", "massif", "valley", "plateau", "cliff", "glacier", "volcano", "barrier")),
            ("rblx_terrain.update_landform_from_guide", "Update Terrain from Guide", "FILE_REFRESH",
             ("update", "rebuild", "regenerate", "apply", "guide")),
            ("rblx_terrain.remove_landform_guide", "Remove Landform", "TRASH",
             ("remove", "delete", "reverse", "guide")),
        ),
        "notes": (
            "Select the guide and every affected unchunked terrain tile before updating or removing it.",
            "Move/edit the curve or change its per-guide settings, then update it. Other edit layers are preserved.",
        ),
    },
    {
        "id": "erosion_drainage",
        "title": "Erosion & Drainage",
        "icon": "MOD_FLUID",
        "keywords": ("erosion", "water", "river", "drainage", "hydraulic", "thermal", "sediment", "runoff"),
        "properties": (
            "erosion_iterations", "erosion_rain", "erosion_capacity",
            "erosion_deposition", "erosion_inertia", "erosion_evaporation",
            "erosion_min_slope", "river_strength", "river_threshold",
            "thermal_iterations", "thermal_talus", "thermal_strength",
            "scree_enabled", "scree_iterations", "scree_talus_angle_degrees",
            "scree_strength",
        ),
        "actions": (
            ("rblx_terrain.connected_erosion", "Run Connected Erosion", "MOD_FLUID",
             ("erosion", "drainage", "hydraulic", "thermal", "river")),
        ),
        "notes": (
            "Connected erosion edits selected adjoining, unchunked terrain tiles as one field.",
        ),
    },
    {
        "id": "materials_biomes_strata",
        "title": "Materials, Biomes & Strata",
        "icon": "BRUSH_DATA",
        "keywords": ("material", "paint", "palette", "surface", "strata", "soil", "rock", "albedo", "texture", "uv", "roughness", "metalness", "normal map"),
        "properties": (
            "topsoil_depth_studs", "subsoil_depth_studs", "surface_season",
            "surface_geology_profile", "surface_variation_strength",
            "surface_blend_strength", "surface_water_proximity_studs",
            "paint_material", "albedo_paint_color",
        ),
        "actions": (
            ("rblx_terrain.set_paint_brush", "Set Material Paint Brush", "BRUSH_DATA",
             ("material", "paint", "vertex color", "palette")),
            ("rblx_terrain.set_albedo_paint_brush", "Use Free Albedo Brush", "BRUSH_DATA",
             ("albedo", "base color", "rgb paint", "free color", "texture painting")),
            ("rblx_terrain.set_pbr_paint_brush", "Use PBR Paint Layer", "BRUSH_DATA",
             ("pbr", "roughness", "metalness", "normal strength", "material properties", "vertex paint")),
        ),
        "notes": (
            "Automatic surfaces blend two palette materials from elevation, slope, aspect, curvature, moisture, geology, soil, erosion, vegetation and season.",
            "Blender mesh exports use continuous color and PBR blends. Native Terrain uses deterministic dithering between exact Roblox palette colors.",
            "Use the PBR Paint Layer to independently paint roughness (R), metalness (G) and normal strength (B); the automatic palette-derived values remain the starting point and artist edits survive compatible terrain regeneration.",
            "The Free Albedo Brush paints arbitrary RGB values without palette quantization. Use the active UV map and authored image fields in Output & Roblox Export to export a hand-painted base-color texture.",
            "Optional authored albedo, tangent normal, roughness and metalness images override the generated maps. Data maps should use Non-Color space; the normal texture must use Roblox OpenGL tangent-space convention.",
            "Material paint controls native Terrain palette keys; free albedo and PBR image maps affect MeshPart texture sidecars only.",
        ),
    },
    {
        "id": "caves_overhangs",
        "title": "Caves & Overhangs",
        "icon": "MESH_CUBE",
        "keywords": ("cave", "cavern", "tunnel", "chamber", "overhang", "cliff", "ledge", "underground"),
        "properties": (
            "cave_count", "cave_radius_studs", "overhang_density",
            "overhang_length_studs", "manual_cave_radius_studs",
            "manual_cave_length_studs",
        ),
        "actions": (
            ("rblx_terrain.add_manual_cave_graph", "Add Editable Cave Graph", "CURVE_DATA",
             ("cave", "tunnel", "manual", "curve")),
            ("rblx_terrain.add_manual_cave_chamber", "Add Cave Chamber", "MESH_UVSPHERE",
             ("cave", "chamber", "manual", "underground")),
        ),
        "notes": (
            "Place the 3D cursor underground before adding a cave graph or chamber.",
        ),
    },
    {
        "id": "environment",
        "title": "Environmental Generation",
        "icon": "OUTLINER_OB_GROUP_INSTANCE",
        "keywords": ("environment", "vegetation", "tree", "forest", "rock", "grass", "scatter", "ecology", "lod", "asset collection", "asset keys", "asset browser"),
        "properties": (
            "environment_enabled", "environment_asset_keys", "tree_density", "tree_spacing_studs",
            "rock_density", "rock_spacing_studs", "vegetation_density",
            "vegetation_spacing_studs",
            "environment_debris_density", "environment_debris_spacing_studs",
            "environment_riverbank_density", "environment_riverbank_spacing_studs",
            "environment_ice_density", "environment_ice_spacing_studs",
            "environment_min_scale",
            "environment_max_scale", "environment_max_instances_per_tile",
            "environment_collision_enabled", "environment_collision_use_3d_bounds",
            "environment_collision_margin_studs",
            "environment_ecology_enabled", "environment_runtime_ecology_enabled",
            "environment_ecology_years",
            "environment_soil_fertility", "environment_seasonal_variability",
            "environment_fire_return_interval", "environment_seed_dispersal_enabled",
            "environment_seed_dispersal_probability",
            "environment_seed_dispersal_distance",
            "environment_seed_dispersal_generations", "environment_max_seedlings",
            "environment_lod_enabled", "environment_lod_medium_distance",
            "environment_lod_low_distance", "environment_lod_hysteresis",
        ),
        "notes": (
            "Custom templates are resolved from the asset keys in the exported environment manifest.",
        ),
    },
    {
        "id": "site_shaping",
        "title": "Roads, Rivers & Site Shaping",
        "icon": "CURVE_BEZCURVE",
        "keywords": (
            "site", "shaping", "road", "river", "channel", "path", "building",
            "pad", "brush", "sculpt", "hydrology", "rainfall", "runoff", "flow",
            "watershed", "basin", "stream order", "accumulation", "tributary",
            "waterfall", "lake outlet", "spillway", "shoreline", "tidal flat",
            "coastal", "beach", "offshore island", "water surface", "water volume",
        ),
        "properties": (
            "pad_width_studs", "pad_depth_studs", "pad_falloff_studs",
            "curve_kind", "curve_width_studs", "curve_surface_offset_studs",
            "river_depth_studs", "road_shoulder_studs", "road_crown_studs",
            "road_max_grade_percent", "road_vertical_curve_length_studs",
            "river_bank_studs", "river_discharge_m3_s", "river_manning_roughness",
            "river_time_step_seconds", "river_simulation_steps",
            "river_sediment_capacity", "river_erosion_rate_m_per_hour",
            "river_deposition_rate_m_per_hour", "surface_rainfall_mm_per_hour",
            "surface_infiltration_mm_per_hour", "surface_hydrology_duration_seconds",
            "surface_hydrology_time_step_seconds", "surface_hydrology_roughness",
            "surface_hydrology_sediment_capacity",
            "surface_hydrology_erosion_mm_per_hour",
            "surface_hydrology_deposition_mm_per_hour",
            "surface_hydrology_open_boundary",
            "hydrology_channel_threshold_cells", "hydrology_minimum_stream_order",
            "hydrology_channel_width_studs", "hydrology_channel_depth_studs",
            "hydrology_valley_width_studs", "hydrology_valley_depth_studs",
            "hydrology_water_base_depth_studs", "hydrology_water_depth_scale_studs",
            "hydrology_waterfall_drop_threshold_studs",
            "hydrology_create_water_geometry", "hydrology_overland_water_minimum_depth_m",
            "coastal_beach_width_studs", "coastal_beach_height_studs",
            "coastal_tidal_flat_width_studs", "coastal_tidal_flat_depth_studs",
            "coastal_cliff_band_width_studs", "coastal_cliff_lip_height_studs",
            "coastal_island_spacing_studs", "coastal_island_radius_studs",
            "coastal_island_peak_height_studs", "coastal_generate_islands",
            "coastal_boundary_is_shore",
            "deform_mode", "deform_radius_studs", "deform_strength_studs",
            "deform_falloff", "deform_smooth_factor",
        ),
        "actions": (
            ("rblx_terrain.flatten_building_pad", "Flatten Building Pad", "MESH_CUBE",
             ("building", "pad", "flatten", "site")),
            ("rblx_terrain.style_curve", "Style Road / River Curve", "CURVE_DATA",
             ("road", "river", "curve", "style")),
            ("rblx_terrain.conform_curve", "Conform Curve to Terrain", "CURVE_DATA",
             ("road", "river", "curve", "conform")),
            ("rblx_terrain.simulate_2d_surface_hydrology", "Run 2D Surface Hydrology", "MOD_FLUID",
             ("water", "rainfall", "runoff", "flow", "sediment", "river")),
            ("rblx_terrain.analyze_watersheds", "Analyze Watersheds", "MOD_FLUID",
             ("watershed", "basin", "divide", "flow accumulation", "drainage analysis")),
            ("rblx_terrain.generate_river_network", "Generate Automatic River Network", "CURVE_DATA",
             ("river", "tributary", "stream order", "automatic", "network", "valley")),
            ("rblx_terrain.generate_lake_river_network", "Generate Lake Outlet & River Network", "OUTLINER_OB_CURVE",
             ("lake", "outlet", "spillway", "downstream", "river network")),
            ("rblx_terrain.shape_coastal_systems", "Shape Coastal Systems", "MOD_OCEAN",
             ("coast", "beach", "tidal flat", "cliff", "offshore island", "shoreline")),
            ("rblx_terrain.refresh_lake_surfaces", "Refresh Lake Shorelines & Islands", "FILE_REFRESH",
             ("lake", "shoreline", "water surface", "lake island")),
            ("rblx_terrain.export_hydrology_package", "Export Hydrology Water Package", "EXPORT",
             ("water", "hydrology", "waterfall", "river volume", "mesh", "export", "roblox")),
            ("rblx_terrain.apply_path_shaping", "Apply Road / River to Terrain", "MOD_BUILD",
             ("road", "river", "channel", "carve", "path")),
            ("rblx_terrain.deform_terrain_brush", "Apply Terrain Deformation Brush", "SCULPTMODE_HLT",
             ("sculpt", "brush", "raise", "lower", "smooth", "flatten")),
        ),
        "notes": (
            "For connected edits, select all adjoining unchunked terrain tiles before applying.",
        ),
    },
    {
        "id": "preview_analysis",
        "title": "Interactive Analysis & Visualization",
        "icon": "VIEW_CAMERA",
        "keywords": ("preview", "analysis", "interactive analysis", "visualization", "analysis overlay", "voxel", "slope", "steep", "scale", "character", "elevation heatmap", "flow accumulation", "watershed", "biome overlay", "material overlay", "contours", "cross-section", "water depth", "statistics", "terrain statistics", "export size"),
        "actions": (
            ("rblx_terrain.create_lightweight_preview", "Create Adaptive World Preview", "MESH_DATA",
             ("preview", "large world", "decimate", "low resolution", "fast preview")),
            ("rblx_terrain.create_voxel_preview", "Create 4-Stud Terrain Preview", "MESH_CUBE",
             ("preview", "voxel", "surface")),
            ("rblx_terrain.toggle_slope_overlay", "Toggle Steep-Slope Overlay", "MOD_SMOOTH",
             ("slope", "steep", "analysis", "overlay")),
            ("rblx_terrain.create_scale_dummy", "Create Character Scale Dummy", "ARMATURE_DATA",
             ("scale", "character", "humanoid", "dummy")),
            ("rblx_terrain.create_analysis_overlay", "Create / Refresh Analysis Overlay", "SHADING_TEXTURE",
             ("heatmap", "elevation overlay", "slope overlay", "flow overlay", "watershed", "biome overlay", "material overlay", "water depth")),
            ("rblx_terrain.create_contour_overlay", "Generate Contour Lines", "MOD_WIREFRAME",
             ("contours", "contour interval", "elevation lines")),
            ("rblx_terrain.create_terrain_cross_section", "Cross-section from Selected Curve", "EMPTY_AXIS",
             ("cross-section", "profile", "elevation profile", "stratigraphy")),
            ("rblx_terrain.update_analysis_statistics", "Refresh Terrain Statistics", "FILE_REFRESH",
             ("statistics", "mesh resolution", "sample count", "export estimate")),
            ("rblx_terrain.clear_analysis_visuals", "Clear Analysis Visuals", "TRASH",
             ("clear overlays", "remove analysis", "remove contours", "clear cross-section")),
        ),
    },
    {
        "id": "output_export",
        "title": "Output & Roblox Export",
        "icon": "EXPORT",
        "keywords": ("output", "export", "roblox", "package", "mesh", "chunks", "lod", "collision", "heightmap"),
        "properties": (
            "output_name", "smooth_shading", "tile_size_studs",
            "palette_file", "package_directory",
            "mesh_albedo_image", "mesh_albedo_layer2_image",
            "mesh_albedo_layer2_mask", "mesh_albedo_layer2_opacity",
            "mesh_albedo_layer3_image", "mesh_albedo_layer3_mask",
            "mesh_albedo_layer3_opacity",
            "mesh_albedo_layer4_image", "mesh_albedo_layer4_mask",
            "mesh_albedo_layer4_opacity",
            "mesh_albedo_layer5_image", "mesh_albedo_layer5_mask",
            "mesh_albedo_layer5_opacity",
            "mesh_albedo_layer6_image", "mesh_albedo_layer6_mask",
            "mesh_albedo_layer6_opacity",
            "mesh_albedo_layer7_image", "mesh_albedo_layer7_mask",
            "mesh_albedo_layer7_opacity",
            "mesh_albedo_layer8_image", "mesh_albedo_layer8_mask",
            "mesh_albedo_layer8_opacity",
            "mesh_normal_image", "mesh_roughness_image", "mesh_metalness_image",
            "mesh_normal_overlay_image", "mesh_normal_overlay_mask", "mesh_normal_overlay_opacity",
            "mesh_roughness_overlay_image", "mesh_roughness_overlay_mask", "mesh_roughness_overlay_opacity",
            "mesh_metalness_overlay_image", "mesh_metalness_overlay_mask", "mesh_metalness_overlay_opacity",
            "mesh_normal_overlay2_image", "mesh_normal_overlay2_mask",
            "mesh_normal_overlay2_opacity",
            "mesh_normal_overlay3_image", "mesh_normal_overlay3_mask",
            "mesh_normal_overlay3_opacity",
            "mesh_roughness_overlay2_image", "mesh_roughness_overlay2_mask",
            "mesh_roughness_overlay2_opacity",
            "mesh_roughness_overlay3_image", "mesh_roughness_overlay3_mask",
            "mesh_roughness_overlay3_opacity",
            "mesh_metalness_overlay2_image", "mesh_metalness_overlay2_mask",
            "mesh_metalness_overlay2_opacity",
            "mesh_metalness_overlay3_image", "mesh_metalness_overlay3_mask",
            "mesh_metalness_overlay3_opacity",
            "mesh_lod_enabled",
            "mesh_lod_medium_distance", "mesh_lod_low_distance",
            "mesh_lod_hysteresis", "mesh_collision_enabled",
            "mesh_collision_voxel_size", "mesh_collision_bottom_depth",
            "mesh_collision_fidelity", "mesh_collision_precision", "mesh_render_fidelity", "mesh_cast_shadows",
            "export_include_caves", "export_include_water", "environment_enabled",
        ),
        "actions": (
            ("rblx_terrain.estimate_generation", "Estimate Generation Memory", "INFO",
             ("memory", "ram", "estimate", "generation preflight", "resolution")),
            ("rblx_terrain.generate", "Generate Terrain", "MESH_GRID",
             ("generate", "create", "build", "terrain")),
            ("rblx_terrain.preview_roblox_export", "Preview Roblox World Export", "VIEW_CAMERA",
             ("preview", "tile grid", "world export preview", "tile selection", "size estimate", "memory estimate")),
            ("rblx_terrain.export_roblox_package", "Export Complete Roblox World Package", "EXPORT",
             ("export", "roblox", "terrain", "water", "waterfall", "caves", "package", "handoff")),
            ("rblx_terrain.validate_export_package", "Validate Existing Export Package", "CHECKMARK",
             ("audit", "missing tile", "mismatched tile", "integrity", "report", "package validation")),
            ("rblx_terrain.preflight", "Validate Selected Roblox Meshes", "CHECKMARK",
             ("validate", "preflight", "roblox", "mesh", "export")),
            ("rblx_terrain.chunk_mesh", "Create Roblox Mesh Chunks", "MOD_DECIM",
             ("mesh", "chunk", "split", "lod")),
            ("rblx_terrain.export_mesh_package", "Export Roblox Mesh Package", "EXPORT",
             ("mesh", "export", "collision", "lod")),
            ("rblx_terrain.export_heightmap", "Export Preview Heightmap", "IMAGE",
             ("heightmap", "png", "preview", "export")),
        ),
        "notes": (
            "Terrain heightmaps use 4 studs per pixel and are split into Roblox-safe tiles.",
        ),
    },
)



# Workspaces reduce the sidebar to a small set of task-oriented destinations.
# Search deliberately remains global so a control is always discoverable.
_WORKSPACES = (
    (
        "CREATE", "Create", "WORLD",
        "Set world size, shape and procedural terrain.",
        (
            "world_dimensions", "reference_elevation", "landmass_climate",
            "terrain_structure", "mountain_systems", "cryosphere", "scree_fans",
        ),
    ),
    (
        "SHAPE", "Shape", "SCULPTMODE_HLT",
        "Edit regions, layers, drainage, paths and landforms.",
        (
            "world_designer", "procedural_layers", "landform_sculpting",
            "erosion_drainage", "site_shaping", "caves_overhangs",
        ),
    ),
    (
        "SURFACE", "Surface", "BRUSH_DATA",
        "Tune materials, biomes and environmental placement.",
        ("materials_biomes_strata", "environment"),
    ),
    (
        "EXPORT", "Export", "EXPORT",
        "Preview and export Roblox terrain and mesh packages.",
        ("preview_analysis", "output_export"),
    ),
    (
        "LIBRARY", "Library", "ASSET_MANAGER",
        "Manage reusable terrain presets.",
        ("terrain_presets",),
    ),
)
_WORKSPACE_BY_ID = {item[0]: item for item in _WORKSPACES}

# High-frequency setup controls stay visible above the workspace-specific panels.
# Their full settings remain searchable but are not duplicated in World Dimensions.
_QUICK_SETUP_PROPERTIES = (
    "width", "depth", "world_span", "height", "sea_level_y",
    "resolution_mode", "resolution", "seed",
    "measurement_style", "auto_regenerate", "auto_regenerate_delay",
)
_QUICK_ACCESS_ACTION_IDS = frozenset({
    "rblx_terrain.generate", "rblx_terrain.estimate_generation",
})
_ANALYSIS_PANEL_ACTION_IDS = frozenset({
    "rblx_terrain.create_analysis_overlay",
    "rblx_terrain.create_contour_overlay",
    "rblx_terrain.create_terrain_cross_section",
    "rblx_terrain.update_analysis_statistics",
    "rblx_terrain.clear_analysis_visuals",
})

# Long settings sections are split into nested, task-specific panels. Search
# results bypass these groups and show every match immediately.
_SECTION_GROUP_LABELS = {
    "world_dimensions": (
        ("footprint", "World Footprint", "WORLD"),
        ("elevation", "Elevation & Water", "IMAGE_DATA"),
        ("quality", "Resolution & Performance", "PREFERENCES"),
        ("seed", "Seed & Reproducibility", "INFO"),
    ),
    "landmass_climate": (
        ("landmass", "Landmass & Climate", "IMAGE_DATA"),
        ("biome", "Biome Overrides", "BRUSH_DATA"),
    ),
    "erosion_drainage": (
        ("hydraulic", "Hydraulic Erosion", "MOD_FLUID"),
        ("rivers", "River Drainage", "CURVE_BEZCURVE"),
        ("thermal", "Thermal Erosion", "MOD_DISPLACE"),
        ("scree", "Scree & Talus", "MESH_CONE"),
    ),
    "materials_biomes_strata": (
        ("strata", "Soil & Geological Layers", "MESH_DATA"),
        ("surface", "Surface Classification", "IMAGE_DATA"),
        ("paint", "Artist Paint Layers", "BRUSH_DATA"),
    ),
    "environment": (
        ("scatter", "Placement & Density", "OUTLINER_OB_GROUP_INSTANCE"),
        ("ecology", "Ecology & Growth", "MOD_FLUIDSIM"),
        ("collision", "Placement Collision", "MESH_CUBE"),
        ("lod", "Distance & LOD", "MODIFIER"),
    ),
    "site_shaping": (
        ("site", "Site Preparation", "MESH_CUBE"),
        ("paths", "Roads & River Paths", "CURVE_BEZCURVE"),
        ("runoff", "Rainfall & Runoff", "MOD_FLUID"),
        ("drainage", "Drainage Networks & Water", "MOD_FLUID"),
        ("coast", "Coastlines & Islands", "IMAGE_DATA"),
        ("brush", "Deformation Brush", "SCULPTMODE_HLT"),
    ),
    "output_export": (
        ("package", "Terrain Package", "EXPORT"),
        ("mesh", "Mesh Geometry & Optimization", "MESH_DATA"),
        ("albedo", "Albedo & Texture Layers", "IMAGE_DATA"),
        ("pbr", "PBR Maps & Overlays", "BRUSH_DATA"),
    ),
}


# Friendly synonyms improve search without adding duplicate controls.
_PROPERTY_ALIASES = {
    "width": ("world width", "world size", "horizontal size", "x size"),
    "depth": ("world depth", "world size", "horizontal size", "z size"),
    "world_span": ("world envelope", "noise scale", "shared world scale"),
    "origin_x": ("tile origin x", "world position x", "center x"),
    "origin_y": ("tile origin y", "world position y", "center z", "north south"),
    "height": ("vertical range", "elevation range", "altitude"),
    "sea_level_y": ("sea level", "water level", "ocean height"),
    "ocean_depth": ("ocean depth", "bathymetry"),
    "resolution_mode": ("adaptive resolution", "sample spacing", "preview density", "authoring density"),
    "generation_memory_limit_mb": ("memory estimate", "ram budget", "generation memory"),
    "resolution": ("grid resolution", "mesh density", "sample count", "vertices"),
    "seed": ("random seed", "variation", "deterministic"),
    "landmass": ("land coverage", "continent coverage"),
    "continent_scale": ("continent size", "landform scale"),
    "continent_power": ("continent shape", "landmass shape"),
    "coastal_shelf": ("coast", "beach", "shoreline"),
    "edge_falloff": ("world edge", "boundary fade"),
    "biome": ("climate profile", "climate"),
    "paint_biome": ("biome paint", "biome selection"),
    "macro_amplitude": ("macro relief", "large landforms"),
    "hills_amplitude": ("hill relief", "rolling hills"),
    "detail_amplitude": ("surface detail", "small detail"),
    "warp_strength": ("domain warp", "noise distortion"),
    "mountain_amplitude": ("mountain height", "ridge height"),
    "mountain_scale": ("ridge scale", "mountain size"),
    "mountain_ridge_width": ("ridge sharpness", "crest width"),
    "range_angle": ("range direction", "mountain direction", "ridge direction"),
    "range_frequency": ("range spacing", "ridge frequency"),
    "valley_strength": ("valley definition", "valley separation"),
    "erosion_iterations": ("hydraulic droplets", "hydraulic erosion"),
    "erosion_rain": ("erosion rain", "droplet rain"),
    "erosion_capacity": ("sediment capacity",),
    "erosion_deposition": ("sediment deposition",),
    "river_strength": ("river carving", "drainage carving"),
    "river_threshold": ("drainage accumulation threshold",),
    "thermal_iterations": ("thermal passes", "talus"),
    "scree_enabled": ("talus", "scree", "rockfall", "debris slope"),
    "scree_iterations": ("scree passes", "talus transport passes"),
    "scree_talus_angle_degrees": ("angle of repose", "talus angle", "scree angle"),
    "scree_strength": ("talus transport strength", "scree amount"),
    "reference_image": ("reference dem", "heightmap", "elevation image", "terrain reference"),
    "reference_blend_strength": ("dem blend", "reference influence", "heightmap strength"),
    "reference_height_scale": ("dem vertical relief", "reference relief scale"),
    "reference_elevation_offset_studs": ("dem elevation offset", "reference height offset"),
    "topsoil_depth_studs": ("topsoil", "soil depth"),
    "subsoil_depth_studs": ("subsoil", "soil depth"),
    "paint_material": ("material paint", "vertex paint", "palette"),
    "cave_count": ("cave networks", "tunnels"),
    "cave_radius_studs": ("cave radius", "tunnel width"),
    "overhang_density": ("cliff shelves", "ledge density"),
    "overhang_length_studs": ("overhang length", "ledge projection"),
    "tree_density": ("trees", "forest density"),
    "rock_density": ("rocks", "boulders"),
    "vegetation_density": ("grass", "shrubs", "ground cover", "flowers", "moss", "bamboo", "forest floor"),
    "environment_debris_density": ("fallen trees", "logs", "stumps", "driftwood", "natural debris"),
    "environment_debris_spacing_studs": ("deadwood spacing", "debris spacing"),
    "environment_riverbank_density": ("riparian", "riverbank plants", "reeds", "cattails", "sedge", "wetland edges"),
    "environment_riverbank_spacing_studs": ("riverbank spacing", "riparian spacing"),
    "environment_ice_density": ("snow", "glacier", "ice boulders", "ice spires", "firn"),
    "environment_ice_spacing_studs": ("ice formation spacing", "glacier debris spacing"),
    "environment_ecology_enabled": ("ecological growth", "succession"),
    "environment_seed_dispersal_enabled": ("seed dispersal", "reproduction"),
    "environment_lod_enabled": ("environment lod", "vegetation lod"),
    "river_depth_studs": ("river channel depth", "watercourse depth"),
    "river_discharge_m3_s": ("river discharge", "flow rate"),
    "surface_rainfall_mm_per_hour": ("rainfall", "runoff"),
    "surface_infiltration_mm_per_hour": ("infiltration",),
    "deform_mode": ("deformation brush", "sculpt mode"),
    "deform_radius_studs": ("brush radius", "sculpt radius"),
    "deform_strength_studs": ("brush strength", "sculpt strength"),
    "mesh_lod_enabled": ("mesh lod", "level of detail"),
    "mesh_albedo_image": ("albedo image", "base color texture", "painted texture"),
    "mesh_albedo_layer2_image": ("albedo overlay 2", "second albedo layer", "secondary base color"),
    "mesh_albedo_layer2_mask": ("albedo overlay 2 mask", "second albedo mask"),
    "mesh_albedo_layer2_opacity": ("albedo overlay 2 opacity", "second albedo strength"),
    "mesh_albedo_layer3_image": ("albedo overlay 3", "third albedo layer"),
    "mesh_albedo_layer3_mask": ("albedo overlay 3 mask", "third albedo mask"),
    "mesh_albedo_layer3_opacity": ("albedo overlay 3 opacity", "third albedo strength"),
    "mesh_albedo_layer4_image": ("albedo overlay 4", "layer 4 base color"),
    "mesh_albedo_layer4_mask": ("albedo overlay 4 mask",),
    "mesh_albedo_layer4_opacity": ("albedo overlay 4 opacity",),
    "mesh_albedo_layer5_image": ("albedo overlay 5", "layer 5 base color"),
    "mesh_albedo_layer5_mask": ("albedo overlay 5 mask",),
    "mesh_albedo_layer5_opacity": ("albedo overlay 5 opacity",),
    "mesh_albedo_layer6_image": ("albedo overlay 6", "layer 6 base color"),
    "mesh_albedo_layer6_mask": ("albedo overlay 6 mask",),
    "mesh_albedo_layer6_opacity": ("albedo overlay 6 opacity",),
    "mesh_albedo_layer7_image": ("albedo overlay 7", "layer 7 base color"),
    "mesh_albedo_layer7_mask": ("albedo overlay 7 mask",),
    "mesh_albedo_layer7_opacity": ("albedo overlay 7 opacity",),
    "mesh_albedo_layer8_image": ("albedo overlay 8", "layer 8 base color"),
    "mesh_albedo_layer8_mask": ("albedo overlay 8 mask",),
    "mesh_albedo_layer8_opacity": ("albedo overlay 8 opacity",),
    "mesh_normal_overlay_image": ("normal overlay", "normal layer"),
    "mesh_normal_overlay_mask": ("normal overlay mask",),
    "mesh_normal_overlay_opacity": ("normal overlay opacity",),
    "mesh_roughness_overlay_image": ("roughness overlay", "roughness layer"),
    "mesh_roughness_overlay_mask": ("roughness overlay mask",),
    "mesh_roughness_overlay_opacity": ("roughness overlay opacity",),
    "mesh_metalness_overlay_image": ("metalness overlay", "metalness layer"),
    "mesh_metalness_overlay_mask": ("metalness overlay mask",),
    "mesh_metalness_overlay_opacity": ("metalness overlay opacity",),
    "mesh_normal_overlay2_image": ("normal overlay 2", "normal layer 2"),
    "mesh_normal_overlay2_mask": ("normal overlay 2 mask",),
    "mesh_normal_overlay2_opacity": ("normal overlay 2 opacity",),
    "mesh_normal_overlay3_image": ("normal overlay 3", "normal layer 3"),
    "mesh_normal_overlay3_mask": ("normal overlay 3 mask",),
    "mesh_normal_overlay3_opacity": ("normal overlay 3 opacity",),
    "mesh_roughness_overlay2_image": ("roughness overlay 2", "roughness layer 2"),
    "mesh_roughness_overlay2_mask": ("roughness overlay 2 mask",),
    "mesh_roughness_overlay2_opacity": ("roughness overlay 2 opacity",),
    "mesh_roughness_overlay3_image": ("roughness overlay 3", "roughness layer 3"),
    "mesh_roughness_overlay3_mask": ("roughness overlay 3 mask",),
    "mesh_roughness_overlay3_opacity": ("roughness overlay 3 opacity",),
    "mesh_metalness_overlay2_image": ("metalness overlay 2", "metalness layer 2"),
    "mesh_metalness_overlay2_mask": ("metalness overlay 2 mask",),
    "mesh_metalness_overlay2_opacity": ("metalness overlay 2 opacity",),
    "mesh_metalness_overlay3_image": ("metalness overlay 3", "metalness layer 3"),
    "mesh_metalness_overlay3_mask": ("metalness overlay 3 mask",),
    "mesh_metalness_overlay3_opacity": ("metalness overlay 3 opacity",),
    "mesh_normal_image": ("normal texture", "tangent normal"),
    "mesh_roughness_image": ("roughness texture"),
    "mesh_metalness_image": ("metalness texture", "metallic map"),
    "mesh_collision_enabled": ("mesh collision", "collision volume"),
    "mesh_collision_voxel_size": ("collision resolution",),
    "mesh_collision_fidelity": ("collision fidelity",),
    "mesh_collision_precision": ("tunable collision precision",),
    "mesh_render_fidelity": ("render fidelity",),
    "mesh_cast_shadows": ("mesh shadows",),
}


# These controls remain visible while inactive, but are dimmed until their
# parent feature is enabled. This makes dependencies discoverable in search.
_PROPERTY_ENABLE_RULES = {
    "tree_density": ("environment_enabled",),
    "tree_spacing_studs": ("environment_enabled",),
    "rock_density": ("environment_enabled",),
    "rock_spacing_studs": ("environment_enabled",),
    "vegetation_density": ("environment_enabled",),
    "vegetation_spacing_studs": ("environment_enabled",),
    "environment_debris_density": ("environment_enabled",),
    "environment_debris_spacing_studs": ("environment_enabled",),
    "environment_riverbank_density": ("environment_enabled",),
    "environment_riverbank_spacing_studs": ("environment_enabled",),
    "environment_ice_density": ("environment_enabled",),
    "environment_ice_spacing_studs": ("environment_enabled",),
    "environment_min_scale": ("environment_enabled",),
    "environment_max_scale": ("environment_enabled",),
    "environment_max_instances_per_tile": ("environment_enabled",),
    "environment_collision_enabled": ("environment_enabled",),
    "environment_collision_use_3d_bounds": ("environment_enabled", "environment_collision_enabled"),
    "environment_collision_margin_studs": ("environment_enabled", "environment_collision_enabled"),
    "environment_ecology_enabled": ("environment_enabled",),
    "environment_ecology_years": ("environment_enabled", "environment_ecology_enabled"),
    "environment_soil_fertility": ("environment_enabled", "environment_ecology_enabled"),
    "environment_seasonal_variability": ("environment_enabled", "environment_ecology_enabled"),
    "environment_fire_return_interval": ("environment_enabled", "environment_ecology_enabled"),
    "environment_seed_dispersal_enabled": ("environment_enabled", "environment_ecology_enabled"),
    "environment_seed_dispersal_probability": ("environment_enabled", "environment_ecology_enabled", "environment_seed_dispersal_enabled"),
    "environment_seed_dispersal_distance": ("environment_enabled", "environment_ecology_enabled", "environment_seed_dispersal_enabled"),
    "environment_seed_dispersal_generations": ("environment_enabled", "environment_ecology_enabled", "environment_seed_dispersal_enabled"),
    "environment_max_seedlings": ("environment_enabled", "environment_ecology_enabled", "environment_seed_dispersal_enabled"),
    "environment_lod_enabled": ("environment_enabled",),
    "environment_lod_medium_distance": ("environment_enabled", "environment_lod_enabled"),
    "environment_lod_low_distance": ("environment_enabled", "environment_lod_enabled"),
    "environment_lod_hysteresis": ("environment_enabled", "environment_lod_enabled"),
    "mesh_lod_medium_distance": ("mesh_lod_enabled",),
    "mesh_lod_low_distance": ("mesh_lod_enabled",),
    "mesh_lod_hysteresis": ("mesh_lod_enabled",),
    "mesh_collision_voxel_size": ("mesh_collision_enabled",),
    "mesh_collision_bottom_depth": ("mesh_collision_enabled",),
    "mesh_collision_fidelity": ("mesh_collision_enabled",),
    "mesh_collision_precision": ("mesh_collision_enabled", ("mesh_collision_fidelity", "TUNABLE")),
    "deform_smooth_factor": (("deform_mode", "SMOOTH"),),
}


# Static property labels and aliases are expensive to reconstruct from Blender's
# RNA API on every keystroke. Cache them by RNA schema and reuse normalized text.
_PROPERTY_LABEL_CACHE = {}
_SEARCH_INDEX_CACHE = {}


@lru_cache(maxsize=8192)
def _normalize_search_text(value):
    return str(value or "").replace("_", " ").replace("-", " ").casefold()


@lru_cache(maxsize=512)
def _query_terms(query):
    return tuple(
        _normalize_search_text(word)
        for word in str(query or "").split()
        if word
    )


def _matches_search_blob(terms, searchable_text):
    return not terms or all(term in searchable_text for term in terms)


def _matches_query(query, *values):
    """Match every query word against the combined searchable labels."""
    terms = _query_terms(query)
    if not terms:
        return True
    haystack = " ".join(
        _normalize_search_text(value) for value in values if value
    )
    return _matches_search_blob(terms, haystack)


def _settings_rna_identifier(settings):
    rna = getattr(settings, "bl_rna", None)
    return getattr(rna, "identifier", type(settings).__qualname__)


def _property_label(settings, identifier):
    cache_key = (_settings_rna_identifier(settings), str(identifier))
    cached = _PROPERTY_LABEL_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        descriptor = settings.bl_rna.properties.get(identifier)
        label = descriptor.name if descriptor is not None else identifier
    except (AttributeError, TypeError):
        label = identifier
    _PROPERTY_LABEL_CACHE[cache_key] = label
    return label


def _build_search_index(settings):
    sections = {}
    property_texts = {}
    for section in _SECTIONS:
        section_properties = []
        for identifier in section.get("properties", ()):
            searchable_text = _normalize_search_text(" ".join((
                identifier,
                _property_label(settings, identifier),
                *_PROPERTY_ALIASES.get(identifier, ()),
            )))
            section_properties.append((identifier, searchable_text))
            property_texts[identifier] = searchable_text

        section_actions = []
        for action in section.get("actions", ()):
            operator_id, label, _icon, keywords = action
            searchable_text = _normalize_search_text(" ".join((
                operator_id, label, *keywords,
            )))
            section_actions.append((action, searchable_text))

        sections[section["id"]] = {
            "title": _normalize_search_text(section["title"]),
            "properties": tuple(section_properties),
            "actions": tuple(section_actions),
        }
    return {"sections": sections, "property_texts": property_texts}


def _search_index_for(settings):
    schema_id = _settings_rna_identifier(settings)
    index = _SEARCH_INDEX_CACHE.get(schema_id)
    if index is None:
        index = _build_search_index(settings)
        _SEARCH_INDEX_CACHE[schema_id] = index
    return index


def clear_search_caches():
    """Drop metadata caches when Blender registers or unregisters the add-on."""
    _SEARCH_INDEX_CACHE.clear()
    _PROPERTY_LABEL_CACHE.clear()
    _normalize_search_text.cache_clear()
    _query_terms.cache_clear()


def _property_matches(settings, identifier, query):
    searchable_text = _search_index_for(settings)["property_texts"].get(identifier)
    if searchable_text is None:
        searchable_text = _normalize_search_text(" ".join((
            identifier,
            _property_label(settings, identifier),
            *_PROPERTY_ALIASES.get(identifier, ()),
        )))
    return _matches_search_blob(_query_terms(query), searchable_text)


def _action_matches(action, query):
    operator_id, label, _icon, keywords = action
    searchable_text = _normalize_search_text(" ".join((operator_id, label, *keywords)))
    return _matches_search_blob(_query_terms(query), searchable_text)


def _conditions_met(settings, identifier):
    for condition in _PROPERTY_ENABLE_RULES.get(identifier, ()):
        if isinstance(condition, tuple):
            controller, expected = condition
        else:
            controller, expected = condition, True
        if getattr(settings, controller, None) != expected:
            return False
    return True


def _draw_property(layout, settings, identifier):
    row = layout.row(align=True)
    row.enabled = _conditions_met(settings, identifier)
    row.prop(settings, identifier)


def _draw_action(layout, action):
    operator_id, label, icon, _keywords = action
    layout.operator(operator_id, text=label, icon=icon)


_REGION_PROPERTY_ALIASES = {
    "enabled": ("region enabled", "toggle region"),
    "region_profile": ("terrain profile", "landform profile", "mountains", "plains", "wetlands"),
    "climate_profile": ("region climate", "regional climate", "temperature moisture"),
    "biome": ("region biome", "biome type", "regional biome"),
    "feature_type": ("regional feature", "mountain range", "lake", "swamp", "forest", "plateau", "coastline"),
    "lake_level_offset_studs": ("lake level", "water level", "water surface height"),
    "lake_depth_studs": ("lake depth", "basin depth"),
    "lake_outlet_enabled": ("lake outlet", "generate outlet", "spillway", "downstream connection"),
    "lake_outlet_mode": ("outlet placement", "automatic outlet", "cursor outlet", "outlet position"),
    "lake_shoreline_inset_studs": ("shoreline inset", "shoreline", "shore", "lake edge"),
    "lake_island_count": ("lake islands", "number of islands", "island count"),
    "lake_island_radius_studs": ("lake island radius", "island size", "island width"),
    "lake_island_height_studs": ("lake island height", "island elevation", "island relief"),
    "feature_elevation_studs": ("plateau elevation", "plateau height", "plateau top"),
    "flatten_strength": ("flatten strength", "basin flatness", "plateau flatness"),
    "priority": ("region priority", "overlap priority", "layer order"),
    "elevation_offset_studs": ("elevation offset", "region height", "raise region", "lower region"),
    "transition_distance_studs": ("transition distance", "blend distance", "feather", "edge blend"),
    "noise_amplitude_studs": ("noise amplitude", "relief amplitude", "height variation"),
    "noise_frequency": ("noise frequency", "regional noise scale"),
    "macro_relief": ("macro relief", "large landforms"),
    "hill_relief": ("hill relief", "rolling hills"),
    "mountain_relief": ("mountain relief", "ridge strength"),
    "ridge_frequency": ("ridge frequency", "mountain spacing"),
    "range_direction": ("range direction", "ridge direction"),
    "ridge_sharpness": ("ridge sharpness", "crest sharpness"),
    "valley_strength": ("valley definition", "valley strength"),
    "seed_offset": ("seed offset", "region random seed", "noise seed"),
}


def _matching_region_properties(region_settings, query, query_terms=None):
    terms = _query_terms(query) if query_terms is None else query_terms
    matches = []
    for identifier in (
        "enabled", "feature_type", "region_profile", "climate_profile", "biome",
        "priority", "elevation_offset_studs", "transition_distance_studs",
        "lake_level_offset_studs", "lake_depth_studs", "lake_outlet_enabled",
        "lake_outlet_mode", "lake_shoreline_inset_studs", "lake_island_count",
        "lake_island_radius_studs", "lake_island_height_studs",
        "feature_elevation_studs", "flatten_strength",
        "noise_amplitude_studs", "noise_frequency",
        "macro_relief", "hill_relief", "mountain_relief", "ridge_frequency",
        "range_direction", "ridge_sharpness", "valley_strength", "seed_offset",
    ):
        label = _property_label(region_settings, identifier)
        current_value = getattr(region_settings, identifier, "")
        searchable_text = _normalize_search_text(" ".join((
            identifier, label, str(current_value),
            *_REGION_PROPERTY_ALIASES.get(identifier, ()),
        )))
        if _matches_search_blob(terms, searchable_text):
            matches.append(identifier)
    return matches



def _draw_terrain_layer_stack(layout, context, actions=None, show_notes=True):
    settings = context.scene.rblx_terrain
    ensure_default_layer_stack(settings)
    if show_notes:
        layout.label(text="Top-to-bottom procedural evaluation order", icon="INFO")
    row = layout.row()
    row.template_list(
        "RBLX_UL_terrain_layers", "",
        settings, "layers",
        settings, "layer_active_index",
        rows=7,
    )
    controls = row.column(align=True)
    controls.operator_menu_enum(
        "rblx_terrain.add_terrain_layer", "kind",
        text="", icon="ADD",
    )
    controls.operator(
        "rblx_terrain.duplicate_terrain_layer", text="", icon="DUPLICATE"
    )
    controls.operator(
        "rblx_terrain.remove_terrain_layer", text="", icon="REMOVE"
    )
    controls.separator()
    move_up = controls.operator(
        "rblx_terrain.move_terrain_layer", text="", icon="TRIA_UP"
    )
    move_up.direction = "UP"
    move_down = controls.operator(
        "rblx_terrain.move_terrain_layer", text="", icon="TRIA_DOWN"
    )
    move_down.direction = "DOWN"

    index = int(settings.layer_active_index)
    if not 0 <= index < len(settings.layers):
        return
    layer = settings.layers[index]
    layout.separator(factor=0.8)
    layout.label(
        text="%s · %s" % (layer.name, layer.kind.replace("_", " ").title()),
        icon="NODETREE",
    )
    column = layout.column(align=True)
    column.use_property_split = True
    column.use_property_decorate = False
    enabled_row = column.row(align=True)
    enabled_row.enabled = layer.kind != "BASE_LANDMASS"
    enabled_row.prop(layer, "enabled")
    column.prop(layer, "name")
    if layer.kind != "BASE_LANDMASS":
        column.prop(layer, "opacity")
        if layer.kind != "BIOME_DISTRIBUTION":
            column.prop(layer, "blend_mode")
    column.prop(layer, "use_scene_settings")
    mask_row = column.row(align=True)
    mask_row.enabled = layer.kind != "BASE_LANDMASS"
    mask_row.prop(layer, "mask_mode")
    if layer.mask_mode != "NONE" and layer.kind != "BASE_LANDMASS":
        column.prop(layer, "mask_regions")
        layout.label(
            text="Enter exact region object names, separated by commas.",
            icon="INFO",
        )

    if not layer.use_scene_settings:
        column.separator(factor=0.7)
        if layer.kind == "BASE_LANDMASS":
            column.prop(layer, "landmass")
            column.prop(layer, "continent_scale")
            column.prop(layer, "continent_power")
            column.prop(layer, "macro_amplitude")
            column.prop(layer, "hills_amplitude")
            column.prop(layer, "detail_amplitude")
        elif layer.kind == "CONTINENTAL_MOUNTAINS":
            column.prop(layer, "strength")
            column.prop(layer, "frequency")
            column.prop(layer, "seed_offset")
        elif layer.kind == "HYDRAULIC_EROSION":
            column.prop(layer, "iterations")
            column.prop(layer, "rain")
            column.prop(layer, "sediment_capacity")
            column.prop(layer, "deposition")
            column.prop(layer, "inertia")
            column.prop(layer, "evaporation")
            column.prop(layer, "minimum_slope")
            column.prop(layer, "seed_offset")
        elif layer.kind == "RIVER_VALLEYS":
            column.prop(layer, "river_strength")
            column.prop(layer, "threshold")
        elif layer.kind == "THERMAL_EROSION":
            column.prop(layer, "thermal_iterations")
            column.prop(layer, "talus")
            column.prop(layer, "thermal_strength")
        elif layer.kind == "BIOME_DISTRIBUTION":
            column.prop(layer, "temperature_offset")
            column.prop(layer, "moisture_offset")
        elif layer.kind in {"LAKE_BASIN", "REGIONAL_ELEVATION"}:
            layout.label(
                text="Edit individual region boundaries and relief in World Designer.",
                icon="INFO",
            )

    layout.separator(factor=0.8)
    layout.label(text="Layer Version History", icon="FILE_BACKUP")
    row = layout.row(align=True)
    row.prop(settings, "layer_version_name", text="Version")
    row.operator(
        "rblx_terrain.save_layer_version", text="Save", icon="ADD"
    )
    layout.operator(
        "rblx_terrain.restore_layer_version",
        text="Restore Saved Version",
        icon="FILE_REFRESH",
    )
    layout.label(
        text="Restoring changes the stack and settings; run Generate Terrain to rebuild.",
        icon="INFO",
    )


def _draw_world_designer(layout, context, query=None, actions=None, query_terms=None):
    """Draw the World Designer controls and the selected region's settings."""
    actions = list(
        _SECTIONS[0].get("actions", ()) if actions is None else actions
    )
    action_column = layout.column(align=True)
    for action in actions:
        operator_id, label, icon, _keywords = action
        if label == "Add Polygon Region":
            operator = action_column.operator(operator_id, text=label, icon=icon)
            operator.shape = "POLYGON"
        elif label == "Add Bezier Region":
            operator = action_column.operator(operator_id, text=label, icon=icon)
            operator.shape = "BEZIER"
        else:
            action_column.operator(operator_id, text=label, icon=icon)

    terms = _query_terms(query) if query_terms is None else query_terms
    region_objects = sorted(
        (
            obj for obj in iter_world_region_objects(context.scene)
            if not query or _matches_search_blob(
                terms,
                _normalize_search_text(" ".join((obj.name, "world region", "boundary"))),
            )
        ),
        key=lambda obj: obj.name.casefold(),
    )
    if region_objects:
        layout.separator(factor=0.6)
        layout.label(text="Regions (%d)" % len(region_objects), icon="OUTLINER_OB_CURVE")
        for region_object in region_objects:
            row = layout.row(align=True)
            select = row.operator(
                "rblx_terrain.select_world_region",
                text=region_object.name,
                icon="RADIOBUT_ON" if region_object == context.view_layer.objects.active else "CURVE_DATA",
                depress=region_object == context.view_layer.objects.active,
            )
            select.object_name = region_object.name
            row.label(text=str(region_object.rblx_world_region.priority), icon="SORT_ASC")
    active = context.view_layer.objects.active
    region_settings = (
        active.rblx_world_region
        if active is not None and active.type == "CURVE"
        and getattr(active, "rblx_world_region", None)
        and active.rblx_world_region.is_region
        else None
    )
    if region_settings is None:
        if query:
            layout.label(text="Select a region boundary to search its settings.", icon="INFO")
        else:
            layout.label(text="Select a region curve to edit its profile, climate and blending.", icon="INFO")
        return

    layout.separator(factor=0.8)
    layout.label(text=active.name, icon="OUTLINER_OB_CURVE")
    if query:
        properties = _matching_region_properties(region_settings, query, query_terms=terms)
    else:
        properties = [
            "enabled", "feature_type", "region_profile", "climate_profile", "biome",
            "priority", "elevation_offset_studs", "transition_distance_studs",
            "noise_amplitude_studs", "noise_frequency", "seed_offset",
        ]
        if region_settings.feature_type == "LAKE":
            properties.extend((
                "lake_level_offset_studs", "lake_depth_studs",
                "lake_outlet_enabled", "lake_outlet_mode",
                "lake_shoreline_inset_studs",
                "lake_island_count", "lake_island_radius_studs",
                "lake_island_height_studs", "flatten_strength",
            ))
        elif region_settings.feature_type == "PLATEAU":
            properties.extend(("feature_elevation_studs", "flatten_strength"))
        properties.extend((
            "macro_relief", "hill_relief", "mountain_relief", "ridge_frequency",
            "range_direction", "ridge_sharpness", "valley_strength",
            "erosion_strength", "snow_coverage_bias",
            "export_caves", "export_environment", "export_water",
        ))
    column = layout.column(align=True)
    column.use_property_split = True
    column.use_property_decorate = False
    for identifier in properties:
        column.prop(region_settings, identifier)
    if not query:
        row = layout.row(align=True)
        row.operator("rblx_terrain.update_world_region_local", text="Update Region Locally", icon="MOD_DISPLACE")
        row.operator("rblx_terrain.update_world_region", text="Update Selected Region", icon="FILE_REFRESH")


def _draw_world_preview_controls(layout, context):
    settings = context.scene.rblx_terrain_analysis
    header, body = layout.panel(
        "rblx_terrain_world_preview_controls",
        default_closed=True,
    )
    header.label(text="Adaptive World Preview", icon="VIEW_CAMERA")
    if body is None:
        return

    column = body.column(align=True)
    column.use_property_split = True
    column.prop(settings, "world_preview_visualization")
    column.prop(settings, "world_preview_lod")
    column.prop(settings, "world_preview_samples")
    column.prop(settings, "world_preview_adaptive_sampling")
    column.prop(settings, "world_preview_tile_boundaries")
    column.prop(settings, "world_preview_contours")
    if settings.world_preview_contours:
        column.prop(settings, "contour_interval")
    if settings.world_preview_visualization == "GEOLOGY":
        column.prop(settings, "world_preview_geology_features")
    row = body.row(align=True)
    row.operator("rblx_terrain.clear_lightweight_preview", text="Clear World Preview", icon="TRASH")
    if settings.world_preview_visualization == "HYDROLOGY":
        body.label(text="Existing rivers, lakes and waterfalls remain visible.", icon="INFO")
    elif settings.world_preview_visualization == "GEOLOGY":
        body.label(text="Cave paths and overhangs are low-resolution descriptors, not a voxel cutaway.", icon="INFO")


def _draw_quick_access(layout, context):
    """Keep the common low-cost generation setup visible in every workspace."""
    settings = context.scene.rblx_terrain
    box = layout.box()
    box.label(text="Quick Access", icon="TOOL_SETTINGS")

    actions = box.column(align=True)
    generate_row = actions.row(align=True)
    generate_row.scale_y = 1.25
    generate_row.operator(
        "rblx_terrain.generate",
        text="Generate / Regenerate Terrain",
        icon="MESH_GRID",
    )
    estimate_row = actions.row(align=True)
    estimate_row.operator(
        "rblx_terrain.estimate_generation",
        text="Estimate Generation Memory",
        icon="INFO",
    )

    box.separator(factor=0.7)
    setup = box.column(align=True)
    setup.label(text="World Setup", icon="WORLD")
    dimensions = setup.row(align=True)
    dimensions.prop(settings, "width", text="Width")
    dimensions.prop(settings, "depth", text="Depth")
    envelope = setup.row(align=True)
    envelope.prop(settings, "world_span", text="Envelope")
    vertical = setup.row(align=True)
    vertical.prop(settings, "height", text="Vertical Range")
    vertical.prop(settings, "sea_level_y", text="Sea Level")
    quality = setup.row(align=True)
    quality.prop(settings, "resolution_mode", text="Resolution")
    if settings.resolution_mode == "MANUAL":
        quality.prop(settings, "resolution", text="Grid")
    seed = setup.row(align=True)
    seed.prop(settings, "seed", text="Seed")
    seed.operator(
        "rblx_terrain.randomize_seed",
        text="",
        icon="FILE_REFRESH",
    )
    display = setup.row(align=True)
    display.prop(settings, "measurement_style", text="Units")
    regeneration = setup.row(align=True)
    regeneration.prop(settings, "auto_regenerate", text="Auto Regenerate")
    delay = regeneration.row(align=True)
    delay.enabled = bool(settings.auto_regenerate)
    delay.prop(settings, "auto_regenerate_delay", text="Delay")
    setup.label(
        text="Auto regeneration waits for edits to settle and keeps generation safety limits.",
        icon="INFO",
    )


def _draw_export_tile_selector(layout, context, query=None, query_terms=None):
    """Draw the interactive tile inclusion list created by Preview Roblox World Export."""
    settings = context.scene.rblx_terrain
    if not settings.export_preview_ready or not len(settings.export_tiles):
        layout.label(text="Run Preview Roblox World Export to build the tile grid.", icon="INFO")
        return
    terms = _query_terms(query) if query_terms is None else query_terms
    visible = [
        item for item in settings.export_tiles
        if not query or _matches_search_blob(
            terms,
            _normalize_search_text(" ".join((
                item.tile_name, "export tile", "tile selection",
                str(item.row), str(item.column),
            ))),
        )
    ]
    selected_count = sum(1 for item in settings.export_tiles if item.include)
    layout.separator(factor=0.7)
    layout.label(
        text="Tile Selection · %d / %d included" % (selected_count, len(settings.export_tiles)),
        icon="CHECKBOX_HLT",
    )
    buttons = layout.row(align=True)
    all_button = buttons.operator(
        "rblx_terrain.set_export_tile_selection", text="All", icon="CHECKBOX_HLT"
    )
    all_button.action = "ALL"
    none_button = buttons.operator(
        "rblx_terrain.set_export_tile_selection", text="None", icon="CHECKBOX_DEHLT"
    )
    none_button.action = "NONE"
    invert_button = buttons.operator(
        "rblx_terrain.set_export_tile_selection", text="Invert", icon="ARROW_LEFTRIGHT"
    )
    invert_button.action = "INVERT"
    if query and not visible:
        layout.label(text="No export tiles match this search.", icon="INFO")
        return
    column = layout.column(align=True)
    for item in visible:
        row = column.row(align=True)
        row.prop(item, "include", text=item.tile_name)
        row.label(
            text="%d×%d studs · X %.0f / Z %.0f" % (
                item.width_studs, item.depth_studs,
                item.origin_x_studs, item.origin_z_studs,
            ),
            icon="CHECKMARK" if item.include else "BLANK1",
        )
    if len(visible) < len(settings.export_tiles):
        layout.label(
            text="Showing %d of %d tiles; search filters only the list, not the export."
            % (len(visible), len(settings.export_tiles)),
            icon="INFO",
        )



def _draw_terrain_preset_section(layout, context):
    draw_terrain_preset_panel(layout, context)


def _draw_landform_section(layout, context, actions=None, show_notes=True):
    section = next(item for item in _SECTIONS if item["id"] == "landform_sculpting")
    _draw_section_contents(
        layout, context.scene.rblx_terrain, section,
        actions=actions, show_notes=show_notes,
    )
    active = context.view_layer.objects.active
    if not (
        active is not None and active.type == "CURVE"
        and active.get("rblxterrain_landform_guide", False)
        and getattr(active, "rblx_landform", None)
        and active.rblx_landform.is_guide
    ):
        layout.label(text="Select a landform guide to edit its settings.", icon="INFO")
        return
    props = active.rblx_landform
    layout.separator(factor=0.8)
    layout.label(text=active.name, icon="OUTLINER_OB_CURVE")
    column = layout.column(align=True)
    column.use_property_split = True
    column.use_property_decorate = False
    column.prop(props, "kind")
    if props.kind not in {"CLIFF", "GLACIER", "VALLEY"}:
        height_label = (
            "Target Elevation" if props.kind == "PLATEAU"
            else "Bank Lift" if props.kind == "VALLEY"
            else "Cone Height" if props.kind == "VOLCANO"
            else "Feature Height"
        )
        column.prop(props, "height_studs", text=height_label)
    if props.kind in {"RIDGE", "VALLEY", "CLIFF", "GLACIER", "BARRIER"}:
        column.prop(props, "width_studs")
    elif props.kind == "MASSIF":
        column.prop(props, "width_studs", text="Peak Width Scale")
    if props.kind in {"VALLEY", "CLIFF", "GLACIER"}:
        column.prop(props, "depth_studs", text="Cut / Depression Depth")
        if props.kind == "VALLEY":
            column.prop(props, "valley_bank_lift_studs")
    elif props.kind == "VOLCANO":
        column.prop(props, "depth_studs", text="Lava Channel Depth")
    if props.kind in {"RIDGE", "VALLEY", "CLIFF", "GLACIER", "BARRIER"}:
        column.prop(props, "shoulder_studs")
    if props.kind in {"MASSIF", "PLATEAU"}:
        column.prop(props, "transition_studs")
    if props.kind == "RIDGE":
        column.prop(props, "branch_spurs")
        column.prop(props, "branch_length_studs")
    elif props.kind == "MASSIF":
        column.prop(props, "peak_count")
    elif props.kind == "CLIFF":
        column.prop(props, "cliff_side")
        column.prop(props, "cliff_face_width_studs")
    elif props.kind == "GLACIER":
        column.prop(props, "moraine_height_studs")
        column.prop(props, "ice_field_height_studs")
    elif props.kind == "VOLCANO":
        column.prop(props, "crater_radius")
        column.prop(props, "crater_depth_studs")
        column.prop(props, "lava_channels")
        column.prop(props, "lava_field_relief_studs")
    elif props.kind == "BARRIER":
        column.prop(props, "barrier_gap_spacing_studs")
        column.prop(props, "barrier_gap_width_studs")
    column.prop(props, "seed_offset")
    row = layout.row(align=True)
    row.operator("rblx_terrain.update_landform_from_guide", text="Update Terrain", icon="FILE_REFRESH")
    row.operator("rblx_terrain.remove_landform_guide", text="Remove", icon="TRASH")
    if active.get("rblxterrain_landform_applied", False):
        layout.label(
            text="%s samples updated on %s tile(s)" % (
                int(active.get("rblxterrain_landform_last_changed_samples", 0)),
                int(active.get("rblxterrain_landform_last_tile_count", 0)),
            ),
            icon="CHECKMARK",
        )

def _matching_section_entries(settings, section, query, search_index=None, query_terms=None):
    """Return matching controls using the per-schema pre-normalized search index."""
    terms = _query_terms(query) if query_terms is None else query_terms
    index = _search_index_for(settings) if search_index is None else search_index
    section_index = index["sections"].get(section["id"])
    if section_index is None:
        section_match = _matches_query(query, section["title"])
        properties = [
            identifier for identifier in section.get("properties", ())
            if section_match or _property_matches(settings, identifier, query)
        ]
        actions = [
            action for action in section.get("actions", ())
            if section_match or _action_matches(action, query)
        ]
        return properties, actions, section_match

    section_match = _matches_search_blob(terms, section_index["title"])
    properties = [
        identifier for identifier, searchable_text in section_index["properties"]
        if section_match or _matches_search_blob(terms, searchable_text)
    ]
    actions = [
        action for action, searchable_text in section_index["actions"]
        if section_match or _matches_search_blob(terms, searchable_text)
    ]
    return properties, actions, section_match


def _property_group_key(section_id, identifier):
    """Return the visual subgroup for a property in a long settings section."""
    if section_id == "world_dimensions":
        if identifier in {"width", "depth", "world_span", "origin_x", "origin_y"}:
            return "footprint"
        if identifier in {"height", "sea_level_y", "ocean_depth"}:
            return "elevation"
        return "seed" if identifier == "seed" else "quality"
    if section_id == "landmass_climate":
        return "biome" if (
            identifier.startswith("biome_") or identifier == "biome"
            or identifier.startswith("paint_biome")
        ) else "landmass"
    if section_id == "erosion_drainage":
        if identifier.startswith("erosion_"):
            return "hydraulic"
        if identifier.startswith("river_"):
            return "rivers"
        if identifier.startswith("thermal_"):
            return "thermal"
        return "scree"
    if section_id == "materials_biomes_strata":
        if identifier.startswith(("topsoil_", "subsoil_")):
            return "strata"
        if identifier.startswith("surface_"):
            return "surface"
        return "paint"
    if section_id == "environment":
        if "ecology" in identifier or "seed_" in identifier or identifier == "environment_soil_fertility":
            return "ecology"
        if identifier.startswith("environment_collision"):
            return "collision"
        if identifier.startswith("environment_lod"):
            return "lod"
        return "scatter"
    if section_id == "site_shaping":
        if identifier.startswith("pad_"):
            return "site"
        if identifier.startswith(("curve_", "road_", "river_")):
            return "paths"
        if identifier.startswith("surface_"):
            return "runoff"
        if identifier.startswith("hydrology_"):
            return "drainage"
        if identifier.startswith("coastal_"):
            return "coast"
        return "brush"
    if section_id == "output_export":
        if identifier.startswith("mesh_albedo"):
            return "albedo"
        if identifier.startswith(("mesh_normal", "mesh_roughness", "mesh_metalness")):
            return "pbr"
        if identifier.startswith(("mesh_lod_", "mesh_collision_")) or identifier in {
            "mesh_render_fidelity", "mesh_cast_shadows",
        }:
            return "mesh"
        return "package"
    return None


def _draw_grouped_properties(layout, settings, section, properties):
    section_id = section["id"]
    labels = _SECTION_GROUP_LABELS.get(section_id, ())
    if not labels:
        column = layout.column(align=True)
        column.use_property_split = True
        column.use_property_decorate = False
        for identifier in properties:
            _draw_property(column, settings, identifier)
        return

    grouped = {}
    for identifier in properties:
        key = _property_group_key(section_id, identifier)
        grouped.setdefault(key or "general", []).append(identifier)

    for index, (key, label, icon) in enumerate(labels):
        identifiers = grouped.pop(key, ())
        if not identifiers:
            continue
        header, body = layout.panel(
            "rblx_terrain_%s_%s" % (section_id, key),
            default_closed=index != 0,
        )
        header.label(text=label, icon=icon)
        if body is not None:
            column = body.column(align=True)
            column.use_property_split = True
            column.use_property_decorate = False
            for identifier in identifiers:
                _draw_property(column, settings, identifier)

    # Future settings remain visible even before a dedicated group is assigned.
    for key, identifiers in grouped.items():
        header, body = layout.panel(
            "rblx_terrain_%s_%s" % (section_id, key),
            default_closed=True,
        )
        header.label(text="Additional Settings", icon="PREFERENCES")
        if body is not None:
            column = body.column(align=True)
            column.use_property_split = True
            column.use_property_decorate = False
            for identifier in identifiers:
                _draw_property(column, settings, identifier)


def _draw_section_contents(layout, settings, section, properties=None, actions=None, show_notes=True):
    properties = list(section.get("properties", ())) if properties is None else properties
    actions = list(section.get("actions", ())) if actions is None else actions
    if show_notes and section["id"] == "output_export":
        actions = [action for action in actions if action[0] not in _QUICK_ACCESS_ACTION_IDS]
    elif show_notes and section["id"] == "preview_analysis":
        actions = [action for action in actions if action[0] not in _ANALYSIS_PANEL_ACTION_IDS]

    if properties:
        if show_notes:
            _draw_grouped_properties(layout, settings, section, properties)
        else:
            # Search results should reveal matching controls immediately,
            # without requiring users to expand their normal settings groups.
            column = layout.column(align=True)
            column.use_property_split = True
            column.use_property_decorate = False
            for identifier in properties:
                _draw_property(column, settings, identifier)

    if actions:
        if show_notes:
            header, body = layout.panel(
                "rblx_terrain_%s_actions" % section["id"],
                default_closed=True,
            )
            header.label(text="Tools & Actions (%d)" % len(actions), icon="TOOL_SETTINGS")
            if body is not None:
                action_column = body.column(align=True)
                for action in actions:
                    _draw_action(action_column, action)
        else:
            action_column = layout.column(align=True)
            for action in actions:
                _draw_action(action_column, action)

    if show_notes and section.get("notes"):
        header, body = layout.panel(
            "rblx_terrain_%s_guidance" % section["id"],
            default_closed=True,
        )
        header.label(text="Guidance", icon="INFO")
        if body is not None:
            for note in section["notes"]:
                body.label(text=note, icon="INFO")


class RBLX_OT_clear_ui_search(bpy.types.Operator):
    """Clear the RBLX Terrain Studio settings search."""

    bl_idname = "rblx_terrain.clear_ui_search"
    bl_label = "Clear Search"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        context.scene.rblx_terrain_search = ""
        return {"FINISHED"}


class RBLX_PT_terrain(bpy.types.Panel):
    bl_label = "RBLX Terrain Studio"
    bl_idname = "RBLX_PT_terrain"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "RBLX Terrain"

    def draw(self, context):
        settings = context.scene.rblx_terrain
        query = context.scene.rblx_terrain_search.strip()
        query_terms = _query_terms(query) if query else ()
        search_index = _search_index_for(settings) if query else None
        layout = self.layout

        search_row = layout.row(align=True)
        search_row.prop(
            context.scene,
            "rblx_terrain_search",
            text="",
            icon="VIEWZOOM",
        )
        if query:
            search_row.operator(
                "rblx_terrain.clear_ui_search",
                text="",
                icon="X",
            )

        # Common generation and world-setup controls remain pinned even while
        # the global search is active.
        _draw_quick_access(layout, context)
        layout.separator(factor=0.7)

        if query:
            layout.label(text="Search includes every workspace", icon="INFO")
            matches = []
            result_count = 0
            for section in _SECTIONS:
                properties, actions, section_match = _matching_section_entries(
                    settings, section, query,
                    search_index=search_index,
                    query_terms=query_terms,
                )
                if section["id"] == "world_dimensions":
                    properties = [
                        identifier for identifier in properties
                        if identifier not in _QUICK_SETUP_PROPERTIES
                    ]
                elif section["id"] == "output_export":
                    actions = [
                        action for action in actions
                        if action[0] not in _QUICK_ACCESS_ACTION_IDS
                    ]
                region_properties = []
                if section["id"] == "world_designer":
                    active = context.view_layer.objects.active
                    if (active is not None and active.type == "CURVE"
                            and getattr(active, "rblx_world_region", None)
                            and active.rblx_world_region.is_region):
                        region_properties = _matching_region_properties(
                            active.rblx_world_region, query, query_terms=query_terms
                        )
                if properties or actions or region_properties:
                    matches.append((section, properties, actions))
                    result_count += len(properties) + len(actions) + len(region_properties)

            header, body = layout.panel(
                "rblx_terrain_search_results",
                default_closed=False,
            )
            header.label(
                text="Search Results (%d)" % result_count,
                icon="VIEWZOOM",
            )
            if body is not None:
                if not matches:
                    body.label(text="No matching settings or tools.", icon="INFO")
                else:
                    for section, properties, actions in matches:
                        body.label(text=section["title"], icon=section["icon"])
                        if section["id"] == "terrain_presets":
                            _draw_terrain_preset_section(body, context)
                        elif section["id"] == "world_designer":
                            _draw_world_designer(
                                body, context, query=query, actions=actions,
                                query_terms=query_terms,
                            )
                        elif section["id"] == "procedural_layers":
                            _draw_terrain_layer_stack(
                                body, context, actions=actions, show_notes=False
                            )
                        elif section["id"] == "landform_sculpting":
                            _draw_landform_section(
                                body, context, actions=actions, show_notes=False
                            )
                        elif section["id"] == "output_export":
                            _draw_section_contents(
                                body, settings, section, properties=properties,
                                actions=actions, show_notes=False,
                            )
                            _draw_export_tile_selector(body, context, query=query, query_terms=query_terms)
                        elif section["id"] == "preview_analysis":
                            draw_terrain_analysis_controls(body, context)
                            # The nested analysis panels own these controls; keep
                            # their matching search actions from rendering twice.
                            visible_actions = [
                                action for action in actions
                                if action[0] not in _ANALYSIS_PANEL_ACTION_IDS
                            ]
                            _draw_section_contents(
                                body, settings, section,
                                properties=properties,
                                actions=visible_actions,
                                show_notes=False,
                            )
                            _draw_world_preview_controls(body, context)
                        else:
                            _draw_section_contents(
                                body,
                                settings,
                                section,
                                properties=properties,
                                actions=actions,
                                show_notes=False,
                            )
                        body.separator(factor=0.7)
            return

        scene = context.scene
        workspace_row = layout.row(align=True)
        workspace_row.prop(scene, "rblx_terrain_workspace", text="Workspace")
        workspace_id = scene.rblx_terrain_workspace
        workspace = _WORKSPACE_BY_ID.get(workspace_id, _WORKSPACE_BY_ID["CREATE"])
        layout.label(text=workspace[3], icon=workspace[2])
        layout.separator(factor=0.5)

        sections_by_id = {section["id"]: section for section in _SECTIONS}
        for index, section_id in enumerate(workspace[4]):
            section = sections_by_id[section_id]
            header, body = layout.panel(
                "rblx_terrain_%s" % section["id"],
                default_closed=index != 0,
            )
            header.label(text=section["title"], icon=section["icon"])
            if body is not None:
                if section["id"] == "terrain_presets":
                    _draw_terrain_preset_section(body, context)
                elif section["id"] == "world_designer":
                    _draw_world_designer(body, context)
                elif section["id"] == "procedural_layers":
                    _draw_terrain_layer_stack(body, context)
                elif section["id"] == "landform_sculpting":
                    _draw_landform_section(body, context)
                elif section["id"] == "output_export":
                    _draw_section_contents(body, settings, section)
                    _draw_export_tile_selector(body, context)
                elif section["id"] == "preview_analysis":
                    draw_terrain_analysis_controls(body, context)
                    _draw_world_preview_controls(body, context)
                    _draw_section_contents(body, settings, section)
                elif section["id"] == "world_dimensions":
                    visible_properties = [
                        identifier for identifier in section.get("properties", ())
                        if identifier not in _QUICK_SETUP_PROPERTIES
                    ]
                    _draw_section_contents(body, settings, section, properties=visible_properties)
                else:
                    _draw_section_contents(body, settings, section)


def register():
    prepare_auto_regeneration_callbacks(RBLX_PG_TerrainLayer, RBLX_PG_WorldRegion)
    register_classes(LAYER_CLASSES + CLASSES + WORLD_DESIGNER_CLASSES + HYDROLOGY_CLASSES + LANDFORM_CLASSES + (RBLX_OT_clear_ui_search, RBLX_PT_terrain) + ANALYSIS_CLASSES + PRESET_CLASSES)
    clear_search_caches()
    bpy.types.Object.rblx_world_region = bpy.props.PointerProperty(type=RBLX_PG_WorldRegion)
    bpy.types.Object.rblx_landform = bpy.props.PointerProperty(type=RBLX_PG_LandformGuide)
    bpy.types.Scene.rblx_terrain_workspace = bpy.props.EnumProperty(
        name="Workspace",
        description="Choose which terrain-authoring workflow to display",
        items=[
            (identifier, label, description, icon, index)
            for index, (identifier, label, icon, description, _section_ids)
            in enumerate(_WORKSPACES)
        ],
        default="CREATE",
    )
    bpy.types.Scene.rblx_terrain_search = bpy.props.StringProperty(
        name="Search RBLX Terrain",
        description="Filter terrain settings and tools by name or keyword",
        default="",
        options={"TEXTEDIT_UPDATE"},
    )
    bpy.types.Scene.rblx_terrain_analysis = bpy.props.PointerProperty(type=RBLX_PG_AnalysisSettings)
    bpy.types.Scene.rblx_terrain_presets = bpy.props.PointerProperty(type=RBLX_PG_TerrainPresetSettings)
    bpy.types.Scene.rblx_terrain = bpy.props.PointerProperty(
        type=__import__(
            __package__ + ".operators",
            fromlist=["RBLXTerrainSettings"],
        ).RBLXTerrainSettings
    )
    register_auto_regeneration_handlers()


def unregister():
    unregister_auto_regeneration_handlers()
    clear_search_caches()
    if hasattr(bpy.types.Object, "rblx_landform"):
        del bpy.types.Object.rblx_landform
    if hasattr(bpy.types.Object, "rblx_world_region"):
        del bpy.types.Object.rblx_world_region
    if hasattr(bpy.types.Scene, "rblx_terrain_presets"):
        del bpy.types.Scene.rblx_terrain_presets
    if hasattr(bpy.types.Scene, "rblx_terrain_analysis"):
        del bpy.types.Scene.rblx_terrain_analysis
    if hasattr(bpy.types.Scene, "rblx_terrain"):
        del bpy.types.Scene.rblx_terrain
    if hasattr(bpy.types.Scene, "rblx_terrain_workspace"):
        del bpy.types.Scene.rblx_terrain_workspace
    if hasattr(bpy.types.Scene, "rblx_terrain_search"):
        del bpy.types.Scene.rblx_terrain_search
    unregister_classes(LAYER_CLASSES + CLASSES + WORLD_DESIGNER_CLASSES + HYDROLOGY_CLASSES + LANDFORM_CLASSES + (RBLX_OT_clear_ui_search, RBLX_PT_terrain) + ANALYSIS_CLASSES + PRESET_CLASSES)


def _validate_workspace_layout():
    section_ids = [section["id"] for section in _SECTIONS]
    workspace_ids = [
        section_id
        for _identifier, _label, _icon, _description, sections in _WORKSPACES
        for section_id in sections
    ]
    sections_by_id = {section["id"]: section for section in _SECTIONS}
    dimensions = set(sections_by_id["world_dimensions"].get("properties", ()))
    output_actions = {
        action[0] for action in sections_by_id["output_export"].get("actions", ())
    }
    analysis_actions = {
        action[0] for action in sections_by_id["preview_analysis"].get("actions", ())
    }
    export_workspace = _WORKSPACE_BY_ID["EXPORT"][4]
    return (
        len(workspace_ids) == len(set(workspace_ids))
        and set(workspace_ids) == set(section_ids)
        and set(_QUICK_SETUP_PROPERTIES).issubset(dimensions)
        and _QUICK_ACCESS_ACTION_IDS.issubset(output_actions)
        and _ANALYSIS_PANEL_ACTION_IDS.issubset(analysis_actions)
        and "preview_analysis" in export_workspace
    )
