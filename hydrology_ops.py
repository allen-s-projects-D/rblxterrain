# SPDX-License-Identifier: MIT
"""Blender authoring, analysis and export operators for connected hydrology."""

import json
import math
import os

import bpy
from mathutils import Vector
from bpy.props import StringProperty

from .advanced_shaping_ops import (
    _collect_selected_tiles, _report_tile_boundary_validation, _write_mosaic,
)
from .rblxterrain.hydrology import (
    analyze_watersheds,
    apply_coastal_shaping,
    carve_river_network,
    extract_river_network,
    trace_downstream,
)
from .rblxterrain.regions import signed_distance_to_polygon
from .rblxterrain.water_geometry import (
    build_river_water_volume,
    build_waterfall_volume,
)
from .rblxterrain.mesh_export import write_mesh_binary
from .world_designer import (
    _curve_world_polygon, _inset_water_polygon, _water_material,
    sync_region_water_surfaces,
)


def _collection(scene, name):
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
        scene.collection.children.link(collection)
    elif scene.collection.children.get(name) is None:
        scene.collection.children.link(collection)
    return collection


def _clear_group(scene, collection_name, group_name):
    collection = bpy.data.collections.get(collection_name)
    if collection is None:
        return
    for obj in list(collection.objects):
        if obj.get("rblxterrain_generated_hydrology", False) and (
            not group_name or obj.get("rblxterrain_hydrology_group") == group_name
        ):
            mesh = obj.data if obj.type == "MESH" else None
            curve = obj.data if obj.type == "CURVE" else None
            bpy.data.objects.remove(obj, do_unlink=True)
            if mesh is not None and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
            if curve is not None and curve.users == 0:
                bpy.data.curves.remove(curve)


def _float_attribute(mesh, name, values):
    attribute = mesh.attributes.get(name)
    if attribute is None or attribute.domain != "POINT" or attribute.data_type != "FLOAT":
        if attribute is not None:
            mesh.attributes.remove(attribute)
        attribute = mesh.attributes.new(name, type="FLOAT", domain="POINT")
    if len(attribute.data) != len(mesh.vertices):
        raise ValueError("%s has an incompatible vertex count" % mesh.name)
    attribute.data.foreach_set("value", [float(value) for value in values])
    return attribute


def _int_attribute(mesh, name, values):
    attribute = mesh.attributes.get(name)
    if attribute is None or attribute.domain != "POINT" or attribute.data_type != "INT":
        if attribute is not None:
            mesh.attributes.remove(attribute)
        attribute = mesh.attributes.new(name, type="INT", domain="POINT")
    if len(attribute.data) != len(mesh.vertices):
        raise ValueError("%s has an incompatible vertex count" % mesh.name)
    attribute.data.foreach_set("value", [int(value) for value in values])
    return attribute


def _write_watershed_attributes(mosaic, analysis):
    for mapping in mosaic["tiles"]:
        obj = mapping["source"]
        nx, nz = mapping["samples_x"], mapping["samples_z"]
        x_start, z_start = mapping["x_start"], mapping["z_start"]
        accumulation = []
        mfd = []
        orders = []
        basins = []
        for z in range(nz):
            for x in range(nx):
                gx, gz = x_start + x, z_start + z
                accumulation.append(analysis["accumulation"][gz][gx])
                mfd.append(analysis["mfd_accumulation"][gz][gx])
                orders.append(analysis["stream_order"][gz][gx])
                basins.append(analysis["basin_ids"][gz][gx])
        _float_attribute(obj.data, "RBLX_FlowAccumulation", accumulation)
        _float_attribute(obj.data, "RBLX_MFDFlowAccumulation", mfd)
        _int_attribute(obj.data, "RBLX_StreamOrder", orders)
        _int_attribute(obj.data, "RBLX_WatershedId", basins)
        obj["rblxterrain_watershed_count"] = int(analysis["basin_count"])
        obj["rblxterrain_watershed_analysis_revision"] = int(
            obj.get("rblxterrain_watershed_analysis_revision", 0)
        ) + 1


