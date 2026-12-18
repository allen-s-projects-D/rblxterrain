# SPDX-License-Identifier: MIT
"""Surface morphology, talus transport and cryosphere fields.

These are deterministic authoring approximations. They are designed to add
consistent, scale-aware surface cues to a heightfield, not to predict a
calibrated geological or climate process.
"""
import math


_NEIGHBORS = (
    (-1, -1), (0, -1), (1, -1),
    (-1, 0),             (1, 0),
    (-1, 1),  (0, 1),  (1, 1),
)


def _shape(grid, label):
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 3 or columns < 3 or any(len(row) != columns for row in grid):
        raise ValueError("%s requires a rectangular grid of at least 3 x 3" % label)
    return rows, columns


def _finite_grid(grid, label):
    try:
        import numpy as np
        if not np.isfinite(np.asarray(grid, dtype=np.float64)).all():
            raise ValueError("%s contains non-finite samples" % label)
    except ImportError:
        for row in grid:
            for value in row:
                if not math.isfinite(float(value)):
                    raise ValueError("%s contains non-finite samples" % label)


def _derivative(grid, spacing, axis):
    rows, columns = len(grid), len(grid[0])
    result = [[0.0] * columns for _ in range(rows)]
    if axis == 1:
        for y in range(rows):
            result[y][0] = (float(grid[y][1]) - float(grid[y][0])) / spacing
            result[y][-1] = (float(grid[y][-1]) - float(grid[y][-2])) / spacing
            for x in range(1, columns - 1):
                result[y][x] = (
                    float(grid[y][x + 1]) - float(grid[y][x - 1])
                ) / (2.0 * spacing)
    else:
        for x in range(columns):
            result[0][x] = (float(grid[1][x]) - float(grid[0][x])) / spacing
            result[-1][x] = (
                float(grid[-1][x]) - float(grid[-2][x])
            ) / spacing
        for y in range(1, rows - 1):
            for x in range(columns):
                result[y][x] = (
                    float(grid[y + 1][x]) - float(grid[y - 1][x])
                ) / (2.0 * spacing)
    return result


