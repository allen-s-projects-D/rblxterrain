# SPDX-License-Identifier: MIT
"""Searchable, collapsible sidebar interface for RBLX Terrain Studio."""

import bpy

from .operators import CLASSES
from .blender_compat import register_classes, unregister_classes


# Each feature group is a native Blender layout panel. Keeping the descriptions
# and aliases alongside the controls makes the search index easy to maintain.
_SECTIONS = (
    {
        "id": "world_dimensions",
        "title": "World Dimensions",
        "icon": "WORLD",
        "keywords": ("world", "size", "scale", "coordinates", "tile", "origin"),
        "properties": (
            "width", "depth", "world_span", "origin_x", "origin_y",
            "height", "sea_level_y", "ocean_depth", "resolution", "seed",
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
        "id": "erosion_drainage",
        "title": "Erosion & Drainage",
        "icon": "MOD_FLUID",
        "keywords": ("erosion", "water", "river", "drainage", "hydraulic", "thermal", "sediment", "runoff"),
        "properties": (
            "erosion_iterations", "erosion_rain", "erosion_capacity",
            "erosion_deposition", "erosion_inertia", "erosion_evaporation",
            "erosion_min_slope", "river_strength", "river_threshold",
            "thermal_iterations", "thermal_talus", "thermal_strength",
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
        "keywords": ("material", "paint", "palette", "surface", "strata", "soil", "rock"),
        "properties": ("topsoil_depth_studs", "subsoil_depth_studs", "paint_material"),
        "actions": (
            ("rblx_terrain.set_paint_brush", "Set Material Paint Brush", "BRUSH_DATA",
             ("material", "paint", "vertex color", "palette")),
        ),
        "notes": (
            "Paint in Vertex Paint Mode. Export maps paint to the selected Roblox palette.",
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
        "keywords": ("environment", "vegetation", "tree", "forest", "rock", "grass", "scatter", "ecology", "lod"),
        "properties": (
            "environment_enabled", "tree_density", "tree_spacing_studs",
            "rock_density", "rock_spacing_studs", "vegetation_density",
            "vegetation_spacing_studs", "environment_min_scale",
            "environment_max_scale", "environment_max_instances_per_tile",
            "environment_collision_enabled", "environment_collision_margin_studs",
            "environment_ecology_enabled", "environment_ecology_years",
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
        "keywords": ("site", "shaping", "road", "river", "channel", "path", "building", "pad", "brush", "sculpt", "hydrology", "rainfall", "runoff", "flow"),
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
            "surface_hydrology_open_boundary", "deform_mode",
            "deform_radius_studs", "deform_strength_studs", "deform_falloff",
            "deform_smooth_factor",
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
        "title": "Preview & Analysis",
        "icon": "VIEW_CAMERA",
        "keywords": ("preview", "analysis", "voxel", "slope", "steep", "scale", "character"),
        "actions": (
            ("rblx_terrain.create_voxel_preview", "Create 4-Stud Terrain Preview", "MESH_CUBE",
             ("preview", "voxel", "surface")),
            ("rblx_terrain.toggle_slope_overlay", "Toggle Steep-Slope Overlay", "MOD_SMOOTH",
             ("slope", "steep", "analysis", "overlay")),
            ("rblx_terrain.create_scale_dummy", "Create Character Scale Dummy", "ARMATURE_DATA",
             ("scale", "character", "humanoid", "dummy")),
        ),
    },
    {
        "id": "output_export",
        "title": "Output & Roblox Export",
        "icon": "EXPORT",
        "keywords": ("output", "export", "roblox", "package", "mesh", "chunks", "lod", "collision", "heightmap"),
        "properties": (
            "output_name", "smooth_shading", "tile_size_studs",
            "palette_file", "package_directory", "mesh_lod_enabled",
            "mesh_lod_medium_distance", "mesh_lod_low_distance",
            "mesh_lod_hysteresis", "mesh_collision_enabled",
            "mesh_collision_voxel_size", "mesh_collision_bottom_depth",
            "mesh_collision_fidelity", "mesh_render_fidelity", "mesh_cast_shadows",
        ),
        "actions": (
            ("rblx_terrain.generate", "Generate Terrain", "MESH_GRID",
             ("generate", "create", "build", "terrain")),
            ("rblx_terrain.export_roblox_package", "Export Roblox Terrain Package", "EXPORT",
             ("export", "roblox", "terrain", "heightmap", "colormap", "voxel")),
            ("rblx_terrain.preflight", "Validate Roblox Export", "CHECKMARK",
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
    "topsoil_depth_studs": ("topsoil", "soil depth"),
    "subsoil_depth_studs": ("subsoil", "soil depth"),
    "paint_material": ("material paint", "vertex paint", "palette"),
    "cave_count": ("cave networks", "tunnels"),
    "cave_radius_studs": ("cave radius", "tunnel width"),
    "overhang_density": ("cliff shelves", "ledge density"),
    "overhang_length_studs": ("overhang length", "ledge projection"),
    "tree_density": ("trees", "forest density"),
    "rock_density": ("rocks", "boulders"),
    "vegetation_density": ("grass", "shrubs", "ground cover"),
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
    "mesh_collision_enabled": ("mesh collision", "collision volume"),
    "mesh_collision_voxel_size": ("collision resolution",),
    "mesh_collision_fidelity": ("collision fidelity",),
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
    "environment_min_scale": ("environment_enabled",),
    "environment_max_scale": ("environment_enabled",),
    "environment_max_instances_per_tile": ("environment_enabled",),
    "environment_collision_enabled": ("environment_enabled",),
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
    "deform_smooth_factor": (("deform_mode", "SMOOTH"),),
}


def _normalize_search_text(value):
    return str(value or "").replace("_", " ").replace("-", " ").casefold()


def _matches_query(query, *values):
    """Match every query word against the combined searchable labels."""
    terms = [_normalize_search_text(word) for word in str(query or "").split() if word]
    if not terms:
        return True
    haystack = " ".join(_normalize_search_text(value) for value in values if value)
    return all(term in haystack for term in terms)


def _property_label(settings, identifier):
    try:
        descriptor = settings.bl_rna.properties.get(identifier)
        return descriptor.name if descriptor is not None else identifier
    except (AttributeError, TypeError):
        return identifier


def _property_matches(settings, identifier, query):
    return _matches_query(
        query,
        identifier,
        _property_label(settings, identifier),
        *_PROPERTY_ALIASES.get(identifier, ()),
    )


def _action_matches(action, query):
    operator_id, label, _icon, keywords = action
    return _matches_query(query, operator_id, label, *keywords)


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


def _matching_section_entries(settings, section, query):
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


def _draw_section_contents(layout, settings, section, properties=None, actions=None, show_notes=True):
    properties = list(section.get("properties", ())) if properties is None else properties
    actions = list(section.get("actions", ())) if actions is None else actions

    column = layout.column(align=True)
    column.use_property_split = True
    column.use_property_decorate = False
    for identifier in properties:
        _draw_property(column, settings, identifier)

    if properties and actions:
        column.separator(factor=0.6)
    for action in actions:
        _draw_action(column, action)

    if show_notes:
        for note in section.get("notes", ()):
            column.separator(factor=0.5)
            column.label(text=note, icon="INFO")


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

        if query:
            matches = []
            result_count = 0
            for section in _SECTIONS:
                properties, actions, section_match = _matching_section_entries(
                    settings, section, query
                )
                if properties or actions:
                    matches.append((section, properties, actions))
                    result_count += len(properties) + len(actions)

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

        # Keep the initial sidebar compact. Each group remembers its own
        # expanded/collapsed state in Blender's UI region.
        for section in _SECTIONS:
            header, body = layout.panel(
                "rblx_terrain_%s" % section["id"],
                default_closed=True,
            )
            header.label(text=section["title"], icon=section["icon"])
            if body is not None:
                _draw_section_contents(body, settings, section)


def register():
    register_classes(CLASSES + (RBLX_OT_clear_ui_search, RBLX_PT_terrain))
    bpy.types.Scene.rblx_terrain_search = bpy.props.StringProperty(
        name="Search RBLX Terrain",
        description="Filter terrain settings and tools by name or keyword",
        default="",
        options={"TEXTEDIT_UPDATE"},
    )
    bpy.types.Scene.rblx_terrain = bpy.props.PointerProperty(
        type=__import__(
            __package__ + ".operators",
            fromlist=["RBLXTerrainSettings"],
        ).RBLXTerrainSettings
    )


def unregister():
    if hasattr(bpy.types.Scene, "rblx_terrain"):
        del bpy.types.Scene.rblx_terrain
    if hasattr(bpy.types.Scene, "rblx_terrain_search"):
        del bpy.types.Scene.rblx_terrain_search
    unregister_classes(CLASSES + (RBLX_OT_clear_ui_search, RBLX_PT_terrain))