def _create_watershed_divides(scene, mosaic, analysis):
    """Create a bounded visual divide overlay; point attributes retain full detail."""
    collection_name = "RBLX Hydrology Analysis"
    group = "WATERSHED_DIVIDES"
    _clear_group(scene, collection_name, group)
    grid = mosaic["grid"]
    basins = analysis["basin_ids"]
    rows, columns = len(grid), len(grid[0])
    min_x, min_y = mosaic["min_x"], mosaic["min_y"]
    sx, sy = mosaic["spacing_x"], mosaic["spacing_y"]
    candidate_count = 0
    for y in range(rows):
        for x in range(columns):
            current = int(basins[y][x])
            if x + 1 < columns and current != int(basins[y][x + 1]):
                candidate_count += 1
            if y + 1 < rows and current != int(basins[y + 1][x]):
                candidate_count += 1
    maximum_segments = 200000
    stride = max(1, int(math.ceil(candidate_count / float(maximum_segments))))
    vertices, edges = [], []
    segment_index = 0
    for y in range(rows):
        for x in range(columns):
            current = int(basins[y][x])
            if x + 1 < columns and current != int(basins[y][x + 1]):
                if segment_index % stride == 0:
                    boundary_x = min_x + (x + 0.5) * sx
                    center_y = min_y + y * sy
                    elevation = (float(grid[y][x]) + float(grid[y][x + 1])) * 0.5 + 0.35
                    start = len(vertices)
                    vertices.extend((
                        (boundary_x, center_y - sy * 0.5, elevation),
                        (boundary_x, center_y + sy * 0.5, elevation),
                    ))
                    edges.append((start, start + 1))
                segment_index += 1
            if y + 1 < rows and current != int(basins[y + 1][x]):
                if segment_index % stride == 0:
                    boundary_y = min_y + (y + 0.5) * sy
                    center_x = min_x + x * sx
                    elevation = (float(grid[y][x]) + float(grid[y + 1][x])) * 0.5 + 0.35
                    start = len(vertices)
                    vertices.extend((
                        (center_x - sx * 0.5, boundary_y, elevation),
                        (center_x + sx * 0.5, boundary_y, elevation),
                    ))
                    edges.append((start, start + 1))
                segment_index += 1
    if not edges:
        return None
    mesh = bpy.data.meshes.new("RBLX_WatershedDivides_Mesh")
    mesh.from_pydata(vertices, edges, [])
    mesh.update()
    obj = bpy.data.objects.new("RBLX_WatershedDivides", mesh)
    _collection(scene, collection_name).objects.link(obj)
    obj.display_type = "WIRE"
    obj.show_in_front = True
    obj.color = (0.95, 0.62, 0.14, 1.0)
    obj["rblxterrain_generated_hydrology"] = True
    obj["rblxterrain_hydrology_group"] = group
    obj["rblxterrain_hydrology_kind"] = "WATERSHED_DIVIDES"
    obj["rblxterrain_basin_count"] = int(analysis["basin_count"])
    obj["rblxterrain_divide_segments_total"] = int(candidate_count)
    obj["rblxterrain_divide_segments_displayed"] = int(len(edges))
    obj["rblxterrain_divide_display_stride"] = int(stride)
    return obj


def _world_cell(mosaic, x, y):
    return (
        float(mosaic["min_x"]) + int(x) * float(mosaic["spacing_x"]),
        float(mosaic["min_y"]) + int(y) * float(mosaic["spacing_y"]),
        float(mosaic["grid"][int(y)][int(x)]),
    )


def _make_polyline_curve(scene, collection_name, name, points, properties):
    if len(points) < 2:
        return None
    curve_data = bpy.data.curves.new(name + "_Curve", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.resolution_u = 1
    curve_data.bevel_depth = 0.0
    spline = curve_data.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for point, value in zip(spline.points, points):
        point.co = (float(value[0]), float(value[1]), float(value[2]), 1.0)
    obj = bpy.data.objects.new(name, curve_data)
    _collection(scene, collection_name).objects.link(obj)
    obj.display_type = "WIRE"
    obj.show_in_front = True
    obj.hide_render = True
    obj["rblxterrain_generated_hydrology"] = True
    for key, value in properties.items():
        obj[key] = value
    return obj


def _make_water_mesh(scene, collection_name, name, geometry, kind, properties):
    vertices = geometry.get("vertices", [])
    triangles = geometry.get("triangles", [])
    if not vertices or not triangles:
        return None
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(vertices, [], triangles)
    mesh.update()
    mesh.validate(clean_customdata=False)
    obj = bpy.data.objects.new(name, mesh)
    _collection(scene, collection_name).objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.color = (0.035, 0.24, 0.34, 0.72)
    obj["rblxterrain_generated_hydrology"] = True
    obj["rblxterrain_hydrology_group"] = "WATER_GEOMETRY"
    obj["rblxterrain_hydrology_kind"] = str(kind)
    obj["rblxterrain_water_volume"] = True
    for key, value in properties.items():
        obj[key] = value
    mesh.materials.clear()
    mesh.materials.append(_water_material())
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    return obj


def _create_runoff_surface(
    scene, mesh_geometry, group="OVERLAND_RUNOFF", name="RBLX_OverlandRunoff",
    metadata=None,
):
    _clear_group(scene, "RBLX Hydrology Water", group)
    if not mesh_geometry.get("triangles"):
        return None
    obj = _make_water_mesh(
        scene, "RBLX Hydrology Water", name, mesh_geometry, "OVERLAND_RUNOFF",
        dict(metadata or {}),
    )
    if obj is not None:
        obj["rblxterrain_hydrology_group"] = group
        obj["rblxterrain_water_representation"] = "2D surface-flow water sheet"
    return obj


def _fast_signed_distance(x, y, polygon):
    inside = False
    minimum = float("inf")
    for index, (x1, y1) in enumerate(polygon):
        x2, y2 = polygon[(index + 1) % len(polygon)]
        dx, dy = x2 - x1, y2 - y1
        length_sq = dx * dx + dy * dy
        if length_sq > 1e-12:
            amount = max(
                0.0,
                min(1.0, ((x - x1) * dx + (y - y1) * dy) / length_sq),
            )
            minimum = min(
                minimum,
                math.hypot(x - (x1 + amount * dx), y - (y1 + amount * dy)),
            )
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * dx / dy:
            inside = not inside
    return minimum if inside else -minimum


def _closest_polygon_point(x, y, polygon):
    best = None
    best_distance = float("inf")
    for index, (x1, y1) in enumerate(polygon):
        x2, y2 = polygon[(index + 1) % len(polygon)]
        dx, dy = x2 - x1, y2 - y1
        length_sq = dx * dx + dy * dy
        amount = 0.0 if length_sq <= 1e-12 else max(
            0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length_sq)
        )
        candidate = (x1 + amount * dx, y1 + amount * dy)
        distance = math.hypot(x - candidate[0], y - candidate[1])
        if distance < best_distance:
            best_distance, best = distance, candidate
    return best