def compute_surface_morphology(
    height_grid, spacing_x_studs, spacing_y_studs, *, height_scale=1.0
):
    """Calculate slope, downhill aspect and signed mean surface curvature.

    Aspect uses compass degrees clockwise from north (+Z): 0 north, 90 east,
    180 south and 270 west. Curvature is positive in concave hollows and
    negative on convex ridges. The dimensionless curvature index is bounded
    to [-1, 1] and is suitable for material/climate weighting.
    """
    rows, columns = _shape(height_grid, "Surface morphology")
    sx, sy = float(spacing_x_studs), float(spacing_y_studs)
    height_scale = float(height_scale)
    if not math.isfinite(sx) or not math.isfinite(sy) or sx <= 0 or sy <= 0:
        raise ValueError("Surface sample spacing must be finite and positive")
    if not math.isfinite(height_scale) or height_scale <= 0.0:
        raise ValueError("Surface height scale must be finite and positive")
    _finite_grid(height_grid, "Surface morphology input")

    try:
        import numpy as np

        heights = np.asarray(height_grid, dtype=np.float64) * height_scale
        dz_dy, dz_dx = np.gradient(heights, sy, sx, edge_order=1)
        dxx = np.gradient(dz_dx, sx, axis=1, edge_order=1)
        dyy = np.gradient(dz_dy, sy, axis=0, edge_order=1)
        dxy_x = np.gradient(dz_dx, sy, axis=0, edge_order=1)
        dxy_y = np.gradient(dz_dy, sx, axis=1, edge_order=1)
        dxy = 0.5 * (dxy_x + dxy_y)

        gradient_sq = dz_dx * dz_dx + dz_dy * dz_dy
        denominator = 2.0 * np.power(1.0 + gradient_sq, 1.5)
        curvature = (
            (1.0 + dz_dy * dz_dy) * dxx
            - 2.0 * dz_dx * dz_dy * dxy
            + (1.0 + dz_dx * dz_dx) * dyy
        ) / np.maximum(denominator, 1e-12)
        slope = np.degrees(np.arctan(np.sqrt(gradient_sq)))
        aspect = np.mod(np.degrees(np.arctan2(-dz_dx, -dz_dy)), 360.0)
        aspect = np.where(gradient_sq <= 1e-18, 0.0, aspect)
        curvature_index = np.tanh(curvature * math.sqrt(sx * sy) * 2.0)
        return {
            "slope_degrees": slope.astype(np.float32, copy=False),
            "aspect_degrees": aspect.astype(np.float32, copy=False),
            "mean_curvature": curvature.astype(np.float32, copy=False),
            "curvature_index": curvature_index.astype(np.float32, copy=False),
            "convexity": np.maximum(-curvature_index, 0.0).astype(np.float32, copy=False),
            "concavity": np.maximum(curvature_index, 0.0).astype(np.float32, copy=False),
        }
    except ImportError:
        physical_grid = [
            [float(value) * height_scale for value in row]
            for row in height_grid
        ]
        dz_dx = _derivative(physical_grid, sx, 1)
        dz_dy = _derivative(physical_grid, sy, 0)
        dxx = _derivative(dz_dx, sx, 1)
        dyy = _derivative(dz_dy, sy, 0)
        dxy_x = _derivative(dz_dx, sy, 0)
        dxy_y = _derivative(dz_dy, sx, 1)
        reference_spacing = math.sqrt(sx * sy)
        slope, aspect, curvature, index, convexity, concavity = [], [], [], [], [], []
        for y in range(rows):
            slope_row, aspect_row, curvature_row = [], [], []
            index_row, convexity_row, concavity_row = [], [], []
            for x in range(columns):
                p, q = dz_dx[y][x], dz_dy[y][x]
                gradient_sq = p * p + q * q
                denominator = 2.0 * (1.0 + gradient_sq) ** 1.5
                cross = 0.5 * (dxy_x[y][x] + dxy_y[y][x])
                value = (
                    (1.0 + q * q) * dxx[y][x]
                    - 2.0 * p * q * cross
                    + (1.0 + p * p) * dyy[y][x]
                ) / max(denominator, 1e-12)
                slope_row.append(math.degrees(math.atan(math.sqrt(gradient_sq))))
                direction = (
                    math.degrees(math.atan2(-p, -q)) % 360.0
                    if gradient_sq > 1e-18 else 0.0
                )
                aspect_row.append(direction)
                normalized = math.tanh(value * reference_spacing * 2.0)
                curvature_row.append(value)
                index_row.append(normalized)
                convexity_row.append(max(0.0, -normalized))
                concavity_row.append(max(0.0, normalized))
            slope.append(slope_row)
            aspect.append(aspect_row)
            curvature.append(curvature_row)
            index.append(index_row)
            convexity.append(convexity_row)
            concavity.append(concavity_row)
        return {
            "slope_degrees": slope,
            "aspect_degrees": aspect,
            "mean_curvature": curvature,
            "curvature_index": index,
            "convexity": convexity,
            "concavity": concavity,
        }


