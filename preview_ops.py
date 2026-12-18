# SPDX-License-Identifier: MIT
"""Roblox voxel preview and scale-analysis tools for Blender."""
import colorsys
import math
from dataclasses import replace

import bpy
from mathutils import Vector

from .blender_compat import create_point_color_attribute
from .rblxterrain.engine import generate_heightfield
from .rblxterrain.performance import adaptive_sample_indices_flat
from array import array
from .rblxterrain.materials import classify_material_name, palette_color_linear
from .rblxterrain.analysis import BIOME_COLORS, colorize_values, marching_squares_segments
from .rblxterrain.caves import build_geology_features
from .rblxterrain.export_validation import plan_export_tiles
from .rblxterrain import roblox_package as _roblox_package
from .operators import _config, _palette_for_settings


compute_slope_field = _roblox_package.compute_slope_field


def _apply_export_erosion(grid, cfg):
    """Apply the shared export erosion delta used by current and transitional installs.

    Older 0.13.0 installations may contain the refactored delta builders but
    not the compatibility wrapper. Resolve the API at runtime so importing
    this module never fails solely because that wrapper is absent.
    """
    apply_erosion = getattr(_roblox_package, "_apply_export_erosion", None)
    if callable(apply_erosion):
        return apply_erosion(grid, cfg)

    build_delta = getattr(_roblox_package, "_build_export_erosion_delta", None)
    apply_delta = getattr(_roblox_package, "_apply_world_delta", None)
    if not callable(build_delta) or not callable(apply_delta):
        raise RuntimeError(
            "This RBLX Terrain Studio install is too old for the preview erosion API. "
            "Rebuild and install version 0.13.1 or newer."
        )

    delta = build_delta(cfg)
    if delta is None:
        return grid
    return apply_delta(
        grid, delta, cfg,
        cfg.origin_x - float(cfg.width) * 0.5,
        cfg.origin_y - float(cfg.depth) * 0.5,
        -1.0,
    )


def _vertex_color_material(name, layer_name):
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    shader = tree.nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Roughness"].default_value = 0.88
    color = tree.nodes.new("ShaderNodeVertexColor")
    color.layer_name = layer_name
    tree.links.new(color.outputs["Color"], shader.inputs["Base Color"])
    tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return material


def _append_quad(vertices, faces, colors, points, rgba):
    base = len(vertices)
    vertices.extend(points)
    faces.append((base, base + 1, base + 2, base + 3))
    colors.extend([rgba, rgba, rgba, rgba])


def _clear_collection(scene, name):
    collection = bpy.data.collections.get(name)
    if collection is not None:
        for obj in list(collection.objects):
            data = obj.data if obj.type in {"MESH", "CURVE"} else None
            object_type = obj.type
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                (bpy.data.meshes if object_type == "MESH" else bpy.data.curves).remove(data)
        bpy.data.collections.remove(collection)
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    return collection


def _create_box(vertices, faces, center, size):
    cx, cy, cz = center
    sx, sy, sz = (float(value) * 0.5 for value in size)
    base = len(vertices)
    vertices.extend([
        (cx-sx, cy-sy, cz-sz), (cx+sx, cy-sy, cz-sz),
        (cx+sx, cy+sy, cz-sz), (cx-sx, cy+sy, cz-sz),
        (cx-sx, cy-sy, cz+sz), (cx+sx, cy-sy, cz+sz),
        (cx+sx, cy+sy, cz+sz), (cx-sx, cy+sy, cz+sz)
    ])
    faces.extend([
        (base+0,base+3,base+2,base+1), (base+4,base+5,base+6,base+7),
        (base+0,base+1,base+5,base+4), (base+1,base+2,base+6,base+5),
        (base+2,base+3,base+7,base+6), (base+3,base+0,base+4,base+7)
    ])


