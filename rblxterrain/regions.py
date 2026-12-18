# SPDX-License-Identifier: MIT
"""World-space regional terrain, climate and biome overlays.

Region masks are evaluated in absolute world coordinates, so adjoining authoring
tiles receive matching samples. NumPy is used by Blender when available; a
pure-Python fallback is retained for tests and portable generation.
"""
import math
from .noise import fbm, ridged

BIOME_IDS = {
    "GRASSLAND": 1, "TEMPERATE_FOREST": 2, "WETLAND": 3,
    "DESERT": 4, "TROPICAL_FOREST": 5, "ALPINE": 6,
    "TUNDRA": 7, "VOLCANIC": 8, "COASTAL": 9,
}
CLIMATE_BASELINES = {
    "TEMPERATE": (0.56, 0.52), "ALPINE": (0.34, 0.48),
    "ARID": (0.68, 0.20), "TROPICAL": (0.82, 0.76),
    "VOLCANIC": (0.50, 0.38),
}
PROFILE_RELIEF = {
    "CUSTOM": (1.0, 1.0, 1.0),
    "SNOWY_MOUNTAINS": (1.15, 0.95, 1.8),
    "HIGHLANDS": (1.45, 1.35, 0.85),
    "RIVER_VALLEY": (0.68, 0.78, 0.18),
    "PLAINS": (0.42, 0.58, 0.08),
    "SWAMPLANDS": (0.30, 0.42, 0.04),
    "SOUTHERN_COAST": (0.82, 0.78, 0.48),
    "VOLCANIC_RANGES": (1.18, 0.86, 1.95),
}
DEFAULT_REGION = {
    "enabled": True, "priority": 0, "transition_distance": 256.0,
    "profile": "CUSTOM", "climate": "TEMPERATE", "biome": "AUTO",
    "feature_type": "GENERAL", "lake_level_offset": 0.0, "lake_depth": 32.0,
    "feature_elevation": 300.0, "flatten_strength": 0.95,
    "elevation_offset": 0.0, "noise_amplitude": 120.0,
    "noise_frequency": 3.5, "macro_relief": 1.0, "hill_relief": 1.0,
    "mountain_relief": 1.0, "ridge_frequency": 4.5,
    "range_direction": 30.0, "ridge_sharpness": 0.7,
    "valley_strength": 0.5, "seed_offset": 0,
    "erosion_strength": 0.0, "snow_coverage_bias": 0.0,
}


def _finite(value, label):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("%s must be finite" % label)
    return value


def _segments_intersect(a, b, c, d, epsilon=1e-8):
    def orient(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])

    def on_segment(p, q, r):
        return (
            min(p[0], r[0])-epsilon <= q[0] <= max(p[0], r[0])+epsilon
            and min(p[1], r[1])-epsilon <= q[1] <= max(p[1], r[1])+epsilon
        )

    o1, o2 = orient(a, b, c), orient(a, b, d)
    o3, o4 = orient(c, d, a), orient(c, d, b)
    if ((o1 > epsilon and o2 < -epsilon) or (o1 < -epsilon and o2 > epsilon)) and (
        (o3 > epsilon and o4 < -epsilon) or (o3 < -epsilon and o4 > epsilon)
    ):
        return True
    return (
        (abs(o1) <= epsilon and on_segment(a, c, b))
        or (abs(o2) <= epsilon and on_segment(a, d, b))
        or (abs(o3) <= epsilon and on_segment(c, a, d))
        or (abs(o4) <= epsilon and on_segment(c, b, d))
    )


