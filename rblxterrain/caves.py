# SPDX-License-Identifier: MIT
"""Deterministic local cave graphs and cliff-overhang descriptors for voxel writing."""
import math
import random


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
    radius = _clamp(cave_radius_studs, 4.0, 64.0)
    shelf_density = _clamp(overhang_density, 0.0, 1.0)
    shelf_length = _clamp(overhang_length_studs, 8.0, 128.0)
    if min(width, depth) < 256.0:
        cave_count = 0
        shelf_density = 0.0
    rng = _feature_rng(seed, origin_x, origin_z, width, depth)
    caves = []
    chambers = []
    step = min(width, depth) * 0.105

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
        stride = max(2, int(math.sqrt((rows * columns) / max(1.0, 140.0 * shelf_density))))
        x_offset = 0.5 if pixel_centers else 0.0
        x_divisor = columns if pixel_centers else columns - 1
        z_divisor = rows if pixel_centers else rows - 1
        sample_x = width / x_divisor
        sample_z = depth / z_divisor
        for y in range(stride, rows - 1, stride):
            for x in range(stride, columns - 1, stride):
                slope = float(slope_grid[y][x])
                elevation = float(height_grid[y][x])
                if slope < 0.60 or elevation < 0.16:
                    continue
                gx = (float(height_grid[y][x + 1]) - float(height_grid[y][x - 1])) * vertical / max(1e-6, 2.0 * sample_x)
                gz = (float(height_grid[y + 1][x]) - float(height_grid[y - 1][x])) * vertical / max(1e-6, 2.0 * sample_z)
                magnitude = math.sqrt(gx * gx + gz * gz)
                if magnitude < 1e-5:
                    continue
                dx, dz = -gx / magnitude, -gz / magnitude
                world_x = float(origin_x) - width * 0.5 + (x + x_offset) * sample_x
                world_z = float(origin_z) - depth * 0.5 + (y + x_offset) * sample_z
                surface_y = _terrain_world(elevation, vertical, sea_level_y)
                length = shelf_length * _clamp((slope - 0.54) / 0.46, 0.15, 1.0)
                half_width = max(8.0, min(stride * min(sample_x, sample_z) * 0.55, shelf_length * 0.9))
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
        "limits": {"maximum_cave_segments": 96, "maximum_overhangs": 48, "minimum_feature_tile_size_studs": 256},
    }
