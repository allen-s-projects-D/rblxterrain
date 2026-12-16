# SPDX-License-Identifier: MIT
"""Sidebar interface for RBLX Terrain Studio."""
import bpy
from .operators import CLASSES
from .blender_compat import register_classes, unregister_classes

class RBLX_PT_terrain(bpy.types.Panel):
    bl_label = "RBLX Terrain Studio"
    bl_idname = "RBLX_PT_terrain"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "RBLX Terrain"
    def draw(self, context):
        s = context.scene.rblx_terrain
        layout = self.layout
        box=layout.box(); box.label(text="World Dimensions",icon="WORLD")
        row=box.row(align=True); row.prop(s,"width"); row.prop(s,"depth")
        box.prop(s,"world_span"); row=box.row(align=True); row.prop(s,"origin_x"); row.prop(s,"origin_y")
        box.prop(s,"height"); box.prop(s,"sea_level_y"); box.prop(s,"ocean_depth"); box.prop(s,"resolution"); box.prop(s,"seed")
        box=layout.box(); box.label(text="Landmass & Climate",icon="IMAGE_DATA")
        box.prop(s,"region_profile"); box.prop(s,"biome"); box.prop(s,"landmass"); box.prop(s,"continent_scale")
        box.prop(s,"continent_power"); box.prop(s,"coastal_shelf"); box.prop(s,"edge_falloff")
        row=box.row(align=True); row.prop(s,"biome_temperature_offset"); row.prop(s,"biome_moisture_offset")
        box.label(text="Biome climate fields use world-coordinate temperature, moisture, elevation and slope.",icon="INFO")
        box=layout.box(); box.label(text="Terrain Structure",icon="MESH_DATA")
        box.prop(s,"macro_amplitude"); box.prop(s,"hills_amplitude"); box.prop(s,"detail_amplitude")
        box.prop(s,"warp_strength"); box.prop(s,"plateau_strength"); box.prop(s,"terrace_steps")
        box=layout.box(); box.label(text="Mountain Systems",icon="MOD_DISPLACE")
        box.prop(s,"mountain_amplitude"); box.prop(s,"mountain_scale")
        box.prop(s,"mountain_ridge_width"); box.prop(s,"range_angle")
        box.prop(s,"range_frequency"); box.prop(s,"valley_strength")
        box=layout.box(); box.label(text="Erosion",icon="MOD_FLUID")
        col=box.column(align=True); col.prop(s,"erosion_iterations"); col.prop(s,"erosion_rain")
        col.prop(s,"erosion_capacity"); col.prop(s,"erosion_deposition")
        col.prop(s,"erosion_inertia"); col.prop(s,"erosion_evaporation"); col.prop(s,"erosion_min_slope")
        col.separator(); col.prop(s,"river_strength"); col.prop(s,"river_threshold")
        col.separator(); col.prop(s,"thermal_iterations"); col.prop(s,"thermal_talus"); col.prop(s,"thermal_strength")
        box.operator("rblx_terrain.connected_erosion",icon="MOD_FLUID")
        box.label(text="Hydraulic droplets, Priority-Flood/MFD drainage and conservative thermal erosion run across selected tile boundaries.",icon="INFO")
        box=layout.box(); box.label(text="Materials, Biomes & Strata",icon="BRUSH_DATA")
        box.prop(s,"topsoil_depth_studs"); box.prop(s,"subsoil_depth_studs")
        box.label(text="Per-biome topsoil, subsoil, fractured rock and bedrock are written by the Studio voxel importer.")
        box.prop(s,"paint_material")
        box.operator("rblx_terrain.set_paint_brush",icon="BRUSH_DATA")
        box.label(text="Paint in Vertex Paint Mode; export quantizes to exact palette RGB.",icon="INFO")
        box=layout.box(); box.label(text="Caves & Overhangs",icon="MESH_CUBE")
        box.prop(s,"cave_count"); box.prop(s,"cave_radius_studs")
        box.prop(s,"overhang_density"); box.prop(s,"overhang_length_studs")
        box.label(text="Caves and ledges export on small tiles; shared-edge portals connect adjacent tiles. Use the companion voxel importer; native heightmaps are surface-only.",icon="INFO")
        box=layout.box(); box.label(text="Environmental Generation",icon="OUTLINER_OB_GROUP_INSTANCE")
        box.prop(s,"environment_enabled")
        col=box.column(align=True)
        col.enabled=s.environment_enabled
        col.prop(s,"tree_density"); col.prop(s,"tree_spacing_studs")
        col.separator(); col.prop(s,"rock_density"); col.prop(s,"rock_spacing_studs")
        col.separator(); col.prop(s,"vegetation_density"); col.prop(s,"vegetation_spacing_studs")
        row=col.row(align=True); row.prop(s,"environment_min_scale"); row.prop(s,"environment_max_scale")
        col.prop(s,"environment_max_instances_per_tile")
        col.separator(); col.prop(s,"environment_collision_enabled")
        col.prop(s,"environment_collision_margin_studs")
        col.separator(); col.prop(s,"environment_ecology_enabled")
        col.prop(s,"environment_ecology_years")
        col.separator(); col.prop(s,"environment_lod_enabled")
        box.label(text="Export resolves collisions and growth in an 80-stud world halo; Studio can generate starter assets and enable native Roblox Model LOD.",icon="INFO")
        box=layout.box(); box.label(text="Site Shaping & Curves",icon="CURVE_BEZCURVE")
        box.label(text="Select all adjoining unchunked terrain tiles; place the cursor at the pad center.")
        row=box.row(align=True); row.prop(s,"pad_width_studs"); row.prop(s,"pad_depth_studs")
        box.prop(s,"pad_falloff_studs")
        box.operator("rblx_terrain.flatten_building_pad",icon="MESH_CUBE")
        box.separator()
        box.prop(s,"curve_kind"); box.prop(s,"curve_width_studs")
        box.prop(s,"curve_surface_offset_studs"); box.prop(s,"river_depth_studs")
        box.operator("rblx_terrain.style_curve",icon="CURVE_DATA")
        box.operator("rblx_terrain.conform_curve",icon="CURVE_DATA")
        box.prop(s,"road_shoulder_studs"); box.prop(s,"road_crown_studs")
        box.prop(s,"road_max_grade_percent"); box.prop(s,"road_vertical_curve_length_studs")
        box.prop(s,"river_bank_studs")
        box.label(text="River flow and sediment transport", icon="MOD_FLUID")
        box.prop(s,"river_discharge_m3_s"); box.prop(s,"river_manning_roughness")
        box.prop(s,"river_time_step_seconds"); box.prop(s,"river_simulation_steps")
        box.prop(s,"river_sediment_capacity")
        box.prop(s,"river_erosion_rate_m_per_hour"); box.prop(s,"river_deposition_rate_m_per_hour")
        box.operator("rblx_terrain.apply_path_shaping",icon="MOD_BUILD")
        box.separator()
        box.label(text="3D cursor is the deformation-brush center.")
        box.prop(s,"deform_mode"); box.prop(s,"deform_radius_studs")
        box.prop(s,"deform_strength_studs"); box.prop(s,"deform_falloff")
        if s.deform_mode == "SMOOTH":
            box.prop(s,"deform_smooth_factor")
        box.operator("rblx_terrain.deform_terrain_brush",icon="SCULPTMODE_HLT")
        box.label(text="Edits are kept as offsets from the procedural base.",icon="INFO")
        box=layout.box(); box.label(text="Preview & Analysis",icon="VIEW_CAMERA")
        box.operator("rblx_terrain.create_voxel_preview",icon="MESH_CUBE")
        box.operator("rblx_terrain.toggle_slope_overlay",icon="MOD_SMOOTH")
        box.operator("rblx_terrain.create_scale_dummy",icon="ARMATURE_DATA")
        box=layout.box(); box.label(text="Output & Roblox Export",icon="EXPORT")
        box.prop(s,"output_name"); box.prop(s,"smooth_shading")
        box.prop(s,"tile_size_studs"); box.prop(s,"palette_file")
        box.prop(s,"package_directory")
        box.operator("rblx_terrain.generate",icon="MESH_GRID")
        box.operator("rblx_terrain.export_roblox_package",icon="EXPORT")
        box.separator()
        box.operator("rblx_terrain.preflight",icon="CHECKMARK")
        box.operator("rblx_terrain.chunk_mesh",icon="MOD_DECIM")
        box.operator("rblx_terrain.export_heightmap",text="Export Preview Heightmap",icon="IMAGE")
        layout.label(text="Production export: 4 studs/pixel, 4096px max per tile.",icon="INFO")

def register():
    register_classes(CLASSES + (RBLX_PT_terrain,))
    bpy.types.Scene.rblx_terrain = bpy.props.PointerProperty(type=__import__(__package__ + ".operators",fromlist=["RBLXTerrainSettings"]).RBLXTerrainSettings)

def unregister():
    if hasattr(bpy.types.Scene,"rblx_terrain"):
        del bpy.types.Scene.rblx_terrain
    unregister_classes(CLASSES + (RBLX_PT_terrain,))
