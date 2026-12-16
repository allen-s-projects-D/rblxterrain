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
import bisect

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



def _path_cumulative_lengths(points):
    offsets = [0.0]
    for index in range(len(points) - 1):
        offsets.append(
            offsets[-1] + math.hypot(
                points[index + 1][0] - points[index][0],
                points[index + 1][1] - points[index][1],
            )
        )
    return offsets


def _resample_polyline(points, max_spacing):
    """Return evenly spaced path samples and their cumulative world stations."""
    points = _normalize_polyline(points)
    max_spacing = _finite(max_spacing, "Path sample spacing")
    if max_spacing <= 0.0:
        raise ValueError("Path sample spacing must be positive")
    samples = [points[0]]
    stations = [0.0]
    station = 0.0
    for index in range(len(points) - 1):
        ax, ay = points[index]
        bx, by = points[index + 1]
        length = math.hypot(bx - ax, by - ay)
        steps = max(1, int(math.ceil(length / max_spacing)))
        for step in range(1, steps + 1):
            t = step / steps
            samples.append((ax + (bx - ax) * t, ay + (by - ay) * t))
            stations.append(station + length * t)
        station += length
    return samples, stations


def _closest_path_position(x, y, points, station_offsets=None):
    best_distance_sq = float("inf")
    best_x = best_y = best_station = 0.0
    if station_offsets is None:
        station_offsets = _path_cumulative_lengths(points)
    for index in range(len(points) - 1):
        ax, ay = points[index]
        bx, by = points[index + 1]
        vx, vy = bx - ax, by - ay
        length_sq = vx * vx + vy * vy
        length = math.sqrt(length_sq)
        t = 0.0 if length_sq <= 1.0e-12 else max(
            0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / length_sq)
        )
        px, py = ax + vx * t, ay + vy * t
        distance_sq = (x - px) ** 2 + (y - py) ** 2
        if distance_sq < best_distance_sq:
            best_distance_sq = distance_sq
            best_x, best_y = px, py
            best_station = station_offsets[index] + length * t
    return math.sqrt(best_distance_sq), best_x, best_y, best_station


def _sample_station_profile(stations, elevations, station):
    if station <= stations[0]:
        return elevations[0]
    if station >= stations[-1]:
        return elevations[-1]
    index = bisect.bisect_right(stations, station) - 1
    span = stations[index + 1] - stations[index]
    t = 0.0 if span <= 1.0e-12 else (station - stations[index]) / span
    return elevations[index] * (1.0 - t) + elevations[index + 1] * t


