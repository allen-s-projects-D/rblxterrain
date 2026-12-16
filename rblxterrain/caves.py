# SPDX-License-Identifier: MIT
"""Deterministic local cave graphs and cliff-overhang descriptors for voxel writing."""
import math
import random


MAX_VOXEL_CAVE_SEGMENTS = 96
MAX_VOXEL_CAVE_CHAMBERS = 64
MAX_VOXEL_OVERHANGS = 48


def validate_voxel_geology_limits(geology, tile_name="tile"):
    """Keep native voxel geology within the Studio companion's declared caps."""
    if not isinstance(geology, dict):
        raise ValueError("%s geology data must be a mapping" % tile_name)
    for key, maximum in (
        ("cave_segments", MAX_VOXEL_CAVE_SEGMENTS),
        ("cave_chambers", MAX_VOXEL_CAVE_CHAMBERS),
        ("overhangs", MAX_VOXEL_OVERHANGS),
    ):
        items = geology.get(key)
        if not isinstance(items, list):
            raise ValueError("%s geology field %s must be a list" % (tile_name, key))
        if len(items) > maximum:
            raise ValueError(
                "%s contains %d %s; the Studio voxel importer limit is %d. "
                "Reduce generated/manual features or export fewer cave networks."
                % (tile_name, len(items), key.replace("_", " "), maximum)
            )
    return geology


def _clamp(value, lower, upper):
    return max(lower, min(upper, float(value)))


def _sample(grid, u, v):
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    fx = _clamp(u, 0.0, 1.0) * (columns - 1)
    fy = _clamp(v, 0.0, 1.0) * (rows - 1)
    x0, y0 = int(math.floor(fx)), int(math.floor(fy))
    x1, y1 = min(columns - 1, x0 + 1), min(rows - 1, y0 + 1)
    tx, ty = fx - x0, fy - y0
    top = float(grid[y0][x0]) * (1.0 - tx) + float(grid[y0][x1]) * tx
    bottom = float(grid[y1][x0]) * (1.0 - tx) + float(grid[y1][x1]) * tx
    return top * (1.0 - ty) + bottom * ty


def _sample_slope(grid, u, v):
    return _sample(grid, u, v)


def _terrain_world(grid_value, height_scale, sea_level):
    return float(sea_level) + float(grid_value) * float(height_scale)


def _feature_rng(seed, origin_x, origin_z, width, depth):
    key_x = int(round((float(origin_x) - float(width) * 0.5) * 17.0))
    key_z = int(round((float(origin_z) - float(depth) * 0.5) * 31.0))
    mixed = (int(seed) * 1000003 + key_x * 374761393 + key_z * 668265263) & 0xFFFFFFFFFFFFFFFF
    return random.Random(mixed)


