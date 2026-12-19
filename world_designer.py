# SPDX-License-Identifier: MIT
"""Blender scene tools for editable World Designer region boundaries."""

import math

import bpy
from bpy.props import (
    BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
)
from mathutils import Vector, geometry
from bpy_extras import view3d_utils

from .rblxterrain.regions import (
    BIOME_IDS, apply_region_layers, combine_biome_overrides, polygon_bounds,
    signed_distance_to_polygon, validate_polygon,
)
from .rblxterrain.biomes import build_biome_fields
from .rblxterrain.surfaces import paint_colors_from_surface_fields
from .rblxterrain.geology import compute_surface_morphology
from .rblxterrain.materials import load_palette
from .blender_compat import create_point_color_attribute


_PROFILE_ITEMS = [
    ("CUSTOM", "Custom", "Use only the region noise and elevation settings"),
    ("SNOWY_MOUNTAINS", "Alpine Mountains", "High-relief mountain systems"),
    ("HIGHLANDS", "Elevated Highlands", "Broad elevated shoulders and rolling uplands"),
    ("RIVER_VALLEY", "River Basin", "Low-relief drainage basin and valley floor"),
    ("PLAINS", "Grassland Plains", "Broad low-relief grasslands"),
    ("SWAMPLANDS", "Wetlands", "Very low-relief saturated lowlands"),
    ("SOUTHERN_COAST", "Coastal Lowlands", "Coastal shelves and lowland relief"),
    ("VOLCANIC_RANGES", "Volcanic Ranges", "Rugged relief and pronounced ridges"),
]
_CLIMATE_ITEMS = [
    ("TEMPERATE", "Temperate", "Balanced temperature and moisture"),
    ("ALPINE", "Alpine", "Cold mountain climate"),
    ("ARID", "Arid", "Dry climate"),
    ("TROPICAL", "Tropical", "Warm, humid climate"),
    ("VOLCANIC", "Volcanic", "Volcanic climate profile"),
]
_BIOME_ITEMS = [
    ("AUTO", "Automatic", "Classify from climate, elevation and slope"),
] + [
    (name, name.replace("_", " ").title(), "Use this biome inside the region")
    for name in BIOME_IDS
]


class RBLX_PG_WorldRegion(bpy.types.PropertyGroup):
    is_region: BoolProperty(name="World Region", default=False)
    enabled: BoolProperty(name="Enabled", default=True)
    region_profile: EnumProperty(name="Terrain Profile", items=_PROFILE_ITEMS, default="CUSTOM")
    climate_profile: EnumProperty(name="Climate", items=_CLIMATE_ITEMS, default="TEMPERATE")
    biome: EnumProperty(name="Biome", items=_BIOME_ITEMS, default="AUTO")
    feature_type: EnumProperty(
        name="Regional Feature",
        description="Apply a landform treatment in addition to the terrain profile",
        items=[
            ("GENERAL", "General Region", "Apply the regional terrain, climate and biome settings"),
            ("MOUNTAIN_RANGE", "Mountain Range", "Strengthen connected directional ridges and peaks"),
            ("LAKE", "Lake", "Create a flattened lake basin and a separate water surface"),
            ("SWAMP", "Swamp", "Shape low wetland terrain and apply wetland climate/biome"),
            ("FOREST", "Forest", "Apply temperate or tropical forest biome"),
            ("PLATEAU", "Plateau", "Flatten the region to a configurable elevated surface"),
            ("COASTLINE", "Coastline", "Apply coastal lowland shaping and coastal biome"),
        ],
        default="GENERAL",
    )
    lake_level_offset_studs: FloatProperty(
        name="Lake Water Level Offset", description="Water surface height relative to world sea level",
        default=0.0, min=-2048.0, max=4096.0, unit="LENGTH",
    )
    lake_depth_studs: FloatProperty(
        name="Lake Depth", default=32.0, min=4.0, max=1024.0, unit="LENGTH",
    )
    lake_outlet_enabled: BoolProperty(
        name="Generate Downstream Outlet", default=True,
    )
    lake_outlet_mode: EnumProperty(
        name="Outlet Placement",
        description="Choose the lowest shoreline point or the point nearest the 3D cursor",
        items=[
            ("AUTOMATIC", "Lowest Shoreline", "Use the lowest suitable shoreline sample"),
            ("CURSOR", "Near 3D Cursor", "Use the suitable shoreline sample nearest the 3D cursor"),
        ],
        default="AUTOMATIC",
    )
    lake_shoreline_inset_studs: FloatProperty(
        name="Shoreline Inset", default=0.0, min=0.0, max=512.0, unit="LENGTH",
    )
    lake_island_count: IntProperty(
        name="Lake Islands", default=0, min=0, max=16,
    )
    lake_island_radius_studs: FloatProperty(
        name="Lake Island Radius", default=18.0, min=4.0, max=256.0, unit="LENGTH",
    )
    lake_island_height_studs: FloatProperty(
        name="Lake Island Height", default=12.0, min=0.0, max=256.0, unit="LENGTH",
    )
    lake_outlet_enabled: BoolProperty(
        name="Generate Downstream Outlet", description="Allow the hydrology tools to route a river from this lake",
        default=True,
    )
    lake_shoreline_inset_studs: FloatProperty(
        name="Shoreline Inset", description="Inset the lake water edge from the region boundary",
        default=0.0, min=0.0, max=512.0, unit="LENGTH",
    )
    lake_island_count: IntProperty(
        name="Lake Islands", default=0, min=0, max=16,
    )
    lake_island_radius_studs: FloatProperty(
        name="Lake Island Radius", default=18.0, min=4.0, max=256.0, unit="LENGTH",
    )
    lake_island_height_studs: FloatProperty(
        name="Lake Island Height", default=12.0, min=0.0, max=256.0, unit="LENGTH",
    )
    feature_elevation_studs: FloatProperty(
        name="Feature Elevation", description="Plateau top height relative to sea level",
        default=300.0, min=-1024.0, max=4096.0, unit="LENGTH",
    )
    flatten_strength: FloatProperty(
        name="Flatten Strength", description="How strongly the lake bed or plateau is flattened",
        default=0.95, min=0.0, max=1.0,
    )
    priority: IntProperty(
        name="Priority", description="Higher-priority regions blend over lower-priority regions",
        default=0, min=-1000, max=1000,
    )
    elevation_offset_studs: FloatProperty(
        name="Elevation Offset", description="Raise or lower the regional baseline in studs",
        default=0.0, min=-4000.0, max=4000.0, unit="LENGTH",
    )
    transition_distance_studs: FloatProperty(
        name="Transition Distance", description="World-space feather distance around the boundary",
        default=512.0, min=0.0, max=8192.0, unit="LENGTH",
    )
    noise_amplitude_studs: FloatProperty(
        name="Noise Amplitude", description="Regional relief amplitude in studs",
        default=160.0, min=0.0, max=2000.0, unit="LENGTH",
    )
    noise_frequency: FloatProperty(
        name="Noise Frequency", description="Regional fractal noise frequency",
        default=3.5, min=0.05, max=24.0,
    )
    macro_relief: FloatProperty(name="Macro Relief", default=1.0, min=0.0, max=3.0)
    hill_relief: FloatProperty(name="Hill Relief", default=1.0, min=0.0, max=3.0)
    mountain_relief: FloatProperty(name="Mountain Relief", default=1.0, min=0.0, max=3.0)
    ridge_frequency: FloatProperty(name="Ridge Frequency", default=4.5, min=0.05, max=24.0)
    range_direction: FloatProperty(
        name="Range Direction",
        description="Direction of the regional ridge system, stored in radians and exported to presets in degrees",
        default=math.radians(30.0), min=-math.pi, max=math.pi, subtype="ANGLE",
    )
    ridge_sharpness: FloatProperty(name="Ridge Sharpness", default=0.7, min=0.25, max=1.5)
    valley_strength: FloatProperty(name="Valley Definition", default=0.5, min=0.0, max=1.0)
    erosion_strength: FloatProperty(name="Regional Erosion Intensity", default=0.0, min=0.0, max=3.0,
        description="Bounded hydraulic erosion applied inside this region and its transition")
    snow_coverage_bias: FloatProperty(name="Snow Coverage Bias", default=0.0, min=-1.0, max=1.0,
        description="Add or suppress automatic snow coverage in this region")
    seed_offset: IntProperty(
        name="Noise Seed Offset", description="Stable per-region variation independent of tile partition",
        default=0, min=-1000000, max=1000000,
    )
    export_caves: BoolProperty(
        name="Export Caves & Overhangs",
        description="Include generated caves, chambers and cliff shelves in overlapping export tiles",
        default=True,
    )
    export_environment: BoolProperty(
        name="Export Environment",
        description="Include environmental instance manifests in overlapping export tiles",
        default=True,
    )
    export_water: BoolProperty(
        name="Export Water Features",
        description="Include water and waterfall geometry associated with this region",
        default=True,
    )


