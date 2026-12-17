# SPDX-License-Identifier: MIT
"""Blender-independent analysis helpers for terrain visualization and reporting."""
import math


BIOME_COLORS = {
    1: (0.46, 0.68, 0.29), 2: (0.12, 0.42, 0.22),
    3: (0.18, 0.48, 0.43), 4: (0.83, 0.62, 0.28),
    5: (0.06, 0.34, 0.18), 6: (0.66, 0.73, 0.77),
    7: (0.78, 0.84, 0.86), 8: (0.52, 0.22, 0.16),
    9: (0.84, 0.77, 0.58),
}
HEAT_STOPS = (
    (0.06, 0.12, 0.48), (0.04, 0.55, 0.78),
    (0.12, 0.72, 0.50), (0.93, 0.82, 0.20),
    (0.78, 0.12, 0.08),
)


def _finite_values(values):
    result = [float(value) for value in values]
    result = [value for value in result if math.isfinite(value)]
    if not result:
        raise ValueError("Analysis requires at least one finite sample")
    return result


def heat_color(value, minimum, maximum, logarithmic=False):
    """Map one scalar to an sRGB heatmap color."""
    low, high, sample = float(minimum), float(maximum), float(value)
    if not all(math.isfinite(item) for item in (low, high, sample)):
        raise ValueError("Heatmap values must be finite")
    if logarithmic:
        low, high, sample = (
            math.log1p(max(0.0, item)) for item in (low, high, sample)
        )
    t = 0.5 if high <= low else max(0.0, min(1.0, (sample - low) / (high - low)))
    scaled = t * (len(HEAT_STOPS) - 1)
    index = min(len(HEAT_STOPS) - 2, int(math.floor(scaled)))
    fraction = scaled - index
    first, second = HEAT_STOPS[index], HEAT_STOPS[index + 1]
    return tuple(first[i] * (1.0 - fraction) + second[i] * fraction for i in range(3))


def colorize_values(values, logarithmic=False):
    """Return sRGB RGBA colors normalized over finite input samples."""
    samples = [float(value) for value in values]
    finite = _finite_values(samples)
    minimum, maximum = min(finite), max(finite)
    return [
        (*heat_color(value, minimum, maximum, logarithmic=logarithmic), 1.0)
        if math.isfinite(value) else (0.35, 0.0, 0.35, 1.0)
        for value in samples
    ]


def biome_color(biome_id):
    """Return the stable sRGB color assigned to a known biome ID."""
    return BIOME_COLORS.get(int(biome_id), (0.8, 0.0, 0.8))


def bilinear_sample(grid, x, y):
    """Sample a row-major rectangular field at fractional grid indices."""
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in grid):
        raise ValueError("Bilinear sampling requires a rectangular grid of at least 2x2")
    fx = max(0.0, min(float(columns - 1), float(x)))
    fy = max(0.0, min(float(rows - 1), float(y)))
    x0, y0 = int(math.floor(fx)), int(math.floor(fy))
    x1, y1 = min(columns - 1, x0 + 1), min(rows - 1, y0 + 1)
    tx, ty = fx - x0, fy - y0
    top = float(grid[y0][x0]) * (1.0 - tx) + float(grid[y0][x1]) * tx
    bottom = float(grid[y1][x0]) * (1.0 - tx) + float(grid[y1][x1]) * tx
    return top * (1.0 - ty) + bottom * ty