def build_geology_features(
    height_grid,
    slope_grid,
    width_studs,
    depth_studs,
    origin_x,
    origin_z,
    height_scale_studs,
    sea_level_y=0.0,
    seed=42,
    cave_count=2,
    cave_radius_studs=12.0,
    overhang_density=0.22,
    overhang_length_studs=48.0,
    pixel_centers=True,
):
    """Build bounded local cave networks and ledge descriptors in world studs.

    Cave paths are connected segment graphs with occasional enlarged chambers.
    Overhangs are oriented shelves placed at steep, elevated faces. The result is
    consumed by the Studio companion's 4-stud voxel writer; a heightmap alone
    cannot encode either feature.
    """
    rows = len(height_grid)
    columns = len(height_grid[0]) if rows else 0
    if rows < 2 or columns < 2 or len(slope_grid) != rows:
        raise ValueError("Geology generation requires matching grids of at least 2x2")
    if any(len(row) != columns for row in height_grid) or any(len(row) != columns for row in slope_grid):
        raise ValueError("Geology height and slope grids must be rectangular and equal-sized")
    width = float(width_studs)
    depth = float(depth_studs)
    vertical = float(height_scale_studs)
    if min(width, depth, vertical) <= 0 or not all(math.isfinite(v) for v in (width, depth, vertical, float(sea_level_y))):
        raise ValueError("Geology dimensions and elevation settings must be finite and positive")
    cave_count = max(0, min(8, int(cave_count)))
    minimum_axis = min(width, depth)
    radius = min(_clamp(cave_radius_studs, 4.0, 64.0), max(4.0, minimum_axis * 0.12))
    shelf_density = _clamp(overhang_density, 0.0, 1.0)
    shelf_length = min(_clamp(overhang_length_studs, 8.0, 128.0), max(8.0, minimum_axis * 0.40))
    rng = _feature_rng(seed, origin_x, origin_z, width, depth)
    caves = []
    chambers = []
    step = max(4.0, minimum_axis * 0.105)

    for cave_index in range(cave_count):
        start = None
        for _ in range(64):
            u = rng.uniform(0.18, 0.82)
            v = rng.uniform(0.18, 0.82)
            elevation = _sample(height_grid, u, v)
            if elevation > 0.18:
                start = (u, v, elevation)
                break
        if start is None:
            continue
        heading = rng.uniform(0.0, math.tau)
        path_length = rng.randint(4, 6)
        path = []
        path_uv = []
        path_headings = []
        path_covers = []
        u, v, _ = start
        for node_index in range(path_length):
            if node_index:
                heading += rng.uniform(-0.38, 0.38)
                u = _clamp(u + math.cos(heading) * step / width, 0.10, 0.90)
                v = _clamp(v + math.sin(heading) * step / depth, 0.10, 0.90)
            surface = _sample(height_grid, u, v)
            slope = _sample_slope(slope_grid, u, v)
            surface_y = _terrain_world(surface, vertical, sea_level_y)
            if surface_y - sea_level_y < max(32.0, radius * 3.0):
                continue
            cover = _clamp(vertical * (0.08 + 0.08 * slope), radius * 2.2, min(vertical * 0.22, 180.0))
            cover = min(cover, max(radius * 1.5, (surface_y - sea_level_y) * 0.48))
            x_offset = 0.5 if pixel_centers else 0.0
            x_divisor = columns if pixel_centers else columns - 1
            z_divisor = rows if pixel_centers else rows - 1
            world_x = float(origin_x) - width * 0.5 + (u * (columns - 1) + x_offset) * width / x_divisor
            world_z = float(origin_z) - depth * 0.5 + (v * (rows - 1) + x_offset) * depth / z_divisor
            point = [world_x, surface_y - cover, world_z]
            path.append(point)
            path_uv.append((u, v))
            path_headings.append(heading)
            path_covers.append(cover)
            if node_index in (2, 4):
                chambers.append({"center": point, "radius": min(radius * rng.uniform(1.35, 1.85), cover * 0.68)})
        for index in range(1, len(path)):
            caves.append({
                "start": path[index - 1],
                "end": path[index],
                "radius": radius * rng.uniform(0.82, 1.18),
                "network": cave_index,
            })
        if len(path) >= 3:
            branch_index = len(path) // 2
            branch_start = path[branch_index]
            branch_start_cover = path_covers[branch_index]
            branch_heading = path_headings[branch_index] + rng.choice((-1.0, 1.0)) * rng.uniform(0.7, 1.2)
            branch_u, branch_v = path_uv[branch_index]
            branch_previous = branch_start
            for _ in range(2):
                branch_heading += rng.uniform(-0.25, 0.25)
                branch_u = _clamp(branch_u + math.cos(branch_heading) * step * 0.75 / width, 0.10, 0.90)
                branch_v = _clamp(branch_v + math.sin(branch_heading) * step * 0.75 / depth, 0.10, 0.90)
                surface = _sample(height_grid, branch_u, branch_v)
                surface_y = _terrain_world(surface, vertical, sea_level_y)
                if surface_y - sea_level_y < max(32.0, radius * 3.0):
                    continue
                cover = min(max(radius * 2.5, vertical * 0.10), max(radius * 1.5, (surface_y - sea_level_y) * 0.45))
                x_offset = 0.5 if pixel_centers else 0.0
                world_x = float(origin_x) - width * 0.5 + (branch_u * (columns - 1) + x_offset) * width / (columns if pixel_centers else columns - 1)
                world_z = float(origin_z) - depth * 0.5 + (branch_v * (rows - 1) + x_offset) * depth / (rows if pixel_centers else rows - 1)
                branch_point = [world_x, surface_y - cover, world_z]
                caves.append({
                    "start": branch_previous,
                    "end": branch_point,
                    "radius": radius * 0.78,
                    "network": cave_index,
                })
                branch_previous = branch_point
            chambers.append({"center": branch_start, "radius": min(radius * 1.25, branch_start_cover * 0.68)})

    overhangs = []
    if shelf_density > 0 and shelf_length > 0:
        stride = max(1, int(math.sqrt((rows * columns) / max(1.0, 140.0 * shelf_density))))
        x_offset = 0.5 if pixel_centers else 0.0
        x_divisor = columns if pixel_centers else columns - 1
        z_divisor = rows if pixel_centers else rows - 1
        sample_x = width / x_divisor
        sample_z = depth / z_divisor
        for y in range(0, rows, stride):
            for x in range(0, columns, stride):
                slope = float(slope_grid[y][x])
                elevation = float(height_grid[y][x])
                if slope < 0.60 or elevation < 0.16:
                    continue
                left, right = max(0, x - 1), min(columns - 1, x + 1)
                down, up = max(0, y - 1), min(rows - 1, y + 1)
                gx = (float(height_grid[y][right]) - float(height_grid[y][left])) * vertical / (max(1, right - left) * sample_x)
                gz = (float(height_grid[up][x]) - float(height_grid[down][x])) * vertical / (max(1, up - down) * sample_z)
                magnitude = math.sqrt(gx * gx + gz * gz)
                if magnitude < 1e-5:
                    continue
                dx, dz = -gx / magnitude, -gz / magnitude
                world_x = float(origin_x) - width * 0.5 + (x + x_offset) * sample_x
                world_z = float(origin_z) - depth * 0.5 + (y + x_offset) * sample_z
                surface_y = _terrain_world(elevation, vertical, sea_level_y)
                length = min(shelf_length, max(8.0, minimum_axis * 0.40)) * _clamp((slope - 0.54) / 0.46, 0.15, 1.0)
                half_width = max(4.0, min(stride * min(sample_x, sample_z) * 0.55, shelf_length * 0.9, minimum_axis * 0.40))
                thickness = _clamp(6.0 + slope * 12.0, 8.0, 20.0)
                overhangs.append({
                    "origin": [world_x, surface_y - 2.0, world_z],
                    "direction": [dx, dz],
                    "length": length,
                    "half_width": half_width,
                    "thickness": thickness,
                })
                if len(overhangs) >= 48:
                    break
            if len(overhangs) >= 48:
                break

    return {
        "format_version": 1,
        "seed": int(seed),
        "cave_segments": caves[:96],
        "cave_chambers": chambers[:64],
        "overhangs": overhangs,
        "boundary_connections": [],
        "limits": {"maximum_cave_segments": 96, "maximum_overhangs": 48, "minimum_feature_tile_size_studs": 0},
    }


