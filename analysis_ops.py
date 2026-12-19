# SPDX-License-Identifier: MIT
"""Interactive terrain analysis overlays, cross-sections and mesh statistics."""
import bisect
import colorsys
import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .blender_compat import create_point_color_attribute
from .rblxterrain.analysis import (
    BIOME_COLORS,
    bilinear_sample,
    colorize_values,
    estimate_terrain_statistics,
    heat_color,
    marching_squares_segments,
    resample_polyline,
)


ANALYSIS_COLLECTION = "RBLX Terrain Analysis"
MAX_WATER_RAY_SAMPLES = 65000
SURFACE_ANALYSIS_TYPES = {
    "ELEVATION", "SLOPE", "FLOW", "WATERSHED",
    "BIOME", "MATERIAL", "WATER_DEPTH",
}


class RBLX_PG_AnalysisSettings(bpy.types.PropertyGroup):
    visualization: EnumProperty(
        name="Visualization",
        description="Terrain field to display on a duplicate analysis surface",
        items=(
            ("ELEVATION", "Elevation Heatmap", "World-space elevation"),
            ("SLOPE", "Slope Heatmap", "Terrain slope angle from 0 to 90 degrees"),
            ("FLOW", "Flow Accumulation", "Log-scaled multiple-flow drainage accumulation"),
            ("WATERSHED", "Watershed Basins", "Color drainage basins and draw their boundaries"),
            ("BIOME", "Biome Overlay", "Display the final biome classification and overrides"),
            ("MATERIAL", "Material Overlay", "Display the current Roblox material-paint colors"),
            ("WATER_DEPTH", "Water Depth", "Sample existing lake/river surfaces and ocean bathymetry"),
        ),
        default="ELEVATION",
    )
    world_preview_visualization: EnumProperty(
        name="World Preview Style", description="Color the generated landscape using stored terrain fields",
        items=(("MATERIAL", "Export Materials", "Final blended Roblox material colors"),
               ("BIOME", "Biomes", "Biome and climate distribution"),
               ("ELEVATION", "Elevation", "World-space height heatmap"),
               ("SLOPE", "Slope", "Slope steepness"),
               ("HYDROLOGY", "Hydrology", "Flow accumulation and water proximity"),
               ("GEOLOGY", "Geology", "Lithology and cave/overhang descriptors")),
        default="MATERIAL",
    )
    world_preview_lod: EnumProperty(
        name="Preview LOD",
        description="Maximum preview mesh density; adaptive sampling spends more vertices around ridges and cliffs",
        items=(
            ("OVERVIEW", "Overview (128)", "Low-cost whole-world overview"),
            ("BALANCED", "Balanced (256)", "Balanced inspection and responsiveness"),
            ("DETAIL", "Detail (512)", "High-detail local inspection"),
        ),
        default="BALANCED",
    )
    world_preview_adaptive_sampling: BoolProperty(
        name="Adaptive Curvature Sampling",
        description="Concentrate preview samples around steep changes and curvature while preserving world coverage",
        default=True,
    )
    world_preview_samples: IntProperty(name="Samples per Axis", default=256, min=64, max=512)
    world_preview_tile_boundaries: BoolProperty(name="Show Export Tile Boundaries", default=True)
    world_preview_contours: BoolProperty(name="Show Elevation Contours", default=False)
    world_preview_geology_features: BoolProperty(name="Show Caves & Overhangs", default=True)
    contour_interval: FloatProperty(
        name="Contour Interval", default=25.0, min=0.25, max=4096.0,
        description="Vertical elevation spacing between contour lines",
        unit="LENGTH",
    )
    cross_section_spacing: FloatProperty(
        name="Cross-section Spacing", default=8.0, min=1.0, max=512.0,
        description="Distance between samples taken along the selected curve",
        unit="LENGTH",
    )
    statistics_source: StringProperty(default="")
    statistics_text: StringProperty(default="")