def marching_squares_segments(height_grid, interval, max_segments=100000,
                              max_cells=500000, max_levels=256):
    """Extract deterministic contour segments from a row-major elevation grid.

    Coordinates are fractional sample units. Large fields use a bounded grid
    stride and dense contour sets are deterministically thinned.
    """
    rows = len(height_grid)
    columns = len(height_grid[0]) if rows else 0
    step = float(interval)
    if rows < 2 or columns < 2 or any(len(row) != columns for row in height_grid):
        raise ValueError("Contours require a rectangular heightfield of at least 2x2")
    if not math.isfinite(step) or step <= 0.0:
        raise ValueError("Contour interval must be a positive finite number")
    if min(int(max_segments), int(max_cells), int(max_levels)) < 1:
        raise ValueError("Contour limits must be positive")
    finite = _finite_values(value for row in height_grid for value in row)
    minimum, maximum = min(finite), max(finite)
    if maximum <= minimum:
        return []
    first_level = int(math.floor(minimum / step)) + 1
    last_level = int(math.floor(maximum / step))
    if last_level < first_level:
        return []
    level_stride = max(1, int(math.ceil((last_level - first_level + 1) / float(max_levels))))
    cell_stride = max(1, int(math.ceil(math.sqrt(
        ((rows - 1) * (columns - 1)) / float(max_cells)
    ))))
    segments, examined, keep_stride = [], 0, 1

    for y in range(0, rows - 1, cell_stride):
        y1 = min(rows - 1, y + cell_stride)
        for x in range(0, columns - 1, cell_stride):
            x1 = min(columns - 1, x + cell_stride)
            corners = (
                (float(height_grid[y][x]), (float(x), float(y))),
                (float(height_grid[y][x1]), (float(x1), float(y))),
                (float(height_grid[y1][x1]), (float(x1), float(y1))),
                (float(height_grid[y1][x]), (float(x), float(y1))),
            )
            cell_min = min(item[0] for item in corners)
            cell_max = max(item[0] for item in corners)
            if cell_min == cell_max:
                continue
            lo = max(first_level, int(math.floor(cell_min / step)) + 1)
            hi = min(last_level, int(math.floor(cell_max / step)))
            for level_index in range(lo, hi + 1):
                if (level_index - first_level) % level_stride:
                    continue
                level = level_index * step
                crossings = []
                for edge_index in range(4):
                    value_a, point_a = corners[edge_index]
                    value_b, point_b = corners[(edge_index + 1) % 4]
                    if not ((value_a < level <= value_b) or (value_b < level <= value_a)):
                        continue
                    denominator = value_b - value_a
                    if abs(denominator) <= 1e-15:
                        continue
                    factor = max(0.0, min(1.0, (level - value_a) / denominator))
                    point = (
                        point_a[0] + (point_b[0] - point_a[0]) * factor,
                        point_a[1] + (point_b[1] - point_a[1]) * factor,
                    )
                    if not any(
                        math.hypot(point[0] - existing[1][0], point[1] - existing[1][1]) <= 1e-9
                        for existing in crossings
                    ):
                        crossings.append((edge_index, point))
                if len(crossings) < 2:
                    continue
                if len(crossings) == 2:
                    pairs = ((crossings[0][1], crossings[1][1]),)
                elif len(crossings) == 3:
                    # A contour passing exactly through one grid corner has
                    # two independent branches meeting at that shared vertex.
                    shared = next((
                        item for item in crossings
                        if abs(item[1][0] - round(item[1][0])) <= 1e-9
                        and abs(item[1][1] - round(item[1][1])) <= 1e-9
                    ), None)
                    if shared is None:
                        pairs = ((crossings[0][1], crossings[1][1]),)
                    else:
                        branches = [item for item in crossings if item is not shared]
                        pairs = (
                            (branches[0][1], shared[1]),
                            (branches[1][1], shared[1]),
                        )
                else:
                    # Saddle cells have four crossings. A stable edge pairing
                    # avoids random flips between adjacent evaluations.
                    pairs = (
                        (crossings[0][1], crossings[1][1]),
                        (crossings[2][1], crossings[3][1]),
                    )
                for start, end in pairs:
                    examined += 1
                    if examined % keep_stride == 0:
                        segments.append((float(level), start, end))
                    if len(segments) > int(max_segments):
                        keep_stride *= 2
                        segments = segments[::2]
    return segments