def validate_polygon(polygon):
    """Return a normalized polygon with at least three distinct XY points."""
    if polygon is None:
        raise ValueError("A region needs a closed polygon boundary")
    points = []
    for point in polygon:
        if len(point) < 2:
            raise ValueError("Region boundary points need X and Y coordinates")
        x = _finite(point[0], "Region X coordinate")
        y = _finite(point[1], "Region Y coordinate")
        if not points or math.hypot(x-points[-1][0], y-points[-1][1]) > 1e-6:
            points.append((x, y))
    if len(points) > 1 and math.hypot(
        points[0][0]-points[-1][0], points[0][1]-points[-1][1]
    ) <= 1e-6:
        points.pop()
    if len(points) < 3:
        raise ValueError("A region boundary must contain at least three distinct points")
    area = sum(
        points[i][0]*points[(i+1) % len(points)][1]
        - points[(i+1) % len(points)][0]*points[i][1]
        for i in range(len(points))
    )
    if abs(area) <= 1e-6:
        raise ValueError("A region boundary must enclose a non-zero area")
    count = len(points)
    for first in range(count):
        first_next = (first + 1) % count
        for second in range(first + 1, count):
            second_next = (second + 1) % count
            if first == second or first_next == second or second_next == first:
                continue
            if _segments_intersect(
                points[first], points[first_next],
                points[second], points[second_next],
            ):
                raise ValueError("Region boundary must not self-intersect")
    return points


def polygon_bounds(polygon, padding=0.0):
    """Return world-space bounds (min_x, max_x, min_y, max_y)."""
    points = validate_polygon(polygon)
    padding = max(0.0, _finite(padding, "Region bounds padding"))
    return (
        min(p[0] for p in points)-padding, max(p[0] for p in points)+padding,
        min(p[1] for p in points)-padding, max(p[1] for p in points)+padding,
    )


def signed_distance_to_polygon(x, y, polygon):
    """Positive inside, negative outside, with magnitude to the nearest edge."""
    points = validate_polygon(polygon)
    x, y = _finite(x, "Sample X"), _finite(y, "Sample Y")
    inside, minimum = False, float("inf")
    for index, (x1, y1) in enumerate(points):
        x2, y2 = points[(index+1) % len(points)]
        dx, dy = x2-x1, y2-y1
        length_sq = dx*dx+dy*dy
        if length_sq > 1e-12:
            amount = max(0.0, min(1.0, ((x-x1)*dx+(y-y1)*dy)/length_sq))
            minimum = min(minimum, math.hypot(x-(x1+amount*dx), y-(y1+amount*dy)))
        if (y1 > y) != (y2 > y):
            if x < x1+(y-y1)*dx/dy:
                inside = not inside
    return minimum if inside else -minimum


def region_weight(signed_distance, transition_distance):
    """Smoothly fade from no influence to full influence across a boundary."""
    distance = _finite(signed_distance, "Region signed distance")
    transition = max(0.0, _finite(transition_distance, "Region transition distance"))
    if transition <= 1e-9:
        return 1.0 if distance >= 0 else 0.0
    amount = max(0.0, min(1.0, (distance+transition)/(2.0*transition)))
    return amount*amount*(3.0-2.0*amount)