def _source_terrain(context):
    settings = getattr(context.scene, "rblx_terrain", None)
    if settings is None:
        raise ValueError("RBLX Terrain settings are not registered")
    active = context.view_layer.objects.active
    if active is not None and active.type == "MESH" and active.get("rblxterrain_resolution", 0):
        source = active
    else:
        source = bpy.data.objects.get(settings.output_name)
    if source is None or source.type != "MESH":
        raise ValueError("Generate terrain or select a generated terrain mesh first")
    nx = int(source.get("rblxterrain_resolution", 0))
    nz = int(source.get("rblxterrain_resolution_z", nx))
    if nx < 2 or nz < 2 or len(source.data.vertices) != nx * nz:
        raise ValueError("The selected mesh is not a supported regular terrain heightfield")
    if len(source.data.polygons) == 0:
        raise ValueError("The terrain source has no surface polygons")
    return source, nx, nz


def _point_attribute(source, name, data_type="FLOAT"):
    attribute = source.data.attributes.get(name)
    if (attribute is None or attribute.domain != "POINT"
            or attribute.data_type != data_type
            or len(attribute.data) != len(source.data.vertices)):
        return None
    return attribute


def _world_vertices(source):
    matrix = source.matrix_world
    return [matrix @ vertex.co for vertex in source.data.vertices]


def _current_slope_values(source, nx, nz, world_vertices=None):
    """Recompute slope from current vertex elevations, including hand edits."""
    world = world_vertices if world_vertices is not None else _world_vertices(source)
    first = world[0]
    x_neighbor = world[nx - 1]
    y_neighbor = world[(nz - 1) * nx]
    spacing_x = math.hypot(x_neighbor.x - first.x, x_neighbor.y - first.y) / (nx - 1)
    spacing_y = math.hypot(y_neighbor.x - first.x, y_neighbor.y - first.y) / (nz - 1)
    if spacing_x <= 1e-9 or spacing_y <= 1e-9:
        raise ValueError("Terrain sample spacing is not valid for slope analysis")
    result = []
    for y in range(nz):
        for x in range(nx):
            left_x, right_x = max(0, x - 1), min(nx - 1, x + 1)
            down_y, up_y = max(0, y - 1), min(nz - 1, y + 1)
            left = world[y * nx + left_x].z
            right = world[y * nx + right_x].z
            down = world[down_y * nx + x].z
            up = world[up_y * nx + x].z
            gx = (right - left) / (spacing_x * (2 if 0 < x < nx - 1 else 1))
            gy = (up - down) / (spacing_y * (2 if 0 < y < nz - 1 else 1))
            result.append(math.atan(math.hypot(gx, gy)) / (math.pi * 0.5))
    return result


def _linear_channel(value):
    value = float(value)
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _linear_rgba(color):
    return (_linear_channel(color[0]), _linear_channel(color[1]),
            _linear_channel(color[2]), float(color[3]) if len(color) > 3 else 1.0)


def _analysis_material(name):
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Roughness"].default_value = 0.9
    color_node = nodes.new("ShaderNodeVertexColor")
    color_node.layer_name = "RBLX_AnalysisColor"
    material.node_tree.links.new(color_node.outputs["Color"], shader.inputs["Base Color"])
    material.node_tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return material


def _analysis_collection(scene):
    collection = bpy.data.collections.get(ANALYSIS_COLLECTION)
    if collection is None:
        collection = bpy.data.collections.new(ANALYSIS_COLLECTION)
        scene.collection.children.link(collection)
    elif scene.collection.children.get(collection.name) is None:
        scene.collection.children.link(collection)
    return collection


def _remove_analysis_objects(scene, analysis_type=None):
    collection = bpy.data.collections.get(ANALYSIS_COLLECTION)
    if collection is None:
        return
    for obj in list(collection.objects):
        if not obj.get("rblxterrain_analysis_generated", False):
            continue
        if analysis_type and obj.get("rblxterrain_analysis_type") != analysis_type:
            continue
        object_type = obj.type
        data = obj.data if object_type in {"MESH", "CURVE"} else None
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            (bpy.data.meshes if object_type == "MESH" else bpy.data.curves).remove(data)