def _curve_world_polygon(obj):
    """Sample one closed Poly or Bezier spline into world-space XY coordinates."""
    if obj is None or obj.type != "CURVE":
        raise ValueError("Select a World Designer curve boundary")
    curve = obj.data
    if len(curve.splines) != 1:
        raise ValueError("A World Designer boundary must contain exactly one spline")
    spline = curve.splines[0]
    points = []
    if spline.type == "BEZIER":
        controls = list(spline.bezier_points)
        if len(controls) < 3:
            raise ValueError("A Bezier region needs at least three control points")
        steps = max(8, int(curve.resolution_u))
        segment_count = len(controls) if spline.use_cyclic_u else len(controls) - 1
        for index in range(segment_count):
            start = controls[index]
            end = controls[(index + 1) % len(controls)]
            p0, p1, p2, p3 = (
                start.co, start.handle_right, end.handle_left, end.co
            )
            for step in range(steps):
                t = step / float(steps)
                inverse = 1.0 - t
                point = (
                    p0 * (inverse ** 3)
                    + p1 * (3.0 * inverse * inverse * t)
                    + p2 * (3.0 * inverse * t * t)
                    + p3 * (t ** 3)
                )
                world = obj.matrix_world @ Vector((point.x, point.y, point.z))
                points.append((float(world.x), float(world.y)))
    elif spline.type == "POLY":
        if len(spline.points) < 3:
            raise ValueError("A polygon region needs at least three control points")
        for point in spline.points:
            world = obj.matrix_world @ Vector((point.co[0], point.co[1], point.co[2]))
            points.append((float(world.x), float(world.y)))
    else:
        raise ValueError("World Designer supports Poly and Bezier region splines")
    return validate_polygon(points)


def _polygon_signed_area(points):
    return 0.5 * sum(
        points[index][0] * points[(index + 1) % len(points)][1]
        - points[(index + 1) % len(points)][0] * points[index][1]
        for index in range(len(points))
    )


def _cross_2d(a, b, c):
    return (
        (b[0] - a[0]) * (c[1] - a[1])
        - (b[1] - a[1]) * (c[0] - a[0])
    )


def _point_in_triangle_2d(point, a, b, c, orientation):
    # Boundary-collinear vertices must not block ear clipping.
    return (
        orientation * _cross_2d(a, b, point) > 1e-8
        and orientation * _cross_2d(b, c, point) > 1e-8
        and orientation * _cross_2d(c, a, point) > 1e-8
    )


def _triangulate_simple_polygon(points):
    """Ear-clip a simple polygon and return CCW triangle index tuples."""
    if len(points) < 3:
        raise ValueError("A water surface needs at least three boundary points")
    orientation = 1.0 if _polygon_signed_area(points) >= 0 else -1.0
    remaining = list(range(len(points)))
    triangles = []
    guard = len(points) * len(points)
    while len(remaining) > 3 and guard > 0:
        guard -= 1
        ear_found = False
        for position in range(len(remaining)):
            previous = remaining[position - 1]
            current = remaining[position]
            following = remaining[(position + 1) % len(remaining)]
            a, b, c = points[previous], points[current], points[following]
            if orientation * _cross_2d(a, b, c) <= 1e-8:
                continue
            contains_vertex = False
            for candidate in remaining:
                if candidate in (previous, current, following):
                    continue
                if _point_in_triangle_2d(points[candidate], a, b, c, orientation):
                    contains_vertex = True
                    break
            if contains_vertex:
                continue
            triangle = (previous, current, following)
            triangles.append(triangle if orientation > 0 else tuple(reversed(triangle)))
            del remaining[position]
            ear_found = True
            break
        if not ear_found:
            raise ValueError(
                "Lake boundary is self-intersecting or too narrow to triangulate; edit its Poly/Bezier points"
            )
    if len(remaining) == 3:
        triangle = tuple(remaining)
        triangles.append(triangle if orientation > 0 else tuple(reversed(triangle)))
    return triangles


def _inset_water_polygon(points, inset):
    """Offset a simple polygon toward its interior; fall back on invalid miters."""
    inset = max(0.0, float(inset))
    if inset <= 1e-6:
        return list(points)
    orientation = 1.0 if _polygon_signed_area(points) >= 0.0 else -1.0
    result = []
    for index, current in enumerate(points):
        previous = points[index - 1]
        following = points[(index + 1) % len(points)]
        e1 = (current[0] - previous[0], current[1] - previous[1])
        e2 = (following[0] - current[0], following[1] - current[1])
        length1 = math.hypot(*e1)
        length2 = math.hypot(*e2)
        if length1 <= 1e-8 or length2 <= 1e-8:
            raise ValueError("Lake shoreline contains a zero-length boundary edge")
        n1 = (-e1[1] * orientation / length1, e1[0] * orientation / length1)
        n2 = (-e2[1] * orientation / length2, e2[0] * orientation / length2)
        bisector = (n1[0] + n2[0], n1[1] + n2[1])
        magnitude = math.hypot(*bisector)
        if magnitude <= 1e-8:
            raise ValueError("Lake shoreline inset cannot resolve a 180-degree corner")
        bisector = (bisector[0] / magnitude, bisector[1] / magnitude)
        denominator = bisector[0] * n1[0] + bisector[1] * n1[1]
        if denominator <= 0.1:
            raise ValueError("Lake shoreline inset produces an unstable corner")
        distance = inset / denominator
        if distance > inset * 8.0:
            raise ValueError("Lake shoreline inset is too large for this boundary")
        result.append((
            current[0] + bisector[0] * distance,
            current[1] + bisector[1] * distance,
        ))
    return validate_polygon(result)


def _lake_island_geometry(region_object, polygon, surface_z):
    settings = region_object.rblx_world_region
    count = int(settings.lake_island_count)
    radius = float(settings.lake_island_radius_studs)
    height = float(settings.lake_island_height_studs)
    if count <= 0 or radius <= 0.0 or height <= 0.0:
        return [], []
    min_x = min(point[0] for point in polygon)
    max_x = max(point[0] for point in polygon)
    min_y = min(point[1] for point in polygon)
    max_y = max(point[1] for point in polygon)
    seed = sum((index + 1) * ord(character) for index, character in enumerate(region_object.name))
    centers = []
    for candidate in range(max(32, count * 160)):
        token = (seed * 73856093 ^ (candidate + 1) * 19349663) & 0xFFFFFFFF
        token ^= token >> 13
        token = (token * 1274126177) & 0xFFFFFFFF
        u = (token & 0xFFFF) / 65535.0
        v = ((token >> 16) & 0xFFFF) / 65535.0
        x = min_x + u * (max_x - min_x)
        y = min_y + v * (max_y - min_y)
        if signed_distance_to_polygon(x, y, polygon) < radius * 1.5:
            continue
        if any(math.hypot(x - old[0], y - old[1]) < radius * 3.0 for old in centers):
            continue
        centers.append((x, y))
        if len(centers) >= count:
            break

    vertices, faces = [], []
    segments = 16
    ring_scales = (0.28, 0.62, 1.0, 1.28)
    ring_heights = (1.0, 0.76, 0.28, -0.35)
    for center_x, center_y in centers:
        base = len(vertices)
        vertices.append((center_x, center_y, surface_z + height))
        for scale, elevation_scale in zip(ring_scales, ring_heights):
            for segment in range(segments):
                angle = 2.0 * math.pi * segment / segments
                vertices.append((
                    center_x + math.cos(angle) * radius * scale,
                    center_y + math.sin(angle) * radius * scale,
                    surface_z + height * elevation_scale,
                ))
        # Center fan followed by each radial ring strip.
        first_ring = base + 1
        for segment in range(segments):
            next_segment = (segment + 1) % segments
            faces.append((base, first_ring + segment, first_ring + next_segment))
        for ring in range(len(ring_scales) - 1):
            inner = base + 1 + ring * segments
            outer = inner + segments
            for segment in range(segments):
                next_segment = (segment + 1) % segments
                faces.append((
                    inner + segment, outer + segment,
                    outer + next_segment, inner + next_segment,
                ))
        outer_start = base + 1 + (len(ring_scales) - 1) * segments
        bottom_center = len(vertices)
        vertices.append((
            center_x, center_y,
            surface_z - max(4.0, height * 0.45),
        ))
        for segment in range(segments):
            next_segment = (segment + 1) % segments
            faces.append((bottom_center, outer_start + next_segment, outer_start + segment))
    return vertices, faces


