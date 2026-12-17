# SPDX-License-Identifier: MIT
"""Blender operators for connected, non-destructive multi-tile shaping."""
import math

import bpy
from mathutils import Vector

from .rblxterrain.hydrology import simulate_2d_surface_hydrology
from .rblxterrain.water_geometry import build_surface_water_mesh
from .rblxterrain.shaping import (
    build_heightfield_mosaic,
    apply_building_pad,
    apply_road_cut_fill,
    apply_river_channel,
    simulate_river_hydrology,
    apply_terrain_brush,
    compute_slope_grid,
    apply_connected_erosion,
    MAX_MOSAIC_SAMPLES,
)


def _is_identity(value, tolerance=1.0e-5):
    return abs(float(value)) <= tolerance


def _collect_selected_tiles(context):
    settings = context.scene.rblx_terrain
    selected = list(context.selected_objects)
    meshes = [obj for obj in selected if obj.type == "MESH" and
              obj.get("rblxterrain_resolution") is not None]
    if not meshes:
        active = context.active_object
        if active is not None and active.type == "MESH" and active.get("rblxterrain_resolution") is not None:
            meshes = [active]
        else:
            fallback = bpy.data.objects.get(settings.output_name)
            if fallback is not None and fallback.type == "MESH":
                meshes = [fallback]
    if not meshes:
        raise ValueError(
            "Select one or more generated RBLX terrain meshes. Select every adjacent tile the edit should cross."
        )

    tiles = []
    total_source_samples = 0
    shared_metadata = None
    for obj in meshes:
        if obj.get("rblxterrain_chunk_index") is not None:
            raise ValueError(
                "%s is a Roblox mesh chunk. Select the original unchunked tile meshes for terrain shaping."
                % obj.name
            )
        if bpy.data.collections.get(obj.name + "_RobloxChunks") is not None:
            raise ValueError(
                "%s has been split into Roblox chunks. Regenerate or combine it before terrain shaping."
                % obj.name
            )
        nx = int(obj.get("rblxterrain_resolution", 0))
        nz = int(obj.get("rblxterrain_resolution_z", nx))
        if nx < 2 or nz < 2 or len(obj.data.vertices) != nx * nz:
            raise ValueError("%s is not a supported regular heightfield mesh" % obj.name)
        required = (
            ("RBLX_BaseElevation", "FLOAT"),
            ("RBLX_Elevation", "FLOAT"),
            ("RBLX_Slope", "FLOAT"),
        )
        for attr_name, data_type in required:
            attr = obj.data.attributes.get(attr_name)
            if (attr is None or attr.domain != "POINT" or attr.data_type != data_type or
                    len(attr.data) != nx * nz):
                raise ValueError("%s is missing a valid %s edit attribute" % (obj.name, attr_name))
        width = float(obj.get("rblxterrain_width_studs", 0.0))
        depth = float(obj.get("rblxterrain_depth_studs", 0.0))
        origin_x = float(obj.get("rblxterrain_origin_x_studs", float("nan")))
        origin_y = float(obj.get("rblxterrain_origin_y_studs", float("nan")))
        height_scale = float(obj.get("rblxterrain_height_studs", float("nan")))
        sea_level = float(obj.get("rblxterrain_sea_level_y_studs", float("nan")))
        world_span = float(obj.get("rblxterrain_world_span_studs", float("nan")))
        seed = int(obj.get("rblxterrain_seed", -1))
        field_signature = str(obj.get("rblxterrain_field_signature", ""))
        if (not all(math.isfinite(value) for value in
                    (width, depth, origin_x, origin_y, height_scale, sea_level, world_span)) or
                width <= 0.0 or depth <= 0.0 or height_scale <= 0.0 or world_span <= 0.0 or seed < 0):
            raise ValueError("%s has invalid world dimensions, origin or terrain metadata" % obj.name)
        if not field_signature and len(meshes) > 1:
            raise ValueError(
                "%s predates the shared terrain-field signature. Regenerate all selected tiles with RBLX Terrain Studio 0.7.0 for multi-tile editing."
                % obj.name
            )
        metadata = (seed, world_span, height_scale, sea_level, field_signature)
        if shared_metadata is None:
            shared_metadata = metadata
        elif (metadata[0] != shared_metadata[0] or metadata[4] != shared_metadata[4] or
              any(abs(metadata[index] - shared_metadata[index]) > 1.0e-4 for index in (1, 2, 3))):
            raise ValueError("Selected tiles must share the same terrain generation settings, seed, world envelope, elevation range and sea level")
        if obj.parent is not None:
            raise ValueError("%s is parented; unparent it while keeping its world transform before shaping" % obj.name)
        if obj.rotation_mode == "QUATERNION":
            rotated = abs(float(obj.rotation_quaternion.angle)) > 1.0e-5
        elif obj.rotation_mode == "AXIS_ANGLE":
            rotated = abs(float(obj.rotation_axis_angle[0])) > 1.0e-5
        else:
            rotated = (
                not _is_identity(obj.rotation_euler.x) or
                not _is_identity(obj.rotation_euler.y) or
                not _is_identity(obj.rotation_euler.z)
            )
        if rotated or any(abs(float(obj.scale[i]) - 1.0) > 1.0e-5 for i in range(3)):
            raise ValueError("%s has unapplied rotation or scale; apply transforms before shaping" % obj.name)
        if (abs(float(obj.location.x) - origin_x) > 1.0e-4 or
                abs(float(obj.location.y) - origin_y) > 1.0e-4 or
                abs(float(obj.location.z)) > 1.0e-4):
            raise ValueError("%s has moved from its generated world-space origin" % obj.name)

        total_source_samples += nx * nz
        if total_source_samples > MAX_MOSAIC_SAMPLES + 65536:
            raise ValueError(
                "Selected source meshes exceed the connected shaping sample budget. "
                "Reduce mesh resolution or select a smaller tile group."
            )
        heights = []
        for z in range(nz):
            row = []
            for x in range(nx):
                value = float(obj.data.vertices[z * nx + x].co.z)
                if not math.isfinite(value):
                    raise ValueError("%s contains a non-finite terrain elevation" % obj.name)
                row.append(value)
            heights.append(row)
        tiles.append({
            "name": obj.name, "grid": heights, "origin_x": origin_x,
            "origin_y": origin_y, "width": width, "depth": depth,
            "source": obj,
        })

    mosaic = build_heightfield_mosaic(tiles)
    mosaic["seed"] = shared_metadata[0]
    mosaic["world_span"] = shared_metadata[1]
    mosaic["height_scale"] = shared_metadata[2]
    mosaic["sea_level"] = shared_metadata[3]
    mosaic["field_signature"] = shared_metadata[4]
    return tiles, mosaic