def _create_surface_overlay(context, source, colors, analysis_type, colors_are_linear=False):
    if len(colors) != len(source.data.vertices):
        raise ValueError("Analysis color count does not match the terrain vertex count")
    _remove_analysis_objects(context.scene, analysis_type)
    mesh = source.data.copy()
    mesh.name = "RBLX_%s_Analysis_Mesh" % analysis_type.title()
    mesh.update()
    color_values = [tuple(color) if colors_are_linear else _linear_rgba(color) for color in colors]
    attribute = create_point_color_attribute(mesh, "RBLX_AnalysisColor", color_values)
    mesh.color_attributes.active_color = attribute
    mesh.materials.clear()
    mesh.materials.append(_analysis_material("RBLX_%s_Analysis_Material" % analysis_type.title()))
    for vertex in mesh.vertices:
        vertex.co += vertex.normal * 0.06
    mesh.update()
    name = "RBLX_%s_Analysis" % analysis_type.title()
    obj = bpy.data.objects.new(name, mesh)
    _analysis_collection(context.scene).objects.link(obj)
    obj.matrix_world = source.matrix_world.copy()
    obj["rblxterrain_analysis_generated"] = True
    obj["rblxterrain_analysis_type"] = analysis_type
    obj["rblxterrain_analysis_source"] = source.name
    obj["rblxterrain_analysis_note"] = "Diagnostic duplicate; source terrain is unchanged"
    return obj


def _create_line_mesh(context, name, vertices, edges, analysis_type, color):
    if not vertices or not edges:
        return None
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(vertices, edges, [])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    _analysis_collection(context.scene).objects.link(obj)
    obj.display_type = "WIRE"
    obj.show_in_front = True
    obj.color = (*color, 1.0)
    obj.hide_render = True
    obj["rblxterrain_analysis_generated"] = True
    obj["rblxterrain_analysis_type"] = analysis_type
    return obj


def _basin_colors(values):
    colors = []
    for value in values:
        basin = max(0, int(value))
        hue = (basin * 0.618033988749895) % 1.0
        colors.append((*colorsys.hsv_to_rgb(hue, 0.68, 0.92), 1.0))
    return colors


def _biome_colors(source):
    attribute = _point_attribute(source, "RBLX_BiomeId")
    if attribute is None:
        raise ValueError("Terrain has no biome field; regenerate terrain with biome distribution enabled")
    # RBLX_BiomeId is written after the deterministic region/manual override
    # decision, so it already represents the final categorical material field.
    return [
        (*BIOME_COLORS.get(int(round(float(item.value))), (0.8, 0.0, 0.8)), 1.0)
        for item in attribute.data
    ]

def _build_water_trees(scene, depsgraph):
    trees = []
    maximum_z = -float("inf")
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        kind = str(obj.get("rblxterrain_water_kind",
                           obj.get("rblxterrain_hydrology_kind", ""))).upper()
        if kind in {"LAKE_ISLAND", "WATERFALL"}:
            continue
        is_water = bool(
            obj.get("rblxterrain_water_volume", False)
            or obj.get("rblx_world_designer_water", False)
            or kind in {"LAKE", "RIVER", "RUNOFF"}
        )
        if not is_water:
            continue
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            if not mesh.vertices or not mesh.polygons:
                continue
            matrix = evaluated.matrix_world
            vertices = [matrix @ vertex.co for vertex in mesh.vertices]
            polygons = [tuple(poly.vertices) for poly in mesh.polygons]
            tree = BVHTree.FromPolygons(vertices, polygons, epsilon=0.001)
            if tree is not None:
                trees.append((obj.name, tree))
                maximum_z = max(maximum_z, max(vertex.z for vertex in vertices))
        finally:
            evaluated.to_mesh_clear()
    return trees, maximum_z


def _axis_neighbors(axis, value):
    upper = bisect.bisect_right(axis, value)
    if upper <= 0:
        return 0, 0, 0.0
    if upper >= len(axis):
        last = len(axis) - 1
        return last, last, 0.0
    lower = upper - 1
    factor = (value - axis[lower]) / max(1e-12, axis[upper] - axis[lower])
    return lower, upper, max(0.0, min(1.0, factor))