def _lake_island_material():
    material = bpy.data.materials.get("RBLX_WorldDesigner_LakeIsland")
    if material is None:
        material = bpy.data.materials.new("RBLX_WorldDesigner_LakeIsland")
    material.diffuse_color = (0.16, 0.27, 0.13, 1.0)
    material.use_nodes = True
    shader = material.node_tree.nodes.get("Principled BSDF") if material.node_tree else None
    if shader is not None:
        shader.inputs["Base Color"].default_value = (0.11, 0.22, 0.09, 1.0)
        shader.inputs["Roughness"].default_value = 0.92
    return material


def _water_material():
    material = bpy.data.materials.get("RBLX_WorldDesigner_Water")
    if material is None:
        material = bpy.data.materials.new("RBLX_WorldDesigner_Water")
    material.diffuse_color = (0.035, 0.24, 0.34, 0.72)
    material.use_nodes = True
    shader = material.node_tree.nodes.get("Principled BSDF") if material.node_tree else None
    if shader is not None:
        shader.inputs["Base Color"].default_value = (0.035, 0.24, 0.34, 1.0)
        shader.inputs["Roughness"].default_value = 0.18
        if "Alpha" in shader.inputs:
            shader.inputs["Alpha"].default_value = 0.72
    return material


def _world_designer_water_collection(scene):
    """Return the managed water collection, migrating legacy tagged objects once."""
    collection = scene.collection.children.get("RBLX World Designer Water")
    if collection is None:
        collection = bpy.data.collections.new("RBLX World Designer Water")
        scene.collection.children.link(collection)
    if not collection.get("rblxterrain_water_collection_migrated", False):
        # Older releases linked these meshes directly to the scene root. Pay
        # the full-scene migration cost once per scene, not on every update.
        for obj in tuple(scene.objects):
            if (
                obj.get("rblx_world_designer_water", False)
                or obj.get("rblxterrain_water_kind") == "LAKE_ISLAND"
            ):
                if obj.name not in collection.objects:
                    collection.objects.link(obj)
        collection["rblxterrain_water_collection_migrated"] = True
    return collection


def sync_region_water_surfaces(scene):
    """Create/update separate editable water meshes for enabled lake regions."""
    valid_regions = {}
    water_collection = _world_designer_water_collection(scene)
    for region_object in iter_world_region_objects(scene):
        settings = region_object.rblx_world_region
        water_name = "RBLX_WaterSurface_" + region_object.name
        terrain_settings = getattr(scene, "rblx_terrain", None)
        layer_stack = getattr(terrain_settings, "layers", ()) if terrain_settings is not None else ()
        lake_layer_enabled = not layer_stack
        if layer_stack:
            for layer in layer_stack:
                if (
                    layer.kind != "LAKE_BASIN"
                    or not layer.enabled
                    or layer.opacity <= 0.0
                ):
                    continue
                selected_names = {
                    name.strip().casefold()
                    for name in layer.mask_regions.split(",")
                    if name.strip()
                }
                region_key = region_object.name.casefold()
                mask_mode = layer.mask_mode
                if mask_mode == "INCLUDE" and region_key not in selected_names:
                    continue
                if mask_mode == "EXCLUDE" and region_key in selected_names:
                    continue
                lake_layer_enabled = True
                break
        should_exist = (
            settings.enabled
            and settings.feature_type == "LAKE"
            and lake_layer_enabled
        )
        if not should_exist:
            old = bpy.data.objects.get(water_name)
            if old is not None and old.get("rblx_world_designer_water", False):
                old_mesh = old.data if old.type == "MESH" else None
                bpy.data.objects.remove(old, do_unlink=True)
                if old_mesh is not None and old_mesh.users == 0:
                    bpy.data.meshes.remove(old_mesh)
            continue

        polygon = _curve_world_polygon(region_object)
        inset_error = ""
        try:
            water_polygon = _inset_water_polygon(
                polygon, settings.lake_shoreline_inset_studs
            )
        except ValueError as exc:
            # Keep the lake surface valid if an artist requests an inset that
            # cannot be represented by this particular concave boundary.
            water_polygon = polygon
            inset_error = str(exc)
        top_faces = _triangulate_simple_polygon(water_polygon)
        sea_level = float(scene.rblx_terrain.sea_level_y)
        surface_z = sea_level + float(settings.lake_level_offset_studs)
        bottom_z = surface_z - max(4.0, float(settings.lake_depth_studs))
        point_count = len(water_polygon)
        vertices = (
            [(x, y, surface_z) for x, y in water_polygon]
            + [(x, y, bottom_z) for x, y in water_polygon]
        )
        faces = list(top_faces)
        faces.extend(
            tuple(point_count + index for index in reversed(face))
            for face in top_faces
        )
        for index in range(point_count):
            following = (index + 1) % point_count
            faces.append((
                following, index, point_count + index, point_count + following
            ))
        mesh = bpy.data.meshes.new(water_name + "_Mesh")
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        old = bpy.data.objects.get(water_name)
        if old is not None and old.type == "MESH":
            old_mesh = old.data
            old.data = mesh
            if old_mesh.users == 0:
                bpy.data.meshes.remove(old_mesh)
            water_object = old
        else:
            water_object = bpy.data.objects.new(water_name, mesh)
            water_collection.objects.link(water_object)
        water_object.location = (0.0, 0.0, 0.0)
        water_object.rotation_euler = (0.0, 0.0, 0.0)
        water_object.scale = (1.0, 1.0, 1.0)
        water_object.display_type = "SOLID"
        water_object.color = (0.035, 0.24, 0.34, 0.72)
        water_object.hide_render = False
        water_object["rblx_world_designer_water"] = True
        water_object["rblx_world_designer_region"] = region_object.name
        water_object["rblx_world_designer_water_level"] = surface_z
        water_object["rblxterrain_water_kind"] = "LAKE"
        water_object["rblxterrain_hydrology_kind"] = "LAKE"
        water_object["rblxterrain_water_volume"] = True
        water_object["rblxterrain_generated_hydrology"] = True
        water_object["rblxterrain_lake_region"] = region_object.name
        water_object["rblxterrain_lake_outlet_enabled"] = bool(settings.lake_outlet_enabled)
        water_object["rblxterrain_lake_shoreline_inset_studs"] = float(settings.lake_shoreline_inset_studs)
        water_object["rblxterrain_lake_shoreline_inset_warning"] = inset_error
        mesh.materials.clear()
        mesh.materials.append(_water_material())

        island_name = "RBLX_LakeIslands_" + region_object.name
        old_islands = bpy.data.objects.get(island_name)
        island_vertices, island_faces = _lake_island_geometry(
            region_object, polygon, surface_z
        )
        if island_vertices and island_faces:
            island_mesh = bpy.data.meshes.new(island_name + "_Mesh")
            island_mesh.from_pydata(island_vertices, [], island_faces)
            island_mesh.update()
            if old_islands is not None and old_islands.type == "MESH":
                old_mesh = old_islands.data
                old_islands.data = island_mesh
                if old_mesh.users == 0:
                    bpy.data.meshes.remove(old_mesh)
                island_object = old_islands
            else:
                island_object = bpy.data.objects.new(island_name, island_mesh)
                water_collection.objects.link(island_object)
            island_object.location = (0.0, 0.0, 0.0)
            island_object.color = (0.16, 0.27, 0.13, 1.0)
            island_object["rblxterrain_water_kind"] = "LAKE_ISLAND"
            island_object["rblxterrain_generated_hydrology"] = True
            island_object["rblxterrain_lake_region"] = region_object.name
            island_object["rblxterrain_lake_island_count"] = int(settings.lake_island_count)
            island_mesh.materials.clear()
            island_mesh.materials.append(_lake_island_material())
            valid_regions[region_object.name + "_ISLANDS"] = island_object
        elif old_islands is not None and old_islands.get("rblxterrain_lake_region") == region_object.name:
            old_mesh = old_islands.data if old_islands.type == "MESH" else None
            bpy.data.objects.remove(old_islands, do_unlink=True)
            if old_mesh is not None and old_mesh.users == 0:
                bpy.data.meshes.remove(old_mesh)
        valid_regions[region_object.name] = water_object

    # Remove orphaned water surfaces if a boundary object was renamed or deleted.
    for obj in tuple(water_collection.all_objects):
        if not obj.get("rblx_world_designer_water", False):
            continue
        region_name = str(obj.get("rblx_world_designer_region", ""))
        if region_name not in valid_regions:
            old_mesh = obj.data if obj.type == "MESH" else None
            bpy.data.objects.remove(obj, do_unlink=True)
            if old_mesh is not None and old_mesh.users == 0:
                bpy.data.meshes.remove(old_mesh)
    for obj in tuple(water_collection.all_objects):
        if obj.get("rblxterrain_water_kind") != "LAKE_ISLAND":
            continue
        region_name = str(obj.get("rblxterrain_lake_region", ""))
        if region_name + "_ISLANDS" not in valid_regions:
            old_mesh = obj.data if obj.type == "MESH" else None
            bpy.data.objects.remove(obj, do_unlink=True)
            if old_mesh is not None and old_mesh.users == 0:
                bpy.data.meshes.remove(old_mesh)