def _report_tile_boundary_validation(operator, mosaic):
    validation = mosaic.get("boundary_validation", {})
    if validation.get("valid", True):
        return
    errors = [
        edge.get("max_error") for edge in validation.get("edges", ())
        if edge.get("max_error") is not None
    ]
    maximum = max(errors, default=0.0)
    operator.report(
        {"WARNING"},
        "Tile seam validation found %d mismatched edge(s); maximum elevation delta %.5g studs. Shared samples will be averaged."
        % (validation.get("mismatched_edge_count", 0), maximum),
    )


def _write_mosaic(mosaic, operation):
    """Write one edited world grid back to every tile, including shared seam rows."""
    grid = mosaic["grid"]
    slopes = compute_slope_grid(grid, mosaic["spacing_x"], mosaic["spacing_y"])
    for mapping in mosaic["tiles"]:
        obj = mapping["source"]
        nx, nz = mapping["samples_x"], mapping["samples_z"]
        x_start, z_start = mapping["x_start"], mapping["z_start"]
        elevations = []
        slope_values = []
        for z in range(nz):
            for x in range(nx):
                value = float(grid[z_start + z][x_start + x])
                obj.data.vertices[z * nx + x].co.z = value
                elevations.append(value)
                slope_values.append(float(slopes[z_start + z][x_start + x]))
        elevation_attr = obj.data.attributes.get("RBLX_Elevation")
        slope_attr = obj.data.attributes.get("RBLX_Slope")
        elevation_attr.data.foreach_set("value", elevations)
        slope_attr.data.foreach_set("value", slope_values)
        obj.data.update()
        obj["rblxterrain_last_shaping_operation"] = str(operation)
        obj["rblxterrain_shaping_revision"] = int(obj.get("rblxterrain_shaping_revision", 0)) + 1
    return sum(mapping["samples_x"] * mapping["samples_z"] for mapping in mosaic["tiles"])