def _sample_world_grid(grid, world_x, world_z, first_center_x, first_center_z, spacing=4.0):
    """Bilinearly sample a pixel-centered grid at an absolute world coordinate."""
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    fx = _clamp((float(world_x) - float(first_center_x)) / float(spacing), 0.0, columns - 1.0)
    fy = _clamp((float(world_z) - float(first_center_z)) / float(spacing), 0.0, rows - 1.0)
    x0, y0 = int(math.floor(fx)), int(math.floor(fy))
    x1, y1 = min(columns - 1, x0 + 1), min(rows - 1, y0 + 1)
    tx, ty = fx - x0, fy - y0
    top = float(grid[y0][x0]) * (1.0 - tx) + float(grid[y0][x1]) * tx
    bottom = float(grid[y1][x0]) * (1.0 - tx) + float(grid[y1][x1]) * tx
    return top * (1.0 - ty) + bottom * ty


def _slope_at_world_grid(grid, world_x, world_z, first_center_x, first_center_z,
                         height_scale, spacing=4.0):
    """Calculate a shared-edge slope using the same halo samples on both tiles."""
    half_step = float(spacing) * 0.5
    left = _sample_world_grid(grid, world_x - half_step, world_z, first_center_x, first_center_z, spacing)
    right = _sample_world_grid(grid, world_x + half_step, world_z, first_center_x, first_center_z, spacing)
    down = _sample_world_grid(grid, world_x, world_z - half_step, first_center_x, first_center_z, spacing)
    up = _sample_world_grid(grid, world_x, world_z + half_step, first_center_x, first_center_z, spacing)
    dx = (right - left) * float(height_scale) / (2.0 * half_step)
    dz = (up - down) * float(height_scale) / (2.0 * half_step)
    return math.atan(math.sqrt(dx * dx + dz * dz)) / (math.pi * 0.5)