def resample_polyline(points, spacing):
    """Uniformly sample a 3D polyline, retaining both endpoints."""
    values = [tuple(float(component) for component in point[:3]) for point in points]
    if len(values) < 2:
        raise ValueError("A cross-section path needs at least two 3D points")
    if any(len(point) != 3 for point in values):
        raise ValueError("Cross-section points must be 3D coordinates")
    step = float(spacing)
    if not math.isfinite(step) or step <= 0.0:
        raise ValueError("Cross-section spacing must be positive and finite")
    if any(not math.isfinite(v) for point in values for v in point):
        raise ValueError("Cross-section path contains non-finite coordinates")
    stations = [(0.0, values[0])]
    cumulative = 0.0
    previous = values[0]
    for point in values[1:]:
        length = math.dist(previous, point)
        if length > 1e-12:
            cumulative += length
            stations.append((cumulative, point))
        previous = point
    if cumulative <= 1e-12:
        raise ValueError("Cross-section path has zero length")
    result = [values[0]]
    segment_index = 1
    for sample_index in range(1, int(math.floor(cumulative / step)) + 1):
        target = sample_index * step
        while segment_index < len(stations) - 1 and stations[segment_index][0] < target:
            segment_index += 1
        start_distance, start_point = stations[segment_index - 1]
        end_distance, end_point = stations[segment_index]
        factor = max(0.0, min(1.0, (target - start_distance) /
                              max(1e-12, end_distance - start_distance)))
        result.append(tuple(
            start_point[axis] + (end_point[axis] - start_point[axis]) * factor
            for axis in range(3)
        ))
    if math.dist(result[-1], values[-1]) > 1e-8:
        result.append(values[-1])
    return result


def estimate_terrain_statistics(elevations, normalized_slopes, width_studs,
                                depth_studs, tile_size_studs=8192,
                                voxel_size_studs=4, mesh_resolution_x=None,
                                mesh_resolution_z=None):
    """Summarize a mesh and estimate uncompressed Terrain raster payload.

    Estimate includes two height PNGs, one colormap PNG, raw16 height,
    raw24 colormap and raw8 biome data (12 bytes per sample), plus a small
    per-tile allowance. PNG compression and optional sidecars are not predicted.
    """
    heights = _finite_values(elevations)
    slopes = _finite_values(normalized_slopes)
    width, depth, tile_size = map(float, (width_studs, depth_studs, tile_size_studs))
    voxel_size = int(voxel_size_studs)
    if not all(math.isfinite(v) and v > 0.0 for v in (width, depth, tile_size)):
        raise ValueError("Terrain dimensions and tile size must be positive and finite")
    if voxel_size < 1:
        raise ValueError("Terrain voxel size must be positive")
    if any(value < 0.0 or value > 1.0 for value in slopes):
        raise ValueError("Normalized slope samples must be in the range 0..1")
    columns = int(math.ceil(width / voxel_size))
    rows = int(math.ceil(depth / voxel_size))
    tile_columns = max(1, int(math.ceil(width / tile_size)))
    tile_rows = max(1, int(math.ceil(depth / tile_size)))
    raster_samples = columns * rows
    tile_count = tile_columns * tile_rows
    mesh_columns = int(mesh_resolution_x) if mesh_resolution_x is not None else 0
    mesh_rows = int(mesh_resolution_z) if mesh_resolution_z is not None else 0
    if mesh_columns < 0 or mesh_rows < 0:
        raise ValueError("Mesh resolution cannot be negative")
    return {
        "minimum_elevation": min(heights),
        "maximum_elevation": max(heights),
        "average_slope_degrees": sum(slopes) / len(slopes) * 90.0,
        "vertex_count": len(heights),
        "triangle_count_estimate": max(0, (mesh_columns - 1) * (mesh_rows - 1) * 2),
        "density_vertices_per_1000_studs2": len(heights) / (width * depth) * 1000.0,
        "spacing_x_studs": width / max(1, mesh_columns - 1) if mesh_columns else width / max(1, columns - 1),
        "spacing_y_studs": depth / max(1, mesh_rows - 1) if mesh_rows else depth / max(1, rows - 1),
        "export_sample_count": raster_samples,
        "export_tile_count": tile_count,
        "export_estimate_bytes": raster_samples * 12 + tile_count * 8192,
    }