def _curve_polyline_world(curve):
    """Sample one Blender Bézier or Poly spline in world X/Y coordinates."""
    if len(curve.data.splines) != 1:
        raise ValueError("Apply one road or river spline at a time; separate splines are independent paths")
    points = []
    for spline in curve.data.splines:
        if spline.type == "BEZIER":
            bezier = list(spline.bezier_points)
            if len(bezier) < 2:
                continue
            segment_count = len(bezier) if spline.use_cyclic_u else len(bezier) - 1
            for index in range(segment_count):
                first = bezier[index]
                second = bezier[(index + 1) % len(bezier)]
                p0 = first.co
                p1 = first.handle_right
                p2 = second.handle_left
                p3 = second.co
                for step in range(12):
                    t = step / 12.0
                    u = 1.0 - t
                    local = (p0 * (u ** 3) + p1 * (3.0 * u * u * t) +
                             p2 * (3.0 * u * t * t) + p3 * (t ** 3))
                    world = curve.matrix_world @ local
                    points.append((float(world.x), float(world.y)))
                if index == segment_count - 1:
                    world = curve.matrix_world @ p3
                    points.append((float(world.x), float(world.y)))
        elif spline.type == "POLY":
            for point in spline.points:
                world = curve.matrix_world @ Vector((point.co.x, point.co.y, point.co.z, 1.0))
                points.append((float(world.x), float(world.y)))
            if spline.use_cyclic_u and spline.points:
                point = spline.points[0]
                world = curve.matrix_world @ Vector((point.co.x, point.co.y, point.co.z, 1.0))
                points.append((float(world.x), float(world.y)))
        else:
            raise ValueError("Terrain shaping supports Bézier and Poly road/river curves")
    compact = []
    for point in points:
        if not compact or math.hypot(point[0] - compact[-1][0], point[1] - compact[-1][1]) > 1.0e-5:
            compact.append(point)
    if len(compact) < 2:
        raise ValueError("The selected curve needs at least two distinct control points")
    return compact


