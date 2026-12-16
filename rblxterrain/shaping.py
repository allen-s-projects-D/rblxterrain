# SPDX-License-Identifier: MIT
"""World-space terrain shaping operations for regular heightfield meshes.

The functions in this module are Blender-independent. A set of adjacent mesh
tiles is first assembled into one complete, shared sample grid; shaping is
performed once on that grid and the result is scattered back to the source
tiles. Shared border samples are averaged on input and become identical on
output, preventing edit seams. Interior overlaps, gaps and oversized mosaics
are rejected before any source mesh is changed.
"""
import math

MAX_MOSAIC_SAMPLES = 1500000


def _finite(value, label):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("%s must be finite" % label)
    return value


def _smoothstep(edge0, edge1, value):
    if edge1 <= edge0:
        return 1.0 if value >= edge1 else 0.0
    t = max(0.0, min(1.0, (value - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _validate_grid(grid, name):
    rows = [list(row) for row in grid]
    height = len(rows)
    width = len(rows[0]) if height else 0
    if width < 2 or height < 2 or any(len(row) != width for row in rows):
        raise ValueError("%s must be a rectangular grid of at least 2 x 2 samples" % name)
    for z, row in enumerate(rows):
        for x, value in enumerate(row):
            row[x] = _finite(value, "%s[%d][%d]" % (name, z, x))
    return rows


def build_heightfield_mosaic(tiles, tolerance=1.0e-5):
    """Assemble aligned regular-grid tiles into one complete world-space grid.

    Each tile is a mapping with grid, origin_x, origin_y, width and depth.
    Tile dimensions describe the distance between the first and last samples.
    All tiles must use the same X/Z sample spacing and lie on one shared
    sample lattice. Gaps, interior overlaps and mosaics beyond the sample
    budget are rejected instead of being silently interpolated or averaged.
    """
    if not tiles:
        raise ValueError("Select at least one generated terrain tile")
    prepared = []
    for index, tile in enumerate(tiles):
        name = str(tile.get("name", "Tile %d" % (index + 1)))
        grid = _validate_grid(tile.get("grid", ()), name)
        nx, nz = len(grid[0]), len(grid)
        width = _finite(tile.get("width"), name + " width")
        depth = _finite(tile.get("depth"), name + " depth")
        origin_x = _finite(tile.get("origin_x"), name + " origin X")
        origin_y = _finite(tile.get("origin_y"), name + " origin Y")
        if width <= 0.0 or depth <= 0.0:
            raise ValueError("%s dimensions must be positive" % name)
        dx, dz = width / (nx - 1), depth / (nz - 1)
        prepared.append({
            "name": name, "grid": grid, "nx": nx, "nz": nz,
            "origin_x": origin_x, "origin_y": origin_y,
            "width": width, "depth": depth,
            "min_x": origin_x - width * 0.5,
            "max_x": origin_x + width * 0.5,
            "min_y": origin_y - depth * 0.5,
            "max_y": origin_y + depth * 0.5,
            "dx": dx, "dz": dz,
            "source": tile.get("source"),
        })

    dx, dz = prepared[0]["dx"], prepared[0]["dz"]
    for tile in prepared[1:]:
        if abs(tile["dx"] - dx) > max(tolerance, abs(dx) * 1.0e-6):
            raise ValueError("Selected terrain tiles must use identical X sample spacing")
        if abs(tile["dz"] - dz) > max(tolerance, abs(dz) * 1.0e-6):
            raise ValueError("Selected terrain tiles must use identical Z sample spacing")

    min_x = min(tile["min_x"] for tile in prepared)
    min_y = min(tile["min_y"] for tile in prepared)
    max_x = max(tile["max_x"] for tile in prepared)
    max_y = max(tile["max_y"] for tile in prepared)
    nx = int(round((max_x - min_x) / dx)) + 1
    nz = int(round((max_y - min_y) / dz)) + 1
    if nx < 2 or nz < 2:
        raise ValueError("Selected terrain tiles do not form a valid grid")
    if nx * nz > MAX_MOSAIC_SAMPLES:
        raise ValueError(
            "Selected terrain region contains %d samples; the shaping limit is %d. "
            "Reduce mesh resolution or edit a smaller connected tile group."
            % (nx * nz, MAX_MOSAIC_SAMPLES)
        )

    values = [[0.0] * nx for _ in range(nz)]
    counts = [[0] * nx for _ in range(nz)]
    interior_counts = [[0] * nx for _ in range(nz)]
    mappings = []
    for tile in prepared:
        x_start_float = (tile["min_x"] - min_x) / dx
        z_start_float = (tile["min_y"] - min_y) / dz
        x_start, z_start = int(round(x_start_float)), int(round(z_start_float))
        if (abs(x_start_float - x_start) > 1.0e-5 or
                abs(z_start_float - z_start) > 1.0e-5):
            raise ValueError("%s is offset from the shared terrain sample lattice" % tile["name"])
        if x_start + tile["nx"] > nx or z_start + tile["nz"] > nz:
            raise ValueError("%s extends outside the shared terrain bounds" % tile["name"])
        for z, row in enumerate(tile["grid"]):
            target_z = z_start + z
            target_row = values[target_z]
            count_row = counts[target_z]
            interior_row = interior_counts[target_z]
            for x, value in enumerate(row):
                target_x = x_start + x
                tile_interior = (0 < x < tile["nx"] - 1 and
                                 0 < z < tile["nz"] - 1)
                if (tile_interior and count_row[target_x] > 0) or interior_row[target_x] > 0:
                    raise ValueError(
                        "Selected terrain tiles overlap away from a shared border near world sample (%d, %d)"
                        % (target_x, target_z)
                    )
                target_row[target_x] += value
                count_row[target_x] += 1
                if tile_interior:
                    interior_row[target_x] += 1
        mappings.append({
            "name": tile["name"], "source": tile["source"],
            "x_start": x_start, "z_start": z_start,
            "samples_x": tile["nx"], "samples_z": tile["nz"],
        })

    missing = sum(1 for row in counts for count in row if count == 0)
    if missing:
        raise ValueError(
            "Selected tiles leave %d uncovered grid samples; select a complete connected tile region"
            % missing
        )
    grid = [
        [values[z][x] / counts[z][x] for x in range(nx)]
        for z in range(nz)
    ]
    return {
        "grid": grid, "min_x": min_x, "min_y": min_y,
        "spacing_x": dx, "spacing_y": dz,
        "samples_x": nx, "samples_z": nz,
        "tiles": mappings,
    }


def sample_height(grid, min_x, min_y, spacing_x, spacing_y, x, y):
    """Bilinearly sample a row-major world-space heightfield."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    gx = (float(x) - min_x) / spacing_x
    gy = (float(y) - min_y) / spacing_y
    if gx < -1.0e-6 or gy < -1.0e-6 or gx > width - 1 + 1.0e-6 or gy > height - 1 + 1.0e-6:
        raise ValueError("Path or edit center falls outside the selected terrain tiles")
    gx = max(0.0, min(width - 1.0, gx))
    gy = max(0.0, min(height - 1.0, gy))
    x0, y0 = int(math.floor(gx)), int(math.floor(gy))
    x1, y1 = min(width - 1, x0 + 1), min(height - 1, y0 + 1)
    tx, ty = gx - x0, gy - y0
    top = grid[y0][x0] * (1.0 - tx) + grid[y0][x1] * tx
    bottom = grid[y1][x0] * (1.0 - tx) + grid[y1][x1] * tx
    return top * (1.0 - ty) + bottom * ty


def _grid_bounds(grid, min_x, min_y, spacing_x, spacing_y, bounds):
    width, height = len(grid[0]), len(grid)
    x0 = max(0, int(math.floor((bounds[0] - min_x) / spacing_x)))
    x1 = min(width - 1, int(math.ceil((bounds[1] - min_x) / spacing_x)))
    y0 = max(0, int(math.floor((bounds[2] - min_y) / spacing_y)))
    y1 = min(height - 1, int(math.ceil((bounds[3] - min_y) / spacing_y)))
    return x0, x1, y0, y1


def apply_building_pad(grid, min_x, min_y, spacing_x, spacing_y, center_x, center_y,
                       width, depth, falloff, target_height=None):
    """Flatten a rectangular pad and feather its cut/fill into the surroundings."""
    width, depth = _finite(width, "Pad width"), _finite(depth, "Pad depth")
    falloff = _finite(falloff, "Pad falloff")
    if width <= 0.0 or depth <= 0.0 or falloff < 0.0:
        raise ValueError("Pad dimensions must be positive and falloff cannot be negative")
    center_x, center_y = _finite(center_x, "Pad center X"), _finite(center_y, "Pad center Y")
    if target_height is None:
        target_height = sample_height(grid, min_x, min_y, spacing_x, spacing_y, center_x, center_y)
    target_height = _finite(target_height, "Pad target elevation")
    half_w, half_d = width * 0.5, depth * 0.5
    bounds = (center_x - half_w - falloff, center_x + half_w + falloff,
              center_y - half_d - falloff, center_y + half_d + falloff)
    x0, x1, y0, y1 = _grid_bounds(grid, min_x, min_y, spacing_x, spacing_y, bounds)
    changed = 0
    for z in range(y0, y1 + 1):
        world_y = min_y + z * spacing_y
        for x in range(x0, x1 + 1):
            world_x = min_x + x * spacing_x
            outside_x = max(0.0, abs(world_x - center_x) - half_w)
            outside_y = max(0.0, abs(world_y - center_y) - half_d)
            distance = math.hypot(outside_x, outside_y)
            if distance <= 0.0:
                influence = 1.0
            elif falloff > 0.0 and distance < falloff:
                influence = 1.0 - _smoothstep(0.0, falloff, distance)
            else:
                continue
            old = grid[z][x]
            new = old + (target_height - old) * influence
            if abs(new - old) > 1.0e-9:
                grid[z][x] = new
                changed += 1
    return changed


def _normalize_polyline(points):
    normalized = []
    for point in points:
        if len(point) < 2:
            raise ValueError("Path points must contain X and Y coordinates")
        x, y = _finite(point[0], "Path X"), _finite(point[1], "Path Y")
        if not normalized or math.hypot(x - normalized[-1][0], y - normalized[-1][1]) > 1.0e-6:
            normalized.append((x, y))
    if len(normalized) < 2:
        raise ValueError("A road or river needs at least two distinct path points")
    return normalized


def _closest_path_position(x, y, points):
    best_distance_sq = float("inf")
    best_x = best_y = 0.0
    for index in range(len(points) - 1):
        ax, ay = points[index]
        bx, by = points[index + 1]
        vx, vy = bx - ax, by - ay
        length_sq = vx * vx + vy * vy
        t = 0.0 if length_sq <= 1.0e-12 else max(
            0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / length_sq)
        )
        px, py = ax + vx * t, ay + vy * t
        distance_sq = (x - px) ** 2 + (y - py) ** 2
        if distance_sq < best_distance_sq:
            best_distance_sq, best_x, best_y = distance_sq, px, py
    return math.sqrt(best_distance_sq), best_x, best_y


def apply_road_cut_fill(grid, min_x, min_y, spacing_x, spacing_y, points,
                        width, shoulder=0.0, crown=0.0):
    """Cut/fill a road corridor to its sampled centerline profile with soft shoulders."""
    points = _normalize_polyline(points)
    width = _finite(width, "Road width")
    shoulder = _finite(shoulder, "Road shoulder")
    crown = _finite(crown, "Road crown")
    if width <= 0.0 or shoulder < 0.0:
        raise ValueError("Road width must be positive and shoulder cannot be negative")
    half_width = width * 0.5
    margin = half_width + shoulder
    bounds = (
        min(point[0] for point in points) - margin,
        max(point[0] for point in points) + margin,
        min(point[1] for point in points) - margin,
        max(point[1] for point in points) + margin,
    )
    x0, x1, y0, y1 = _grid_bounds(grid, min_x, min_y, spacing_x, spacing_y, bounds)
    original = [row[:] for row in grid]
    changed = 0
    for z in range(y0, y1 + 1):
        world_y = min_y + z * spacing_y
        for x in range(x0, x1 + 1):
            world_x = min_x + x * spacing_x
            distance, path_x, path_y = _closest_path_position(world_x, world_y, points)
            if distance > margin:
                continue
            if distance <= half_width:
                influence = 1.0
            elif shoulder > 0.0:
                influence = 1.0 - _smoothstep(half_width, margin, distance)
            else:
                continue
            sample_x = max(min_x, min(min_x + (len(original[0]) - 1) * spacing_x, path_x))
            sample_y = max(min_y, min(min_y + (len(original) - 1) * spacing_y, path_y))
            profile_height = sample_height(
                original, min_x, min_y, spacing_x, spacing_y, sample_x, sample_y
            )
            crown_factor = max(0.0, 1.0 - (distance / half_width) ** 2)
            target = profile_height + crown * crown_factor
            old = original[z][x]
            new = old + (target - old) * influence
            if abs(new - old) > 1.0e-9:
                grid[z][x] = new
                changed += 1
    return changed


def apply_river_channel(grid, min_x, min_y, spacing_x, spacing_y, points,
                        width, depth, bank_width=0.0):
    """Carve a connected river bed; the operation only removes terrain material."""
    points = _normalize_polyline(points)
    width = _finite(width, "River width")
    depth = _finite(depth, "River depth")
    bank_width = _finite(bank_width, "River bank width")
    if width <= 0.0 or depth <= 0.0 or bank_width < 0.0:
        raise ValueError("River width and depth must be positive; bank width cannot be negative")
    half_width = width * 0.5
    bed_radius = half_width * 0.35
    outer_radius = half_width + bank_width
    bounds = (
        min(point[0] for point in points) - outer_radius,
        max(point[0] for point in points) + outer_radius,
        min(point[1] for point in points) - outer_radius,
        max(point[1] for point in points) + outer_radius,
    )
    x0, x1, y0, y1 = _grid_bounds(grid, min_x, min_y, spacing_x, spacing_y, bounds)
    original = [row[:] for row in grid]
    changed = 0
    for z in range(y0, y1 + 1):
        world_y = min_y + z * spacing_y
        for x in range(x0, x1 + 1):
            world_x = min_x + x * spacing_x
            distance, path_x, path_y = _closest_path_position(world_x, world_y, points)
            if distance > outer_radius:
                continue
            if distance <= bed_radius:
                profile = 1.0
            else:
                profile = 1.0 - _smoothstep(bed_radius, outer_radius, distance)
            if profile <= 0.0:
                continue
            sample_x = max(min_x, min(min_x + (len(original[0]) - 1) * spacing_x, path_x))
            sample_y = max(min_y, min(min_y + (len(original) - 1) * spacing_y, path_y))
            center_height = sample_height(
                original, min_x, min_y, spacing_x, spacing_y, sample_x, sample_y
            )
            target = center_height - depth * profile
            old = original[z][x]
            new = min(old, target)
            if new < old - 1.0e-9:
                grid[z][x] = new
                changed += 1
    return changed


def apply_terrain_brush(grid, min_x, min_y, spacing_x, spacing_y, center_x, center_y,
                        radius, amount, mode="RAISE", falloff=0.25,
                        smooth_factor=0.35, target_height=None):
    """Apply a world-space raise/lower/smooth/flatten brush to a shared grid."""
    center_x = _finite(center_x, "Brush center X")
    center_y = _finite(center_y, "Brush center Y")
    radius = _finite(radius, "Brush radius")
    amount = _finite(amount, "Brush amount")
    falloff = _finite(falloff, "Brush falloff")
    smooth_factor = _finite(smooth_factor, "Smooth strength")
    if radius <= 0.0 or amount < 0.0 or not 0.0 <= falloff < 1.0:
        raise ValueError("Brush radius/amount must be positive and falloff must be in [0, 1)")
    mode = str(mode).upper()
    if mode not in ("RAISE", "LOWER", "SMOOTH", "FLATTEN"):
        raise ValueError("Unsupported terrain brush mode: " + mode)
    original = [row[:] for row in grid]
    if mode == "FLATTEN" and target_height is None:
        target_height = sample_height(
            original, min_x, min_y, spacing_x, spacing_y, center_x, center_y
        )
    if target_height is not None:
        target_height = _finite(target_height, "Brush target elevation")
    inner_radius = radius * falloff
    x0, x1, y0, y1 = _grid_bounds(
        grid, min_x, min_y, spacing_x, spacing_y,
        (center_x - radius, center_x + radius, center_y - radius, center_y + radius),
    )
    changed = 0
    for z in range(y0, y1 + 1):
        world_y = min_y + z * spacing_y
        for x in range(x0, x1 + 1):
            world_x = min_x + x * spacing_x
            distance = math.hypot(world_x - center_x, world_y - center_y)
            if distance > radius:
                continue
            weight = 1.0 - _smoothstep(inner_radius, radius, distance)
            old = original[z][x]
            if mode == "RAISE":
                new = old + amount * weight
            elif mode == "LOWER":
                new = old - amount * weight
            elif mode == "FLATTEN":
                new = old + (target_height - old) * weight
            else:
                total = 0.0
                weight_sum = 0.0
                for oz, wz in ((-1, 1.0), (0, 2.0), (1, 1.0)):
                    for ox, wx in ((-1, 1.0), (0, 2.0), (1, 1.0)):
                        sx, sz = min(len(original[0]) - 1, max(0, x + ox)), min(
                            len(original) - 1, max(0, z + oz)
                        )
                        sample_weight = wx * wz
                        total += original[sz][sx] * sample_weight
                        weight_sum += sample_weight
                average = total / weight_sum
                new = old + (average - old) * max(0.0, min(1.0, smooth_factor)) * weight
            if abs(new - old) > 1.0e-9:
                grid[z][x] = new
                changed += 1
    return changed


def compute_slope_grid(grid, spacing_x, spacing_y):
    """Return normalized slope angles using central differences over the full mosaic."""
    height, width = len(grid), len(grid[0]) if grid else 0
    if width < 2 or height < 2 or spacing_x <= 0.0 or spacing_y <= 0.0:
        raise ValueError("Slope calculation requires a 2 x 2 grid and positive sample spacing")
    result = [[0.0] * width for _ in range(height)]
    for z in range(height):
        z0, z1 = max(0, z - 1), min(height - 1, z + 1)
        dz = spacing_y * (z1 - z0)
        for x in range(width):
            x0, x1 = max(0, x - 1), min(width - 1, x + 1)
            dx = spacing_x * (x1 - x0)
            gx = (grid[z][x1] - grid[z][x0]) / dx if dx else 0.0
            gy = (grid[z1][x] - grid[z0][x]) / dz if dz else 0.0
            result[z][x] = min(1.0, math.atan(math.hypot(gx, gy)) / (math.pi * 0.5))
    return result


def apply_connected_erosion(grid, hydraulic_iterations=0, rain=0.035, capacity=3.0,
                            deposition=0.3, seed=42, river_strength=0.0,
                            river_threshold=0.002, thermal_iterations=0,
                            thermal_talus=0.035, thermal_strength=0.18,
                            height_scale=1.0, height_offset=0.0):
    """Run enabled erosion passes once over the complete shared heightfield.

    Hydraulic and thermal parameters are normalized terrain-height fractions.
    The conversion keeps the algorithm's behavior independent of the mesh's
    world-stud elevation range.
    """
    from .engine import apply_hydraulic_erosion, apply_thermal_erosion
    from .hydrology import apply_river_carving
    height_scale = _finite(height_scale, "Erosion height scale")
    height_offset = _finite(height_offset, "Erosion height offset")
    if height_scale <= 0.0:
        raise ValueError("Erosion height scale must be positive")
    normalized = [
        [(float(value) - height_offset) / height_scale for value in row]
        for row in grid
    ]
    if hydraulic_iterations:
        apply_hydraulic_erosion(
            normalized, hydraulic_iterations, rain, capacity, deposition, seed
        )
    if river_strength:
        apply_river_carving(normalized, river_strength, river_threshold)
    if thermal_iterations:
        apply_thermal_erosion(normalized, thermal_iterations, thermal_talus, thermal_strength)
    for z, row in enumerate(normalized):
        for x, value in enumerate(row):
            grid[z][x] = value * height_scale + height_offset
    return grid