def _find_lake_spill(scene, mosaic, analysis, lake_object):
    settings = lake_object.rblx_world_region
    if settings.feature_type != "LAKE" or not settings.lake_outlet_enabled:
        raise ValueError("Enable downstream outlet generation on the selected Lake region")
    polygon = _curve_world_polygon(lake_object)
    try:
        water_polygon = _inset_water_polygon(
            polygon, settings.lake_shoreline_inset_studs
        )
    except ValueError:
        water_polygon = polygon
    spacing = max(float(mosaic["spacing_x"]), float(mosaic["spacing_y"]))
    margin = spacing * 2.5
    candidates = []
    min_x, min_y = float(mosaic["min_x"]), float(mosaic["min_y"])
    rows, columns = len(mosaic["grid"]), len(mosaic["grid"][0])
    lake_level = (
        float(scene.rblx_terrain.sea_level_y)
        + float(settings.lake_level_offset_studs)
    )
    for y in range(rows):
        world_y = min_y + y * float(mosaic["spacing_y"])
        for x in range(columns):
            world_x = min_x + x * float(mosaic["spacing_x"])
            signed = _fast_signed_distance(world_x, world_y, polygon)
            if signed > 0.0 or signed < -margin:
                continue
            bed = float(mosaic["grid"][y][x])
            if bed >= lake_level:
                continue
            candidates.append((
                bed, abs(signed), x, y, world_x, world_y, signed
            ))
    if not candidates:
        raise ValueError(
            "No below-water terrain sample touches the lake shoreline. "
            "Lower the lake outlet terrain, increase its water level, or enlarge the selected tile mosaic."
        )
    if settings.lake_outlet_mode == "CURSOR":
        cursor = scene.cursor.location
        spill = min(
            candidates,
            key=lambda item: (
                (item[4] - float(cursor.x)) ** 2
                + (item[5] - float(cursor.y)) ** 2,
                item[0], item[1], item[3], item[2],
            ),
        )
    else:
        spill = min(
            candidates,
            key=lambda item: (item[0], item[1], item[3], item[2]),
        )
    _bed, _distance, x, y, world_x, world_y, signed = spill
    path = trace_downstream(analysis, x, y)
    basin_id = int(analysis["basin_ids"][y][x])
    boundary_point = _closest_polygon_point(world_x, world_y, water_polygon)
    return {
        "cell": (x, y),
        "path": path,
        "basin_id": basin_id,
        "water_level": lake_level,
        "edge_position": boundary_point,
        "lake_bed": lake_level - float(settings.lake_depth_studs),
        "signed_distance": float(signed),
        "water_depth": float(settings.lake_depth_studs),
        "outlet_mode": str(settings.lake_outlet_mode),
    }


def _flow_water_depth(accumulation, maximum_accumulation, settings):
    base = float(settings.hydrology_water_base_depth_studs)
    scale = float(settings.hydrology_water_depth_scale_studs)
    ratio = math.log1p(max(0.0, float(accumulation))) / max(
        1e-9, math.log1p(max(1.0, float(maximum_accumulation)))
    )
    return base + scale * max(0.0, min(1.0, ratio))


