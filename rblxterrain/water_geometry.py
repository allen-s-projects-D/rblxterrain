# SPDX-License-Identifier: MIT
"""Pure geometry builders for river, waterfall and overland-water surfaces."""

import math


def _finite(value, label):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("%s must be finite" % label)
    return number


def _point3(point, label):
    if len(point) < 3:
        raise ValueError("%s needs X, Y and elevation values" % label)
    return (
        _finite(point[0], label + " X"),
        _finite(point[1], label + " Y"),
        _finite(point[2], label + " elevation"),
    )


def _quad(triangles, a, b, c, d):
    triangles.append((a, b, c))
    triangles.append((a, c, d))


def build_river_water_volume(
    centerline,
    half_width_studs,
    *,
    water_depth_studs=1.5,
    bottom_clearance_studs=0.05,
):
    """Build a closed water prism following a 3D channel centerline.

    Each centerline point is (world_x, world_y, channel_bed_z) or
    (world_x, world_y, channel_bed_z, water_depth). Blender's horizontal
    plane is XY and the vertical axis is Z. Returns vertices and triangles.
    """
    if centerline is None or len(centerline) < 2:
        raise ValueError("A river water volume needs at least two centerline points")
    half_width = _finite(half_width_studs, "River half-width")
    default_depth = _finite(water_depth_studs, "Water depth")
    clearance = _finite(bottom_clearance_studs, "Water bottom clearance")
    if half_width <= 0.0 or default_depth <= 0.0 or clearance < 0.0:
        raise ValueError("River width and water depth must be positive; clearance cannot be negative")

    points = []
    for index, item in enumerate(centerline):
        x, y, bed = _point3(item, "River centerline point %d" % index)
        depth = (
            _finite(item[3], "River water depth")
            if len(item) > 3 else default_depth
        )
        if depth <= 0.0:
            raise ValueError("River water depth must be positive")
        points.append((x, y, bed, depth))
    if any(
        math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1]) <= 1e-7
        for i in range(len(points) - 1)
    ):
        raise ValueError("River centerline contains duplicate consecutive points")

    vertices = []
    sections = []
    for index, (x, y, bed, depth) in enumerate(points):
        previous = points[max(0, index - 1)]
        following = points[min(len(points) - 1, index + 1)]
        tangent_x = following[0] - previous[0]
        tangent_y = following[1] - previous[1]
        tangent_length = math.hypot(tangent_x, tangent_y)
        if tangent_length <= 1e-9:
            raise ValueError("River centerline has an undefined tangent")
        normal_x, normal_y = -tangent_y / tangent_length, tangent_x / tangent_length
        top = bed + depth
        lower = bed + clearance
        start = len(vertices)
        vertices.extend((
            (x + normal_x * half_width, y + normal_y * half_width, top),
            (x - normal_x * half_width, y - normal_y * half_width, top),
            (x + normal_x * half_width, y + normal_y * half_width, lower),
            (x - normal_x * half_width, y - normal_y * half_width, lower),
        ))
        sections.append((start, top, lower))

    triangles = []
    for index in range(len(sections) - 1):
        a = sections[index][0]
        b = sections[index + 1][0]
        # Top water surface, closed underside and both channel side walls.
        _quad(triangles, a, a + 1, b + 1, b)
        _quad(triangles, a + 2, b + 2, b + 3, a + 3)
        _quad(triangles, a, b, b + 2, a + 2)
        _quad(triangles, a + 1, a + 3, b + 3, b + 1)

    first = sections[0][0]
    last = sections[-1][0]
    _quad(triangles, first, first + 2, first + 3, first + 1)
    _quad(triangles, last, last + 1, last + 3, last + 2)
    return {"vertices": vertices, "triangles": triangles}