def iter_scree_transport(
    height_grid,
    spacing_x_studs,
    spacing_y_studs,
    *,
    talus_angle_degrees=34.0,
    strength=0.12,
    iterations=2,
    height_scale=1.0,
):
    """Yield conservative, deterministic downslope talus/scree redistribution.

    Material moves only where the physical neighbor-to-neighbor slope exceeds
    the configured talus angle. Every pass is evaluated from a snapshot and
    applied as a delta field, avoiding scan-order bias and conserving height.
    """
    rows, columns = _shape(height_grid, "Scree transport")
    sx, sy = float(spacing_x_studs), float(spacing_y_studs)
    angle = float(talus_angle_degrees)
    strength = float(strength)
    iterations = int(iterations)
    height_scale = float(height_scale)
    if not all(math.isfinite(value) for value in (sx, sy, angle, strength, height_scale)):
        raise ValueError("Scree transport parameters must be finite")
    if min(sx, sy) <= 0:
        raise ValueError("Scree sample spacing must be positive")
    if not 0.0 < angle < 89.0:
        raise ValueError("Talus angle must be greater than 0 and less than 89 degrees")
    if not 0.0 <= strength <= 1.0:
        raise ValueError("Scree transport strength must be between 0 and 1")
    if height_scale <= 0.0:
        raise ValueError("Scree height scale must be positive")
    if not 0 <= iterations <= 100:
        raise ValueError("Scree transport iterations must be from 0 to 100")
    _finite_grid(height_grid, "Scree transport input")
    if iterations == 0 or strength == 0.0:
        return height_grid

    tangent = math.tan(math.radians(angle))
    numpy_input = False
    try:
        import numpy as np
        numpy_input = isinstance(height_grid, np.ndarray)
        source = np.asarray(height_grid, dtype=np.float64).copy() * height_scale
        for iteration in range(iterations):
            total_excess = np.zeros_like(source)
            lowest = source.copy()
            for dy, dx in _NEIGHBORS:
                # Keep the outer sample ring immutable so separately generated
                # adjoining tiles retain identical shared-border elevations.
                y0 = max(1, 1 - dy)
                y1 = min(rows - 1, rows - 1 - dy)
                x0 = max(1, 1 - dx)
                x1 = min(columns - 1, columns - 1 - dx)
                if y0 >= y1 or x0 >= x1:
                    continue
                ny0, ny1 = y0 + dy, y1 + dy
                nx0, nx1 = x0 + dx, x1 + dx
                center = source[y0:y1, x0:x1]
                neighbor = source[ny0:ny1, nx0:nx1]
                distance = math.hypot(dx * sx, dy * sy)
                excess = np.maximum(
                    0.0, center - neighbor - tangent * distance
                )
                total_excess[y0:y1, x0:x1] += excess
                lowest[y0:y1, x0:x1] = np.minimum(
                    lowest[y0:y1, x0:x1], neighbor
                )

            movable = np.maximum(0.0, source - lowest) * 0.5
            amount = np.minimum(total_excess * strength, movable)
            delta = np.zeros_like(source)
            for dy, dx in _NEIGHBORS:
                # Restrict both donors and receivers to the interior. The
                # scalar implementation applies the same tile-edge lock.
                y0 = max(1, 1 - dy)
                y1 = min(rows - 1, rows - 1 - dy)
                x0 = max(1, 1 - dx)
                x1 = min(columns - 1, columns - 1 - dx)
                if y0 >= y1 or x0 >= x1:
                    continue
                ny0, ny1 = y0 + dy, y1 + dy
                nx0, nx1 = x0 + dx, x1 + dx
                center = source[y0:y1, x0:x1]
                neighbor = source[ny0:ny1, nx0:nx1]
                distance = math.hypot(dx * sx, dy * sy)
                excess = np.maximum(
                    0.0, center - neighbor - tangent * distance
                )
                ratio = np.divide(
                    excess, total_excess[y0:y1, x0:x1],
                    out=np.zeros_like(excess),
                    where=total_excess[y0:y1, x0:x1] > 1e-12,
                )
                moved = amount[y0:y1, x0:x1] * ratio
                delta[y0:y1, x0:x1] -= moved
                delta[ny0:ny1, nx0:nx1] += moved

            source += delta
            if not np.isfinite(source).all():
                raise ValueError("Scree transport produced non-finite elevations")
            yield {
                "stage": "thermal",
                "progress": (iteration + 1) / float(iterations),
                "message": "Talus and scree redistribution (%d/%d)" % (iteration + 1, iterations),
            }
        source /= height_scale
        if numpy_input:
            return source.astype(height_grid.dtype, copy=False)
        return source.tolist()
    except ImportError:
        source = [[float(value) * height_scale for value in row] for row in height_grid]
        for iteration in range(iterations):
            delta = [[0.0] * columns for _ in range(rows)]
            for y in range(1, rows - 1):
                for x in range(1, columns - 1):
                    value = source[y][x]
                    lower = []
                    total_excess = 0.0
                    lowest = value
                    for dy, dx in _NEIGHBORS:
                        ny, nx = y + dy, x + dx
                        if not (1 <= ny < rows - 1 and 1 <= nx < columns - 1):
                            continue
                        neighbor = source[ny][nx]
                        lowest = min(lowest, neighbor)
                        distance = math.hypot(dx * sx, dy * sy)
                        excess = max(0.0, value - neighbor - tangent * distance)
                        if excess > 0.0:
                            lower.append((ny, nx, excess))
                            total_excess += excess
                    if total_excess <= 1e-12:
                        continue
                    amount = min(total_excess * strength, max(0.0, value - lowest) * 0.5)
                    if amount <= 0.0:
                        continue
                    for ny, nx, excess in lower:
                        moved = amount * excess / total_excess
                        delta[y][x] -= moved
                        delta[ny][nx] += moved
            source = [
                [source[y][x] + delta[y][x] for x in range(columns)]
                for y in range(rows)
            ]
            _finite_grid(source, "Scree transport output")
            yield {
                "stage": "thermal",
                "progress": (iteration + 1) / float(iterations),
                "message": "Talus and scree redistribution (%d/%d)" % (iteration + 1, iterations),
            }
        return [[value / height_scale for value in row] for row in source]