def _create_river_assets(
    scene, mosaic, network, analysis, settings, lake_object=None, spill=None,
):
    _clear_group(scene, "RBLX Hydrology Guides", "RIVER_GUIDES")
    _clear_group(scene, "RBLX Hydrology Water", "RIVER_WATER")
    _clear_group(scene, "RBLX Hydrology Waterfalls", "WATERFALLS")
    reaches = network["reaches"]
    maximum_accumulation = max(
        (float(value) for row in analysis["accumulation"] for value in row),
        default=1.0,
    )
    water_count = 0
    waterfall_count = 0
    guide_count = 0
    lake_outlet_connected = False
    for reach in reaches:
        cells = list(reach["cells"])
        if len(cells) < 2:
            continue
        order = max(1, int(reach["stream_order"]))
        width = float(settings.hydrology_channel_width_studs) * min(
            2.5, 1.0 + 0.22 * (order - 1)
        )
        centerline = []
        route_points = []
        for cell_index, (x, y) in enumerate(cells):
            px, py, bed = _world_cell(mosaic, x, y)
            accumulation = float(analysis["accumulation"][y][x])
            depth = _flow_water_depth(accumulation, maximum_accumulation, settings)
            centerline.append((px, py, bed, depth))
            route_points.append((px, py, bed + 0.2))
        spill_index = None
        if (
            spill is not None and lake_object is not None
            and not lake_outlet_connected
        ):
            try:
                spill_index = cells.index(tuple(spill["cell"]))
            except ValueError:
                spill_index = None
        is_lake_outlet = spill_index is not None
        if is_lake_outlet:
            edge_x, edge_y = spill["edge_position"]
            centerline.insert(spill_index, (
                float(edge_x), float(edge_y), float(spill["lake_bed"]),
                float(spill["water_depth"]),
            ))
            route_points.insert(spill_index, (
                float(edge_x), float(edge_y), float(spill["water_level"]) + 0.2,
            ))
            lake_outlet_connected = True
        properties = {
            "rblxterrain_hydrology_group": "RIVER_GUIDES",
            "rblxterrain_hydrology_kind": "RIVER_GUIDE",
            "rblxterrain_river_reach_id": str(reach["id"]),
            "rblxterrain_stream_order": int(order),
            "rblxterrain_basin_id": int(reach["basin_id"]),
            "rblxterrain_channel_width_studs": float(width),
            "rblxterrain_generated_hydrology": True,
            "rblxterrain_curve_kind": "RIVER",
            "rblxterrain_curve_width_studs": float(width),
            "rblxterrain_river_depth_studs": float(settings.hydrology_channel_depth_studs),
            "rblxterrain_source_lake": lake_object.name if is_lake_outlet else "",
        }
        if _make_polyline_curve(
            scene, "RBLX Hydrology Guides",
            "RBLX_River_" + str(reach["id"]), route_points, properties,
        ):
            guide_count += 1
        if settings.hydrology_create_water_geometry:
            volume = build_river_water_volume(
                centerline, width * 0.5,
                water_depth_studs=float(settings.hydrology_water_base_depth_studs),
            )
            water_obj = _make_water_mesh(
                scene, "RBLX Hydrology Water",
                "RBLX_RiverWater_" + str(reach["id"]), volume, "RIVER",
                {
                    "rblxterrain_hydrology_group": "RIVER_WATER",
                    "rblxterrain_river_reach_id": str(reach["id"]),
                    "rblxterrain_stream_order": int(order),
                    "rblxterrain_basin_id": int(reach["basin_id"]),
                    "rblxterrain_source_lake": lake_object.name if is_lake_outlet else "",
                },
            )
            if water_obj is not None:
                water_count += 1

        if settings.hydrology_create_water_geometry:
            for index, (first, second) in enumerate(zip(centerline, centerline[1:])):
                upper_surface = first[2] + first[3]
                lower_surface = second[2] + second[3]
                drop = upper_surface - lower_surface
                if drop <= float(settings.hydrology_waterfall_drop_threshold_studs):
                    continue
                waterfall = build_waterfall_volume(
                    (first[0], first[1], upper_surface),
                    (second[0], second[1], lower_surface),
                    width * 0.5,
                    minimum_drop_studs=float(settings.hydrology_waterfall_drop_threshold_studs),
                )
                obj = _make_water_mesh(
                    scene, "RBLX Hydrology Waterfalls",
                    "RBLX_Waterfall_%s_%03d" % (reach["id"], index),
                    waterfall, "WATERFALL",
                    {
                        "rblxterrain_hydrology_group": "WATERFALLS",
                        "rblxterrain_river_reach_id": str(reach["id"]),
                        "rblxterrain_stream_order": int(order),
                        "rblxterrain_basin_id": int(reach["basin_id"]),
                        "rblxterrain_drop_studs": float(drop),
                    },
                )
                if obj is not None:
                    waterfall_count += 1
    return {
        "reach_count": guide_count, "water_volume_count": water_count,
        "waterfall_count": waterfall_count,
    }