def design_road_grade_profile(stations, terrain_elevations, max_grade_percent=12.0,
                              vertical_curve_length=64.0):
    """Design a tie-in profile with a hard grade cap and parabolic vertical transitions.

    The terrain-derived longitudinal grades are smoothed over the requested
    vertical-curve length. Their weighted mean is preserved so both endpoint
    elevations remain exact tie-ins. A final scalar projection limits both
    maximum grade and grade-change rate without shifting those endpoints.
    """
    if len(stations) != len(terrain_elevations) or len(stations) < 2:
        raise ValueError("A road profile requires matching station/elevation samples")
    stations = [_finite(value, "Road station") for value in stations]
    elevations = [_finite(value, "Road terrain elevation") for value in terrain_elevations]
    max_grade_percent = _finite(max_grade_percent, "Maximum road grade")
    vertical_curve_length = _finite(vertical_curve_length, "Vertical curve length")
    if max_grade_percent <= 0.0 or max_grade_percent > 100.0:
        raise ValueError("Maximum road grade must be greater than 0 and at most 100 percent")
    if vertical_curve_length < 0.0:
        raise ValueError("Vertical curve length cannot be negative")
    if any(stations[index + 1] <= stations[index] for index in range(len(stations) - 1)):
        raise ValueError("Road stations must be strictly increasing")

    segment_lengths = [
        stations[index + 1] - stations[index]
        for index in range(len(stations) - 1)
    ]
    total_length = sum(segment_lengths)
    max_grade = max_grade_percent / 100.0
    mean_grade = (elevations[-1] - elevations[0]) / total_length
    if abs(mean_grade) > max_grade + 1.0e-8:
        raise ValueError(
            "Road endpoints require a %.2f%% grade, above the configured %.2f%% maximum; "
            "adjust the route or increase the grade limit"
            % (abs(mean_grade) * 100.0, max_grade_percent)
        )

    grades = [
        (elevations[index + 1] - elevations[index]) / segment_lengths[index]
        for index in range(len(segment_lengths))
    ]
    deviations = [grade - mean_grade for grade in grades]
    radius = vertical_curve_length * 0.5
    if radius > 0.0:
        grade_stations = [
            0.5 * (stations[index] + stations[index + 1])
            for index in range(len(segment_lengths))
        ]
        smoothed = []
        for index, station in enumerate(grade_stations):
            weighted_total = 0.0
            weight_sum = 0.0
            for other, other_station in enumerate(grade_stations):
                distance = abs(other_station - station)
                if distance > radius:
                    continue
                weight = 1.0 - distance / radius
                weighted_total += deviations[other] * weight
                weight_sum += weight
            smoothed.append(
                weighted_total / weight_sum if weight_sum > 0.0 else deviations[index]
            )
        deviations = smoothed

    # Recenter after smoothing so the integrated profile still lands exactly
    # on the original end elevation, including nonuniform station spacing.
    weighted_mean = sum(
        deviation * length
        for deviation, length in zip(deviations, segment_lengths)
    ) / total_length
    deviations = [deviation - weighted_mean for deviation in deviations]

    attenuation = 1.0
    for deviation in deviations:
        if deviation > 1.0e-12:
            attenuation = min(
                attenuation, (max_grade - mean_grade) / deviation
            )
        elif deviation < -1.0e-12:
            attenuation = min(
                attenuation, (-max_grade - mean_grade) / deviation
            )
    if vertical_curve_length > 0.0:
        max_grade_change_per_stud = 2.0 * max_grade / vertical_curve_length
        for index in range(len(deviations) - 1):
            station_gap = 0.5 * (
                segment_lengths[index] + segment_lengths[index + 1]
            )
            allowed_change = max_grade_change_per_stud * station_gap
            actual_change = abs(deviations[index + 1] - deviations[index])
            if actual_change > 1.0e-12:
                attenuation = min(attenuation, allowed_change / actual_change)
    attenuation = max(0.0, min(1.0, attenuation))
    grades = [
        mean_grade + attenuation * deviation
        for deviation in deviations
    ]

    profile = [elevations[0]]
    for grade, length in zip(grades, segment_lengths):
        profile.append(profile[-1] + grade * length)
    endpoint_error = abs(profile[-1] - elevations[-1])
    if endpoint_error > 1.0e-6:
        raise ValueError("Road vertical-curve solver could not preserve both endpoint tie-ins")
    profile[-1] = elevations[-1]

    for index, grade in enumerate(grades):
        if abs(grade) > max_grade + 1.0e-6:
            raise ValueError("Road grade constraints could not be satisfied for this path")
        if vertical_curve_length > 0.0 and index + 1 < len(grades):
            gap = 0.5 * (segment_lengths[index] + segment_lengths[index + 1])
            allowed = (2.0 * max_grade / vertical_curve_length) * gap
            if abs(grades[index + 1] - grade) > allowed + 1.0e-6:
                raise ValueError("Road vertical-curve transition constraints could not be satisfied")
    return profile