def iter_world_region_objects(scene):
    """Yield region curves from their dedicated collection, avoiding full-scene scans."""
    collection = scene.collection.children.get("RBLX World Regions")
    candidates = collection.all_objects if collection is not None else scene.objects
    for obj in candidates:
        settings = getattr(obj, "rblx_world_region", None)
        if obj.type == "CURVE" and settings is not None and settings.is_region:
            yield obj


def collect_world_region_specs(scene):
    """Collect enabled scene regions in stable name order."""
    specs = []
    for obj in iter_world_region_objects(scene):
        settings = obj.rblx_world_region
        if not settings.enabled:
            continue
        polygon = _curve_world_polygon(obj)
        specs.append({
            "name": obj.name,
            "polygon": polygon,
            "enabled": settings.enabled,
            "priority": settings.priority,
            "profile": settings.region_profile,
            "climate": settings.climate_profile,
            "biome": settings.biome,
            "feature_type": settings.feature_type,
            "lake_level_offset": settings.lake_level_offset_studs,
            "lake_depth": settings.lake_depth_studs,
            "feature_elevation": settings.feature_elevation_studs,
            "flatten_strength": settings.flatten_strength,
            "elevation_offset": settings.elevation_offset_studs,
            "transition_distance": settings.transition_distance_studs,
            "noise_amplitude": settings.noise_amplitude_studs,
            "noise_frequency": settings.noise_frequency,
            "macro_relief": settings.macro_relief,
            "hill_relief": settings.hill_relief,
            "mountain_relief": settings.mountain_relief,
            "ridge_frequency": settings.ridge_frequency,
            "range_direction": math.degrees(settings.range_direction),
            "ridge_sharpness": settings.ridge_sharpness,
            "valley_strength": settings.valley_strength,
            "erosion_strength": settings.erosion_strength,
            "snow_coverage_bias": settings.snow_coverage_bias,
            "seed_offset": settings.seed_offset,
        })
    specs.sort(key=lambda item: (item["priority"], item["name"].casefold()))
    return specs



def collect_world_export_specs(scene):
    """Collect export-only region policies without changing terrain generation signatures."""
    specs = collect_world_region_specs(scene)
    objects = {
        obj.name: obj for obj in iter_world_region_objects(scene)
        if obj.rblx_world_region.enabled
    }
    for spec in specs:
        obj = objects.get(spec["name"])
        if obj is None:
            continue
        settings = obj.rblx_world_region
        spec["export_caves"] = bool(settings.export_caves)
        spec["export_environment"] = bool(settings.export_environment)
        spec["export_water"] = bool(settings.export_water)
    return specs


def stamp_region_bounds(scene):
    """Remember the last generated bounds so region edits can restore old coverage."""
    for obj in iter_world_region_objects(scene):
        settings = obj.rblx_world_region
        try:
            padding = settings.transition_distance_studs
            obj["rblx_world_region_last_bounds"] = list(
                polygon_bounds(_curve_world_polygon(obj), padding)
            )
        except ValueError:
            if "rblx_world_region_last_bounds" in obj:
                del obj["rblx_world_region_last_bounds"]
    sync_region_water_surfaces(scene)


def _world_regions_collection(scene):
    collection = bpy.data.collections.get("RBLX World Regions")
    if collection is None:
        collection = bpy.data.collections.new("RBLX World Regions")
        scene.collection.children.link(collection)
    return collection