def add_tile_boundary_cave_connections(
    geology, halo_height_grid, tile_x0, tile_z0, tile_width, tile_depth,
    height_scale_studs, sea_level_y=0.0, seed=42, cave_radius_studs=12.0,
    grid_first_center_x=None, grid_first_center_z=None,
    connect_west=False, connect_east=False, connect_south=False, connect_north=False,
    sample_spacing=4.0,
):
    """Add deterministic paired cave portals at shared exported tile edges."""
    rows = len(halo_height_grid)
    columns = len(halo_height_grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in halo_height_grid):
        raise ValueError("Boundary cave connection grid must be rectangular and at least 2x2")
    width, depth = float(tile_width), float(tile_depth)
    spacing, vertical = float(sample_spacing), float(height_scale_studs)
    first_x = float(grid_first_center_x if grid_first_center_x is not None else tile_x0 + spacing * 0.5)
    first_z = float(grid_first_center_z if grid_first_center_z is not None else tile_z0 + spacing * 0.5)
    minimum_axis = min(width, depth)
    radius = min(_clamp(cave_radius_studs, 4.0, 64.0), max(4.0, minimum_axis * 0.12))
    segments = geology.setdefault("cave_segments", [])
    chambers = geology.setdefault("cave_chambers", [])
    connections = geology.setdefault("boundary_connections", [])

    def positions(start, length):
        count = 2 if float(length) >= 512.0 else 1
        return [float(start) + float(length) * (index + 1) / (count + 1) for index in range(count)]

    def add_portal(edge, bx, bz, ix, iz):
        surface = _sample_world_grid(halo_height_grid, bx, bz, first_x, first_z, spacing)
        slope = _slope_at_world_grid(halo_height_grid, bx, bz, first_x, first_z, vertical, spacing)
        surface_y = _terrain_world(surface, vertical, sea_level_y)
        if surface_y - float(sea_level_y) < max(24.0, radius * 3.0):
            return
        cover = _clamp(vertical * (0.08 + 0.08 * slope), radius * 2.2,
                       max(radius * 2.2, min(vertical * 0.22, 180.0)))
        cover = min(cover, max(radius * 1.5, (surface_y - float(sea_level_y)) * 0.48))
        inside_surface = _sample_world_grid(halo_height_grid, ix, iz, first_x, first_z, spacing)
        inside_slope = _slope_at_world_grid(halo_height_grid, ix, iz, first_x, first_z, vertical, spacing)
        inside_y_surface = _terrain_world(inside_surface, vertical, sea_level_y)
        inside_cover = _clamp(vertical * (0.08 + 0.08 * inside_slope), radius * 2.2,
                              max(radius * 2.2, min(vertical * 0.22, 180.0)))
        inside_cover = min(inside_cover, max(radius * 1.5, (inside_y_surface - float(sea_level_y)) * 0.48))
        portal = [float(bx), float(surface_y - cover), float(bz)]
        interior = [float(ix), float(inside_y_surface - inside_cover), float(iz)]
        edge_rng = _feature_rng(seed, bx, bz, 1.0, 1.0)
        network_id = 1000000000 + edge_rng.randint(0, 900000000)
        segments.append({"start": portal, "end": interior, "radius": radius, "network": network_id})
        chambers.append({"center": portal, "radius": radius * 1.25})
        connections.append({"edge": edge, "portal": portal, "network": network_id, "neighbor": True})

    if connect_west:
        inward = min(max(radius * 2.0, 8.0), max(4.0, width * 0.40))
        for z in positions(tile_z0, depth):
            add_portal("WEST", tile_x0, z, tile_x0 + inward, z)
    if connect_east:
        inward = min(max(radius * 2.0, 8.0), max(4.0, width * 0.40))
        for z in positions(tile_z0, depth):
            add_portal("EAST", tile_x0 + width, z, tile_x0 + width - inward, z)
    if connect_south:
        inward = min(max(radius * 2.0, 8.0), max(4.0, depth * 0.40))
        for x in positions(tile_x0, width):
            add_portal("SOUTH", x, tile_z0, x, tile_z0 + inward)
    if connect_north:
        inward = min(max(radius * 2.0, 8.0), max(4.0, depth * 0.40))
        for x in positions(tile_x0, width):
            add_portal("NORTH", x, tile_z0 + depth, x, tile_z0 + depth - inward)

    if len(segments) > 96:
        segments[:] = segments[:96]
    if len(chambers) > 64:
        chambers[:] = chambers[:64]
    return geology