def apply_scree_transport(
    height_grid,
    spacing_x_studs,
    spacing_y_studs,
    *,
    talus_angle_degrees=34.0,
    strength=0.12,
    iterations=2,
    height_scale=1.0,
    progress=None,
):
    """Synchronous convenience wrapper around the cancellable scree iterator."""
    steps = iter_scree_transport(
        height_grid, spacing_x_studs, spacing_y_studs,
        talus_angle_degrees=talus_angle_degrees,
        strength=strength, iterations=iterations, height_scale=height_scale,
    )
    while True:
        try:
            update = next(steps)
        except StopIteration as completed:
            return completed.value
        if progress is not None:
            progress(float(update["progress"]), str(update["message"]))


def build_snow_ice_fields(
    temperature_grid,
    moisture_grid,
    slope_degrees_grid,
    aspect_degrees_grid=None,
    curvature_index_grid=None,
):
    """Estimate snow retention and perennial-ice suitability as 0..1 fields.

    Cold, moisture availability, north-facing exposure, concave accumulation
    zones and slope shedding are combined into a stable authoring heuristic.
    The result is not a seasonal weather or glacier mass-balance simulation.
    """
    rows = len(temperature_grid)
    columns = len(temperature_grid[0]) if rows else 0
    if rows < 2 or columns < 2:
        raise ValueError("Snow and ice analysis needs grids of at least 2 x 2")
    for label, grid in (
        ("moisture", moisture_grid), ("slope", slope_degrees_grid),
        ("aspect", aspect_degrees_grid), ("curvature", curvature_index_grid),
    ):
        if grid is not None and (
            len(grid) != rows or any(len(row) != columns for row in grid)
        ):
            raise ValueError("%s field must match the temperature grid" % label)
    _finite_grid(temperature_grid, "Temperature")
    _finite_grid(moisture_grid, "Moisture")
    _finite_grid(slope_degrees_grid, "Slope")
    if aspect_degrees_grid is not None:
        _finite_grid(aspect_degrees_grid, "Aspect")
    if curvature_index_grid is not None:
        _finite_grid(curvature_index_grid, "Curvature")

    try:
        import numpy as np
        temperature = np.asarray(temperature_grid, dtype=np.float64)
        moisture = np.clip(np.asarray(moisture_grid, dtype=np.float64), 0.0, 1.0)
        slope = np.maximum(0.0, np.asarray(slope_degrees_grid, dtype=np.float64))
        aspect = (
            np.asarray(aspect_degrees_grid, dtype=np.float64)
            if aspect_degrees_grid is not None else np.zeros_like(temperature)
        )
        curvature = (
            np.asarray(curvature_index_grid, dtype=np.float64)
            if curvature_index_grid is not None else np.zeros_like(temperature)
        )
        northness = np.cos(np.radians(aspect))
        cold = np.clip((0.52 - temperature) / 0.32, 0.0, 1.0)
        moisture_factor = 0.55 + 0.45 * moisture
        exposure_factor = (
            np.clip(1.0 + 0.18 * northness, 0.65, 1.2)
            if aspect_degrees_grid is not None else np.ones_like(temperature)
        )
        hollow_factor = 1.0 + 0.15 * np.maximum(curvature, 0.0)
        slope_retention = 1.0 - 0.55 * np.clip((slope - 35.0) / 45.0, 0.0, 1.0)
        snow = np.clip(
            cold * moisture_factor * exposure_factor * hollow_factor * slope_retention,
            0.0, 1.0,
        )
        glacier_temperature = np.clip((0.36 - temperature) / 0.24, 0.0, 1.0)
        glacier_slope = (
            0.70 + 0.30 * np.clip(slope / 8.0, 0.0, 1.0)
        ) * (1.0 - np.clip((slope - 43.0) / 28.0, 0.0, 1.0))
        ice = np.clip((snow - 0.60) / 0.40, 0.0, 1.0) * glacier_temperature * glacier_slope
        return {
            "snow_cover": snow.astype(np.float32, copy=False),
            "glacier_ice": ice.astype(np.float32, copy=False),
        }
    except ImportError:
        snow_grid, ice_grid = [], []
        for y in range(rows):
            snow_row, ice_row = [], []
            for x in range(columns):
                temperature = float(temperature_grid[y][x])
                moisture = max(0.0, min(1.0, float(moisture_grid[y][x])))
                slope = max(0.0, float(slope_degrees_grid[y][x]))
                aspect = (
                    float(aspect_degrees_grid[y][x])
                    if aspect_degrees_grid is not None else 0.0
                )
                curvature = (
                    float(curvature_index_grid[y][x])
                    if curvature_index_grid is not None else 0.0
                )
                northness = math.cos(math.radians(aspect))
                cold = max(0.0, min(1.0, (0.52 - temperature) / 0.32))
                moisture_factor = 0.55 + 0.45 * moisture
                exposure_factor = (
                    max(0.65, min(1.2, 1.0 + 0.18 * northness))
                    if aspect_degrees_grid is not None else 1.0
                )
                hollow_factor = 1.0 + 0.15 * max(curvature, 0.0)
                slope_retention = 1.0 - 0.55 * max(0.0, min(1.0, (slope - 35.0) / 45.0))
                snow = max(0.0, min(
                    1.0, cold * moisture_factor * exposure_factor
                    * hollow_factor * slope_retention,
                ))
                glacier_temperature = max(
                    0.0, min(1.0, (0.36 - temperature) / 0.24)
                )
                glacier_slope = (
                    0.70 + 0.30 * max(0.0, min(1.0, slope / 8.0))
                ) * (1.0 - max(0.0, min(1.0, (slope - 43.0) / 28.0)))
                ice = max(
                    0.0, min(1.0, (snow - 0.60) / 0.40)
                    * glacier_temperature * glacier_slope,
                )
                snow_row.append(snow)
                ice_row.append(ice)
            snow_grid.append(snow_row)
            ice_grid.append(ice_row)
        return {"snow_cover": snow_grid, "glacier_ice": ice_grid}