class RBLX_OT_analyze_watersheds(bpy.types.Operator):
    bl_idname = "rblx_terrain.analyze_watersheds"
    bl_label = "Analyze Watersheds"
    bl_description = "Calculate drainage basins, divides, flow accumulation and Strahler stream order"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            analysis = analyze_watersheds(mosaic["grid"])
            _write_watershed_attributes(mosaic, analysis)
            divide = _create_watershed_divides(context.scene, mosaic, analysis)
            self.report({"INFO"}, (
                "Watershed analysis found %d basin(s), %d boundary outlet(s)%s."
                % (
                    analysis["basin_count"], len(analysis["outlets"]),
                    " and created the watershed divide overlay" if divide else "",
                )
            ))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_generate_river_network(bpy.types.Operator):
    bl_idname = "rblx_terrain.generate_river_network"
    bl_label = "Generate Automatic River Network"
    bl_description = "Extract tributaries and major rivers from drainage accumulation, then carve channels and valleys"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        lake_object = None
        try:
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            analysis = analyze_watersheds(mosaic["grid"])
            network = extract_river_network(
                analysis,
                minimum_accumulation_cells=settings.hydrology_channel_threshold_cells,
                minimum_order=settings.hydrology_minimum_stream_order,
            )
            if not network["reaches"]:
                raise ValueError(
                    "No channels met the accumulation threshold. Lower Channel Accumulation Threshold and retry."
                )
            stats = carve_river_network(
                mosaic["grid"], network["reaches"],
                mosaic["spacing_x"], mosaic["spacing_y"], mosaic["height_scale"],
                channel_width_studs=settings.hydrology_channel_width_studs,
                channel_depth_studs=settings.hydrology_channel_depth_studs,
                valley_width_studs=settings.hydrology_valley_width_studs,
                valley_depth_studs=settings.hydrology_valley_depth_studs,
            )
            _write_mosaic(mosaic, "AUTOMATIC_RIVER_NETWORK")
            _write_watershed_attributes(mosaic, analysis)
            _create_watershed_divides(context.scene, mosaic, analysis)
            geometry_stats = _create_river_assets(
                context.scene, mosaic, network, analysis, settings
            )
            for mapping in mosaic["tiles"]:
                mapping["source"]["rblxterrain_river_network_revision"] = int(
                    mapping["source"].get("rblxterrain_river_network_revision", 0)
                ) + 1
            self.report({"INFO"}, (
                "Generated %d river reach(es), %d water volume(s), %d waterfall(s), "
                "and carved %d terrain sample(s)."
                % (
                    geometry_stats["reach_count"],
                    geometry_stats["water_volume_count"],
                    geometry_stats["waterfall_count"],
                    stats["changed_cells"],
                )
            ))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_generate_lake_river_network(bpy.types.Operator):
    bl_idname = "rblx_terrain.generate_lake_river_network"
    bl_label = "Generate Lake Outlet & River Network"
    bl_description = "Trace the selected lake's natural spill point into its downstream watershed and river network"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        lake_object = context.view_layer.objects.active
        if (
            lake_object is None or lake_object.type != "CURVE"
            or not getattr(lake_object, "rblx_world_region", None)
            or not lake_object.rblx_world_region.is_region
            or lake_object.rblx_world_region.feature_type != "LAKE"
        ):
            self.report({"ERROR"}, "Select a World Designer Lake boundary before generating its outlet")
            return {"CANCELLED"}
        settings = context.scene.rblx_terrain
        try:
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            analysis = analyze_watersheds(mosaic["grid"])
            spill = _find_lake_spill(context.scene, mosaic, analysis, lake_object)
            network = extract_river_network(
                analysis,
                minimum_accumulation_cells=settings.hydrology_channel_threshold_cells,
                minimum_order=settings.hydrology_minimum_stream_order,
                basin_id=spill["basin_id"],
                mandatory_paths=[spill["path"]],
            )
            if not network["reaches"]:
                raise ValueError("No connected river reach could be built from the lake's downstream spill path")
            stats = carve_river_network(
                mosaic["grid"], network["reaches"],
                mosaic["spacing_x"], mosaic["spacing_y"], mosaic["height_scale"],
                channel_width_studs=settings.hydrology_channel_width_studs,
                channel_depth_studs=settings.hydrology_channel_depth_studs,
                valley_width_studs=settings.hydrology_valley_width_studs,
                valley_depth_studs=settings.hydrology_valley_depth_studs,
            )
            _write_mosaic(mosaic, "LAKE_OUTLET_RIVER_NETWORK")
            _write_watershed_attributes(mosaic, analysis)
            _create_watershed_divides(context.scene, mosaic, analysis)
            geometry_stats = _create_river_assets(
                context.scene, mosaic, network, analysis, settings,
                lake_object=lake_object, spill=spill,
            )
            lake_object["rblxterrain_lake_outlet_cell_x"] = int(spill["cell"][0])
            lake_object["rblxterrain_lake_outlet_cell_y"] = int(spill["cell"][1])
            lake_object["rblxterrain_lake_outlet_basin_id"] = int(spill["basin_id"])
            lake_object["rblxterrain_lake_outlet_world"] = [
                float(spill["edge_position"][0]), float(spill["edge_position"][1]),
            ]
            self.report({"INFO"}, (
                "Connected lake %s to basin %d: %d reach(es), %d waterfall(s), %d carved samples."
                % (
                    lake_object.name, spill["basin_id"],
                    geometry_stats["reach_count"], geometry_stats["waterfall_count"],
                    stats["changed_cells"],
                )
            ))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_shape_coastal_systems(bpy.types.Operator):
    bl_idname = "rblx_terrain.shape_coastal_systems"
    bl_label = "Shape Coastal Systems"
    bl_description = "Generate beaches, tidal flats, coastal cliffs and deterministic offshore islands"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        try:
            _, mosaic = _collect_selected_tiles(context)
            _report_tile_boundary_validation(self, mosaic)
            stats = apply_coastal_shaping(
                mosaic["grid"], mosaic["spacing_x"], mosaic["spacing_y"],
                mosaic["sea_level"],
                beach_width_studs=settings.coastal_beach_width_studs,
                beach_height_studs=settings.coastal_beach_height_studs,
                tidal_flat_width_studs=settings.coastal_tidal_flat_width_studs,
                tidal_flat_depth_studs=settings.coastal_tidal_flat_depth_studs,
                cliff_band_width_studs=settings.coastal_cliff_band_width_studs,
                cliff_lip_height_studs=settings.coastal_cliff_lip_height_studs,
                island_spacing_studs=settings.coastal_island_spacing_studs,
                island_radius_studs=settings.coastal_island_radius_studs,
                island_peak_height_studs=settings.coastal_island_peak_height_studs,
                island_seed=mosaic["seed"],
                generate_islands=settings.coastal_generate_islands,
                origin_x_studs=mosaic["min_x"],
                origin_y_studs=mosaic["min_y"],
                boundary_is_shore=settings.coastal_boundary_is_shore,
            )
            _write_mosaic(mosaic, "COASTAL_SHAPING")
            for mapping in mosaic["tiles"]:
                mapping["source"]["rblxterrain_coastal_shaping_revision"] = int(
                    mapping["source"].get("rblxterrain_coastal_shaping_revision", 0)
                ) + 1
                mapping["source"]["rblxterrain_offshore_island_count"] = int(
                    stats["offshore_islands"]
                )
            self.report({"INFO"}, (
                "Coastal shaping changed %d samples: %d beach samples and %d offshore island candidate(s)."
                % (stats["changed_cells"], stats["beach_cells"], stats["offshore_islands"])
            ))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_refresh_lake_surfaces(bpy.types.Operator):
    bl_idname = "rblx_terrain.refresh_lake_surfaces"
    bl_label = "Refresh Lake Shorelines & Islands"
    bl_description = "Rebuild World Designer lake surfaces using each lake's shoreline and island settings"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            sync_region_water_surfaces(context.scene)
            self.report({"INFO"}, "Refreshed World Designer lake water surfaces and island geometry")
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