def _normalize_region(source):
    values = dict(DEFAULT_REGION)
    values.update(source or {})
    values["enabled"] = bool(values["enabled"])
    values["priority"] = int(values["priority"])
    values["seed_offset"] = int(values["seed_offset"])
    for key in (
        "transition_distance", "elevation_offset", "noise_amplitude",
        "noise_frequency", "macro_relief", "hill_relief", "mountain_relief",
        "ridge_frequency", "range_direction", "ridge_sharpness", "valley_strength",
        "lake_level_offset", "lake_depth", "feature_elevation", "flatten_strength",
        "erosion_strength", "snow_coverage_bias",
    ):
        values[key] = _finite(values[key], "Region %s" % key)
    values["transition_distance"] = max(0.0, values["transition_distance"])
    values["noise_amplitude"] = max(0.0, values["noise_amplitude"])
    values["noise_frequency"] = max(0.05, values["noise_frequency"])
    values["macro_relief"] = max(0.0, values["macro_relief"])
    values["hill_relief"] = max(0.0, values["hill_relief"])
    values["mountain_relief"] = max(0.0, values["mountain_relief"])
    values["ridge_frequency"] = max(0.05, values["ridge_frequency"])
    values["ridge_sharpness"] = max(0.25, min(1.5, values["ridge_sharpness"]))
    values["valley_strength"] = max(0.0, min(1.0, values["valley_strength"]))
    values["erosion_strength"] = max(0.0, min(3.0, values["erosion_strength"]))
    values["snow_coverage_bias"] = max(-1.0, min(1.0, values["snow_coverage_bias"]))
    values["profile"] = str(values["profile"]).upper()
    values["climate"] = str(values["climate"]).upper()
    values["biome"] = str(values["biome"]).upper()
    values["feature_type"] = str(values["feature_type"]).upper()
    features = {"GENERAL", "MOUNTAIN_RANGE", "LAKE", "SWAMP", "FOREST", "PLATEAU", "COASTLINE"}
    if values["feature_type"] not in features:
        raise ValueError("Unsupported region feature: " + values["feature_type"])
    values["flatten_strength"] = max(0.0, min(1.0, values["flatten_strength"]))
    if values["feature_type"] == "MOUNTAIN_RANGE" and values["profile"] == "CUSTOM":
        values["profile"] = "SNOWY_MOUNTAINS"
    elif values["feature_type"] == "SWAMP" and values["profile"] == "CUSTOM":
        values["profile"] = "SWAMPLANDS"
    elif values["feature_type"] == "PLATEAU" and values["profile"] == "CUSTOM":
        values["profile"] = "HIGHLANDS"
    elif values["feature_type"] == "LAKE" and values["profile"] == "CUSTOM":
        values["profile"] = "RIVER_VALLEY"
    elif values["feature_type"] == "COASTLINE" and values["profile"] == "CUSTOM":
        values["profile"] = "SOUTHERN_COAST"
    if values["biome"] == "AUTO":
        if values["feature_type"] == "SWAMP":
            values["biome"] = "WETLAND"
        elif values["feature_type"] == "FOREST":
            values["biome"] = "TROPICAL_FOREST" if values["climate"] == "TROPICAL" else "TEMPERATE_FOREST"
        elif values["feature_type"] in ("LAKE", "COASTLINE"):
            values["biome"] = "COASTAL"
    if values["profile"] not in PROFILE_RELIEF:
        raise ValueError("Unsupported region terrain profile: " + values["profile"])
    if values["climate"] not in CLIMATE_BASELINES:
        raise ValueError("Unsupported region climate profile: " + values["climate"])
    if values["biome"] != "AUTO" and values["biome"] not in BIOME_IDS:
        raise ValueError("Unsupported region biome: " + values["biome"])
    return values


def _row_mask_numpy(xs, world_y, polygon, transition, np):
    inside = np.zeros(len(xs), dtype=bool)
    minimum = np.full(len(xs), np.inf, dtype=np.float64)
    for index, (x1, y1) in enumerate(polygon):
        x2, y2 = polygon[(index+1) % len(polygon)]
        dx, dy = x2-x1, y2-y1
        length_sq = dx*dx+dy*dy
        if length_sq > 1e-12:
            amount = np.clip(((xs-x1)*dx+(world_y-y1)*dy)/length_sq, 0.0, 1.0)
            nearest_x, nearest_y = x1+amount*dx, y1+amount*dy
            distance = np.sqrt((xs-nearest_x)**2+(world_y-nearest_y)**2)
            minimum = np.minimum(minimum, distance)
        if (y1 > world_y) != (y2 > world_y):
            inside ^= xs < x1+(world_y-y1)*dx/dy
    signed = np.where(inside, minimum, -minimum)
    if transition <= 1e-9:
        return inside.astype(np.float64)
    amount = np.clip((signed+transition)/(2.0*transition), 0.0, 1.0)
    return amount*amount*(3.0-2.0*amount)