class RBLX_OT_flatten_building_pad(bpy.types.Operator):
    bl_idname = "rblx_terrain.flatten_building_pad"
    bl_label = "Flatten Building Pad"
    bl_description = "Flatten a building site across all selected adjacent terrain tiles"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        try:
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            changed = apply_building_pad(
                mosaic["grid"], mosaic["min_x"], mosaic["min_y"],
                mosaic["spacing_x"], mosaic["spacing_y"],
                context.scene.cursor.location.x, context.scene.cursor.location.y,
                settings.pad_width_studs, settings.pad_depth_studs,
                settings.pad_falloff_studs,
            )
            if not changed:
                raise ValueError("Building pad did not intersect the selected terrain tiles")
            tile_count = len(mosaic["tiles"])
            _write_mosaic(mosaic, "BUILDING_PAD")
            for mapping in mosaic["tiles"]:
                obj = mapping["source"]
                obj["rblxterrain_building_pad_count"] = int(
                    obj.get("rblxterrain_building_pad_count", 0)
                ) + 1
            self.report({"INFO"}, "Flattened %d samples across %d terrain tile(s)" % (changed, tile_count))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_apply_path_shaping(bpy.types.Operator):
    bl_idname = "rblx_terrain.apply_path_shaping"
    bl_label = "Apply Road / River to Terrain"
    bl_description = "Cut/fill a road or carve a river channel from the selected curve across adjacent tiles"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        curve = context.active_object
        if curve is None or curve.type != "CURVE":
            self.report({"ERROR"}, "Select the styled road or river curve as the active object")
            return {"CANCELLED"}
        kind = str(curve.get("rblxterrain_curve_kind", settings.curve_kind)).upper()
        try:
            points = _curve_polyline_world(curve)
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            width = float(curve.get("rblxterrain_curve_width_studs", settings.curve_width_studs))
            if kind == "RIVER":
                depth = float(curve.get("rblxterrain_river_depth_studs", settings.river_depth_studs))
                changed = apply_river_channel(
                    mosaic["grid"], mosaic["min_x"], mosaic["min_y"],
                    mosaic["spacing_x"], mosaic["spacing_y"], points,
                    width, depth, settings.river_bank_studs,
                )
                flow_stats = simulate_river_hydrology(
                    mosaic["grid"], mosaic["min_x"], mosaic["min_y"],
                    mosaic["spacing_x"], mosaic["spacing_y"], points,
                    width,
                    discharge_m3_s=settings.river_discharge_m3_s,
                    roughness=settings.river_manning_roughness,
                    time_step_seconds=settings.river_time_step_seconds,
                    simulation_steps=settings.river_simulation_steps,
                    sediment_capacity=settings.river_sediment_capacity,
                    erosion_rate_m_per_hour=settings.river_erosion_rate_m_per_hour,
                    deposition_rate_m_per_hour=settings.river_deposition_rate_m_per_hour,
                )
                curve["rblxterrain_river_reach_count"] = int(flow_stats["reach_count"])
                curve["rblxterrain_river_water_in_m3"] = float(flow_stats["water_in_m3"])
                curve["rblxterrain_river_water_out_m3"] = float(flow_stats["water_out_m3"])
                curve["rblxterrain_river_water_stored_m3"] = float(flow_stats["water_stored_m3"])
                curve["rblxterrain_river_sediment_eroded_m3"] = float(flow_stats["sediment_eroded_m3"])
                curve["rblxterrain_river_sediment_deposited_m3"] = float(flow_stats["sediment_deposited_m3"])
                curve["rblxterrain_river_sediment_exported_m3"] = float(flow_stats["sediment_exported_m3"])
                curve["rblxterrain_river_sediment_stored_m3"] = float(flow_stats["sediment_stored_m3"])
                operation = "RIVER_CHANNEL_AND_FLOW"
            elif kind == "ROAD":
                changed = apply_road_cut_fill(
                    mosaic["grid"], mosaic["min_x"], mosaic["min_y"],
                    mosaic["spacing_x"], mosaic["spacing_y"], points,
                    width, settings.road_shoulder_studs, settings.road_crown_studs,
                    settings.road_max_grade_percent,
                    settings.road_vertical_curve_length_studs,
                )
                operation = "ROAD_CUT_FILL"
            else:
                raise ValueError("Curve must be styled as ROAD or RIVER before applying it")
            if not changed:
                raise ValueError("The curve does not intersect the selected terrain tiles")
            tile_count = len(mosaic["tiles"])
            _write_mosaic(mosaic, operation)
            if kind == "RIVER":
                self.report({"INFO"}, (
                    "Carved %d samples across %d tile(s); routed %.2f m³ water through %d reaches; "
                    "eroded %.4f m³ and deposited %.4f m³ sediment"
                    % (
                        changed, tile_count, flow_stats["water_out_m3"],
                        flow_stats["reach_count"], flow_stats["sediment_eroded_m3"],
                        flow_stats["sediment_deposited_m3"],
                    )
                ))
            else:
                self.report({"INFO"}, "Applied engineered road grading to %d samples across %d tile(s)" % (
                    changed, tile_count,
                ))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_deform_terrain_brush(bpy.types.Operator):
    bl_idname = "rblx_terrain.deform_terrain_brush"
    bl_label = "Apply Terrain Deformation Brush"
    bl_description = "Raise, lower, smooth or flatten terrain around the 3D cursor across selected tiles"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        try:
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            changed = apply_terrain_brush(
                mosaic["grid"], mosaic["min_x"], mosaic["min_y"],
                mosaic["spacing_x"], mosaic["spacing_y"],
                context.scene.cursor.location.x, context.scene.cursor.location.y,
                settings.deform_radius_studs, settings.deform_strength_studs,
                mode=settings.deform_mode, falloff=settings.deform_falloff,
                smooth_factor=settings.deform_smooth_factor,
            )
            if not changed:
                raise ValueError("The deformation brush did not affect the selected terrain tiles")
            tile_count = len(mosaic["tiles"])
            _write_mosaic(mosaic, "BRUSH_" + settings.deform_mode)
            self.report({"INFO"}, "Deformed %d samples across %d tile(s)" % (changed, tile_count))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}