def apply_road_cut_fill(grid, min_x, min_y, spacing_x, spacing_y, points,
                        width, shoulder=0.0, crown=0.0, max_grade_percent=12.0,
                        vertical_curve_length=64.0):
    """Cut/fill a corridor to an engineered centerline profile with vertical curves."""
    points = _normalize_polyline(points)
    width = _finite(width, "Road width")
    shoulder = _finite(shoulder, "Road shoulder")
    crown = _finite(crown, "Road crown")
    if width <= 0.0 or shoulder < 0.0:
        raise ValueError("Road width must be positive and shoulder cannot be negative")
    path_offsets = _path_cumulative_lengths(points)
    profile_points, profile_stations = _resample_polyline(
        points, min(spacing_x, spacing_y)
    )
    terrain_profile = [
        sample_height(
            grid, min_x, min_y, spacing_x, spacing_y, point[0], point[1]
        )
        for point in profile_points
    ]
    design_profile = design_road_grade_profile(
        profile_stations, terrain_profile, max_grade_percent, vertical_curve_length
    )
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
            distance, _, _, station = _closest_path_position(
                world_x, world_y, points, path_offsets
            )
            if distance > margin:
                continue
            if distance <= half_width:
                influence = 1.0
            elif shoulder > 0.0:
                influence = 1.0 - _smoothstep(half_width, margin, distance)
            else:
                continue
            profile_height = _sample_station_profile(
                profile_stations, design_profile, station
            )
            crown_factor = max(0.0, 1.0 - (distance / half_width) ** 2)
            target = profile_height + crown * crown_factor
            old = original[z][x]
            new = old + (target - old) * influence
            if abs(new - old) > 1.0e-9:
                grid[z][x] = new
                changed += 1
    return changed


STUDS_TO_METERS = 0.28