def clip_manual_cave_features(cave_segments, cave_chambers,
                              minimum_x, maximum_x, minimum_z, maximum_z):
    """Clip authored cave paths to a tile/chunk footprint, retaining radius overlap.

    Coordinates use Roblox XYZ (X horizontal, Y elevation, Z horizontal).
    Segment centerlines are clipped to footprint bounds expanded by tube radius.
    """
    bounds = tuple(float(value) for value in (
        minimum_x, maximum_x, minimum_z, maximum_z
    ))
    if not all(math.isfinite(value) for value in bounds):
        raise ValueError("Manual cave bounds must be finite")
    min_x, max_x, min_z, max_z = bounds
    if min_x >= max_x or min_z >= max_z:
        raise ValueError("Manual cave bounds must have positive horizontal area")
    clipped_segments, clipped_chambers = [], []
    for index, segment in enumerate(cave_segments or []):
        if not isinstance(segment, dict):
            raise ValueError("Manual cave segment %d must be a mapping" % index)
        start = tuple(float(value) for value in segment.get("start", ()))
        end = tuple(float(value) for value in segment.get("end", ()))
        radius = float(segment.get("radius", 0.0))
        if len(start) != 3 or len(end) != 3 or not all(
            math.isfinite(value) for value in start + end + (radius,)
        ) or radius <= 0.0:
            raise ValueError("Manual cave segment %d has invalid endpoints or radius" % index)
        t0, t1 = 0.0, 1.0
        accepted = True
        for origin, delta, lower, upper in (
            (start[0], end[0] - start[0], min_x - radius, max_x + radius),
            (start[2], end[2] - start[2], min_z - radius, max_z + radius),
        ):
            if abs(delta) <= 1e-12:
                if origin < lower or origin > upper:
                    accepted = False
                    break
            else:
                a = (lower - origin) / delta
                b = (upper - origin) / delta
                if a > b:
                    a, b = b, a
                t0, t1 = max(t0, a), min(t1, b)
                if t0 > t1:
                    accepted = False
                    break
        if not accepted:
            continue
        def interpolate(t):
            return [
                start[axis] + (end[axis] - start[axis]) * t
                for axis in range(3)
            ]
        clipped_segments.append({
            "start": interpolate(t0),
            "end": interpolate(t1),
            "radius": radius,
            "network": str(segment.get("network", "manual")),
            "authored": True,
        })
    for index, chamber in enumerate(cave_chambers or []):
        if not isinstance(chamber, dict):
            raise ValueError("Manual cave chamber %d must be a mapping" % index)
        center = tuple(float(value) for value in chamber.get("center", ()))
        radius = float(chamber.get("radius", 0.0))
        if len(center) != 3 or not all(
            math.isfinite(value) for value in center + (radius,)
        ) or radius <= 0.0:
            raise ValueError("Manual cave chamber %d has an invalid center or radius" % index)
        nearest_x = min(max(center[0], min_x), max_x)
        nearest_z = min(max(center[2], min_z), max_z)
        if (center[0] - nearest_x) ** 2 + (center[2] - nearest_z) ** 2 <= radius ** 2:
            clipped_chambers.append({
                "center": list(center),
                "radius": radius,
                "authored": True,
            })
    return clipped_segments, clipped_chambers