def _midpoint3(a, b):
    return tuple((float(a[index]) + float(b[index])) * 0.5 for index in range(3))


def _subdivide_export_triangle(triangle, max_span=512.0, depth=0):
    """Split oversized water triangles to keep Roblox water chunks spatially bounded."""
    xs = [point[0] for point in triangle]
    zs = [point[2] for point in triangle]
    span = max(max(xs)-min(xs), max(zs)-min(zs))
    if span <= max_span:
        return [triangle]
    if depth >= 8:
        raise ValueError("Water mesh has a triangle too large to split safely for Roblox")
    a, b, c = triangle
    ab, bc, ca = _midpoint3(a, b), _midpoint3(b, c), _midpoint3(c, a)
    children = (
        (a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca),
    )
    output = []
    for child in children:
        output.extend(_subdivide_export_triangle(child, max_span, depth+1))
    return output


def _water_export_chunks(objects, directory):
    """Write water geometry as standard Studio MeshPackage LOD0 payloads."""
    from collections import defaultdict

    spatial_groups = defaultdict(list)
    group_metadata = {}
    max_triangles = 8000
    spatial_size = 1024.0

    for obj in objects:
        kind = str(
            obj.get("rblxterrain_hydrology_kind")
            or obj.get("rblxterrain_water_kind")
            or ("LAKE" if obj.get("rblx_world_designer_water", False) else "WATER")
        )
        source_lake = str(
            obj.get("rblxterrain_source_lake")
            or obj.get("rblxterrain_lake_region")
            or ""
        )
        color = tuple(
            int(max(0, min(255, round(float(channel)*255.0))))
            for channel in obj.color[:3]
        )
        for polygon in obj.data.polygons:
            indices = list(polygon.vertices)
            if len(indices) < 3:
                continue
            world_points = []
            for index in indices:
                world = obj.matrix_world @ obj.data.vertices[index].co
                # Blender X/Y/Z maps to Roblox X/Z/Y.
                world_points.append((
                    float(world.x), float(world.z), float(world.y)
                ))
            for index in range(1, len(world_points)-1):
                triangle = (
                    world_points[0], world_points[index], world_points[index+1]
                )
                for piece in _subdivide_export_triangle(triangle):
                    center_x = sum(point[0] for point in piece) / 3.0
                    center_z = sum(point[2] for point in piece) / 3.0
                    bucket = (
                        math.floor(center_x/spatial_size),
                        math.floor(center_z/spatial_size),
                        kind,
                        source_lake,
                        obj.name,
                    )
                    spatial_groups[bucket].append((piece, color))
                    group_metadata[bucket] = {
                        "kind": kind,
                        "source_lake": source_lake,
                        "stream_order": int(obj.get("rblxterrain_stream_order", 0)),
                        "basin_id": int(obj.get("rblxterrain_basin_id", 0)),
                        "reach_id": str(obj.get("rblxterrain_river_reach_id", "")),
                        "drop_studs": float(obj.get("rblxterrain_drop_studs", 0.0)),
                        "object_name": obj.name,
                    }

    chunks = []
    chunk_id = 0
    for bucket in sorted(spatial_groups):
        triangles = spatial_groups[bucket]
        for offset in range(0, len(triangles), max_triangles):
            batch = triangles[offset:offset+max_triangles]
            vertex_indices = {}
            vertices, colors, faces = [], [], []
            for triangle, color in batch:
                face = []
                for point in triangle:
                    key = tuple(round(float(value), 5) for value in point)
                    index = vertex_indices.get(key)
                    if index is None:
                        index = len(vertices)
                        vertex_indices[key] = index
                        vertices.append(point)
                        colors.append(color)
                    face.append(index)
                faces.append(tuple(face))
            if len(vertices) > 30000:
                raise ValueError("Hydrology chunk exceeds Roblox's 30,000 vertex limit")
            if len(faces) > 19998:
                raise ValueError("Hydrology chunk exceeds Roblox's triangle limit")
            minima = tuple(
                min(point[axis] for point in vertices) for axis in range(3)
            )
            maxima = tuple(
                max(point[axis] for point in vertices) for axis in range(3)
            )
            if maxima[0]-minima[0] > 2048.1 or maxima[2]-minima[2] > 2048.1:
                raise ValueError("Hydrology chunk exceeds Studio's 2,048-stud horizontal bounds")
            origin = tuple((minima[axis]+maxima[axis])*0.5 for axis in range(3))
            local_vertices = [
                tuple(point[axis]-origin[axis] for axis in range(3))
                for point in vertices
            ]
            filename = "Water_%04d.meshbin" % chunk_id
            stats = write_mesh_binary(
                os.path.join(directory, filename),
                local_vertices, faces, colors,
            )
            metadata = group_metadata[bucket]
            is_island = metadata["kind"] == "LAKE_ISLAND"
            water = {
                "is_water": not is_island,
                "kind": metadata["kind"],
                "material": "Grass" if is_island else "Glass",
                "transparency": 0.0 if is_island else (
                    0.38 if metadata["kind"] == "OVERLAND_RUNOFF" else
                    0.24 if metadata["kind"] == "WATERFALL" else 0.2
                ),
                "reflectance": 0.0 if is_island else 0.05,
                "can_collide": bool(is_island),
                "cast_shadows": bool(is_island),
                "basin_id": metadata["basin_id"],
                "stream_order": metadata["stream_order"],
                "reach_id": metadata["reach_id"],
                "source_lake": metadata["source_lake"],
                "drop_studs": metadata["drop_studs"],
            }
            chunks.append({
                "id": chunk_id,
                "name": "%s_%04d" % (metadata["object_name"], chunk_id),
                "origin": list(origin),
                "bounds": list(minima+maxima),
                "lods": {
                    "0": {
                        "file": filename,
                        "vertex_count": stats["vertex_count"],
                        "triangle_count": stats["triangle_count"],
                    }
                },
                "water": water,
            })
            chunk_id += 1
            if chunk_id > 1000:
                raise ValueError("Hydrology export exceeds the Studio limit of 1,000 mesh chunks")
    return chunks