def simulate_river_hydrology(grid, min_x, min_y, spacing_x, spacing_y, points,
                              width, discharge_m3_s=1.5, roughness=0.035,
                              time_step_seconds=1.0, simulation_steps=128,
                              sediment_capacity=0.15,
                              erosion_rate_m_per_hour=2.0,
                              deposition_rate_m_per_hour=2.0,
                              max_active_cells=250000):
    """Solve a 2D, depth-averaged shallow-water and sediment-routing model.

    The solver uses a finite-volume water-depth field on the terrain grid,
    eight-neighbour Manning fluxes, an upstream source boundary, lateral
    floodplain spill and a downstream outlet. It is a stable terrain-authoring
    approximation, not a full Navier-Stokes or wave-resolving CFD solver.
    Volumes are conserved between the inlet, grid storage and all exits.
    """
    points = _normalize_polyline(points)
    if (len(grid) < 2 or not grid[0] or
            any(len(row) != len(grid[0]) for row in grid)):
        raise ValueError("River hydrology requires a rectangular heightfield of at least 2 x 2 samples")
    spacing_x = _finite(spacing_x, "River X sample spacing")
    spacing_y = _finite(spacing_y, "River Y sample spacing")
    if spacing_x <= 0.0 or spacing_y <= 0.0:
        raise ValueError("River sample spacing must be positive")
    width = _finite(width, "River width")
    discharge = _finite(discharge_m3_s, "River discharge")
    roughness = _finite(roughness, "Manning roughness")
    dt = _finite(time_step_seconds, "River time step")
    capacity_factor = _finite(sediment_capacity, "Sediment transport capacity")
    erosion_rate = _finite(erosion_rate_m_per_hour, "River erosion rate")
    deposition_rate = _finite(deposition_rate_m_per_hour, "River deposition rate")
    if width <= 0.0 or discharge <= 0.0 or dt <= 0.0:
        raise ValueError("River width, discharge and time step must be positive")
    if not 0.005 <= roughness <= 0.2:
        raise ValueError("Manning roughness must be in the range 0.005 to 0.2")
    if not 0.0 <= capacity_factor <= 2.0 or erosion_rate < 0.0 or deposition_rate < 0.0:
        raise ValueError("Sediment capacity must be in [0, 2] and erosion/deposition rates cannot be negative")
    try:
        steps = int(simulation_steps)
        cell_limit = int(max_active_cells)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("River simulation steps and active-cell limit must be integers")
    if steps < 1 or steps > 4096 or steps != simulation_steps:
        raise ValueError("River simulation steps must be an integer in [1, 4096]")
    if cell_limit < 16 or cell_limit != max_active_cells:
        raise ValueError("River active-cell limit must be an integer of at least 16")

    grid_height, grid_width = len(grid), len(grid[0])
    station_offsets = _path_cumulative_lengths(points)
    total_length_studs = station_offsets[-1]
    if total_length_studs <= 1.0e-6:
        raise ValueError("River path must have a positive length")
    # The first point is the source unless it is lower than the downstream end.
    first_x = max(0, min(grid_width - 1, int(round((points[0][0] - min_x) / spacing_x))))
    first_z = max(0, min(grid_height - 1, int(round((points[0][1] - min_y) / spacing_y))))
    last_x = max(0, min(grid_width - 1, int(round((points[-1][0] - min_x) / spacing_x))))
    last_z = max(0, min(grid_height - 1, int(round((points[-1][1] - min_y) / spacing_y))))
    if grid[first_z][first_x] < grid[last_z][last_x]:
        points.reverse()
        station_offsets = _path_cumulative_lengths(points)
        total_length_studs = station_offsets[-1]
        first_x = max(0, min(grid_width - 1, int(round((points[0][0] - min_x) / spacing_x))))
        first_z = max(0, min(grid_height - 1, int(round((points[0][1] - min_y) / spacing_y))))
        last_x = max(0, min(grid_width - 1, int(round((points[-1][0] - min_x) / spacing_x))))
        last_z = max(0, min(grid_height - 1, int(round((points[-1][1] - min_y) / spacing_y))))

    width_m = width * STUDS_TO_METERS
    dx_m, dz_m = spacing_x * STUDS_TO_METERS, spacing_y * STUDS_TO_METERS
    cell_area_m2 = dx_m * dz_m
    min_cell = min(spacing_x, spacing_y)
    domain_radius = max(width * 1.5, min_cell * 2.0)
    bounds = (
        min(point[0] for point in points) - domain_radius,
        max(point[0] for point in points) + domain_radius,
        min(point[1] for point in points) - domain_radius,
        max(point[1] for point in points) + domain_radius,
    )
    x0, x1, z0, z1 = _grid_bounds(grid, min_x, min_y, spacing_x, spacing_y, bounds)
    cells = {}
    for z in range(z0, z1 + 1):
        world_z = min_y + z * spacing_y
        for x in range(x0, x1 + 1):
            world_x = min_x + x * spacing_x
            distance, _, _, station = _closest_path_position(
                world_x, world_z, points, station_offsets
            )
            if distance > domain_radius:
                continue
            if not math.isfinite(float(grid[z][x])):
                raise ValueError("River heightfield contains a non-finite elevation")
            cells[(x, z)] = {
                "station": station,
                "distance": distance,
                "bed": float(grid[z][x]) * STUDS_TO_METERS,
            }
            if len(cells) > cell_limit:
                raise ValueError(
                    "2D river corridor contains more than %d active cells; reduce river width/length or increase grid spacing"
                    % cell_limit
                )
    if len(cells) < 4:
        raise ValueError("River corridor intersects fewer than four terrain samples")

    source_zone = max(min_cell * 1.5, width * 0.25)
    source_cells = [
        key for key, cell in cells.items()
        if cell["station"] <= source_zone and cell["distance"] <= max(width * 0.5, min_cell)
    ]
    outlet_cells = [
        key for key, cell in cells.items()
        if cell["station"] >= total_length_studs - source_zone and
        cell["distance"] <= max(width * 0.5, min_cell)
    ]
    if not source_cells:
        source_cells = [min(cells, key=lambda key: (cells[key]["station"], cells[key]["distance"]))]
    if not outlet_cells:
        outlet_cells = [min(cells, key=lambda key: (
            total_length_studs - cells[key]["station"], cells[key]["distance"]
        ))]
    source_set, outlet_set = set(source_cells), set(outlet_cells)
    # Estimate only the terminal slope for the downstream boundary. Local
    # neighbour fluxes use the instantaneous two-dimensional water surface.
    terminal_key = min(outlet_cells, key=lambda key: abs(cells[key]["station"] - total_length_studs))
    previous_key = min(cells, key=lambda key: abs(
        cells[key]["station"] - max(0.0, total_length_studs - min_cell)
    ))
    terminal_distance_m = max(
        math.hypot((terminal_key[0] - previous_key[0]) * dx_m,
                   (terminal_key[1] - previous_key[1]) * dz_m),
        min(dx_m, dz_m),
    )
    outlet_slope = max(
        (cells[previous_key]["bed"] - cells[terminal_key]["bed"]) /
        terminal_distance_m,
        1.0e-4,
    )

    water = {key: 0.0 for key in cells}
    sediment = {key: 0.0 for key in cells}
    water_in = discharge * dt * steps
    water_downstream = 0.0
    water_spill = 0.0
    eroded = 0.0
    deposited = 0.0
    sediment_exported = 0.0
    max_water_depth = 0.0
    neighbour_offsets = (
        (-1, 0, dz_m), (1, 0, dz_m), (0, -1, dx_m), (0, 1, dx_m),
        (-1, -1, math.hypot(dx_m, dz_m)), (-1, 1, math.hypot(dx_m, dz_m)),
        (1, -1, math.hypot(dx_m, dz_m)), (1, 1, math.hypot(dx_m, dz_m)),
    )

    for _ in range(steps):
        source_volume = discharge * dt / len(source_cells)
        for key in source_cells:
            water[key] += source_volume

        water_delta = {key: 0.0 for key in cells}
        sediment_delta = {key: 0.0 for key in cells}
        transfers = []
        for key, cell in cells.items():
            available_water = water[key]
            if available_water <= 1.0e-12:
                continue
            depth_m = available_water / cell_area_m2
            max_water_depth = max(max_water_depth, depth_m)
            head = cell["bed"] + depth_m
            capacities = []
            steepest_slope = 1.0e-4

            for offset_x, offset_z, distance_m in neighbour_offsets:
                neighbour = (key[0] + offset_x, key[1] + offset_z)
                neighbour_head = (
                    cells[neighbour]["bed"] + water[neighbour] / cell_area_m2
                    if neighbour in cells else
                    (float(grid[neighbour[1]][neighbour[0]]) * STUDS_TO_METERS
                     if 0 <= neighbour[0] < grid_width and 0 <= neighbour[1] < grid_height
                     else cell["bed"])
                )
                slope = (head - neighbour_head) / distance_m
                if slope <= 1.0e-8:
                    continue
                steepest_slope = max(steepest_slope, slope)
                edge_width_m = (dx_m if offset_z else dz_m)
                if offset_x and offset_z:
                    edge_width_m = min(dx_m, dz_m) / math.sqrt(2.0)
                area_m2 = edge_width_m * depth_m
                wetted_perimeter = edge_width_m + 2.0 * depth_m
                hydraulic_radius = area_m2 / max(wetted_perimeter, 1.0e-8)
                capacity = (
                    (1.0 / roughness) * area_m2 *
                    (hydraulic_radius ** (2.0 / 3.0)) * math.sqrt(slope) * dt
                )
                if capacity > 1.0e-12:
                    capacities.append((neighbour if neighbour in cells else None, capacity, slope, False))

            # The outlet is an explicit open boundary, allowing the channel to
            # discharge even when the last grid row has no lower neighbour.
            if key in outlet_set:
                area_m2 = width_m * depth_m
                hydraulic_radius = area_m2 / max(width_m + 2.0 * depth_m, 1.0e-8)
                capacity = (
                    (1.0 / roughness) * area_m2 *
                    (hydraulic_radius ** (2.0 / 3.0)) *
                    math.sqrt(outlet_slope) * dt
                )
                if capacity > 1.0e-12:
                    capacities.append((None, capacity, outlet_slope, True))

            total_capacity = sum(item[1] for item in capacities)
            total_outflow = min(available_water, total_capacity)
            if total_outflow <= 1.0e-12:
                continue
            scale = total_outflow / total_capacity
            water_delta[key] -= total_outflow
            local_slope = max([item[2] for item in capacities], default=steepest_slope)
            sediment_capacity_volume = capacity_factor * total_outflow * math.sqrt(local_slope)
            available_sediment = sediment[key]

            if available_sediment < sediment_capacity_volume and erosion_rate > 0.0:
                erosion_volume = min(
                    sediment_capacity_volume - available_sediment,
                    erosion_rate * dt / 3600.0 * cell_area_m2,
                )
                if erosion_volume > 0.0:
                    elevation_delta_m = erosion_volume / cell_area_m2
                    grid[key[1]][key[0]] -= elevation_delta_m / STUDS_TO_METERS
                    cell["bed"] -= elevation_delta_m
                    available_sediment += erosion_volume
                    sediment_delta[key] += erosion_volume
                    eroded += erosion_volume
            elif available_sediment > sediment_capacity_volume and deposition_rate > 0.0:
                deposit_volume = min(
                    available_sediment - sediment_capacity_volume,
                    deposition_rate * dt / 3600.0 * cell_area_m2,
                )
                if deposit_volume > 0.0:
                    elevation_delta_m = deposit_volume / cell_area_m2
                    grid[key[1]][key[0]] += elevation_delta_m / STUDS_TO_METERS
                    cell["bed"] += elevation_delta_m
                    available_sediment -= deposit_volume
                    sediment_delta[key] -= deposit_volume
                    deposited += deposit_volume

            sediment_out = min(available_sediment, sediment_capacity_volume)
            sediment_out *= min(1.0, total_outflow / max(available_water, 1.0e-12))
            sediment_delta[key] -= sediment_out
            for destination, capacity, slope, is_terminal in capacities:
                transfer_volume = capacity * scale
                fraction = transfer_volume / total_outflow
                transfer_sediment = sediment_out * fraction
                if destination is None:
                    if is_terminal:
                        water_downstream += transfer_volume
                    else:
                        water_spill += transfer_volume
                    sediment_exported += transfer_sediment
                else:
                    water_delta[destination] += transfer_volume
                    sediment_delta[destination] += transfer_sediment

        for key in cells:
            water[key] = max(0.0, water[key] + water_delta[key])
            sediment[key] = max(0.0, sediment[key] + sediment_delta[key])

    water_stored = sum(water.values())
    sediment_stored = sum(sediment.values())
    water_out = water_downstream + water_spill
    return {
        "model": "2D depth-averaged shallow-water grid",
        "active_cell_count": len(cells),
        "source_cell_count": len(source_cells),
        "outlet_cell_count": len(outlet_cells),
        "water_in_m3": water_in,
        "water_out_m3": water_out,
        "water_downstream_m3": water_downstream,
        "water_lateral_spill_m3": water_spill,
        "water_stored_m3": water_stored,
        "max_water_depth_m": max_water_depth,
        "sediment_eroded_m3": eroded,
        "sediment_deposited_m3": deposited,
        "sediment_exported_m3": sediment_exported,
        "sediment_stored_m3": sediment_stored,
    }

def apply_river_channel(grid, min_x, min_y, spacing_x, spacing_y, points,
                        width, depth, bank_width=0.0):
    """Excavate a channel cross-section before the water/sediment flow simulation."""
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
            distance, path_x, path_y, _ = _closest_path_position(world_x, world_y, points)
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
                            height_scale=1.0, height_offset=0.0,
                            inertia=0.32, evaporation=0.015, min_slope=0.01):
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
            normalized, hydraulic_iterations, rain, capacity, deposition, seed,
            inertia, evaporation, min_slope,
        )
    if river_strength:
        apply_river_carving(normalized, river_strength, river_threshold)
    if thermal_iterations:
        apply_thermal_erosion(normalized, thermal_iterations, thermal_talus, thermal_strength)
    for z, row in enumerate(normalized):
        for x, value in enumerate(row):
            grid[z][x] = value * height_scale + height_offset
    return grid