def _make_region_curve(context, points, shape, name):
    curve = bpy.data.curves.new(name + "_Boundary", type="CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = 24
    curve.bevel_depth = 0.0
    spline = curve.splines.new("BEZIER" if shape == "BEZIER" else "POLY")
    if shape == "BEZIER":
        spline.bezier_points.add(len(points) - 1)
        for point, coordinate in zip(spline.bezier_points, points):
            point.co = coordinate
            point.handle_left_type = "AUTO"
            point.handle_right_type = "AUTO"
        spline.use_cyclic_u = True
    else:
        spline.points.add(len(points) - 1)
        for point, coordinate in zip(spline.points, points):
            point.co = (coordinate[0], coordinate[1], coordinate[2], 1.0)
        spline.use_cyclic_u = True
    obj = bpy.data.objects.new(name, curve)
    _world_regions_collection(context.scene).objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.display_type = "WIRE"
    obj.show_in_front = True
    obj.hide_render = True
    obj.color = (0.18, 0.72, 0.45, 1.0)
    obj.rblx_world_region.is_region = True
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    context.view_layer.objects.active = obj
    return obj


class RBLX_OT_select_world_region(bpy.types.Operator):
    """Select a region boundary from the World Designer region list."""

    bl_idname = "rblx_terrain.select_world_region"
    bl_label = "Select World Region"
    bl_options = {"INTERNAL", "UNDO"}

    object_name: bpy.props.StringProperty()

    def execute(self, context):
        obj = bpy.data.objects.get(self.object_name)
        if (obj is None or obj.type != "CURVE"
                or not getattr(obj, "rblx_world_region", None)
                or not obj.rblx_world_region.is_region):
            self.report({"ERROR"}, "The requested World Designer region no longer exists")
            return {"CANCELLED"}
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {"FINISHED"}


class RBLX_OT_add_world_region(bpy.types.Operator):
    """Create an editable polygon or Bezier region centered on the 3D cursor."""

    bl_idname = "rblx_terrain.add_world_region"
    bl_label = "Add Region Boundary"
    bl_options = {"REGISTER", "UNDO"}

    shape: EnumProperty(
        name="Boundary Type",
        items=[
            ("POLYGON", "Polygon", "Straight-edged editable polygon"),
            ("BEZIER", "Bezier", "Smooth editable Bezier boundary"),
        ],
        default="POLYGON",
    )
    width_studs: FloatProperty(name="Initial Width", default=4096.0, min=32.0, max=65536.0, unit="LENGTH")
    depth_studs: FloatProperty(name="Initial Depth", default=4096.0, min=32.0, max=65536.0, unit="LENGTH")

    def execute(self, context):
        cursor = context.scene.cursor.location
        half_x, half_y = self.width_studs * 0.5, self.depth_studs * 0.5
        points = [
            (-half_x, -half_y, cursor.z),
            (half_x, -half_y, cursor.z),
            (half_x, half_y, cursor.z),
            (-half_x, half_y, cursor.z),
        ]
        # The boundary is stored in world XY so users can move/edit its control
        # points directly without applying object transforms.
        points = [(x + cursor.x, y + cursor.y, z) for x, y, z in points]
        name = "WorldRegion_%s" % self.shape.title()
        _make_region_curve(context, points, self.shape, name)
        self.report({"INFO"}, "Edit the boundary in Curve Edit Mode, then configure its regional settings.")
        return {"FINISHED"}


class RBLX_OT_draw_freehand_world_region(bpy.types.Operator):
    """Draw a freehand polygon by dragging in the 3D viewport."""

    bl_idname = "rblx_terrain.draw_freehand_world_region"
    bl_label = "Draw Freehand Region"
    bl_options = {"REGISTER", "UNDO"}

    minimum_spacing_pixels: IntProperty(default=5, min=1, max=32)

    def invoke(self, context, event):
        if context.area is None or context.area.type != "VIEW_3D":
            self.report({"ERROR"}, "Run freehand region drawing from the 3D Viewport")
            return {"CANCELLED"}
        self._window_region = next(
            (region for region in context.area.regions if region.type == "WINDOW"), None
        )
        if self._window_region is None:
            self.report({"ERROR"}, "The 3D Viewport window region is unavailable")
            return {"CANCELLED"}
        self._region_3d = context.space_data.region_3d
        self._plane_z = float(context.scene.cursor.location.z)
        self._points = []
        self._last_screen = None
        self._drawing = False
        context.window_manager.modal_handler_add(self)
        context.workspace.status_text_set("Left-drag to draw a closed region boundary; release to finish; Esc to cancel")
        return {"RUNNING_MODAL"}

    def _sample(self, event):
        coord = (
            event.mouse_x - self._window_region.x,
            event.mouse_y - self._window_region.y,
        )
        origin = view3d_utils.region_2d_to_origin_3d(
            self._window_region, self._region_3d, coord
        )
        direction = view3d_utils.region_2d_to_vector_3d(
            self._window_region, self._region_3d, coord
        )
        plane_point = Vector((0.0, 0.0, self._plane_z))
        intersection = geometry.intersect_line_plane(
            origin, origin + direction * 100000.0,
            plane_point, Vector((0.0, 0.0, 1.0)),
        )
        if intersection is None:
            return
        screen = (float(coord[0]), float(coord[1]))
        point = (float(intersection.x), float(intersection.y), self._plane_z)
        if self._last_screen is None or math.hypot(
            screen[0] - self._last_screen[0],
            screen[1] - self._last_screen[1],
        ) >= self.minimum_spacing_pixels:
            self._points.append(point)
            self._last_screen = screen

    def modal(self, context, event):
        if event.type == "ESC":
            context.workspace.status_text_set(None)
            return {"CANCELLED"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            self._drawing = True
            self._sample(event)
            return {"RUNNING_MODAL"}
        if event.type == "MOUSEMOVE" and self._drawing:
            self._sample(event)
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE" and event.value == "RELEASE" and self._drawing:
            self._sample(event)
            context.workspace.status_text_set(None)
            if len(self._points) < 3:
                self.report({"WARNING"}, "Draw a boundary with at least three distinct points")
                return {"CANCELLED"}
            try:
                _make_region_curve(
                    context, self._points, "POLYGON", "WorldRegion_Freehand"
                )
            except ValueError as exc:
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
            self.report({"INFO"}, "Freehand region created. Edit its Poly spline to refine the boundary.")
            return {"FINISHED"}
        return {"RUNNING_MODAL"}


def _region_bounds_union(region_object):
    current = polygon_bounds(
        _curve_world_polygon(region_object),
        region_object.rblx_world_region.transition_distance_studs,
    )
    previous = region_object.get("rblx_world_region_last_bounds")
    if not previous or len(previous) != 4:
        return current
    return (
        min(float(previous[0]), current[0]),
        max(float(previous[1]), current[1]),
        min(float(previous[2]), current[2]),
        max(float(previous[3]), current[3]),
    )


def _grid_window_for_bounds(bounds, width, depth, origin_x, origin_y, nx, ny):
    min_x, max_x, min_y, max_y = bounds
    dx, dy = width / float(nx - 1), depth / float(ny - 1)
    world_min_x, world_min_y = origin_x - width * 0.5, origin_y - depth * 0.5
    x0 = max(0, int(math.floor((min_x - world_min_x) / dx)))
    x1 = min(nx, int(math.ceil((max_x - world_min_x) / dx)) + 1)
    y0 = max(0, int(math.floor((min_y - world_min_y) / dy)))
    y1 = min(ny, int(math.ceil((max_y - world_min_y) / dy)) + 1)
    return x0, max(x0 + 1, x1), y0, max(y0 + 1, y1)


def _read_point_attribute(attribute, count, default=0.0, dtype="value"):
    try:
        import numpy as np
        values = np.full(count, default, dtype=np.float64)
        if attribute is not None and len(attribute.data) == count:
            attribute.data.foreach_get(dtype, values)
        return values
    except ImportError:
        if attribute is None:
            return [default] * count
        return [getattr(item, dtype) for item in attribute.data]


def _write_point_attribute(mesh, name, data_type, values):
    attribute = mesh.attributes.get(name)
    if (
        attribute is None or attribute.domain != "POINT"
        or attribute.data_type != data_type
        or len(attribute.data) != total_width * int(mesh.get("rblxterrain_resolution_z", 0))
    ):
        if attribute is not None:
            mesh.attributes.remove(attribute)
        attribute = mesh.attributes.new(name, type=data_type, domain="POINT")
    flat = values.reshape(-1) if hasattr(values, "reshape") else [
        value for row in values for value in row
    ]
    attribute.data.foreach_set("value", flat)
    return attribute


def _write_point_attribute_window(mesh, name, data_type, values, total_width, x0, y0):
    attribute = mesh.attributes.get(name)
    if attribute is None or attribute.domain != "POINT" or attribute.data_type != data_type:
        if attribute is not None:
            mesh.attributes.remove(attribute)
        attribute = mesh.attributes.new(name, type=data_type, domain="POINT")
    rows = len(values)
    columns = len(values[0]) if rows else 0
    for local_y in range(rows):
        base = (y0 + local_y) * total_width + x0
        for local_x in range(columns):
            attribute.data[base + local_x].value = values[local_y][local_x]
    return attribute


def _write_point_color_window(mesh, name, colors, total_width, x0, y0):
    attribute = mesh.color_attributes.get(name)
    if (
        attribute is None or attribute.domain != "POINT"
        or attribute.data_type != "FLOAT_COLOR"
        or len(attribute.data) != total_width * int(mesh.get("rblxterrain_resolution_z", 0))
    ):
        if attribute is not None:
            mesh.color_attributes.remove(attribute)
        attribute = mesh.color_attributes.new(name=name, type="FLOAT_COLOR", domain="POINT")
    rows = len(colors)
    columns = len(colors[0]) if rows else 0
    for local_y in range(rows):
        base = (y0 + local_y) * total_width + x0
        for local_x in range(columns):
            attribute.data[base + local_x].color = colors[local_y][local_x]
    return attribute


def _rebuild_region_area_local(context, source, region_object=None, bounds_override=None):
    """Recompute region heights and surface fields only in a padded local window."""
    settings = context.scene.rblx_terrain
    if source is None or source.type != "MESH":
        raise ValueError("Generate terrain before updating a region")
    if bpy.data.collections.get(source.name + "_RobloxChunks") is not None:
        raise ValueError("Regenerate the unchunked source mesh before updating individual regions")
    nx = int(source.get("rblxterrain_resolution", 0))
    ny = int(source.get("rblxterrain_resolution_z", nx))
    if nx < 2 or ny < 2 or len(source.data.vertices) != nx * ny:
        raise ValueError("The selected terrain is not a supported regular heightfield")
    world_base = source.data.attributes.get("RBLX_WorldBaseElevation")
    base_attr = source.data.attributes.get("RBLX_BaseElevation")
    elevation_attr = source.data.attributes.get("RBLX_Elevation")
    if any(attribute is None or len(attribute.data) != nx * ny for attribute in (world_base, base_attr, elevation_attr)):
        raise ValueError("This terrain predates World Designer. Regenerate it once to create regional base layers.")
    origin_x = float(source.get("rblxterrain_origin_x_studs", settings.origin_x))
    origin_z = float(source.get("rblxterrain_origin_y_studs", settings.origin_y))
    width = float(source.get("rblxterrain_width_studs", settings.width))
    depth = float(source.get("rblxterrain_depth_studs", settings.depth))
    height = float(source.get("rblxterrain_height_studs", settings.height))
    sea_level = float(source.get("rblxterrain_sea_level_y_studs", settings.sea_level_y))
    if min(width, depth, height) <= 0:
        raise ValueError("Terrain dimensions or vertical range are invalid")
    if bounds_override is not None:
        bounds = bounds_override
    elif region_object is not None:
        bounds = _region_bounds_union(region_object)
    else:
        raise ValueError("Select a World Designer region boundary")

    x0, x1, y0, y1 = _grid_window_for_bounds(bounds, width, depth, origin_x, origin_z, nx, ny)
    dx, dy = width / float(nx - 1), depth / float(ny - 1)
    padding = 2
    px0, px1 = max(0, x0 - padding), min(nx, x1 + padding)
    py0, py1 = max(0, y0 - padding), min(ny, y1 + padding)
    local_width = max(dx, (px1 - px0 - 1) * dx)
    local_depth = max(dy, (py1 - py0 - 1) * dy)
    local_origin_x = origin_x - width * 0.5 + (px0 + px1 - 1) * dx * 0.5
    local_origin_z = origin_z - depth * 0.5 + (py0 + py1 - 1) * dy * 0.5

    base_grid, sculpt_delta = [], []
    for global_y in range(py0, py1):
        base_row, sculpt_row = [], []
        for global_x in range(px0, px1):
            index = global_y * nx + global_x
            base_value = float(world_base.data[index].value)
            base_elevation = float(base_attr.data[index].value)
            vertex_elevation = float(source.data.vertices[index].co.z) + float(source.location.z)
            base_row.append((base_value - sea_level) / height)
            sculpt_row.append(vertex_elevation - base_elevation)
        base_grid.append(base_row)
        sculpt_delta.append(sculpt_row)

    region_specs = collect_world_region_specs(context.scene)
    region_fields = apply_region_layers(
        base_grid, region_specs, width=local_width, depth=local_depth,
        origin_x=local_origin_x, origin_y=local_origin_z,
        world_span=float(source.get("rblxterrain_world_span_studs", settings.world_span)),
        vertical_range=height, seed=int(source.get("rblxterrain_seed", settings.seed)),
        global_climate=str(source.get("rblxterrain_climate_profile", settings.biome)),
    )
    revised_grid = region_fields["height_grid"]
    for global_y in range(y0, y1):
        local_y = global_y - py0
        for global_x in range(x0, x1):
            local_x = global_x - px0
            new_base = sea_level + float(revised_grid[local_y][local_x]) * height
            delta = float(sculpt_delta[local_y][local_x])
            index = global_y * nx + global_x
            base_attr.data[index].value = new_base
            source.data.vertices[index].co.z = new_base + delta - float(source.location.z)
            elevation_attr.data[index].value = new_base + delta

    surface_grid = [
        [
            float(revised_grid[local_y][local_x]) + float(sculpt_delta[local_y][local_x]) / height
            for local_x in range(px1 - px0)
        ]
        for local_y in range(py1 - py0)
    ]
    morphology = compute_surface_morphology(surface_grid, dx, dy, height_scale=height)
    slope_degrees = morphology["slope_degrees"]
    slopes = [[float(value) / 90.0 for value in row] for row in slope_degrees]
    manual_ids_attr = source.data.attributes.get("RBLX_ManualBiomeOverride")
    manual_strength_attr = source.data.attributes.get("RBLX_ManualBiomeOverrideStrength")
    if manual_ids_attr is None:
        manual_ids_attr = source.data.attributes.get("RBLX_BiomeOverride")
        manual_strength_attr = source.data.attributes.get("RBLX_BiomeOverrideStrength")
    manual_ids, manual_strengths = [], []
    for global_y in range(py0, py1):
        ids, strengths = [], []
        for global_x in range(px0, px1):
            index = global_y * nx + global_x
            ids.append(int(manual_ids_attr.data[index].value) if manual_ids_attr else 0)
            strengths.append(float(manual_strength_attr.data[index].value) if manual_strength_attr else 0.0)
        manual_ids.append(ids)
        manual_strengths.append(strengths)
    combined_ids, combined_strengths = combine_biome_overrides(
        region_fields, manual_ids, manual_strengths
    )
    biome_fields = build_biome_fields(
        surface_grid, slopes,
        seed=int(source.get("rblxterrain_seed", settings.seed)),
        world_span=float(source.get("rblxterrain_world_span_studs", settings.world_span)),
        origin_x=local_origin_x, origin_z=local_origin_z,
        width_studs=local_width, depth_studs=local_depth,
        climate_profile=str(source.get("rblxterrain_climate_profile", settings.biome)),
        biome_override_grid=combined_ids,
        biome_override_strength_grid=combined_strengths,
        temperature_bias_grid=region_fields["temperature_bias"],
        moisture_bias_grid=region_fields["moisture_bias"],
        snow_coverage_bias_grid=region_fields["snow_coverage_bias"],
        slope_degrees_grid=morphology["slope_degrees"],
        aspect_degrees_grid=morphology["aspect_degrees"],
        curvature_index_grid=morphology["curvature_index"],
        season=settings.surface_season,
        geology_profile=settings.surface_geology_profile,
        surface_variation_strength=settings.surface_variation_strength,
        surface_blend_strength=settings.surface_blend_strength,
        surface_water_proximity_studs=settings.surface_water_proximity_studs,
        surface_topsoil_depth_studs=settings.topsoil_depth_studs,
        height_range_studs=height,
    )
    attr_values = (
        ("RBLX_Slope", "FLOAT", slopes),
        ("RBLX_BiomeId", "FLOAT", biome_fields["biome_ids"]),
        ("RBLX_Temperature", "FLOAT", biome_fields["temperature"]),
        ("RBLX_Moisture", "FLOAT", biome_fields["moisture"]),
        ("RBLX_SurfacePrimaryMaterialId", "FLOAT", biome_fields["surface_primary_material_ids"]),
        ("RBLX_SurfaceSecondaryMaterialId", "FLOAT", biome_fields["surface_secondary_material_ids"]),
        ("RBLX_SurfaceBlend", "FLOAT", biome_fields["surface_blend"]),
        ("RBLX_VegetationCoverage", "FLOAT", biome_fields["vegetation_coverage"]),
        ("RBLX_SoilDepthStuds", "FLOAT", biome_fields["soil_depth_studs"]),
        ("RBLX_ErosionExposure", "FLOAT", biome_fields["erosion_exposure"]),
        ("RBLX_WaterProximity", "FLOAT", biome_fields["water_proximity"]),
        ("RBLX_GeologyId", "FLOAT", biome_fields["geology_id"]),
        ("RBLX_BiomeOverride", "INT", combined_ids),
        ("RBLX_BiomeOverrideStrength", "FLOAT", combined_strengths),
    )
    for attribute_name, data_type, values in attr_values:
        _write_point_attribute_window(source.data, attribute_name, data_type, values, nx, px0, py0)

    palette_path = bpy.path.abspath(settings.palette_file) if settings.palette_file else None
    palette = load_palette(palette_path)
    automatic_paint = paint_colors_from_surface_fields(biome_fields, palette)
    old_auto_attr = source.data.color_attributes.get("RBLX_AutomaticMaterialPaint")
    current_paint_attr = source.data.color_attributes.get("RBLX_MaterialPaint")
    if old_auto_attr is not None and current_paint_attr is not None and (
        len(old_auto_attr.data) == nx * ny and len(current_paint_attr.data) == nx * ny
    ):
        for local_y, global_y in enumerate(range(py0, py1)):
            for local_x, global_x in enumerate(range(px0, px1)):
                index = global_y * nx + global_x
                current_color = current_paint_attr.data[index].color
                previous_auto = old_auto_attr.data[index].color
                new_auto = automatic_paint[local_y][local_x]
                if max(abs(current_color[channel] - previous_auto[channel]) for channel in range(4)) <= 1e-4:
                    current_paint_attr.data[index].color = new_auto
                old_auto_attr.data[index].color = new_auto
    elif current_paint_attr is None:
        _write_point_color_window(source.data, "RBLX_MaterialPaint", automatic_paint, nx, px0, py0)
        _write_point_color_window(source.data, "RBLX_AutomaticMaterialPaint", automatic_paint, nx, px0, py0)

    if region_object is not None:
        region_object["rblx_world_region_last_bounds"] = list(
            polygon_bounds(_curve_world_polygon(region_object), region_object.rblx_world_region.transition_distance_studs)
        )
    source.data.update()
    sync_region_water_surfaces(context.scene)
    return (x0, x1, y0, y1)



def _rebuild_region_area(context, source, region_object=None, bounds_override=None, force_local=False):
    settings = context.scene.rblx_terrain
    if force_local:
        return _rebuild_region_area_local(context, source, region_object, bounds_override)
    # The layered generator is now the source of truth for regional height,
    # erosion and biome stages. A local mask-only rebuild would bypass later
    # procedural layers and could produce a surface different from Generate.
    # Re-run the ordered stack instead; Generate captures/reapplies the user's
    # sculpt delta independently before writing the new mesh.
    if not force_local and getattr(settings, "layers", None) is not None and len(settings.layers):
        if source is None or source.type != "MESH":
            raise ValueError("Generate terrain before updating a World Designer region")
        if bpy.data.collections.get(source.name + "_RobloxChunks") is not None:
            raise ValueError("Regenerate the unchunked source mesh before updating individual regions")
        result = bpy.ops.rblx_terrain.generate()
        if "FINISHED" not in result:
            raise RuntimeError("Could not rebuild the ordered terrain layer stack after the region change")
        rebuilt = bpy.data.objects.get(settings.output_name)
        if rebuilt is None or rebuilt.type != "MESH":
            raise RuntimeError("Layer stack regeneration did not produce the terrain mesh")
        nx = int(rebuilt.get("rblxterrain_resolution", 0))
        ny = int(rebuilt.get("rblxterrain_resolution_z", nx))
        return (0, nx, 0, ny)
    if source is None or source.type != "MESH":
        raise ValueError("Generate terrain before updating a region")
    if bpy.data.collections.get(source.name + "_RobloxChunks") is not None:
        raise ValueError("Regenerate the unchunked source mesh before updating individual regions")
    nx = int(source.get("rblxterrain_resolution", 0))
    ny = int(source.get("rblxterrain_resolution_z", nx))
    if nx < 2 or ny < 2 or len(source.data.vertices) != nx * ny:
        raise ValueError("The selected terrain is not a supported regular heightfield")
    world_base = source.data.attributes.get("RBLX_WorldBaseElevation")
    base_attr = source.data.attributes.get("RBLX_BaseElevation")
    elevation_attr = source.data.attributes.get("RBLX_Elevation")
    if any(attribute is None or len(attribute.data) != nx * ny for attribute in (world_base, base_attr, elevation_attr)):
        raise ValueError("This terrain predates World Designer. Regenerate it once to create regional base layers.")
    origin_x = float(source.get("rblxterrain_origin_x_studs", settings.origin_x))
    origin_y = float(source.get("rblxterrain_origin_y_studs", settings.origin_y))
    width = float(source.get("rblxterrain_width_studs", settings.width))
    depth = float(source.get("rblxterrain_depth_studs", settings.depth))
    height = float(source.get("rblxterrain_height_studs", settings.height))
    sea_level = float(source.get("rblxterrain_sea_level_y_studs", settings.sea_level_y))
    if min(width, depth, height) <= 0:
        raise ValueError("Terrain dimensions or vertical range are invalid")

    if bounds_override is not None:
        bounds = bounds_override
    elif region_object is not None:
        bounds = _region_bounds_union(region_object)
    else:
        raise ValueError("Select a World Designer region boundary")

    try:
        import numpy as np
        raw_world_base = np.empty(nx * ny, dtype=np.float64)
        world_base.data.foreach_get("value", raw_world_base)
        old_base = np.empty(nx * ny, dtype=np.float64)
        base_attr.data.foreach_get("value", old_base)
        world_base_grid = (raw_world_base.reshape((ny, nx)) - sea_level) / height
        sculpt_delta = np.empty(nx * ny * 3, dtype=np.float64)
        source.data.vertices.foreach_get("co", sculpt_delta)
        sculpt_delta = sculpt_delta.reshape((ny, nx, 3))[:, :, 2] + float(source.location.z) - old_base.reshape((ny, nx))
        index_window = _grid_window_for_bounds(bounds, width, depth, origin_x, origin_y, nx, ny)
    except ImportError:
        raw_world_base = [float(item.value) for item in world_base.data]
        old_base = [float(item.value) for item in base_attr.data]
        world_base_grid = [
            [(raw_world_base[y*nx+x]-sea_level)/height for x in range(nx)]
            for y in range(ny)
        ]
        sculpt_delta = [
            [
                source.data.vertices[y*nx+x].co.z + float(source.location.z) - old_base[y*nx+x]
                for x in range(nx)
            ]
            for y in range(ny)
        ]
        index_window = _grid_window_for_bounds(bounds, width, depth, origin_x, origin_y, nx, ny)

    region_specs = collect_world_region_specs(context.scene)
    region_fields = apply_region_layers(
        world_base_grid, region_specs, width=width, depth=depth,
        origin_x=origin_x, origin_y=origin_y, world_span=float(source.get("rblxterrain_world_span_studs", settings.world_span)),
        vertical_range=height, seed=int(source.get("rblxterrain_seed", settings.seed)),
        global_climate=str(source.get("rblxterrain_climate_profile", settings.biome)),
    )
    revised_grid = region_fields["height_grid"]
    x0, x1, y0, y1 = index_window

    for y in range(y0, y1):
        for x in range(x0, x1):
            index = y * nx + x
            new_base = sea_level + float(revised_grid[y][x]) * height
            old_delta = float(sculpt_delta[y][x] if hasattr(sculpt_delta, "shape") else sculpt_delta[y][x])
            base_attr.data[index].value = new_base
            source.data.vertices[index].co.z = new_base + old_delta - float(source.location.z)
            elevation_attr.data[index].value = new_base + old_delta

    # Reclassify all samples so climate and biome boundaries remain consistent
    # where the updated region overlaps another region or a painted override.
    try:
        import numpy as np
        coordinates = np.empty(nx * ny * 3, dtype=np.float64)
        source.data.vertices.foreach_get("co", coordinates)
        current = coordinates.reshape((ny, nx, 3))[:, :, 2] + float(source.location.z)
        surface_grid = (current - sea_level) / height
        dx, dy = width / (nx - 1), depth / (ny - 1)
        gx = np.gradient(surface_grid * height, dx, axis=1)
        gy = np.gradient(surface_grid * height, dy, axis=0)
        slopes = np.arctan(np.sqrt(gx * gx + gy * gy)) / (math.pi * 0.5)
        manual_ids_attr = source.data.attributes.get("RBLX_ManualBiomeOverride")
        manual_strength_attr = source.data.attributes.get("RBLX_ManualBiomeOverrideStrength")
        if manual_ids_attr is None:
            manual_ids_attr = source.data.attributes.get("RBLX_BiomeOverride")
            manual_strength_attr = source.data.attributes.get("RBLX_BiomeOverrideStrength")
        manual_ids = _read_point_attribute(manual_ids_attr, nx*ny, 0, "value").reshape((ny, nx))
        manual_strengths = _read_point_attribute(manual_strength_attr, nx*ny, 0.0, "value").reshape((ny, nx))
        combined_ids, combined_strengths = combine_biome_overrides(
            region_fields, manual_ids, manual_strengths
        )
        morphology = compute_surface_morphology(
            surface_grid, width / float(nx - 1), depth / float(ny - 1),
            height_scale=float(source.get("rblxterrain_height_studs", settings.height)),
        )
        biome_fields = build_biome_fields(
            surface_grid, slopes,
            seed=int(source.get("rblxterrain_seed", settings.seed)),
            world_span=float(source.get("rblxterrain_world_span_studs", settings.world_span)),
            origin_x=origin_x, origin_z=origin_y, width_studs=width, depth_studs=depth,
            climate_profile=str(source.get("rblxterrain_climate_profile", settings.biome)),
            biome_override_grid=combined_ids,
            biome_override_strength_grid=combined_strengths,
            temperature_bias_grid=region_fields["temperature_bias"],
            moisture_bias_grid=region_fields["moisture_bias"],
            snow_coverage_bias_grid=region_fields["snow_coverage_bias"],
            slope_degrees_grid=morphology["slope_degrees"],
            aspect_degrees_grid=morphology["aspect_degrees"],
            curvature_index_grid=morphology["curvature_index"],
            season=settings.surface_season,
            geology_profile=settings.surface_geology_profile,
            surface_variation_strength=settings.surface_variation_strength,
            surface_blend_strength=settings.surface_blend_strength,
            surface_water_proximity_studs=settings.surface_water_proximity_studs,
            surface_topsoil_depth_studs=settings.topsoil_depth_studs,
            height_range_studs=float(source.get("rblxterrain_height_studs", settings.height)),
        )
        _write_point_attribute(source.data, "RBLX_Slope", "FLOAT", slopes)
        _write_point_attribute(source.data, "RBLX_BiomeId", "FLOAT", biome_fields["biome_ids"])
        _write_point_attribute(source.data, "RBLX_Temperature", "FLOAT", biome_fields["temperature"])
        _write_point_attribute(source.data, "RBLX_Moisture", "FLOAT", biome_fields["moisture"])
        _write_point_attribute(source.data, "RBLX_SurfacePrimaryMaterialId", "FLOAT", biome_fields["surface_primary_material_ids"])
        _write_point_attribute(source.data, "RBLX_SurfaceSecondaryMaterialId", "FLOAT", biome_fields["surface_secondary_material_ids"])
        _write_point_attribute(source.data, "RBLX_SurfaceBlend", "FLOAT", biome_fields["surface_blend"])
        _write_point_attribute(source.data, "RBLX_VegetationCoverage", "FLOAT", biome_fields["vegetation_coverage"])
        _write_point_attribute(source.data, "RBLX_SoilDepthStuds", "FLOAT", biome_fields["soil_depth_studs"])
        _write_point_attribute(source.data, "RBLX_ErosionExposure", "FLOAT", biome_fields["erosion_exposure"])
        _write_point_attribute(source.data, "RBLX_WaterProximity", "FLOAT", biome_fields["water_proximity"])
        _write_point_attribute(source.data, "RBLX_GeologyId", "FLOAT", biome_fields["geology_id"])
        _write_point_attribute(source.data, "RBLX_BiomeOverride", "INT", combined_ids)
        _write_point_attribute(source.data, "RBLX_BiomeOverrideStrength", "FLOAT", combined_strengths)

        # Refresh generated material colors only where the current paint still
        # matches its previous automatic value. Hand-painted vertices survive.
        palette_path = bpy.path.abspath(settings.palette_file) if settings.palette_file else None
        palette = load_palette(palette_path)
        automatic_paint = paint_colors_from_surface_fields(biome_fields, palette)
        flat_auto = [
            channel for row in automatic_paint for color in row for channel in color
        ]
        old_auto_attr = source.data.color_attributes.get("RBLX_AutomaticMaterialPaint")
        current_paint_attr = source.data.color_attributes.get("RBLX_MaterialPaint")
        new_auto = np.asarray(flat_auto, dtype=np.float32).reshape((ny, nx, 4))
        if current_paint_attr is None:
            create_point_color_attribute(source.data, "RBLX_MaterialPaint", flat_auto)
        elif old_auto_attr is not None and len(old_auto_attr.data) == nx * ny:
            old_auto = np.empty(nx * ny * 4, dtype=np.float32)
            current = np.empty(nx * ny * 4, dtype=np.float32)
            old_auto_attr.data.foreach_get("color", old_auto)
            current_paint_attr.data.foreach_get("color", current)
            old_auto = old_auto.reshape((ny, nx, 4))
            current = current.reshape((ny, nx, 4))
            for y in range(y0, y1):
                for x in range(x0, x1):
                    if np.max(np.abs(current[y, x] - old_auto[y, x])) <= 1e-4:
                        current[y, x] = new_auto[y, x]
            current_paint_attr.data.foreach_set("color", current.reshape(-1))
        create_point_color_attribute(source.data, "RBLX_AutomaticMaterialPaint", flat_auto)
    except ImportError:
        pass

    if region_object is not None:
        region_object["rblx_world_region_last_bounds"] = list(
            polygon_bounds(_curve_world_polygon(region_object), region_object.rblx_world_region.transition_distance_studs)
        )
    source.data.update()
    sync_region_water_surfaces(context.scene)
    return index_window


class RBLX_OT_update_world_region(bpy.types.Operator):
    bl_idname = "rblx_terrain.update_world_region"
    bl_label = "Update Selected Region"
    bl_description = "Rebuild only the selected region footprint from the stored procedural base"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        region_object = context.view_layer.objects.active
        if (region_object is None or region_object.type != "CURVE"
                or not region_object.rblx_world_region.is_region):
            self.report({"ERROR"}, "Select a World Designer region boundary")
            return {"CANCELLED"}
        source = bpy.data.objects.get(context.scene.rblx_terrain.output_name)
        try:
            window = _rebuild_region_area(context, source, region_object)
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report(
            {"INFO"},
            "Updated region in sample window X %d:%d, Y %d:%d" % window,
        )
        return {"FINISHED"}


class RBLX_OT_update_world_region_local(bpy.types.Operator):
    bl_idname = "rblx_terrain.update_world_region_local"
    bl_label = "Update Region Locally (Fast)"
    bl_description = "Patch only the selected region and transition without rerunning unrelated global layers"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        region_object = context.view_layer.objects.active
        if (region_object is None or region_object.type != "CURVE"
                or not region_object.rblx_world_region.is_region):
            self.report({"ERROR"}, "Select a World Designer region boundary")
            return {"CANCELLED"}
        source = bpy.data.objects.get(context.scene.rblx_terrain.output_name)
        try:
            window = _rebuild_region_area(context, source, region_object, force_local=True)
        except (ValueError, RuntimeError, TypeError, MemoryError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "Locally updated sample window X %d:%d, Y %d:%d" % window)
        return {"FINISHED"}


class RBLX_OT_delete_world_region(bpy.types.Operator):
    bl_idname = "rblx_terrain.delete_world_region"
    bl_label = "Delete Selected Region"
    bl_description = "Remove the selected region and restore its affected terrain from the procedural base"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.view_layer.objects.active
        return bool(obj and obj.type == "CURVE" and obj.rblx_world_region.is_region)

    def execute(self, context):
        region_object = context.view_layer.objects.active
        bounds = region_object.get("rblx_world_region_last_bounds")
        if not bounds:
            try:
                bounds = polygon_bounds(
                    _curve_world_polygon(region_object),
                    region_object.rblx_world_region.transition_distance_studs,
                )
            except ValueError as exc:
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
        name = region_object.name
        bpy.data.objects.remove(region_object, do_unlink=True)
        source = bpy.data.objects.get(context.scene.rblx_terrain.output_name)
        try:
            _rebuild_region_area(context, source, bounds_override=bounds)
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, "Region removed; regenerate terrain to restore it: %s" % exc)
            return {"CANCELLED"}
        self.report({"INFO"}, "Removed %s and restored its affected area" % name)
        return {"FINISHED"}


CLASSES = (
    RBLX_PG_WorldRegion,
    RBLX_OT_select_world_region,
    RBLX_OT_add_world_region,
    RBLX_OT_draw_freehand_world_region,
    RBLX_OT_update_world_region,
    RBLX_OT_update_world_region_local,
    RBLX_OT_delete_world_region,
)