def _profile_noise_numpy(x_norm, y_norm, region, seed, np):
    from .engine import _np_fbm, _np_ridged
    frequency = region["noise_frequency"]
    region_seed = int(seed)+region["seed_offset"]
    macro = _np_fbm(x_norm*frequency+13.7, y_norm*frequency-5.2, region_seed+1103, np, 4)
    hills = _np_fbm(
        x_norm*frequency*2.35-21.4, y_norm*frequency*2.35+8.6,
        region_seed+1301, np, 3
    )
    angle = math.radians(region["range_direction"])
    cosine, sine = math.cos(angle), math.sin(angle)
    ridge_x = (x_norm*cosine+y_norm*sine)*frequency*region["ridge_frequency"]
    ridge_y = (-x_norm*sine+y_norm*cosine)*frequency*region["ridge_frequency"]
    ridge = _np_ridged(ridge_x, ridge_y, region_seed+1511, np, 4)
    ridge = np.power(np.maximum(ridge, 0.0), region["ridge_sharpness"])
    valley = np.abs(_np_fbm(
        ridge_x*0.32+7.3, ridge_y*0.32-4.1, region_seed+1709, np, 3
    ))
    ridge = (ridge-0.34)*1.55*np.clip(1.0-valley*region["valley_strength"], 0.0, 1.0)
    macro_factor, hill_factor, mountain_factor = PROFILE_RELIEF[region["profile"]]
    return (
        macro*0.48*macro_factor*region["macro_relief"]
        + hills*0.24*hill_factor*region["hill_relief"]
        + ridge*0.44*mountain_factor*region["mountain_relief"]
    )


def _profile_noise_scalar(x_norm, y_norm, region, seed):
    frequency = region["noise_frequency"]
    region_seed = int(seed)+region["seed_offset"]
    macro = fbm(x_norm*frequency+13.7, y_norm*frequency-5.2, region_seed+1103, 4)
    hills = fbm(
        x_norm*frequency*2.35-21.4, y_norm*frequency*2.35+8.6,
        region_seed+1301, 3
    )
    angle = math.radians(region["range_direction"])
    cosine, sine = math.cos(angle), math.sin(angle)
    ridge_x = (x_norm*cosine+y_norm*sine)*frequency*region["ridge_frequency"]
    ridge_y = (-x_norm*sine+y_norm*cosine)*frequency*region["ridge_frequency"]
    ridge = ridged(ridge_x, ridge_y, region_seed+1511, 4)
    ridge = max(0.0, ridge) ** region["ridge_sharpness"]
    valley = abs(fbm(ridge_x*0.32+7.3, ridge_y*0.32-4.1, region_seed+1709, 3))
    ridge = (ridge-0.34)*1.55*max(0.0, min(1.0, 1.0-valley*region["valley_strength"]))
    macro_factor, hill_factor, mountain_factor = PROFILE_RELIEF[region["profile"]]
    return (
        macro*0.48*macro_factor*region["macro_relief"]
        + hills*0.24*hill_factor*region["hill_relief"]
        + ridge*0.44*mountain_factor*region["mountain_relief"]
    )


def _apply_region_hydraulic_erosion(grid, strength, seed):
    """Run deterministic, bounded erosion on a regional height window."""
    from .engine import apply_hydraulic_erosion

    candidate = [list(map(float, row)) for row in grid]
    iterations = max(1, min(144, int(round(48.0 * float(strength)))))
    apply_hydraulic_erosion(
        candidate, iterations=iterations, rain=0.035, capacity=3.0,
        deposition=0.3, seed=int(seed), inertia=0.32,
        evaporation=0.015, min_slope=0.01,
    )
    return candidate