class RBLX_OT_create_voxel_preview(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_voxel_preview"
    bl_label = "Create 4-Stud Terrain Preview"
    bl_description = "Create an exact 4-stud stepped surface preview for a manageable region"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        width = int(round(settings.width))
        depth = int(round(settings.depth))
        if width < 8 or depth < 8 or width % 4 or depth % 4:
            self.report({"ERROR"}, "Preview width and depth must be multiples of 4 studs and at least 8")
            return {"CANCELLED"}
        samples_x, samples_z = width // 4, depth // 4
        if samples_x * samples_z > 16384:
            self.report({"ERROR"}, "Preview limit is 16,384 surface cells. Reduce the region dimensions and move its origin.")
            return {"CANCELLED"}

        cfg = replace(
            _config(settings),
            width=float(width),
            depth=float(depth),
            resolution=(samples_x, samples_z),
            sample_spacing=4.0
        )
        try:
            grid = _apply_export_erosion(generate_heightfield(cfg), cfg)
            slopes = compute_slope_field(grid, settings.height, 4.0)
            palette = _palette_for_settings(settings)
        except (ValueError, OSError, MemoryError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

        palette_colors = {
            item["name"]: palette_color_linear(item)
            for item in palette["materials"]
        }
        fallback = palette_colors.get("Grass") or palette_colors.get("Ground") or next(iter(palette_colors.values()))
        rock = palette_colors.get("Rock", fallback)
        water = palette_colors.get("Water", fallback)
        cells = [[0.0] * samples_x for _ in range(samples_z)]
        floor_y = math.floor((settings.sea_level_y - settings.ocean_depth * settings.height) / 4.0) * 4.0
        for z in range(samples_z):
            for x in range(samples_x):
                world_height = settings.sea_level_y + float(grid[z][x]) * settings.height
                cells[z][x] = round(world_height / 4.0) * 4.0

        vertices, faces, colors = [], [], []
        water_vertices, water_faces, water_colors = [], [], []
        for z in range(samples_z):
            y0 = -depth * 0.5 + z * 4.0
            y1 = y0 + 4.0
            for x in range(samples_x):
                x0 = -width * 0.5 + x * 4.0
                x1 = x0 + 4.0
                top = cells[z][x]
                height_value = float(grid[z][x])
                material_name = classify_material_name(height_value, float(slopes[z][x]), palette["rules"])
                if material_name == "Water":
                    material_name = "Mud" if "Mud" in palette_colors else ("Sand" if "Sand" in palette_colors else "Ground")
                surface_color = palette_colors.get(material_name, fallback)
                _append_quad(vertices, faces, colors,
                             [(x0,y0,top),(x1,y0,top),(x1,y1,top),(x0,y1,top)],
                             (surface_color[0],surface_color[1],surface_color[2],1.0))

                neighbors = [
                    (x-1,z,"WEST"), (x+1,z,"EAST"),
                    (x,z-1,"SOUTH"), (x,z+1,"NORTH")
                ]
                for nx, nz, side in neighbors:
                    neighbor_height = cells[nz][nx] if 0 <= nx < samples_x and 0 <= nz < samples_z else floor_y
                    if top <= neighbor_height:
                        continue
                    bottom = neighbor_height
                    if side == "WEST":
                        points = [(x0,y0,top),(x0,y1,top),(x0,y1,bottom),(x0,y0,bottom)]
                    elif side == "EAST":
                        points = [(x1,y1,top),(x1,y0,top),(x1,y0,bottom),(x1,y1,bottom)]
                    elif side == "SOUTH":
                        points = [(x1,y0,top),(x0,y0,top),(x0,y0,bottom),(x1,y0,bottom)]
                    else:
                        points = [(x0,y1,top),(x1,y1,top),(x1,y1,bottom),(x0,y1,bottom)]
                    _append_quad(vertices, faces, colors, points, (rock[0],rock[1],rock[2],1.0))

                if top < settings.sea_level_y:
                    _append_quad(
                        water_vertices, water_faces, water_colors,
                        [(x0,y0,settings.sea_level_y),(x1,y0,settings.sea_level_y),
                         (x1,y1,settings.sea_level_y),(x0,y1,settings.sea_level_y)],
                        (water[0],water[1],water[2],0.72)
                    )

        collection = _clear_collection(context.scene, "RBLX_4StudPreview")
        mesh = bpy.data.meshes.new("RBLX_4StudPreview_Surface_Mesh")
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        create_point_color_attribute(mesh, "RBLX_PreviewColor", colors)
        mesh.materials.append(_vertex_color_material("RBLX_4StudPreview_Surface_Material", "RBLX_PreviewColor"))
        surface = bpy.data.objects.new("RBLX_4StudPreview_Surface", mesh)
        collection.objects.link(surface)
        surface.location = (settings.origin_x, settings.origin_y, 0.0)
        surface["sample_spacing_studs"] = 4
        surface["preview_kind"] = "stepped heightfield; not native Roblox voxel Terrain"

        if water_faces:
            water_mesh = bpy.data.meshes.new("RBLX_4StudPreview_Water_Mesh")
            water_mesh.from_pydata(water_vertices, [], water_faces)
            water_mesh.update()
            create_point_color_attribute(water_mesh, "RBLX_PreviewColor", water_colors)
            water_mesh.materials.append(_vertex_color_material("RBLX_4StudPreview_Water_Material", "RBLX_PreviewColor"))
            water_obj = bpy.data.objects.new("RBLX_4StudPreview_Water", water_mesh)
            collection.objects.link(water_obj)
            water_obj.location = surface.location

        self.report({"INFO"}, "Created %d × %d four-stud preview cells" % (samples_x, samples_z))
        return {"FINISHED"}



def _srgb_unit_to_linear(channel):
    value = max(0.0, min(1.0, float(channel)))
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _linear_color(color):
    return tuple(_srgb_unit_to_linear(channel) for channel in color[:3]) + (1.0,)


def _preview_attribute_values(source, name):
    attribute = source.data.attributes.get(name)
    if (attribute is None or attribute.domain != "POINT"
            or len(attribute.data) != len(source.data.vertices)):
        return None
    try:
        return [float(item.value) for item in attribute.data]
    except (AttributeError, TypeError, ValueError):
        return None


def _preview_colors(source, x_indices, z_indices, visualization):
    count = len(source.data.vertices)
    nx = int(source.get("rblxterrain_resolution", 2))
    fallback = (0.20, 0.34, 0.20, 1.0)
    color_attribute = source.data.color_attributes.get("RBLX_MaterialPaint")
    if color_attribute is None:
        color_attribute = source.data.color_attributes.get("RBLX_AutomaticMaterialPaint")

    if visualization == "MATERIAL":
        if color_attribute is None or len(color_attribute.data) != count:
            return [fallback] * (len(x_indices) * len(z_indices))
        return [
            tuple(float(value) for value in color_attribute.data[z * nx + x].color)
            for z in z_indices for x in x_indices
        ]

    if visualization == "BIOME":
        values = _preview_attribute_values(source, "RBLX_BiomeId")
        if values is None:
            raise ValueError("Biome preview needs RBLX_BiomeId. Generate terrain with biome classification enabled.")
        return [
            _linear_color(BIOME_COLORS.get(int(round(values[z * nx + x])), (0.8, 0.0, 0.8)))
            for z in z_indices for x in x_indices
        ]

    if visualization == "ELEVATION":
        values = [
            float((source.matrix_world @ source.data.vertices[z * nx + x].co).z)
            for z in z_indices for x in x_indices
        ]
        return [_linear_color(color) for color in colorize_values(values)]

    if visualization == "SLOPE":
        values = _preview_attribute_values(source, "RBLX_Slope")
        if values is None:
            raise ValueError("Slope preview needs RBLX_Slope. Regenerate terrain to calculate morphology.")
        sampled = [values[z * nx + x] for z in z_indices for x in x_indices]
        return [_linear_color(color) for color in colorize_values(sampled)]

    if visualization == "HYDROLOGY":
        values = _preview_attribute_values(source, "RBLX_MFDFlowAccumulation")
        if values is None:
            values = _preview_attribute_values(source, "RBLX_FlowAccumulation")
        logarithmic = values is not None
        if values is None:
            values = _preview_attribute_values(source, "RBLX_WaterProximity")
        if values is None:
            raise ValueError("Hydrology preview needs watershed flow attributes or RBLX_WaterProximity.")
        sampled = [values[z * nx + x] for z in z_indices for x in x_indices]
        return [_linear_color(color) for color in colorize_values(sampled, logarithmic=logarithmic)]

    if visualization == "GEOLOGY":
        values = _preview_attribute_values(source, "RBLX_GeologyId")
        if values is None:
            raise ValueError("Geology preview needs RBLX_GeologyId. Regenerate terrain with surface quality enabled.")
        geology_colors = {
            0: (0.68, 0.52, 0.34),
            1: (0.31, 0.34, 0.38),
            2: (0.48, 0.52, 0.61),
        }
        colors = []
        for z in z_indices:
            for x in x_indices:
                value = int(round(values[z * nx + x]))
                colors.append(_linear_color(geology_colors.get(
                    value, colorsys.hsv_to_rgb((value * 0.61803398875) % 1.0, 0.55, 0.78)
                )))
        return colors

    raise ValueError("Unsupported world preview style: " + str(visualization))


def _make_preview_line_object(collection, source, name, vertices, edges, color, kind):
    if not vertices or not edges:
        return None
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(vertices, edges, [])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.matrix_world = source.matrix_world.copy()
    obj.display_type = "WIRE"
    obj.show_in_front = True
    obj.hide_render = True
    obj.color = (*color, 1.0)
    obj["rblxterrain_preview_overlay"] = kind
    return obj


def _add_preview_tile_boundaries(context, collection, source, nx, nz):
    settings = context.scene.rblx_terrain
    analysis = context.scene.rblx_terrain_analysis
    if not analysis.world_preview_tile_boundaries:
        return 0
    try:
        plan = plan_export_tiles(
            float(settings.width), float(settings.depth),
            float(settings.origin_x), float(settings.origin_y),
            int(settings.tile_size_studs), bool(settings.environment_enabled),
        )
    except (ValueError, TypeError):
        return 0
    selected = {
        item.tile_name: bool(item.include) for item in settings.export_tiles
    } if settings.export_preview_ready else {}
    groups = {True: ([], []), False: ([], [])}
    width, depth = float(settings.width), float(settings.depth)
    origin_x, origin_z = float(settings.origin_x), float(settings.origin_y)
    spacing_x, spacing_z = width / (nx - 1), depth / (nz - 1)

    def surface_z(world_x, world_z):
        ix = max(0, min(nx - 1, int(round((world_x - (origin_x - width * 0.5)) / spacing_x))))
        iz = max(0, min(nz - 1, int(round((world_z - (origin_z - depth * 0.5)) / spacing_z))))
        return float(source.data.vertices[iz * nx + ix].co.z) + 0.6

    def add_edge(group, start, end):
        vertices, edges = groups[group]
        length = math.dist(start, end)
        steps = max(1, min(256, int(math.ceil(length / max(16.0, float(settings.tile_size_studs) / 48.0)))))
        first = len(vertices)
        for step in range(steps + 1):
            factor = step / float(steps)
            wx = start[0] + (end[0] - start[0]) * factor
            wz = start[1] + (end[1] - start[1]) * factor
            vertices.append((wx - origin_x, wz - origin_z, surface_z(wx, wz)))
            if step:
                edges.append((first + step - 1, first + step))

    for tile in plan["tiles"]:
        is_selected = selected.get(tile["name"], True)
        x0, z0 = float(tile["min_x_studs"]), float(tile["min_z_studs"])
        x1, z1 = x0 + float(tile["width_studs"]), z0 + float(tile["depth_studs"])
        add_edge(is_selected, (x0, z0), (x1, z0))
        add_edge(is_selected, (x1, z0), (x1, z1))
        add_edge(is_selected, (x1, z1), (x0, z1))
        add_edge(is_selected, (x0, z1), (x0, z0))

    for is_selected, name, color in (
        (True, "RBLX_Preview_SelectedTiles", (0.12, 0.85, 0.55)),
        (False, "RBLX_Preview_ExcludedTiles", (0.95, 0.24, 0.16)),
    ):
        vertices, edges = groups[is_selected]
        _make_preview_line_object(collection, source, name, vertices, edges, color, "tile_boundaries")
    return len(plan["tiles"])


def _add_preview_contours(collection, source, nx, nz, interval):
    grid = [[float(source.data.vertices[z * nx + x].co.z) for x in range(nx)] for z in range(nz)]
    segments = marching_squares_segments(grid, interval, max_segments=30000, max_cells=300000)
    width = float(source.get("rblxterrain_width_studs", 1.0))
    depth = float(source.get("rblxterrain_depth_studs", 1.0))
    vertices, edges = [], []
    for level, start, end in segments:
        first = len(vertices)
        for x, z in (start, end):
            vertices.append((
                -width * 0.5 + x * width / (nx - 1),
                -depth * 0.5 + z * depth / (nz - 1),
                float(level) + 0.25,
            ))
        edges.append((first, first + 1))
    _make_preview_line_object(
        collection, source, "RBLX_Preview_ElevationContours",
        vertices, edges, (0.12, 0.12, 0.12), "elevation_contours",
    )
    return len(segments)


def _add_preview_geology_features(context, collection, source, nx, nz):
    settings = context.scene.rblx_terrain
    analysis = context.scene.rblx_terrain_analysis
    if not analysis.world_preview_geology_features:
        return 0
    width = float(source.get("rblxterrain_width_studs", settings.width))
    depth = float(source.get("rblxterrain_depth_studs", settings.depth))
    origin_x = float(source.get("rblxterrain_origin_x_studs", settings.origin_x))
    origin_z = float(source.get("rblxterrain_origin_y_studs", settings.origin_y))
    height = float(source.get("rblxterrain_height_studs", settings.height))
    sea_level = float(source.get("rblxterrain_sea_level_y_studs", settings.sea_level_y))
    stride_x = max(1, int(math.ceil((nx - 1) / 63.0)))
    stride_z = max(1, int(math.ceil((nz - 1) / 63.0)))
    x_indices = list(range(0, nx, stride_x))
    z_indices = list(range(0, nz, stride_z))
    if x_indices[-1] != nx - 1:
        x_indices.append(nx - 1)
    if z_indices[-1] != nz - 1:
        z_indices.append(nz - 1)
    slope_values = _preview_attribute_values(source, "RBLX_Slope")
    if slope_values is None:
        return 0
    inverse_world = source.matrix_world.inverted()
    height_grid = [[
        max(0.0, min(1.0, (
            float((source.matrix_world @ source.data.vertices[z * nx + x].co).z) - sea_level
        ) / max(height, 1e-6)))
        for x in x_indices
    ] for z in z_indices]
    slope_grid = [[
        max(0.0, min(1.0, float(slope_values[z * nx + x]))) for x in x_indices
    ] for z in z_indices]
    result = build_geology_features(
        height_grid, slope_grid, width, depth, origin_x, origin_z, height,
        sea_level_y=sea_level, seed=int(source.get("rblxterrain_seed", settings.seed)),
        cave_count=int(settings.cave_count), cave_radius_studs=float(settings.cave_radius_studs),
        overhang_density=float(settings.overhang_density),
        overhang_length_studs=float(settings.overhang_length_studs),
        pixel_centers=False,
    )
    vertices, edges = [], []

    def local_point(point):
        # Geology uses world X / elevation / Z; Blender transforms world XYZ.
        return tuple(inverse_world @ Vector((float(point[0]), float(point[2]), float(point[1]))))

    for cave in result["cave_segments"]:
        first = len(vertices)
        vertices.extend((local_point(cave["start"]), local_point(cave["end"])))
        edges.append((first, first + 1))
    for chamber in result["cave_chambers"]:
        center = local_point(chamber["center"])
        radius = float(chamber["radius"])
        first = len(vertices)
        steps = 12
        for index in range(steps):
            angle = math.tau * index / steps
            vertices.append((center[0] + math.cos(angle) * radius, center[1] + math.sin(angle) * radius, center[2]))
        edges.extend((first + index, first + (index + 1) % steps) for index in range(steps))
    _make_preview_line_object(
        collection, source, "RBLX_Preview_CaveNetworks",
        vertices, edges, (0.95, 0.48, 0.12), "cave_networks",
    )

    overhang_vertices, overhang_edges = [], []
    for shelf in result["overhangs"]:
        center = local_point(shelf["origin"])
        dx, dz = shelf["direction"]
        half_width, length = float(shelf["half_width"]), float(shelf["length"])
        px, pz = -float(dz), float(dx)
        corners = [
            (center[0] + px * half_width, center[1] + pz * half_width, center[2]),
            (center[0] + dx * length + px * half_width, center[1] + dz * length + pz * half_width, center[2]),
            (center[0] + dx * length - px * half_width, center[1] + dz * length - pz * half_width, center[2]),
            (center[0] - px * half_width, center[1] - pz * half_width, center[2]),
        ]
        first = len(overhang_vertices)
        overhang_vertices.extend(corners)
        overhang_edges.extend((first + i, first + (i + 1) % 4) for i in range(4))
    _make_preview_line_object(
        collection, source, "RBLX_Preview_Overhangs",
        overhang_vertices, overhang_edges, (0.9, 0.25, 0.15), "overhangs",
    )
    return len(result["cave_segments"]) + len(result["overhangs"])


class RBLX_OT_create_lightweight_preview(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_lightweight_preview"
    bl_label = "Create Adaptive World Preview"
    bl_description = "Build a decimated preview from the generated terrain without recalculating noise or changing the source mesh"
    bl_options = {"REGISTER", "UNDO"}

    max_samples_per_axis = 512

    def execute(self, context):
        settings = context.scene.rblx_terrain
        source = bpy.data.objects.get(settings.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before creating an adaptive preview")
            return {"CANCELLED"}
        nx = int(source.get("rblxterrain_resolution", 0))
        nz = int(source.get("rblxterrain_resolution_z", nx))
        if nx < 2 or nz < 2 or len(source.data.vertices) != nx * nz:
            self.report({"ERROR"}, "Source terrain is not a supported regular grid")
            return {"CANCELLED"}

        analysis = context.scene.rblx_terrain_analysis
        lod_limits = {"OVERVIEW": 128, "BALANCED": 256, "DETAIL": 512}
        lod_limit = lod_limits.get(str(analysis.world_preview_lod), 256)
        target_limit = min(self.max_samples_per_axis, int(analysis.world_preview_samples), lod_limit)
        target_x = min(target_limit, nx)
        target_z = min(target_limit, nz)
        if analysis.world_preview_adaptive_sampling:
            height_values = array("f", (float(vertex.co.z) for vertex in source.data.vertices))
            x_indices = adaptive_sample_indices_flat(height_values, nx, nz, target_x, axis="X")
            z_indices = adaptive_sample_indices_flat(height_values, nx, nz, target_z, axis="Z")
            del height_values
        else:
            x_indices = [
                int(round(index * (nx - 1) / float(max(1, target_x - 1))))
                for index in range(target_x)
            ]
            z_indices = [
                int(round(index * (nz - 1) / float(max(1, target_z - 1))))
                for index in range(target_z)
            ]
        vertices = []
        colors = _preview_colors(source, x_indices, z_indices, analysis.world_preview_visualization)
        for z in z_indices:
            for x in x_indices:
                coordinate = source.data.vertices[z * nx + x].co
                vertices.append((float(coordinate.x), float(coordinate.y), float(coordinate.z) + 0.08))
        preview_nx, preview_nz = len(x_indices), len(z_indices)
        faces = []
        for z in range(preview_nz - 1):
            for x in range(preview_nx - 1):
                base = z * preview_nx + x
                faces.append((base, base + 1, base + preview_nx + 1, base + preview_nx))

        collection = _clear_collection(context.scene, "RBLX_LargeWorldPreview")
        mesh = bpy.data.meshes.new("RBLX_LargeWorldPreview_Mesh")
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        create_point_color_attribute(mesh, "RBLX_PreviewColor", colors)
        mesh.materials.append(_vertex_color_material(
            "RBLX_LargeWorldPreview_Material", "RBLX_PreviewColor"
        ))
        preview = bpy.data.objects.new("RBLX_LargeWorldPreview", mesh)
        collection.objects.link(preview)
        preview.matrix_world = source.matrix_world.copy()
        preview["preview_kind"] = "decimated generated terrain with stored-field visualization; inspection only"
        preview["visualization"] = analysis.world_preview_visualization
        preview["source_object"] = source.name
        preview["source_samples_x"] = nx
        preview["source_samples_z"] = nz
        preview["preview_samples_x"] = preview_nx
        preview["preview_samples_z"] = preview_nz
        preview["source_sample_reduction"] = max(nx / float(preview_nx), nz / float(preview_nz))
        preview["preview_lod"] = str(analysis.world_preview_lod)
        preview["adaptive_sampling"] = bool(analysis.world_preview_adaptive_sampling)
        preview["surface_preview_is_exact_export"] = False
        preview["water_geometry_source"] = "Existing Blender hydrology objects remain visible in the scene"
        tile_count = _add_preview_tile_boundaries(context, collection, source, nx, nz)
        contour_count = 0
        if analysis.world_preview_contours:
            contour_count = _add_preview_contours(
                collection, source, nx, nz, float(context.scene.rblx_terrain_analysis.contour_interval)
            )
        geology_count = 0
        if analysis.world_preview_visualization == "GEOLOGY":
            geology_count = _add_preview_geology_features(context, collection, source, nx, nz)
        preview["tile_boundaries"] = tile_count
        preview["contour_segments"] = contour_count
        preview["geology_preview_descriptors"] = geology_count
        self.report(
            {"INFO"},
            "Created %s %s preview (%d vertices, %d export tiles, %d geology features)"
            % (analysis.world_preview_visualization.title(), analysis.world_preview_lod.title(), len(vertices), tile_count, geology_count),
        )
        return {"FINISHED"}


class RBLX_OT_clear_lightweight_preview(bpy.types.Operator):
    bl_idname = "rblx_terrain.clear_lightweight_preview"
    bl_label = "Clear World Preview"
    bl_description = "Remove the adaptive world preview and its tile, contour and geology overlays"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        collection = bpy.data.collections.get("RBLX_LargeWorldPreview")
        if collection is None:
            self.report({"INFO"}, "No adaptive world preview exists")
            return {"CANCELLED"}
        for obj in list(collection.objects):
            data = obj.data if obj.type in {"MESH", "CURVE"} else None
            object_type = obj.type
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                (bpy.data.meshes if object_type == "MESH" else bpy.data.curves).remove(data)
        bpy.data.collections.remove(collection)
        self.report({"INFO"}, "Removed the adaptive world preview overlays")
        return {"FINISHED"}


class RBLX_OT_toggle_slope_overlay(bpy.types.Operator):
    bl_idname = "rblx_terrain.toggle_slope_overlay"
    bl_label = "Toggle Steep-Slope Overlay"
    bl_description = "Show gentle, moderate and steep slopes as a colored analysis overlay"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        source = bpy.data.objects.get(settings.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before creating a slope overlay")
            return {"CANCELLED"}
        overlay_name = source.name + "_SlopeOverlay"
        existing = bpy.data.objects.get(overlay_name)
        if existing is not None:
            bpy.data.objects.remove(existing, do_unlink=True)
            self.report({"INFO"}, "Removed slope overlay")
            return {"FINISHED"}

        slope = source.data.attributes.get("RBLX_Slope")
        if slope is None or slope.domain != "POINT" or slope.data_type != "FLOAT":
            self.report({"ERROR"}, "Terrain has no compatible RBLX_Slope attribute")
            return {"CANCELLED"}
        green = tuple(_srgb_to_linear(value) for value in (45, 170, 80))
        yellow = tuple(_srgb_to_linear(value) for value in (245, 205, 55))
        red = tuple(_srgb_to_linear(value) for value in (210, 55, 45))
        paint = []
        for datum in slope.data:
            value = max(0.0, min(1.0, float(datum.value)))
            if value < 0.35:
                factor = value / 0.35
                rgb = tuple(green[i]*(1.0-factor)+yellow[i]*factor for i in range(3))
            else:
                factor = min(1.0, (value-0.35)/0.45)
                rgb = tuple(yellow[i]*(1.0-factor)+red[i]*factor for i in range(3))
            paint.append((rgb[0],rgb[1],rgb[2],1.0))

        mesh = source.data.copy()
        mesh.name = overlay_name + "_Mesh"
        create_point_color_attribute(mesh, "RBLX_SlopeOverlayColor", paint)
        mesh.materials.clear()
        mesh.materials.append(_vertex_color_material("RBLX_SlopeOverlayMaterial", "RBLX_SlopeOverlayColor"))
        overlay = bpy.data.objects.new(overlay_name, mesh)
        context.collection.objects.link(overlay)
        overlay.matrix_world = source.matrix_world.copy()
        overlay.location.z += 0.08
        overlay["rblxterrain_analysis"] = "slope"
        overlay["gentle_slope_threshold"] = 0.35
        overlay["steep_slope_threshold"] = 0.80
        self.report({"INFO"}, "Slope overlay created; use Material Preview or Rendered shading")
        return {"FINISHED"}


def _srgb_to_linear(channel):
    channel = float(channel) / 255.0
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


class RBLX_OT_create_scale_dummy(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_scale_dummy"
    bl_label = "Create Character Scale Dummy"
    bl_description = "Place an approximately 5-stud-tall humanoid reference at the center of the generated terrain"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        source = bpy.data.objects.get(settings.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before placing the scale dummy")
            return {"CANCELLED"}
        nx = int(source.get("rblxterrain_resolution", 0))
        nz = int(source.get("rblxterrain_resolution_z", nx))
        if nx < 2 or nz < 2 or len(source.data.vertices) != nx * nz:
            self.report({"ERROR"}, "Terrain is not a supported regular grid")
            return {"CANCELLED"}

        old = bpy.data.objects.get("RBLX_CharacterScaleDummy")
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        center_index = (nz // 2) * nx + (nx // 2)
        base_point = source.matrix_world @ Vector((0.0, 0.0, source.data.vertices[center_index].co.z))
        vertices, faces = [], []
        _create_box(vertices, faces, (0.0,0.0,2.80), (1.50,0.85,1.98))
        _create_box(vertices, faces, (0.0,0.0,4.40), (0.84,0.84,0.84))
        _create_box(vertices, faces, (-0.98,0.0,2.85), (0.48,0.58,1.58))
        _create_box(vertices, faces, (0.98,0.0,2.85), (0.48,0.58,1.58))
        _create_box(vertices, faces, (-0.40,0.0,1.03), (0.56,0.62,2.06))
        _create_box(vertices, faces, (0.40,0.0,1.03), (0.56,0.62,2.06))
        mesh = bpy.data.meshes.new("RBLX_CharacterScaleDummy_Mesh")
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        dummy = bpy.data.objects.new("RBLX_CharacterScaleDummy", mesh)
        collection = bpy.data.collections.get("RBLX_Reference")
        if collection is None:
            collection = bpy.data.collections.new("RBLX_Reference")
            context.scene.collection.children.link(collection)
        collection.objects.link(dummy)
        dummy.location = base_point
        dummy["height_studs"] = 4.82
        dummy["purpose"] = "Terrain scale reference only; not a production character rig"
        material = bpy.data.materials.get("RBLX_Dummy_Material") or bpy.data.materials.new("RBLX_Dummy_Material")
        material.diffuse_color = (0.55,0.68,0.82,1.0)
        dummy.data.materials.append(material)
        bevel = dummy.modifiers.new("Soft Reference Edges", "BEVEL")
        bevel.width = 0.06
        bevel.segments = 2
        self.report({"INFO"}, "Created 4.82-stud character scale reference")
        return {"FINISHED"}


CLASSES = (
    RBLX_OT_create_voxel_preview,
    RBLX_OT_create_lightweight_preview,
    RBLX_OT_clear_lightweight_preview,
    RBLX_OT_toggle_slope_overlay,
    RBLX_OT_create_scale_dummy
)