def build_waterfall_volume(
    upper_point,
    lower_point,
    half_width_studs,
    *,
    thickness_studs=0.4,
    minimum_drop_studs=0.0,
):
    """Build a closed vertical water curtain between two successive river levels."""
    ux, uy, upper_z = _point3(upper_point, "Waterfall upper point")
    lx, ly, lower_z = _point3(lower_point, "Waterfall lower point")
    half_width = _finite(half_width_studs, "Waterfall half-width")
    thickness = _finite(thickness_studs, "Waterfall thickness")
    minimum_drop = _finite(minimum_drop_studs, "Waterfall minimum drop")
    drop = upper_z - lower_z
    if half_width <= 0.0 or thickness <= 0.0 or minimum_drop < 0.0:
        raise ValueError("Waterfall width/thickness must be positive and minimum drop non-negative")
    if drop <= minimum_drop:
        raise ValueError("Waterfall elevation change does not exceed the configured threshold")
    dx, dy = lx - ux, ly - uy
    length = math.hypot(dx, dy)
    if length <= 1e-8:
        raise ValueError("Waterfall points must have distinct horizontal positions")
    tangent_x, tangent_y = dx / length, dy / length
    normal_x, normal_y = -tangent_y, tangent_x
    center_x, center_y = (ux + lx) * 0.5, (uy + ly) * 0.5
    vertices = []
    for flow_offset in (-thickness * 0.5, thickness * 0.5):
        for elevation in (lower_z, upper_z):
            for side in (-1.0, 1.0):
                vertices.append((
                    center_x + tangent_x * flow_offset + normal_x * half_width * side,
                    center_y + tangent_y * flow_offset + normal_y * half_width * side,
                    elevation,
                ))
    triangles = []
    # Index layout for each thickness face: low-left, low-right, high-left, high-right.
    _quad(triangles, 0, 1, 3, 2)
    _quad(triangles, 4, 6, 7, 5)
    _quad(triangles, 0, 2, 6, 4)
    _quad(triangles, 1, 5, 7, 3)
    _quad(triangles, 0, 4, 5, 1)
    _quad(triangles, 2, 3, 7, 6)
    return {"vertices": vertices, "triangles": triangles, "drop_studs": drop}


def build_surface_water_mesh(
    water_surface_grid,
    water_depth_grid_m,
    origin_x_studs,
    origin_y_studs,
    spacing_x_studs,
    spacing_y_studs,
    *,
    minimum_depth_m=0.002,
):
    """Build a shared-vertex water surface over adjacent cells with standing water.

    Coordinates are Blender world (X, Y, Z). A quad is emitted only when all
    four surrounding samples exceed the minimum water depth, preventing
    isolated wet samples from producing one-pixel spikes.
    """
    rows = len(water_surface_grid)
    columns = len(water_surface_grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in water_surface_grid):
        raise ValueError("Water surface requires a rectangular elevation grid of at least 2 x 2")
    if len(water_depth_grid_m) != rows or any(len(row) != columns for row in water_depth_grid_m):
        raise ValueError("Water depth grid must match the water surface grid")
    origin_x = _finite(origin_x_studs, "Water surface origin X")
    origin_y = _finite(origin_y_studs, "Water surface origin Y")
    spacing_x = _finite(spacing_x_studs, "Water surface sample spacing X")
    spacing_y = _finite(spacing_y_studs, "Water surface sample spacing Y")
    minimum_depth = _finite(minimum_depth_m, "Minimum water depth")
    if min(spacing_x, spacing_y) <= 0.0 or minimum_depth < 0.0:
        raise ValueError("Water surface spacing must be positive and minimum depth non-negative")

    vertices = []
    triangles = []
    index_grid = [[-1] * columns for _ in range(rows)]
    wet = [[
        _finite(water_depth_grid_m[y][x], "Water depth sample") >= minimum_depth
        and float(water_depth_grid_m[y][x]) > 0.0
        for x in range(columns)
    ] for y in range(rows)]
    for y in range(rows):
        for x in range(columns):
            if not wet[y][x]:
                continue
            height = _finite(water_surface_grid[y][x], "Water surface elevation")
            index_grid[y][x] = len(vertices)
            vertices.append((origin_x + x * spacing_x, origin_y + y * spacing_y, height))

    wet_cell_count = 0
    for y in range(rows - 1):
        for x in range(columns - 1):
            if not (wet[y][x] and wet[y][x + 1] and wet[y + 1][x] and wet[y + 1][x + 1]):
                continue
            a = index_grid[y][x]
            b = index_grid[y][x + 1]
            c = index_grid[y + 1][x + 1]
            d = index_grid[y + 1][x]
            triangles.extend(((a, b, c), (a, c, d)))
            wet_cell_count += 1
    return {
        "vertices": vertices,
        "triangles": triangles,
        "wet_sample_count": sum(sum(1 for value in row if value) for row in wet),
        "wet_cell_count": wet_cell_count,
    }