def _water_object_region_policy(obj, region_specs):
    """Apply the highest-priority overlapping region's water export policy."""
    direct_name = str(
        obj.get("rblxterrain_lake_region")
        or obj.get("rblxterrain_source_lake")
        or obj.get("rblx_world_designer_region")
        or ""
    )
    by_name = {
        str(item.get("name", "")): item for item in (region_specs or [])
    }
    if direct_name in by_name:
        region = by_name[direct_name]
        return bool(region.get("export_water", True)), direct_name
    if not region_specs:
        return True, None
    world_bounds = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    object_min_x = min(float(point.x) for point in world_bounds)
    object_max_x = max(float(point.x) for point in world_bounds)
    object_min_z = min(float(point.y) for point in world_bounds)
    object_max_z = max(float(point.y) for point in world_bounds)
    overlapping = []
    for region in region_specs:
        polygon = region.get("polygon") or []
        if len(polygon) < 3:
            continue
        minimum_x = min(float(point[0]) for point in polygon)
        maximum_x = max(float(point[0]) for point in polygon)
        minimum_z = min(float(point[1]) for point in polygon)
        maximum_z = max(float(point[1]) for point in polygon)
        if (
            maximum_x >= object_min_x and minimum_x <= object_max_x
            and maximum_z >= object_min_z and minimum_z <= object_max_z
        ):
            overlapping.append(region)
    if not overlapping:
        return True, None
    overlapping.sort(
        key=lambda item: (
            int(item.get("priority", 0)),
            str(item.get("name", "")).casefold(),
        ),
        reverse=True,
    )
    selected = overlapping[0]
    return bool(selected.get("export_water", True)), str(selected.get("name", ""))