def simulate_snow_glacier(
    height_grid,
    temperature_grid,
    moisture_grid,
    spacing_x_studs,
    spacing_y_studs,
    *,
    years=12,
    annual_precipitation_m=1.4,
    temperature_min_c=-25.0,
    temperature_max_c=25.0,
    seasonal_temperature_amplitude_c=9.0,
    degree_day_factor_mm_c_day=3.0,
    firn_storage_mwe=2.5,
    ice_flow_scale=1.0,
    height_units_to_m=0.28,
    snow_density_kg_m3=350.0,
    ice_density_kg_m3=917.0,
    active_mask=None,
):
    """Run a bounded seasonal snowpack and shallow-ice mass-balance model.

    Temperature is supplied as the normalized 0..1 climate field produced by
    the biome system. Monthly snowfall is partitioned from precipitation by
    temperature, melt uses a positive-degree-day factor, old firn compacts to
    glacier ice, and ice moves down its own surface gradient using a
    shallow-ice flux approximation. Cell-edge fluxes are pairwise conservative
    and the simulation uses a closed ice boundary.

    Returned depths and thicknesses are metres. This is a useful deterministic
    process model for terrain authoring, not a calibrated regional climate
    prediction or a substitute for a full Stokes solver.
    """
    rows, columns = _shape(height_grid, "Cryosphere simulation")
    for label, field in (
        ("temperature", temperature_grid), ("moisture", moisture_grid),
        ("active mask", active_mask),
    ):
        if field is not None and (
            len(field) != rows or any(len(row) != columns for row in field)
        ):
            raise ValueError("%s must match the terrain dimensions" % label)
        if field is not None:
            _finite_grid(field, label)
    _finite_grid(height_grid, "Cryosphere elevation")
    sx = float(spacing_x_studs) * float(height_units_to_m)
    sy = float(spacing_y_studs) * float(height_units_to_m)
    years = int(years)
    precipitation = float(annual_precipitation_m)
    minimum_temp = float(temperature_min_c)
    maximum_temp = float(temperature_max_c)
    seasonal_amplitude = float(seasonal_temperature_amplitude_c)
    degree_day = float(degree_day_factor_mm_c_day)
    firn_capacity = float(firn_storage_mwe)
    flow_scale = float(ice_flow_scale)
    snow_density = float(snow_density_kg_m3)
    ice_density = float(ice_density_kg_m3)
    parameters = (
        sx, sy, precipitation, minimum_temp, maximum_temp,
        seasonal_amplitude, degree_day, firn_capacity, flow_scale,
        snow_density, ice_density,
    )
    if not all(math.isfinite(value) for value in parameters):
        raise ValueError("Cryosphere simulation parameters must be finite")
    if sx <= 0.0 or sy <= 0.0:
        raise ValueError("Cryosphere sample spacing must be positive")
    if not 1 <= years <= 100:
        raise ValueError("Cryosphere simulation years must be from 1 to 100")
    if precipitation < 0.0 or minimum_temp >= maximum_temp:
        raise ValueError("Cryosphere precipitation and temperature range are invalid")
    if seasonal_amplitude < 0.0 or not 0.0 <= degree_day <= 20.0:
        raise ValueError("Cryosphere seasonal amplitude or degree-day factor is invalid")
    if firn_capacity <= 0.0 or not 0.0 <= flow_scale <= 10.0:
        raise ValueError("Firn storage and glacier flow scale are invalid")
    if snow_density <= 0.0 or ice_density <= 0.0 or snow_density >= ice_density:
        raise ValueError("Snow and ice densities must be positive and snow must be less dense than ice")

    cell_area = sx * sy
    # Glen's-law-like shallow-ice coefficient expressed for metres and years.
    # Flux is capped per edge to maintain stability at coarse sample spacing.
    flow_coefficient = 2.0e-5 * flow_scale
    try:
        import numpy as np
        terrain = np.asarray(height_grid, dtype=np.float64) * float(height_units_to_m)
        normalized_temperature = np.clip(
            np.asarray(temperature_grid, dtype=np.float64), 0.0, 1.0
        )
        moisture = np.clip(
            np.asarray(moisture_grid, dtype=np.float64), 0.0, 1.0
        )
        mean_temperature = (
            minimum_temp + normalized_temperature * (maximum_temp - minimum_temp)
        )
        active = (
            np.ones((rows, columns), dtype=bool)
            if active_mask is None
            else np.asarray(active_mask, dtype=np.float64) > 0.0
        )
        annual_precipitation = np.where(
            active, precipitation * (0.25 + 1.5 * moisture), 0.0
        )
        snow_water = np.zeros((rows, columns), dtype=np.float64)
        ice = np.zeros_like(snow_water)
        snowfall_total = 0.0
        melt_total = 0.0
        for year in range(years):
            for month in range(12):
                seasonal = -math.cos(2.0 * math.pi * (month + 0.5) / 12.0)
                monthly_temperature = mean_temperature + seasonal * seasonal_amplitude
                monthly_precipitation = (
                    annual_precipitation * (1.0 + 0.25 * seasonal) / 12.0
                )
                snow_fraction = np.clip((1.0 - monthly_temperature) / 5.0, 0.0, 1.0)
                snowfall = monthly_precipitation * snow_fraction
                snow_water += snowfall
                snowfall_total += float(snowfall.sum()) * cell_area
                melt = (
                    degree_day * np.maximum(monthly_temperature, 0.0)
                    * (365.0 / 12.0) / 1000.0
                )
                snow_melt = np.minimum(snow_water, melt)
                snow_water -= snow_melt
                ice_melt_water = np.maximum(0.0, melt - snow_melt)
                ice_melt_water = np.minimum(ice_melt_water, ice * (ice_density / 1000.0))
                ice -= ice_melt_water * (1000.0 / ice_density)
                melt_total += float((snow_melt + ice_melt_water).sum()) * cell_area

                compacted_water = np.maximum(
                    0.0, snow_water - firn_capacity
                ) * 0.12
                snow_water -= compacted_water
                ice += compacted_water * (1000.0 / ice_density)

            if flow_coefficient > 0.0 and ice.max() > 1.0e-6:
                surface = terrain + ice
                delta = np.zeros_like(ice)
                # East/west interfaces are processed once, with the outer
                # sample ring excluded so adjacent tiles retain identical ice.
                difference = surface[1:-1, 1:-2] - surface[1:-1, 2:-1]
                mean_ice = 0.5 * (ice[1:-1, 1:-2] + ice[1:-1, 2:-1])
                flux = flow_coefficient * np.power(mean_ice, 5.0) * np.power(
                    np.abs(difference) / sx, 3.0
                )
                flux = np.where(
                    active[1:-1, 1:-2] & active[1:-1, 2:-1], flux, 0.0
                )
                donor = np.where(
                    difference >= 0.0, ice[1:-1, 1:-2], ice[1:-1, 2:-1]
                )
                volume = np.minimum(flux * sy, donor * cell_area * 0.20)
                moved = volume / cell_area
                signed = np.where(difference >= 0.0, -moved, moved)
                delta[1:-1, 1:-2] += signed
                delta[1:-1, 2:-1] -= signed

                # North/south pairs use the same locked perimeter.
                difference = surface[1:-2, 1:-1] - surface[2:-1, 1:-1]
                mean_ice = 0.5 * (ice[1:-2, 1:-1] + ice[2:-1, 1:-1])
                flux = flow_coefficient * np.power(mean_ice, 5.0) * np.power(
                    np.abs(difference) / sy, 3.0
                )
                flux = np.where(
                    active[1:-2, 1:-1] & active[2:-1, 1:-1], flux, 0.0
                )
                donor = np.where(
                    difference >= 0.0, ice[1:-2, 1:-1], ice[2:-1, 1:-1]
                )
                volume = np.minimum(flux * sx, donor * cell_area * 0.20)
                moved = volume / cell_area
                signed = np.where(difference >= 0.0, -moved, moved)
                delta[1:-2, 1:-1] += signed
                delta[2:-1, 1:-1] -= signed
                ice = np.maximum(0.0, ice + delta)

        if not np.isfinite(snow_water).all() or not np.isfinite(ice).all():
            raise ValueError("Cryosphere simulation produced non-finite values")
        snow_depth = snow_water * (1000.0 / snow_density)
        stored = float((snow_water + ice * (ice_density / 1000.0)).sum()) * cell_area
        input_volume = snowfall_total
        balance_error = input_volume - stored - melt_total
        return {
            "snow_water_equivalent_m": snow_water.astype(np.float32),
            "snow_depth_m": snow_depth.astype(np.float32),
            "glacier_ice_thickness_m": ice.astype(np.float32),
            "snowfall_water_equivalent_m3": input_volume,
            "meltwater_m3": melt_total,
            "stored_water_equivalent_m3": stored,
            "mass_balance_error_m3": balance_error,
            "simulated_years": years,
        }
    except ImportError:
        terrain = [
            [float(value) * float(height_units_to_m) for value in row]
            for row in height_grid
        ]
        mean_temperature = [
            [
                minimum_temp + max(0.0, min(1.0, float(temperature_grid[y][x])))
                * (maximum_temp - minimum_temp)
                for x in range(columns)
            ]
            for y in range(rows)
        ]
        active = [
            [
                active_mask is None or float(active_mask[y][x]) > 0.0
                for x in range(columns)
            ]
            for y in range(rows)
        ]
        annual_precipitation = [
            [
                precipitation * (0.25 + 1.5 * max(0.0, min(1.0, float(moisture_grid[y][x]))))
                if active[y][x] else 0.0
                for x in range(columns)
            ]
            for y in range(rows)
        ]
        snow_water = [[0.0] * columns for _ in range(rows)]
        ice = [[0.0] * columns for _ in range(rows)]
        snowfall_total = 0.0
        melt_total = 0.0
        for _year in range(years):
            for month in range(12):
                seasonal = -math.cos(2.0 * math.pi * (month + 0.5) / 12.0)
                for y in range(rows):
                    for x in range(columns):
                        temperature = mean_temperature[y][x] + seasonal * seasonal_amplitude
                        snowfall = (
                            annual_precipitation[y][x] * (1.0 + 0.25 * seasonal)
                            / 12.0 * max(0.0, min(1.0, (1.0 - temperature) / 5.0))
                        )
                        snow_water[y][x] += snowfall
                        snowfall_total += snowfall * cell_area
                        melt = degree_day * max(temperature, 0.0) * (365.0 / 12.0) / 1000.0
                        snow_melt = min(snow_water[y][x], melt)
                        snow_water[y][x] -= snow_melt
                        ice_melt = min(
                            max(0.0, melt - snow_melt),
                            ice[y][x] * ice_density / 1000.0,
                        )
                        ice[y][x] -= ice_melt * 1000.0 / ice_density
                        melt_total += (snow_melt + ice_melt) * cell_area
                        compacted = max(0.0, snow_water[y][x] - firn_capacity) * 0.12
                        snow_water[y][x] -= compacted
                        ice[y][x] += compacted * 1000.0 / ice_density
            if flow_coefficient > 0.0:
                delta = [[0.0] * columns for _ in range(rows)]
                surface = [
                    [terrain[y][x] + ice[y][x] for x in range(columns)]
                    for y in range(rows)
                ]
                for y in range(1, rows - 1):
                    for x in range(1, columns - 1):
                        for dy, dx, spacing, edge_length in (
                            (0, 1, sx, sy), (1, 0, sy, sx)
                        ):
                            ny, nx = y + dy, x + dx
                            if (
                                ny >= rows - 1 or nx >= columns - 1
                                or not active[y][x] or not active[ny][nx]
                            ):
                                continue
                            difference = surface[y][x] - surface[ny][nx]
                            if abs(difference) <= 1.0e-12:
                                continue
                            mean_ice = 0.5 * (ice[y][x] + ice[ny][nx])
                            flux = (
                                flow_coefficient * mean_ice ** 5
                                * (abs(difference) / spacing) ** 3
                            )
                            donor = ice[y][x] if difference >= 0.0 else ice[ny][nx]
                            moved = min(
                                flux * edge_length / cell_area,
                                donor * 0.20,
                            )
                            if difference >= 0.0:
                                delta[y][x] -= moved
                                delta[ny][nx] += moved
                            else:
                                delta[y][x] += moved
                                delta[ny][nx] -= moved
                ice = [
                    [max(0.0, ice[y][x] + delta[y][x]) for x in range(columns)]
                    for y in range(rows)
                ]
        stored = sum(
            sum(snow_water[y][x] + ice[y][x] * ice_density / 1000.0 for x in range(columns))
            for y in range(rows)
        ) * cell_area
        return {
            "snow_water_equivalent_m": snow_water,
            "snow_depth_m": [
                [value * 1000.0 / snow_density for value in row]
                for row in snow_water
            ],
            "glacier_ice_thickness_m": ice,
            "snowfall_water_equivalent_m3": snowfall_total,
            "meltwater_m3": melt_total,
            "stored_water_equivalent_m3": stored,
            "mass_balance_error_m3": snowfall_total - stored - melt_total,
            "simulated_years": years,
        }