def _water_depth_values(context, source, nx, nz):
    terrain_vertices = source.data.vertices
    sea_level = float(context.scene.rblx_terrain.sea_level_y)
    trees, water_max_z = _build_water_trees(
        context.scene, context.evaluated_depsgraph_get()
    )
    stride = max(1, int(math.ceil(math.sqrt(
        (nx * nz) / float(MAX_WATER_RAY_SAMPLES)
    ))))
    x_axis = list(range(0, nx, stride))
    z_axis = list(range(0, nz, stride))
    if x_axis[-1] != nx - 1:
        x_axis.append(nx - 1)
    if z_axis[-1] != nz - 1:
        z_axis.append(nz - 1)

    maximum_terrain_z = max(
        (source.matrix_world @ vertex.co).z for vertex in terrain_vertices
    )
    ray_top = max(maximum_terrain_z, water_max_z) + max(1024.0, abs(maximum_terrain_z) * 0.25 + 128.0)
    direction = Vector((0.0, 0.0, -1.0))
    matrix = source.matrix_world
    sampled = []
    for z in z_axis:
        row = []
        for x in x_axis:
            world = matrix @ terrain_vertices[z * nx + x].co
            water_surface_z = None
            if trees:
                origin = Vector((world.x, world.y, ray_top))
                max_distance = max(1.0, ray_top - world.z)
                for _name, tree in trees:
                    hit = tree.ray_cast(origin, direction, max_distance)
                    if hit and hit[0] is not None and hit[0].z > world.z + 1e-4:
                        candidate_z = float(hit[0].z)
                        water_surface_z = (
                            candidate_z if water_surface_z is None
                            else max(water_surface_z, candidate_z)
                        )
            # Prefer an actual lake/river surface when it exists. Only samples
            # without a water hit use the configured sea level as bathymetry.
            reference_z = sea_level if water_surface_z is None else water_surface_z
            row.append(max(0.0, reference_z - world.z))
        sampled.append(row)

    depths = [0.0] * (nx * nz)
    for z in range(nz):
        z0, z1, tz = _axis_neighbors(z_axis, z)
        for x in range(nx):
            x0, x1, tx = _axis_neighbors(x_axis, x)
            top = sampled[z0][x0] * (1.0 - tx) + sampled[z0][x1] * tx
            bottom = sampled[z1][x0] * (1.0 - tx) + sampled[z1][x1] * tx
            depths[z * nx + x] = top * (1.0 - tz) + bottom * tz
    return depths, len(x_axis) * len(z_axis), bool(trees)