def export_hydrology_package(scene, directory, region_specs=None, fail_if_empty=False):
    """Write water, waterfall, lake-island and runoff meshes for a world export."""
    objects = []
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        if not (
            obj.get("rblxterrain_water_volume", False)
            or obj.get("rblx_world_designer_water", False)
            or obj.get("rblxterrain_water_kind") == "LAKE_ISLAND"
        ):
            continue
        export_enabled, region_name = _water_object_region_policy(obj, region_specs or [])
        if not export_enabled:
            continue
        objects.append(obj)
    if not objects:
        if fail_if_empty:
            raise ValueError("Generate river, lake, waterfall or runoff water geometry before exporting")
        return None

    os.makedirs(directory, exist_ok=True)
    chunks = _water_export_chunks(
        sorted(objects, key=lambda item: item.name.casefold()),
        directory,
    )
    if not chunks:
        if fail_if_empty:
            raise ValueError("No exportable water triangles were found")
        return None
    feature_kinds = sorted({
        str(chunk.get("water", {}).get("kind", "WATER"))
        for chunk in chunks
    })
    mesh_bytes = 0
    mesh_files = []
    for chunk in chunks:
        for lod in chunk.get("lods", {}).values():
            filename = str(lod["file"])
            mesh_files.append(filename)
            mesh_bytes += os.path.getsize(os.path.join(directory, filename))
    package = {
        "format": "RBLX Terrain Studio Mesh Chunk Package",
        "format_version": 2,
        "source_name": "RBLX_Hydrology_Water",
        "purpose": "HYDROLOGY_WATER",
        "chunk_count": len(chunks),
        "feature_kinds": feature_kinds,
        "mesh_payload_bytes": mesh_bytes,
        "chunks": chunks,
        "lod": {"enabled": False},
        "collision": {"enabled": False},
        "render": {"fidelity": "PERFORMANCE", "cast_shadows": False},
    }
    manifest_path = os.path.join(directory, "MeshPackage.json")
    with open(manifest_path, "w", encoding="utf-8") as stream:
        json.dump(package, stream, indent=2, allow_nan=False)
        stream.write("\n")
    instructions_path = os.path.join(directory, "README.txt")
    with open(instructions_path, "w", encoding="utf-8") as stream:
        stream.write(
            "RBLX Terrain Studio Hydrology Water Package\n"
            "1. Open the RBLX Terrain Studio plugin in Roblox Studio.\n"
            "2. Select MeshPackage.json and every referenced Water_*.meshbin file.\n"
            "3. Place mesh chunks. Water surfaces are non-collidable; lake islands are collidable.\n"
            "Feature kinds: %s\n" % ", ".join(feature_kinds)
        )
    return {
        "manifest": package,
        "manifest_path": manifest_path,
        "chunk_count": len(chunks),
        "feature_kinds": feature_kinds,
        "mesh_files": mesh_files,
        "mesh_payload_bytes": mesh_bytes,
        "source_object_count": len(objects),
    }


class RBLX_OT_export_hydrology_package(bpy.types.Operator):
    bl_idname = "rblx_terrain.export_hydrology_package"
    bl_label = "Export Hydrology Water Package"
    bl_description = "Export connected rivers, waterfalls, lakes, runoff sheets and islands for the Roblox Studio mesh importer"
    bl_options = {"REGISTER"}

    directory: StringProperty(name="Waterway Package Directory", subtype="DIR_PATH")

    def invoke(self, context, event):
        settings = context.scene.rblx_terrain
        base = bpy.path.abspath(settings.package_directory or "//RBLX_Terrain_Package")
        self.directory = os.path.join(base, "Hydrology")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        try:
            result = export_hydrology_package(
                context.scene, self.directory, fail_if_empty=True,
            )
            self.report(
                {"INFO"},
                "Exported %d water mesh chunk(s) (%s) for Roblox Studio to %s"
                % (result["chunk_count"], ", ".join(result["feature_kinds"]), self.directory),
            )
            return {"FINISHED"}
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, "Hydrology export failed: %s" % exc)
            return {"CANCELLED"}



CLASSES = (
    RBLX_OT_analyze_watersheds,
    RBLX_OT_generate_river_network,
    RBLX_OT_generate_lake_river_network,
    RBLX_OT_shape_coastal_systems,
    RBLX_OT_refresh_lake_surfaces,
    RBLX_OT_export_hydrology_package,
)