class RBLX_OT_simulate_2d_surface_hydrology(bpy.types.Operator):
    bl_idname = "rblx_terrain.simulate_2d_surface_hydrology"
    bl_label = "Run 2D Surface Hydrology"
    bl_description = "Simulate rainfall runoff, overland flow and sediment exchange across selected adjacent terrain tiles"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        try:
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            stats = simulate_2d_surface_hydrology(
                mosaic["grid"],
                mosaic["spacing_x"],
                mosaic["spacing_y"],
                rainfall_mm_per_hour=settings.surface_rainfall_mm_per_hour,
                infiltration_mm_per_hour=settings.surface_infiltration_mm_per_hour,
                duration_seconds=settings.surface_hydrology_duration_seconds,
                time_step_seconds=settings.surface_hydrology_time_step_seconds,
                manning_roughness=settings.surface_hydrology_roughness,
                sediment_capacity=settings.surface_hydrology_sediment_capacity,
                erosion_rate_mm_per_hour=settings.surface_hydrology_erosion_mm_per_hour,
                deposition_rate_mm_per_hour=settings.surface_hydrology_deposition_mm_per_hour,
                open_boundary=settings.surface_hydrology_open_boundary,
                return_water_grid=settings.hydrology_create_water_geometry,
            )
            _write_mosaic(mosaic, "HYDROLOGY_2D")
            if settings.hydrology_create_water_geometry:
                from .hydrology_ops import _create_runoff_surface
                runoff_geometry = build_surface_water_mesh(
                    stats["water_surface_grid_studs"],
                    stats["water_depth_grid_m"],
                    mosaic["min_x"], mosaic["min_y"],
                    mosaic["spacing_x"], mosaic["spacing_y"],
                    minimum_depth_m=settings.hydrology_overland_water_minimum_depth_m,
                )
                _create_runoff_surface(
                    context.scene,
                    runoff_geometry,
                    group="OVERLAND_RUNOFF",
                    name="RBLX_OverlandRunoff",
                    metadata={
                        "rblxterrain_runoff_duration_seconds": float(settings.surface_hydrology_duration_seconds),
                        "rblxterrain_runoff_water_stored_m3": float(stats["water_stored_m3"]),
                        "rblxterrain_runoff_open_boundary": bool(settings.surface_hydrology_open_boundary),
                    },
                )
            active = context.active_object
            if active is not None and active.type == "CURVE":
                for key, value in stats.items():
                    if isinstance(value, (int, float, bool)):
                        active["rblxterrain_hydrology_2d_" + key] = value
            self.report({"INFO"}, (
                "2D runoff completed: %.3f m³ rain, %.3f m³ infiltrated, %.3f m³ outlet flow; "
                "eroded %.6f m³ and deposited %.6f m³ sediment."
                % (
                    stats["water_input_m3"], stats["water_infiltrated_m3"],
                    stats["water_outlet_m3"], stats["sediment_eroded_m3"],
                    stats["sediment_deposited_m3"],
                )
            ))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_connected_erosion(bpy.types.Operator):
    bl_idname = "rblx_terrain.connected_erosion"
    bl_label = "Run Connected Erosion"
    bl_description = "Run hydraulic, drainage and thermal erosion once over the selected multi-tile terrain mosaic"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        from .operators import _config, _region_river_scale, _terrain_field_signature
        try:
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            active_signature = _terrain_field_signature(_config(settings), settings.sea_level_y)
            if mosaic["field_signature"] and active_signature != mosaic["field_signature"]:
                raise ValueError(
                    "Terrain generation settings differ from the selected tiles. Restore their shared profile/seed/world settings before running connected erosion."
                )
            if not (settings.erosion_iterations or settings.river_strength or settings.thermal_iterations):
                raise ValueError("Enable at least one hydraulic, river or thermal erosion pass first")
            apply_connected_erosion(
                mosaic["grid"],
                hydraulic_iterations=settings.erosion_iterations,
                rain=settings.erosion_rain,
                capacity=settings.erosion_capacity,
                deposition=settings.erosion_deposition,
                seed=mosaic["seed"],
                river_strength=settings.river_strength * _region_river_scale(settings),
                river_threshold=settings.river_threshold,
                thermal_iterations=settings.thermal_iterations,
                thermal_talus=settings.thermal_talus,
                thermal_strength=settings.thermal_strength,
                inertia=settings.erosion_inertia,
                evaporation=settings.erosion_evaporation,
                min_slope=settings.erosion_min_slope,
                height_scale=mosaic["height_scale"],
                height_offset=mosaic["sea_level"],
            )
            tile_count = len(mosaic["tiles"])
            _write_mosaic(mosaic, "CONNECTED_EROSION")
            self.report({"INFO"}, "Completed connected erosion across %d terrain tile(s)" % tile_count)
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


CLASSES = (
    RBLX_OT_flatten_building_pad,
    RBLX_OT_apply_path_shaping,
    RBLX_OT_simulate_2d_surface_hydrology,
    RBLX_OT_deform_terrain_brush,
    RBLX_OT_connected_erosion,
)
