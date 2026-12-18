# SPDX-License-Identifier: MIT
"""Editable talus-fan geometry and coarse-to-fine sediment sorting."""

import math


def _validate_field(field, rows, columns, label):
    if len(field) != rows or any(len(row) != columns for row in field):
        raise ValueError("%s must match the terrain dimensions" % label)
    if any(not math.isfinite(float(value)) for row in field for value in row):
        raise ValueError("%s contains non-finite values" % label)


def _sample_height(grid, x, y):
    rows, columns = len(grid), len(grid[0])
    x = max(0.0, min(columns - 1.0, float(x)))
    y = max(0.0, min(rows - 1.0, float(y)))
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    x1, y1 = min(columns - 1, x0 + 1), min(rows - 1, y0 + 1)
    tx, ty = x - x0, y - y0
    a = float(grid[y0][x0]) * (1.0 - tx) + float(grid[y0][x1]) * tx
    b = float(grid[y1][x0]) * (1.0 - tx) + float(grid[y1][x1]) * tx
    return a * (1.0 - ty) + b * ty


def build_scree_fan_features(
    height_grid,
    slope_degrees_grid,
    aspect_degrees_grid,
    *,
    width_studs,
    depth_studs,
    sea_level_y=0.0,
    minimum_source_slope_degrees=42.0,
    maximum_fans=96,
    fan_length_studs=256.0,
    fan_width_studs=192.0,
    deposit_depth_studs=3.0,
    coarse_grain_mm=128.0,
    fine_grain_mm=0.25,
    minimum_separation_studs=None,
):
    """Create deterministic, independently editable debris-fan mesh data.

    Fan apices are sampled from local steep-slope maxima. Each fan widens
    downslope and carries per-vertex grain-size and deposit-thickness fields:
    large clasts are concentrated near the apex, with progressively finer
    sediment toward the toe and lateral margins.
    """
    rows = len(height_grid)
    columns = len(height_grid[0]) if rows else 0
    if rows < 5 or columns < 5 or any(len(row) != columns for row in height_grid):
        raise ValueError("Scree fans require a rectangular terrain grid of at least 5 x 5")
    _validate_field(slope_degrees_grid, rows, columns, "Slope")
    _validate_field(aspect_degrees_grid, rows, columns, "Aspect")
    _validate_field(height_grid, rows, columns, "Elevation")
    width, depth, sea_level = float(width_studs), float(depth_studs), float(sea_level_y)
    minimum_slope = float(minimum_source_slope_degrees)
    length, fan_width, deposit_depth = (
        float(fan_length_studs), float(fan_width_studs), float(deposit_depth_studs)
    )
    coarse, fine = float(coarse_grain_mm), float(fine_grain_mm)
    count = int(maximum_fans)
    if not all(math.isfinite(value) for value in (
        width, depth, sea_level, minimum_slope, length, fan_width,
        deposit_depth, coarse, fine,
    )):
        raise ValueError("Scree fan settings must be finite")
    if min(width, depth, length, fan_width, deposit_depth, coarse, fine) <= 0.0:
        raise ValueError("Scree fan dimensions and grain sizes must be positive")
    if not 0.0 < minimum_slope < 89.0 or not 0.0 < fine < coarse:
        raise ValueError("Scree source slope and grain-size range are invalid")
    if not 1 <= count <= 512:
        raise ValueError("Maximum scree fan count must be from 1 to 512")
    sx = width / float(columns - 1)
    sy = depth / float(rows - 1)
    separation = (
        max(sx, sy) * 3.0
        if minimum_separation_studs is None
        else float(minimum_separation_studs)
    )
    if not math.isfinite(separation) or separation < 0.0:
        raise ValueError("Scree fan separation must be finite and non-negative")
    local_radius = max(1, min(4, int(round(fan_width / max(sx, sy) * 0.25))))
    candidates = []
    for y in range(2, rows - 2):
        for x in range(2, columns - 2):
            slope = float(slope_degrees_grid[y][x])
            if slope < minimum_slope:
                continue
            if (
                y - local_radius < 0 or y + local_radius >= rows
                or x - local_radius < 0 or x + local_radius >= columns
            ):
                continue
            is_peak = True
            for dy in range(-local_radius, local_radius + 1):
                if not is_peak:
                    break
                for dx in range(-local_radius, local_radius + 1):
                    if dx == 0 and dy == 0:
                        continue
                    other = float(slope_degrees_grid[y + dy][x + dx])
                    if other > slope or (other == slope and (dy < 0 or (dy == 0 and dx < 0))):
                        is_peak = False
                        break
            if is_peak:
                candidates.append((slope, y, x))
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

    selected = []
    min_sep_sq = separation * separation
    for slope, y, x in candidates:
        px, py = x * sx, y * sy
        if any(
            (px - item[0] * sx) ** 2 + (py - item[1] * sy) ** 2 < min_sep_sq
            for item in selected
        ):
            continue
        selected.append((y, x, slope))
        if len(selected) >= count:
            break

    features = []
    ring_count = 6
    side_count = 13
    for index, (source_y, source_x, source_slope) in enumerate(selected):
        angle = math.radians(float(aspect_degrees_grid[source_y][source_x]) % 360.0)
        direction_x, direction_y = math.sin(angle), math.cos(angle)
        perpendicular_x, perpendicular_y = -direction_y, direction_x
        vertices, grains, thicknesses, faces, radii = [], [], [], [], []
        apex_height = _sample_height(height_grid, source_x, source_y)
        vertices.append((
            (source_x / (columns - 1) - 0.5) * width,
            (source_y / (rows - 1) - 0.5) * depth,
            sea_level + apex_height + deposit_depth + 0.025,
        ))
        grains.append(coarse)
        thicknesses.append(deposit_depth)
        radii.append(0.0)
        for ring in range(1, ring_count + 1):
            radial = ring / float(ring_count)
            center_x = source_x + direction_x * (length / sx) * radial
            center_y = source_y + direction_y * (length / sy) * radial
            for side in range(side_count):
                lateral = side / float(side_count - 1) * 2.0 - 1.0
                lateral_distance_studs = fan_width * 0.5 * radial * lateral
                sample_x = center_x + perpendicular_x * lateral_distance_studs / sx
                sample_y = center_y + perpendicular_y * lateral_distance_studs / sy
                height = _sample_height(height_grid, sample_x, sample_y)
                edge_fade = max(0.0, 1.0 - abs(lateral) ** 1.5)
                proximal_fade = max(0.0, 1.0 - radial) ** 1.35
                thickness = deposit_depth * proximal_fade * edge_fade
                vertices.append((
                    (sample_x / (columns - 1) - 0.5) * width,
                    (sample_y / (rows - 1) - 0.5) * depth,
                    sea_level + height + thickness + 0.025,
                ))
                # Logarithmic sorting better represents the broad clast-size range.
                grain = coarse * ((fine / coarse) ** (radial ** 1.15))
                grains.append(grain)
                thicknesses.append(thickness)
                radii.append(radial)
        for side in range(side_count - 1):
            faces.append((0, 1 + side, 1 + side + 1))
        for ring in range(ring_count - 1):
            row_start = 1 + ring * side_count
            next_start = row_start + side_count
            for side in range(side_count - 1):
                a = row_start + side
                b = a + 1
                c = next_start + side + 1
                d = next_start + side
                faces.append((d, c, b, a))
        features.append({
            "index": index + 1,
            "source_sample": (source_x, source_y),
            "source_slope_degrees": source_slope,
            "downhill_aspect_degrees": float(aspect_degrees_grid[source_y][source_x]) % 360.0,
            "vertices": vertices,
            "faces": faces,
            "grain_size_mm": grains,
            "deposit_thickness_studs": thicknesses,
            "fan_distance_ratio": radii,
            "grain_sorting": "coarse apex to fine toe",
        })
    return features