class RBLX_OT_create_analysis_overlay(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_analysis_overlay"
    bl_label = "Create / Refresh Analysis Overlay"
    bl_description = "Display an elevation, slope, flow, watershed, biome, material or water-depth field"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        source = None
        try:
            source, nx, nz = _source_terrain(context)
            mode = context.scene.rblx_terrain_analysis.visualization
            mesh = source.data
            if mode == "ELEVATION":
                values = [point.z for point in _world_vertices(source)]
                colors = colorize_values(values)
                analysis_note = "World-space elevation in studs"
            elif mode == "SLOPE":
                values = _current_slope_values(source, nx, nz)
                colors = colorize_values(values)
                analysis_note = "Slope recomputed from current mesh elevations (0..90 degrees)"
            elif mode == "FLOW":
                attribute = _point_attribute(source, "RBLX_MFDFlowAccumulation")
                field_name = "MFD flow accumulation"
                if attribute is None:
                    attribute = _point_attribute(source, "RBLX_FlowAccumulation")
                    field_name = "D8 flow accumulation"
                if attribute is None:
                    raise ValueError("Run Analyze Watersheds first to calculate flow accumulation")
                values = [max(0.0, float(item.value)) for item in attribute.data]
                colors = colorize_values(values, logarithmic=True)
                analysis_note = field_name + " (log-scaled)"
            elif mode == "WATERSHED":
                attribute = _point_attribute(source, "RBLX_WatershedId", "INT")
                if attribute is None:
                    raise ValueError("Run Analyze Watersheds first to calculate basin IDs")
                values = [int(item.value) for item in attribute.data]
                colors = _basin_colors(values)
                analysis_note = "Drainage basin ID"
            elif mode == "BIOME":
                colors = _biome_colors(source)
                analysis_note = "Automatic biome with regional and manual overrides"
            elif mode == "MATERIAL":
                attribute = mesh.color_attributes.get("RBLX_MaterialPaint")
                if (attribute is None or attribute.domain != "POINT"
                        or attribute.data_type != "FLOAT_COLOR"
                        or len(attribute.data) != len(mesh.vertices)):
                    raise ValueError("Terrain has no compatible RBLX_MaterialPaint color attribute")
                colors = [tuple(item.color) for item in attribute.data]
                colors_are_linear = True
                analysis_note = "Current Roblox material palette colors"
            elif mode == "WATER_DEPTH":
                values, sample_count, has_water_meshes = _water_depth_values(
                    context, source, nx, nz
                )
                maximum = max(values, default=0.0)
                colors = [
                    (*heat_color(value, 0.0, max(1.0, maximum)), 1.0)
                    for value in values
                ]
                analysis_note = (
                    "Water depth from existing lake/river meshes and sea level; sampled %d points%s"
                    % (sample_count, "" if has_water_meshes else "; ocean bathymetry only")
                )
            else:
                raise ValueError("Unsupported terrain analysis mode: " + str(mode))

            for previous_type in SURFACE_ANALYSIS_TYPES:
                _remove_analysis_objects(context.scene, previous_type)
            overlay = _create_surface_overlay(
                context, source, colors, mode,
                colors_are_linear=(mode == "MATERIAL"),
            )
            overlay["rblxterrain_analysis_note"] = analysis_note
            if mode == "WATERSHED":
                world = _world_vertices(source)
                boundaries, edges = [], []
                basins = values
                for z in range(nz):
                    for x in range(nx):
                        index = z * nx + x
                        for nx2, nz2 in ((x + 1, z), (x, z + 1)):
                            if nx2 >= nx or nz2 >= nz:
                                continue
                            other = nz2 * nx + nx2
                            if basins[index] == basins[other]:
                                continue
                            if len(edges) >= 200000:
                                break
                            first, second = world[index], world[other]
                            start = len(boundaries)
                            boundaries.extend((
                                (first.x, first.y, first.z + 0.16),
                                (second.x, second.y, second.z + 0.16),
                            ))
                            edges.append((start, start + 1))
                        if len(edges) >= 200000:
                            break
                    if len(edges) >= 200000:
                        break
                _create_line_mesh(
                    context, "RBLX_WatershedBoundaryLines", boundaries, edges,
                    "WATERSHED", (1.0, 0.82, 0.15),
                )
            self.report({"INFO"}, "Created %s overlay for %s" % (mode.replace("_", " ").title(), source.name))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError, MemoryError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_create_contour_overlay(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_contour_overlay"
    bl_label = "Generate Contour Lines"
    bl_description = "Extract elevation contours from the generated terrain heightfield"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            source, nx, nz = _source_terrain(context)
            elevations = [point.z for point in _world_vertices(source)]
            grid = [elevations[z * nx:(z + 1) * nx] for z in range(nz)]
            settings = context.scene.rblx_terrain_analysis
            segments = marching_squares_segments(
                grid, settings.contour_interval, max_segments=100000,
            )
            if not segments:
                raise ValueError("No contour lines were produced. Change the contour interval or terrain elevation range.")
            _remove_analysis_objects(context.scene, "CONTOURS")
            x_min = float(source.data.vertices[0].co.x)
            x_max = float(source.data.vertices[nx - 1].co.x)
            y_min = float(source.data.vertices[0].co.y)
            y_max = float(source.data.vertices[(nz - 1) * nx].co.y)
            vertices, edges = [], []
            for _level, first, second in segments:
                start = len(vertices)
                for gx, gy in (first, second):
                    local_x = x_min + (x_max - x_min) * gx / (nx - 1)
                    local_y = y_min + (y_max - y_min) * gy / (nz - 1)
                    world = source.matrix_world @ Vector((local_x, local_y, 0.0))
                    vertices.append((world.x, world.y, _level + 0.12))
                edges.append((start, start + 1))
            obj = _create_line_mesh(
                context, "RBLX_TerrainContours", vertices, edges,
                "CONTOURS", (0.06, 0.06, 0.06),
            )
            obj["rblxterrain_contour_interval_studs"] = float(settings.contour_interval)
            obj["rblxterrain_contour_segments"] = len(edges)
            self.report({"INFO"}, "Generated %d contour segments at %.2f-stud intervals" %
                        (len(edges), settings.contour_interval))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError, MemoryError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


def _spline_world_points(path_object, depsgraph):
    evaluated = path_object.evaluated_get(depsgraph)
    points = []
    for spline in evaluated.data.splines:
        evaluated_points = getattr(spline, "evaluated_points", ())
        if len(evaluated_points) >= 2:
            local_points = [Vector((point.co.x, point.co.y, point.co.z)) for point in evaluated_points]
        elif spline.type == "BEZIER":
            local_points = [Vector(point.co) for point in spline.bezier_points]
        else:
            local_points = [Vector((point.co.x, point.co.y, point.co.z)) for point in spline.points]
        if len(local_points) >= 2:
            points = [evaluated.matrix_world @ point for point in local_points]
            if len(points) >= 2:
                return points
    raise ValueError("The selected curve must contain a spline with at least two evaluated points")


def _make_profile_curve(context, name, points, analysis_type, color, note):
    if len(points) < 2:
        return None
    curve = bpy.data.curves.new(name + "_Curve", type="CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = 1
    curve.bevel_depth = 0.45
    curve.bevel_resolution = 2
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for item, point in zip(spline.points, points):
        item.co = (float(point[0]), float(point[1]), float(point[2]), 1.0)
    obj = bpy.data.objects.new(name, curve)
    _analysis_collection(context.scene).objects.link(obj)
    material_name = name + "_Material"
    material = bpy.data.materials.get(material_name) or bpy.data.materials.new(material_name)
    material.diffuse_color = (*color, 1.0)
    curve.materials.append(material)
    obj.color = (*color, 1.0)
    obj["rblxterrain_analysis_generated"] = True
    obj["rblxterrain_analysis_type"] = analysis_type
    obj["rblxterrain_analysis_note"] = note
    obj.hide_render = True
    return obj


class RBLX_OT_create_terrain_cross_section(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_terrain_cross_section"
    bl_label = "Create Elevation Cross-section"
    bl_description = "Sample the terrain along the selected Blender curve and plot its vertical profile and strata"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            source, nx, nz = _source_terrain(context)
            path = context.view_layer.objects.active
            if path is None or path.type != "CURVE":
                raise ValueError("Select a Poly or Bezier path curve as the active object")
            path_points = _spline_world_points(path, context.evaluated_depsgraph_get())
            settings = context.scene.rblx_terrain_analysis
            samples = resample_polyline(path_points, settings.cross_section_spacing)
            local_matrix = source.matrix_world.inverted()
            vertices = source.data.vertices
            x_min = float(vertices[0].co.x)
            x_max = float(vertices[nx - 1].co.x)
            y_min = float(vertices[0].co.y)
            y_max = float(vertices[(nz - 1) * nx].co.y)
            elevations = [
                [float(vertices[z * nx + x].co.z) for x in range(nx)]
                for z in range(nz)
            ]
            profile = []
            cumulative = 0.0
            previous = None
            for sample_point in samples:
                world_point = Vector(sample_point)
                local = local_matrix @ world_point
                gx = (local.x - x_min) / max(1e-12, x_max - x_min) * (nx - 1)
                gy = (local.y - y_min) / max(1e-12, y_max - y_min) * (nz - 1)
                if gx < -1e-5 or gx > nx - 1 + 1e-5 or gy < -1e-5 or gy > nz - 1 + 1e-5:
                    raise ValueError("The selected path leaves the terrain bounds; keep the full cross-section inside the source mesh")
                local_z = bilinear_sample(elevations, gx, gy)
                world_surface = source.matrix_world @ Vector((local.x, local.y, local_z))
                if previous is not None:
                    cumulative += (world_point - previous).length
                profile.append((cumulative, world_surface.z))
                previous = world_point
            _remove_analysis_objects(context.scene, "CROSS_SECTION")
            chart_x = float(source.matrix_world.translation.x) - float(source.dimensions.x) * 0.5
            chart_y = float(source.matrix_world.translation.y) + float(source.dimensions.y) * 0.5 + 64.0
            surface_line = [(chart_x + distance, chart_y, elevation)
                            for distance, elevation in profile]
            section = _make_profile_curve(
                context, "RBLX_TerrainCrossSection", surface_line,
                "CROSS_SECTION", (0.95, 0.34, 0.08),
                "Elevation sampled from the generated heightfield along " + path.name,
            )
            section["rblxterrain_section_path"] = path.name
            section["rblxterrain_section_sample_spacing_studs"] = float(settings.cross_section_spacing)
            section["rblxterrain_section_sample_count"] = len(profile)

            terrain_settings = context.scene.rblx_terrain
            topsoil = float(terrain_settings.topsoil_depth_studs)
            subsoil = float(terrain_settings.subsoil_depth_studs)
            strata = (
                ("TOPSOIL_BASE", topsoil, (0.48, 0.27, 0.12)),
                ("SUBSOIL_BASE", topsoil + subsoil, (0.56, 0.38, 0.23)),
                ("FRACTURED_ROCK_BASE", topsoil + subsoil * 3.0, (0.42, 0.43, 0.44)),
            )
            for label, depth, color in strata:
                points = [(chart_x + distance, chart_y, elevation - depth)
                          for distance, elevation in profile]
                layer = _make_profile_curve(
                    context, "RBLX_CrossSection_" + label, points,
                    "CROSS_SECTION", color,
                    "Approximate exported subsurface stratum boundary",
                )
                layer["rblxterrain_section_depth_studs"] = depth
            self.report({"INFO"}, "Created %d-sample cross-section with three subsurface strata boundaries" % len(profile))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError, MemoryError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_update_analysis_statistics(bpy.types.Operator):
    bl_idname = "rblx_terrain.update_analysis_statistics"
    bl_label = "Update Terrain Statistics"
    bl_description = "Calculate elevation, slope, mesh-density and approximate Roblox raster-export statistics"
    bl_options = {"REGISTER"}

    def execute(self, context):
        try:
            source, nx, nz = _source_terrain(context)
            elevations = [point.z for point in _world_vertices(source)]
            slope_values = _current_slope_values(source, nx, nz)
            settings = context.scene.rblx_terrain
            metrics = estimate_terrain_statistics(
                elevations, slope_values,
                float(source.get("rblxterrain_width_studs", source.dimensions.x)),
                float(source.get("rblxterrain_depth_studs", source.dimensions.y)),
                settings.tile_size_studs, 4, nx, nz,
            )
            spacing_x = float(source.get("rblxterrain_width_studs", source.dimensions.x)) / (nx - 1)
            spacing_y = float(source.get("rblxterrain_depth_studs", source.dimensions.y)) / (nz - 1)
            mib = metrics["export_estimate_bytes"] / (1024.0 * 1024.0)
            target = context.scene.rblx_terrain_analysis
            target.statistics_source = source.name
            target.statistics_text = "\n".join((
                "Elevation: %.2f to %.2f studs" % (metrics["minimum_elevation"], metrics["maximum_elevation"]),
                "Average slope: %.2f degrees" % metrics["average_slope_degrees"],
                "Mesh: %d vertices, ~%d triangles (%d x %d), spacing %.2f x %.2f studs" % (
                    metrics["vertex_count"], metrics["triangle_count_estimate"],
                    nx, nz, spacing_x, spacing_y,
                ),
                "Density: %.3f vertices per 1,000 studs²" % metrics["density_vertices_per_1000_studs2"],
                "Estimated 4-stud vertices/samples: %d across %d tiles" % (
                    metrics["export_sample_count"], metrics["export_tile_count"],
                ),
                "Estimated raster payload: %.2f MiB uncompressed" % mib,
                "Estimate excludes PNG compression and optional geology/environment sidecars",
            ))
            self.report({"INFO"}, "Updated terrain statistics for %s" % source.name)
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError, MemoryError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_clear_analysis_visuals(bpy.types.Operator):
    bl_idname = "rblx_terrain.clear_analysis_visuals"
    bl_label = "Clear Analysis Visuals"
    bl_description = "Remove generated heatmaps, contour lines, watershed colors and cross-sections"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        _remove_analysis_objects(context.scene)
        self.report({"INFO"}, "Cleared generated terrain analysis visuals")
        return {"FINISHED"}



def draw_terrain_analysis_controls(layout, context):
    """Draw analysis tools as nested controls inside the main terrain workspace."""
    settings = context.scene.rblx_terrain_analysis

    header, body = layout.panel(
        "rblx_terrain_analysis_overlay",
        default_closed=False,
    )
    header.label(text="Terrain Overlay", icon="SHADING_TEXTURE")
    if body is not None:
        column = body.column(align=True)
        column.prop(settings, "visualization")
        column.operator(
            "rblx_terrain.create_analysis_overlay",
            text="Create / Refresh Overlay",
            icon="SHADING_TEXTURE",
        )
        legend = {
            "ELEVATION": "Blue = lower elevation; red = higher elevation",
            "SLOPE": "Blue = flatter ground; red = steeper slopes",
            "FLOW": "Blue = low flow; red = high contributing area",
            "WATERSHED": "Each color marks a separate drainage basin",
            "BIOME": "Color shows the final biome classification",
            "MATERIAL": "Color shows the assigned Roblox terrain material",
            "WATER_DEPTH": "Blue = shallow/dry; red = deeper water",
        }.get(settings.visualization)
        if legend:
            body.label(text=legend, icon="INFO")

    header, body = layout.panel(
        "rblx_terrain_analysis_contours",
        default_closed=True,
    )
    header.label(text="Contours & Cross-sections", icon="IPO_BEZIER")
    if body is not None:
        column = body.column(align=True)
        column.prop(settings, "contour_interval")
        column.operator(
            "rblx_terrain.create_contour_overlay",
            text="Generate Contour Lines",
            icon="MOD_WIREFRAME",
        )
        column.separator(factor=0.4)
        column.prop(settings, "cross_section_spacing")
        column.operator(
            "rblx_terrain.create_terrain_cross_section",
            text="Cross-section from Selected Curve",
            icon="EMPTY_AXIS",
        )

    header, body = layout.panel(
        "rblx_terrain_analysis_statistics",
        default_closed=True,
    )
    header.label(text="Terrain Statistics", icon="INFO")
    if body is not None:
        body.operator(
            "rblx_terrain.update_analysis_statistics",
            text="Refresh Statistics",
            icon="FILE_REFRESH",
        )
        if settings.statistics_source:
            body.label(text="Source: " + settings.statistics_source)
        if settings.statistics_text:
            for line in settings.statistics_text.splitlines():
                body.label(text=line)
        else:
            body.label(text="No statistics calculated yet", icon="INFO")

    clear_row = layout.row(align=True)
    clear_row.operator(
        "rblx_terrain.clear_analysis_visuals",
        text="Clear Analysis Visuals",
        icon="TRASH",
    )


CLASSES = (
    RBLX_PG_AnalysisSettings,
    RBLX_OT_create_analysis_overlay,
    RBLX_OT_create_contour_overlay,
    RBLX_OT_create_terrain_cross_section,
    RBLX_OT_update_analysis_statistics,
    RBLX_OT_clear_analysis_visuals,
)