def apply_region_layers(
    height_grid, regions, *, width, depth, origin_x=0.0, origin_y=0.0,
    world_span=None, vertical_range=900.0, seed=42,
    global_climate="TEMPERATE", window=None,
):
    """Apply feathered regions to a normalized heightfield.

    Regions are dictionaries containing a world-space polygon and DEFAULT_REGION
    values. Higher priorities are applied later. The optional window is a
    half-open (x_start, x_end, y_start, y_end) sample range for local updates.
    """
    try:
        rows = len(height_grid)
        columns = len(height_grid[0]) if rows else 0
    except (TypeError, IndexError):
        raise ValueError("Region shaping requires a rectangular heightfield")
    if rows < 2 or columns < 2:
        raise ValueError("Region shaping requires a rectangular heightfield of at least 2x2")
    if any(len(row) != columns for row in height_grid):
        raise ValueError("Region shaping requires a rectangular heightfield")
    width, depth = _finite(width, "World width"), _finite(depth, "World depth")
    origin_x, origin_y = _finite(origin_x, "World origin X"), _finite(origin_y, "World origin Y")
    vertical_range = _finite(vertical_range, "Vertical range")
    world_span = _finite(world_span if world_span is not None else max(width, depth), "World span")
    if min(width, depth, vertical_range, world_span) <= 0:
        raise ValueError("World dimensions, world span and vertical range must be positive")
    climate = str(global_climate).upper()
    if climate not in CLIMATE_BASELINES:
        raise ValueError("Unsupported global climate profile: " + climate)
    if window is None:
        x_start, x_end, y_start, y_end = 0, columns, 0, rows
    else:
        x_start, x_end, y_start, y_end = (int(v) for v in window)
        x_start = max(0, min(columns-1, x_start))
        y_start = max(0, min(rows-1, y_start))
        x_end = max(x_start+1, min(columns, x_end))
        y_end = max(y_start+1, min(rows, y_end))
    normalized = []
    for source in regions or ():
        region = dict(source)
        if not region.get("enabled", True):
            continue
        region["polygon"] = validate_polygon(region.get("polygon"))
        region.update(_normalize_region(region))
        normalized.append(region)
    normalized.sort(key=lambda item: item["priority"])
    global_temperature, global_moisture = CLIMATE_BASELINES[climate]

    try:
        import numpy as np
        source = np.asarray(height_grid, dtype=np.float64)
        if source.shape != (rows, columns) or not np.isfinite(source).all():
            raise ValueError("Terrain heightfield contains invalid samples")
        result = source.copy()
        biome_ids = np.zeros((rows, columns), dtype=np.uint8)
        biome_strengths = np.zeros((rows, columns), dtype=np.float32)
        temperature_bias = np.zeros((rows, columns), dtype=np.float32)
        moisture_bias = np.zeros((rows, columns), dtype=np.float32)
        snow_coverage_bias = np.zeros((rows, columns), dtype=np.float32)
        for region in normalized:
            polygon = region["polygon"]
            min_x, max_x, min_y, max_y = polygon_bounds(polygon, region["transition_distance"])
            x0 = max(x_start, int(math.floor((min_x-(origin_x-width*0.5))*(columns-1)/width)))
            x1 = min(x_end, int(math.ceil((max_x-(origin_x-width*0.5))*(columns-1)/width))+1)
            y0 = max(y_start, int(math.floor((min_y-(origin_y-depth*0.5))*(rows-1)/depth)))
            y1 = min(y_end, int(math.ceil((max_y-(origin_y-depth*0.5))*(rows-1)/depth))+1)
            if x0 >= x1 or y0 >= y1:
                continue
            xs = origin_x-width*0.5+(np.arange(x0, x1, dtype=np.float64)/(columns-1))*width
            x_norm = xs/(world_span*0.5)
            target_temperature, target_moisture = CLIMATE_BASELINES[region["climate"]]
            temperature_delta = target_temperature-global_temperature
            moisture_delta = target_moisture-global_moisture
            erosion_mask = np.zeros((y1 - y0, x1 - x0), dtype=np.float32)
            for row in range(y0, y1):
                world_y = origin_y-depth*0.5+row*depth/(rows-1)
                mask = _row_mask_numpy(xs, world_y, polygon, region["transition_distance"], np)
                if not np.any(mask):
                    continue
                y_norm = world_y/(world_span*0.5)
                noise = _profile_noise_numpy(
                    x_norm, np.full(len(xs), y_norm, dtype=np.float64), region, seed, np
                )
                base_values = source[row, x0:x1]
                target_values = base_values + (
                    region["elevation_offset"]+noise*region["noise_amplitude"]
                )/vertical_range
                if region["feature_type"] in ("LAKE", "PLATEAU"):
                    if region["feature_type"] == "LAKE":
                        target_elevation = region["lake_level_offset"] - region["lake_depth"]
                    else:
                        target_elevation = region["feature_elevation"]
                    flatten = region["flatten_strength"]
                    target_normalized = target_elevation / vertical_range
                    target_values = (
                        target_values * (1.0-flatten)
                        + target_normalized * flatten
                    )
                result[row, x0:x1] = (
                    result[row, x0:x1] * (1.0-mask)
                    + target_values * mask
                )
                temperature_bias[row, x0:x1] = (
                    temperature_bias[row, x0:x1]*(1.0-mask)+temperature_delta*mask
                )
                moisture_bias[row, x0:x1] = (
                    moisture_bias[row, x0:x1]*(1.0-mask)+moisture_delta*mask
                )
                snow_coverage_bias[row, x0:x1] = (
                    snow_coverage_bias[row, x0:x1] * (1.0 - mask)
                    + region["snow_coverage_bias"] * mask
                )
                erosion_mask[row - y0, :] = mask
                if region["biome"] != "AUTO":
                    strength = biome_strengths[row, x0:x1]
                    # Regions are applied in ascending priority order;
                    # the later/higher-priority region owns its active core.
                    wins = mask >= 0.5
                    biome_ids[row, x0:x1] = np.where(
                        wins, BIOME_IDS[region["biome"]], biome_ids[row, x0:x1]
                    )
                    biome_strengths[row, x0:x1] = np.where(wins, mask, strength)
            if region["erosion_strength"] > 0.0 and (y1 - y0) >= 3 and (x1 - x0) >= 3:
                original = result[y0:y1, x0:x1].copy()
                candidate = _apply_region_hydraulic_erosion(
                    original.tolist(), region["erosion_strength"],
                    int(seed) + int(region["seed_offset"]) + 7919,
                )
                candidate = np.asarray(candidate, dtype=np.float64)
                result[y0:y1, x0:x1] = original + (candidate - original) * erosion_mask
        return {
            "height_grid": result.astype(np.float32, copy=False),
            "biome_ids": biome_ids, "biome_strengths": biome_strengths,
            "temperature_bias": temperature_bias, "moisture_bias": moisture_bias,
            "snow_coverage_bias": snow_coverage_bias,
        }
    except ImportError:
        result = [[float(v) for v in row] for row in height_grid]
        biome_ids = [[0 for _ in range(columns)] for _ in range(rows)]
        biome_strengths = [[0.0 for _ in range(columns)] for _ in range(rows)]
        temperature_bias = [[0.0 for _ in range(columns)] for _ in range(rows)]
        moisture_bias = [[0.0 for _ in range(columns)] for _ in range(rows)]
        snow_coverage_bias = [[0.0 for _ in range(columns)] for _ in range(rows)]
        dx, dy = width/(columns-1), depth/(rows-1)
        for region in normalized:
            polygon = region["polygon"]
            min_x, max_x, min_y, max_y = polygon_bounds(polygon, region["transition_distance"])
            x0 = max(x_start, int(math.floor((min_x-(origin_x-width*0.5))/dx)))
            x1 = min(x_end, int(math.ceil((max_x-(origin_x-width*0.5))/dx))+1)
            y0 = max(y_start, int(math.floor((min_y-(origin_y-depth*0.5))/dy)))
            y1 = min(y_end, int(math.ceil((max_y-(origin_y-depth*0.5))/dy))+1)
            if x0 >= x1 or y0 >= y1:
                continue
            target_temperature, target_moisture = CLIMATE_BASELINES[region["climate"]]
            temperature_delta = target_temperature-global_temperature
            moisture_delta = target_moisture-global_moisture
            erosion_mask = [[0.0 for _ in range(x1 - x0)] for _ in range(y1 - y0)]
            for row in range(y0, y1):
                world_y = origin_y-depth*0.5+row*dy
                y_norm = world_y/(world_span*0.5)
                for column in range(x0, x1):
                    world_x = origin_x-width*0.5+column*dx
                    mask = region_weight(signed_distance_to_polygon(world_x, world_y, polygon), region["transition_distance"])
                    if mask <= 0:
                        continue
                    noise = _profile_noise_scalar(world_x/(world_span*0.5), y_norm, region, seed)
                    target_value = float(height_grid[row][column]) + (
                        region["elevation_offset"]+noise*region["noise_amplitude"]
                    )/vertical_range
                    if region["feature_type"] in ("LAKE", "PLATEAU"):
                        target_elevation = (
                            region["lake_level_offset"] - region["lake_depth"]
                            if region["feature_type"] == "LAKE"
                            else region["feature_elevation"]
                        )
                        flatten = region["flatten_strength"]
                        target_value = (
                            target_value * (1.0-flatten)
                            + (target_elevation/vertical_range) * flatten
                        )
                    result[row][column] = (
                        result[row][column] * (1.0-mask)
                        + target_value * mask
                    )
                    temperature_bias[row][column] = (
                        temperature_bias[row][column]*(1.0-mask)+temperature_delta*mask
                    )
                    moisture_bias[row][column] = (
                        moisture_bias[row][column]*(1.0-mask)+moisture_delta*mask
                    )
                    snow_coverage_bias[row][column] = (
                        snow_coverage_bias[row][column] * (1.0 - mask)
                        + region["snow_coverage_bias"] * mask
                    )
                    erosion_mask[row - y0][column - x0] = mask
                    if region["biome"] != "AUTO" and mask >= 0.5:
                        biome_ids[row][column] = BIOME_IDS[region["biome"]]
                        biome_strengths[row][column] = mask
            if region["erosion_strength"] > 0.0 and (y1 - y0) >= 3 and (x1 - x0) >= 3:
                original = [list(row) for row in result[y0:y1]]
                candidate = _apply_region_hydraulic_erosion(
                    original, region["erosion_strength"],
                    int(seed) + int(region["seed_offset"]) + 7919,
                )
                for local_y in range(y1 - y0):
                    for local_x in range(x1 - x0):
                        weight = erosion_mask[local_y][local_x]
                        result[y0 + local_y][x0 + local_x] = (
                            original[local_y][local_x]
                            + (candidate[local_y][local_x] - original[local_y][local_x]) * weight
                        )
        return {
            "height_grid": result, "biome_ids": biome_ids,
            "biome_strengths": biome_strengths, "temperature_bias": temperature_bias,
            "moisture_bias": moisture_bias, "snow_coverage_bias": snow_coverage_bias,
        }


def combine_biome_overrides(region_fields, manual_ids=None, manual_strengths=None):
    """Combine region biome masks with artist-painted overrides; manual wins ties."""
    region_ids = region_fields["biome_ids"]
    region_strengths = region_fields["biome_strengths"]
    rows = len(region_ids)
    columns = len(region_ids[0]) if rows else 0
    try:
        import numpy as np
        ids = np.asarray(region_ids, dtype=np.int16).copy()
        strengths = np.asarray(region_strengths, dtype=np.float32).copy()
        if manual_ids is not None:
            manual = np.asarray(manual_ids, dtype=np.int16)
            weight = np.ones((rows, columns), dtype=np.float32) if manual_strengths is None else np.asarray(manual_strengths, dtype=np.float32)
            if manual.shape != (rows, columns) or weight.shape != (rows, columns):
                raise ValueError("Manual biome paint must match the region field dimensions")
            if (not np.isfinite(weight).all() or np.any(weight < 0) or np.any(weight > 1)
                    or np.any(manual < 0) or np.any(manual > max(BIOME_IDS.values()))):
                raise ValueError("Manual biome paint contains invalid values")
            # Explicit artist paint takes precedence over generated regional masks.
            wins = (manual > 0) & (weight > 0.0)
            ids[wins], strengths[wins] = manual[wins], weight[wins]
        return ids, strengths
    except ImportError:
        ids = [[int(v) for v in row] for row in region_ids]
        strengths = [[float(v) for v in row] for row in region_strengths]
        if manual_ids is not None:
            for y in range(rows):
                for x in range(columns):
                    identifier = int(manual_ids[y][x])
                    weight = 1.0 if manual_strengths is None else float(manual_strengths[y][x])
                    if identifier < 0 or identifier > max(BIOME_IDS.values()) or not 0 <= weight <= 1:
                        raise ValueError("Manual biome paint contains invalid values")
                    if identifier > 0 and weight > 0.0:
                        ids[y][x], strengths[y][x] = identifier, weight
        return ids, strengths
