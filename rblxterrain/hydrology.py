# SPDX-License-Identifier: MIT
"""Priority-flood, multiple-flow-direction drainage and channel carving."""
import heapq
import math

from .cache import get_or_compute, get_cached, store_cached


_NEIGHBORS = (
    (-1, -1, math.sqrt(2.0)), (0, -1, 1.0), (1, -1, math.sqrt(2.0)),
    (-1, 0, 1.0), (1, 0, 1.0),
    (-1, 1, math.sqrt(2.0)), (0, 1, 1.0), (1, 1, math.sqrt(2.0)),
)


def _priority_flood(grid):
    """Fill closed depressions for drainage routing without changing source heights."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    filled = [[float("inf")] * width for _ in range(height)]
    receiver = [[-1] * width for _ in range(height)]
    visited = [[False] * width for _ in range(height)]
    queue = []
    for y in range(height):
        for x in (0, width - 1):
            if not visited[y][x]:
                visited[y][x] = True
                filled[y][x] = float(grid[y][x])
                heapq.heappush(queue, (filled[y][x], y, x))
    for x in range(1, width - 1):
        for y in (0, height - 1):
            if not visited[y][x]:
                visited[y][x] = True
                filled[y][x] = float(grid[y][x])
                heapq.heappush(queue, (filled[y][x], y, x))
    epsilon = 1e-9
    while queue:
        level, y, x = heapq.heappop(queue)
        for ox, oy, _ in _NEIGHBORS:
            nx, ny = x + ox, y + oy
            if nx < 0 or nx >= width or ny < 0 or ny >= height or visited[ny][nx]:
                continue
            visited[ny][nx] = True
            source = float(grid[ny][nx])
            next_level = max(source, level + epsilon)
            filled[ny][nx] = next_level
            receiver[ny][nx] = y * width + x
            heapq.heappush(queue, (next_level, ny, nx))
    return filled, receiver


def _multiple_flow_accumulation(grid, filled, receiver):
    """Distribute runoff over lower neighbors using a memory-bounded DAG traversal.

    Lower-neighbor edges are calculated twice instead of materialized for every
    cell, keeping the watershed solver usable on large heightfields. Flat-filled
    depressions fall back to their Priority-Flood parent edge.
    """
    height = len(grid)
    width = len(grid[0]) if height else 0
    count = width * height
    accumulation = [1.0] * count
    indegree = [0] * count

    def targets_for(index):
        x, y = index % width, index // width
        current = filled[y][x]
        lower = []
        total_weight = 0.0
        for ox, oy, distance in _NEIGHBORS:
            nx, ny = x + ox, y + oy
            if nx < 0 or nx >= width or ny < 0 or ny >= height:
                continue
            difference = current - filled[ny][nx]
            if difference <= 0.0:
                continue
            weight = (difference / distance) ** 1.1
            if weight > 0.0:
                lower.append((ny * width + nx, weight))
                total_weight += weight
        if lower and total_weight > 0.0:
            return [
                (target, weight / total_weight)
                for target, weight in lower
            ]
        parent = receiver[y][x]
        return [(int(parent), 1.0)] if parent >= 0 else ()

    for index in range(count):
        for target, _weight in targets_for(index):
            indegree[target] += 1

    ready = [index for index, degree in enumerate(indegree) if degree == 0]
    heapq.heapify(ready)
    processed = 0
    while ready:
        index = heapq.heappop(ready)
        processed += 1
        amount = accumulation[index]
        for target, weight in targets_for(index):
            accumulation[target] += amount * weight
            indegree[target] -= 1
            if indegree[target] == 0:
                heapq.heappush(ready, target)
    if processed != count:
        raise RuntimeError("MFD drainage graph contains a cycle")
    return [
        [accumulation[y * width + x] for x in range(width)]
        for y in range(height)
    ]



def _cached_drainage_fields(grid):
    """Reuse deterministic Priority-Flood and MFD outputs for an unchanged field."""
    def compute():
        filled, receiver = _priority_flood(grid)
        accumulation = _multiple_flow_accumulation(grid, filled, receiver)
        return filled, receiver, accumulation
    return get_or_compute("priority-flood-mfd-v1", grid, compute)


def _priority_flood_steps(grid, batch_cells=4096):
    """Incremental Priority-Flood for cooperative Blender generation."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    filled = [[float("inf")] * width for _ in range(height)]
    receiver = [[-1] * width for _ in range(height)]
    visited = [[False] * width for _ in range(height)]
    queue = []
    for y in range(height):
        for x in (0, width - 1):
            if not visited[y][x]:
                visited[y][x] = True
                filled[y][x] = float(grid[y][x])
                heapq.heappush(queue, (filled[y][x], y, x))
    for x in range(1, width - 1):
        for y in (0, height - 1):
            if not visited[y][x]:
                visited[y][x] = True
                filled[y][x] = float(grid[y][x])
                heapq.heappush(queue, (filled[y][x], y, x))
    epsilon = 1e-9
    processed = 0
    total = max(1, width * height)
    while queue:
        level, y, x = heapq.heappop(queue)
        processed += 1
        for ox, oy, _distance in _NEIGHBORS:
            nx, ny = x + ox, y + oy
            if nx < 0 or nx >= width or ny < 0 or ny >= height or visited[ny][nx]:
                continue
            visited[ny][nx] = True
            source = float(grid[ny][nx])
            next_level = max(source, level + epsilon)
            filled[ny][nx] = next_level
            receiver[ny][nx] = y * width + x
            heapq.heappush(queue, (next_level, ny, nx))
        if processed % max(1, int(batch_cells)) == 0 or processed == total:
            yield {
                "stage": "drainage", "progress": min(1.0, processed / float(total)),
                "message": "Priority-Flood drainage (%d/%d cells)" % (processed, total),
            }
    return filled, receiver


def _multiple_flow_accumulation_steps(grid, filled, receiver, batch_cells=4096):
    """Incremental memory-bounded MFD DAG traversal."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    count = width * height
    accumulation = [1.0] * count
    indegree = [0] * count

    def targets_for(index):
        x, y = index % width, index // width
        current = filled[y][x]
        lower = []
        total_weight = 0.0
        for ox, oy, distance in _NEIGHBORS:
            nx, ny = x + ox, y + oy
            if nx < 0 or nx >= width or ny < 0 or ny >= height:
                continue
            difference = current - filled[ny][nx]
            if difference <= 0.0:
                continue
            weight = (difference / distance) ** 1.1
            if weight > 0.0:
                lower.append((ny * width + nx, weight))
                total_weight += weight
        if lower and total_weight > 0.0:
            return [(target, weight / total_weight) for target, weight in lower]
        parent = receiver[y][x]
        return [(int(parent), 1.0)] if parent >= 0 else ()

    batch_cells = max(1, int(batch_cells))
    for index in range(count):
        for target, _weight in targets_for(index):
            indegree[target] += 1
        if (index + 1) % batch_cells == 0 or index == count - 1:
            yield {
                "stage": "drainage", "progress": 0.5 * (index + 1) / float(count),
                "message": "Building MFD receiver graph (%d/%d cells)" % (index + 1, count),
            }

    ready = [index for index, degree in enumerate(indegree) if degree == 0]
    heapq.heapify(ready)
    processed = 0
    while ready:
        index = heapq.heappop(ready)
        processed += 1
        amount = accumulation[index]
        for target, weight in targets_for(index):
            accumulation[target] += amount * weight
            indegree[target] -= 1
            if indegree[target] == 0:
                heapq.heappush(ready, target)
        if processed % batch_cells == 0 or processed == count:
            yield {
                "stage": "drainage", "progress": 0.5 + 0.5 * processed / float(count),
                "message": "Accumulating drainage (%d/%d cells)" % (processed, count),
            }
    if processed != count:
        raise RuntimeError("MFD drainage graph contains a cycle")
    return [
        [accumulation[y * width + x] for x in range(width)]
        for y in range(height)
    ]


def _iter_cached_drainage_fields(grid):
    """Yield drainage progress and cache the full-precision result."""
    namespace = "priority-flood-mfd-v1"
    cached = get_cached(namespace, grid)
    if cached is not None:
        yield {
            "stage": "drainage", "progress": 1.0,
            "message": "Reused cached Priority-Flood and MFD fields",
        }
        return cached
    filled, receiver = yield from _priority_flood_steps(grid)
    accumulation = yield from _multiple_flow_accumulation_steps(grid, filled, receiver)
    result = (filled, receiver, accumulation)
    store_cached(namespace, grid, result)
    return result


def iter_river_carving(grid, strength=0.035, threshold_ratio=0.002, bank_width=1.6):
    """Yield progress while calculating and applying a deterministic MFD river field."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 3 or height < 3 or strength <= 0:
        return grid
    if any(len(row) != width for row in grid):
        raise ValueError("River carving requires a rectangular heightfield")
    strength = max(0.0, min(0.2, float(strength)))
    threshold_ratio = max(0.0001, min(0.1, float(threshold_ratio)))
    bank_width = max(0.25, min(8.0, float(bank_width)))
    filled, receiver, accumulation = yield from _iter_cached_drainage_fields(grid)
    count = width * height
    threshold = max(4.0, count * threshold_ratio)
    log_scale = max(1.0, math.log1p(count / threshold))
    carve = [[0.0] * width for _ in range(height)]
    batch_rows = max(1, min(32, 262144 // max(1, width)))
    for y in range(height):
        for x in range(width):
            flow = accumulation[y][x]
            if flow <= threshold or float(grid[y][x]) <= 0.0:
                continue
            strength_factor = min(1.0, math.log1p(flow / threshold) / log_scale)
            carve[y][x] = strength * strength_factor
        if (y + 1) % batch_rows == 0 or y == height - 1:
            yield {
                "stage": "drainage", "progress": 0.70 + 0.10 * (y + 1) / float(height),
                "message": "Building river channel field (%d/%d rows)" % (y + 1, height),
            }
    original = [list(row) for row in carve]
    for y in range(height):
        for x in range(width):
            amount = original[y][x]
            if amount <= 0.0:
                continue
            for oy in range(-1, 2):
                ny = y + oy
                if ny < 0 or ny >= height:
                    continue
                for ox in range(-1, 2):
                    nx = x + ox
                    if nx < 0 or nx >= width or (ox == 0 and oy == 0):
                        continue
                    distance = math.sqrt(ox * ox + oy * oy)
                    weight = math.exp(-distance / bank_width)
                    carve[ny][nx] = max(carve[ny][nx], amount * weight * 0.28)
        if (y + 1) % batch_rows == 0 or y == height - 1:
            yield {
                "stage": "drainage", "progress": 0.80 + 0.10 * (y + 1) / float(height),
                "message": "Broadening river banks (%d/%d rows)" % (y + 1, height),
            }
    for y in range(height):
        for x in range(width):
            grid[y][x] = max(0.0, float(grid[y][x]) - carve[y][x])
        if (y + 1) % batch_rows == 0 or y == height - 1:
            yield {
                "stage": "drainage", "progress": 0.90 + 0.10 * (y + 1) / float(height),
                "message": "Applying river valleys (%d/%d rows)" % (y + 1, height),
            }
    return grid


def apply_river_carving(grid, strength=0.035, threshold_ratio=0.002, bank_width=1.6, progress=None):
    """Synchronous compatibility wrapper around the cancellable river iterator."""
    steps = iter_river_carving(grid, strength, threshold_ratio, bank_width)
    while True:
        try:
            update = next(steps)
        except StopIteration as completed:
            return completed.value
        if progress is not None:
            progress(float(update["progress"]), str(update["message"]))



STUDS_TO_METERS = 0.28
MAX_SURFACE_HYDROLOGY_STEPS = 2048
MAX_SURFACE_HYDROLOGY_CELL_STEPS = 4000000


def simulate_2d_surface_hydrology(
    grid,
    spacing_x_studs,
    spacing_z_studs,
    rainfall_mm_per_hour=25.0,
    infiltration_mm_per_hour=2.0,
    duration_seconds=300.0,
    time_step_seconds=15.0,
    manning_roughness=0.035,
    sediment_capacity=0.15,
    erosion_rate_mm_per_hour=2.0,
    deposition_rate_mm_per_hour=2.0,
    open_boundary=True,
    outlet_elevation_studs=None,
    return_water_grid=False,
):
    """Simulate 2D rainfall-runoff, overland flow and sediment exchange.

    The model uses a conservative finite-volume water balance over the complete
    rectangular heightfield. Surface gradients drive four-neighbour shallow
    overland flow using the Manning wide-channel approximation. Sediment moves
    with water fluxes; capacity-limited erosion and deposition modify the bed.

    Elevation and horizontal spacing use Blender/Roblox studs; water depth and
    sediment solid volume use SI metres and cubic metres. One stud is 0.28 m.
    This is an explicit authoring-scale surface-flow model, not a full
    Navier-Stokes solver or a calibrated watershed forecast.
    """
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 3 or columns < 3 or any(len(row) != columns for row in grid):
        raise ValueError("2D surface hydrology requires a rectangular heightfield of at least 3 x 3")
    if rows * columns > MAX_SURFACE_HYDROLOGY_CELL_STEPS:
        raise ValueError("Heightfield exceeds the 2D hydrology cell budget; select fewer tiles or lower resolution")
    elevations = [[float(value) for value in row] for row in grid]
    if not all(math.isfinite(value) for row in elevations for value in row):
        raise ValueError("2D hydrology heightfield contains non-finite elevations")

    spacing_x = float(spacing_x_studs) * STUDS_TO_METERS
    spacing_z = float(spacing_z_studs) * STUDS_TO_METERS
    rainfall = float(rainfall_mm_per_hour)
    infiltration = float(infiltration_mm_per_hour)
    duration = float(duration_seconds)
    maximum_dt = float(time_step_seconds)
    roughness = float(manning_roughness)
    capacity_factor = float(sediment_capacity)
    erosion_rate = float(erosion_rate_mm_per_hour) / 1000.0
    deposition_rate = float(deposition_rate_mm_per_hour) / 1000.0
    numeric = (
        spacing_x, spacing_z, rainfall, infiltration, duration, maximum_dt,
        roughness, capacity_factor, erosion_rate, deposition_rate,
    )
    if not all(math.isfinite(value) for value in numeric):
        raise ValueError("2D hydrology parameters must be finite")
    if spacing_x <= 0.0 or spacing_z <= 0.0:
        raise ValueError("2D hydrology sample spacing must be positive")
    if rainfall < 0.0 or infiltration < 0.0 or duration <= 0.0 or maximum_dt <= 0.0:
        raise ValueError("Rainfall and infiltration cannot be negative; duration and time step must be positive")
    if not 0.005 <= roughness <= 0.2:
        raise ValueError("Manning roughness must be in the range 0.005 to 0.2")
    if not 0.0 <= capacity_factor <= 2.0 or erosion_rate < 0.0 or deposition_rate < 0.0:
        raise ValueError("Sediment capacity must be in [0, 2] and erosion/deposition rates cannot be negative")
    steps = int(math.ceil(duration / maximum_dt))
    if steps < 1 or steps > MAX_SURFACE_HYDROLOGY_STEPS:
        raise ValueError("2D hydrology requires 1 to %d time steps" % MAX_SURFACE_HYDROLOGY_STEPS)
    if rows * columns * steps > MAX_SURFACE_HYDROLOGY_CELL_STEPS:
        raise ValueError(
            "2D hydrology exceeds its %d cell-step budget; increase the time step or reduce duration/resolution"
            % MAX_SURFACE_HYDROLOGY_CELL_STEPS
        )

    cell_area = spacing_x * spacing_z
    cell_width_x = spacing_z
    cell_width_z = spacing_x
    water = [[0.0] * columns for _ in range(rows)]
    sediment = [[0.0] * columns for _ in range(rows)]
    outlet_level = (
        min(value for row in elevations for value in row) * STUDS_TO_METERS
        if outlet_elevation_studs is None
        else float(outlet_elevation_studs) * STUDS_TO_METERS
    )
    if not math.isfinite(outlet_level):
        raise ValueError("Outlet elevation must be finite")

    rain_rate = rainfall / 1000.0 / 3600.0
    infiltration_rate = infiltration / 1000.0 / 3600.0
    total_input = 0.0
    total_infiltrated = 0.0
    total_outlet = 0.0
    total_eroded = 0.0
    total_deposited = 0.0
    total_sediment_exported = 0.0
    maximum_depth = 0.0
    flowed_cells = set()
    changed_cells = set()
    remaining_time = duration

    for _step in range(steps):
        dt = min(maximum_dt, remaining_time)
        remaining_time = max(0.0, remaining_time - dt)
        for z in range(rows):
            for x in range(columns):
                added = rain_rate * cell_area * dt
                water[z][x] += added
                total_input += added
                removed = min(water[z][x], infiltration_rate * cell_area * dt)
                water[z][x] -= removed
                total_infiltrated += removed
                maximum_depth = max(maximum_depth, water[z][x] / cell_area)

        surface = [
            [
                elevations[z][x] * STUDS_TO_METERS + water[z][x] / cell_area
                for x in range(columns)
            ]
            for z in range(rows)
        ]
        fluxes = []
        fluxes_by_source = {}
        requested_outflow = [[0.0] * columns for _ in range(rows)]
        max_local_slope = [[0.0] * columns for _ in range(rows)]

        def add_flux(source_z, source_x, target_z, target_x, edge_length, edge_width, slope):
            depth = water[source_z][source_x] / cell_area
            if depth <= 1.0e-8 or slope <= 1.0e-10:
                return
            velocity = (1.0 / roughness) * (depth ** (2.0 / 3.0)) * math.sqrt(slope)
            volume = velocity * depth * edge_width * dt
            if volume <= 1.0e-14:
                return
            fluxes.append((source_z, source_x, target_z, target_x, volume))
            fluxes_by_source.setdefault((source_z, source_x), []).append(
                (target_z, target_x, volume)
            )
            requested_outflow[source_z][source_x] += volume
            max_local_slope[source_z][source_x] = max(
                max_local_slope[source_z][source_x], slope
            )
            flowed_cells.add((source_z, source_x))

        # Each internal east/south face is processed once and directed from
        # higher water surface to lower water surface.
        for z in range(rows):
            for x in range(columns):
                for dz, dx, edge_length, edge_width in (
                    (0, 1, spacing_x, cell_width_x),
                    (1, 0, spacing_z, cell_width_z),
                ):
                    nz, nx = z + dz, x + dx
                    if nz >= rows or nx >= columns:
                        continue
                    difference = surface[z][x] - surface[nz][nx]
                    if abs(difference) <= 1.0e-12:
                        continue
                    if difference > 0.0:
                        add_flux(z, x, nz, nx, edge_length, edge_width, difference / edge_length)
                    else:
                        add_flux(nz, nx, z, x, edge_length, edge_width, -difference / edge_length)

        # Open borders discharge toward a fixed exterior stage. Closed borders
        # retain all water and are useful for basin-fill studies.
        if open_boundary:
            for z in range(rows):
                for x in range(columns):
                    boundary_faces = []
                    if x == 0:
                        boundary_faces.append((spacing_x * 0.5, cell_width_x))
                    if x == columns - 1:
                        boundary_faces.append((spacing_x * 0.5, cell_width_x))
                    if z == 0:
                        boundary_faces.append((spacing_z * 0.5, cell_width_z))
                    if z == rows - 1:
                        boundary_faces.append((spacing_z * 0.5, cell_width_z))
                    for edge_length, edge_width in boundary_faces:
                        difference = surface[z][x] - outlet_level
                        if difference > 1.0e-12:
                            add_flux(z, x, -1, -1, edge_length, edge_width, difference / edge_length)

        # Limit total outgoing face flux per cell to available water. Incoming
        # flux is intentionally applied next step, keeping the update stable.
        incoming_water = [[0.0] * columns for _ in range(rows)]
        outgoing_water = [[0.0] * columns for _ in range(rows)]
        outlet_step = 0.0
        for z, x, tz, tx, requested in fluxes:
            available = water[z][x]
            total_requested = requested_outflow[z][x]
            scale = min(1.0, available / total_requested) if total_requested > 0 else 0.0
            volume = requested * scale
            outgoing_water[z][x] += volume
            if tz < 0:
                outlet_step += volume
            else:
                incoming_water[tz][tx] += volume
        next_water = [[0.0] * columns for _ in range(rows)]
        for z in range(rows):
            for x in range(columns):
                next_water[z][x] = max(
                    0.0, water[z][x] - outgoing_water[z][x] + incoming_water[z][x]
                )
        water = next_water
        total_outlet += outlet_step

        # Soil is represented as mobile solid volume. Erosion/deposition update
        # both the terrain elevation and the sediment ledger in the same cell.
        sediment_after_exchange = [[sediment[z][x] for x in range(columns)] for z in range(rows)]
        for z in range(rows):
            for x in range(columns):
                outflow = outgoing_water[z][x]
                load = sediment[z][x]
                slope = max_local_slope[z][x]
                capacity = capacity_factor * outflow * math.sqrt(max(slope, 0.0))
                if outflow > 0.0 and load < capacity and erosion_rate > 0.0:
                    amount = min(
                        capacity - load,
                        erosion_rate * dt / 3600.0 * cell_area,
                    )
                    if amount > 0.0:
                        elevations[z][x] -= amount / cell_area / STUDS_TO_METERS
                        load += amount
                        total_eroded += amount
                        changed_cells.add((z, x))
                elif load > capacity and deposition_rate > 0.0:
                    amount = min(
                        load - capacity,
                        deposition_rate * dt / 3600.0 * cell_area,
                    )
                    if amount > 0.0:
                        elevations[z][x] += amount / cell_area / STUDS_TO_METERS
                        load -= amount
                        total_deposited += amount
                        changed_cells.add((z, x))
                sediment_after_exchange[z][x] = max(0.0, load)

        next_sediment = [[0.0] * columns for _ in range(rows)]
        for z in range(rows):
            for x in range(columns):
                available_water = water[z][x] + outgoing_water[z][x] - incoming_water[z][x]
                # Reconstruct the donor's pre-flux water depth. Sediment is
                # advected in proportion to that donor's outgoing water volume.
                outgoing = outgoing_water[z][x]
                if outgoing <= 0.0 or available_water <= 1.0e-14:
                    next_sediment[z][x] += sediment_after_exchange[z][x]
                    continue
                fraction = min(1.0, outgoing / available_water)
                mobile = sediment_after_exchange[z][x] * fraction
                next_sediment[z][x] += sediment_after_exchange[z][x] - mobile
                total_requested = requested_outflow[z][x]
                if total_requested <= 0.0:
                    continue
                scale = min(
                    1.0,
                    (water[z][x] + outgoing_water[z][x] - incoming_water[z][x]) /
                    total_requested
                )
                for target_z, target_x, requested in fluxes_by_source.get((z, x), ()):
                    volume_fraction = requested * scale / outgoing
                    transported = mobile * volume_fraction
                    if target_z < 0:
                        total_sediment_exported += transported
                    else:
                        next_sediment[target_z][target_x] += transported
        sediment = next_sediment

    for z in range(rows):
        for x in range(columns):
            grid[z][x] = elevations[z][x]
    water_stored = sum(sum(row) for row in water)
    sediment_stored = sum(sum(row) for row in sediment)
    water_balance = total_input - total_infiltrated - total_outlet - water_stored
    sediment_balance = total_eroded - total_deposited - total_sediment_exported - sediment_stored
    tolerance = max(1.0e-8, total_input * 1.0e-8)
    if abs(water_balance) > tolerance:
        raise RuntimeError("2D hydrology water balance failed by %.12g m³" % water_balance)
    sediment_tolerance = max(1.0e-8, total_eroded * 1.0e-8)
    if abs(sediment_balance) > sediment_tolerance:
        raise RuntimeError("2D hydrology sediment balance failed by %.12g m³" % sediment_balance)
    result = {
        "steps": steps,
        "cell_count": rows * columns,
        "duration_seconds": duration,
        "water_input_m3": total_input,
        "water_infiltrated_m3": total_infiltrated,
        "water_outlet_m3": total_outlet,
        "water_stored_m3": water_stored,
        "water_balance_error_m3": water_balance,
        "sediment_eroded_m3": total_eroded,
        "sediment_deposited_m3": total_deposited,
        "sediment_exported_m3": total_sediment_exported,
        "sediment_stored_m3": sediment_stored,
        "sediment_balance_error_m3": sediment_balance,
        "maximum_water_depth_m": maximum_depth,
        "flowed_cell_count": len(flowed_cells),
        "eroded_or_deposited_cell_count": len(changed_cells),
        "open_boundary": bool(open_boundary),
    }
    if return_water_grid:
        result["water_depth_grid_m"] = [
            [water[z][x] / cell_area for x in range(columns)]
            for z in range(rows)
        ]
        result["water_surface_grid_studs"] = [
            [
                elevations[z][x]
                + (water[z][x] / cell_area) / STUDS_TO_METERS
                for x in range(columns)
            ]
            for z in range(rows)
        ]
    return result


def analyze_watersheds(grid):
    """Return deterministic D8 watersheds, basin IDs, flow accumulation and stream order."""
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 3 or columns < 3 or any(len(row) != columns for row in grid):
        raise ValueError("Watershed analysis requires a rectangular heightfield of at least 3 x 3")
    elevations = [[float(value) for value in row] for row in grid]
    if not all(math.isfinite(value) for row in elevations for value in row):
        raise ValueError("Watershed analysis requires finite elevations")

    filled, flood_receiver, mfd_accumulation = _cached_drainage_fields(elevations)
    count = rows * columns
    receivers = [-1] * count
    directions = [[-1] * columns for _ in range(rows)]
    direction_lookup = {(ox, oy): index for index, (ox, oy, _d) in enumerate(_NEIGHBORS)}

    for y in range(rows):
        for x in range(columns):
            index = y * columns + x
            if x == 0 or x == columns - 1 or y == 0 or y == rows - 1:
                continue
            best = None
            best_slope = -1.0
            for ox, oy, distance in _NEIGHBORS:
                nx, ny = x + ox, y + oy
                drop = filled[y][x] - filled[ny][nx]
                if drop <= 0.0:
                    continue
                slope = drop / distance
                candidate = (ny * columns + nx, ox, oy)
                if (
                    slope > best_slope + 1e-15
                    or (abs(slope - best_slope) <= 1e-15 and
                        (best is None or candidate[0] < best[0]))
                ):
                    best_slope, best = slope, candidate
            if best is None:
                parent = flood_receiver[y][x]
                if parent >= 0:
                    py, px = divmod(parent, columns)
                    best = (parent, px - x, py - y)
            if best is not None:
                receivers[index] = int(best[0])
                directions[y][x] = direction_lookup.get((best[1], best[2]), -1)

    import heapq
    indegree = [0] * count
    for target in receivers:
        if target >= 0:
            indegree[target] += 1
    ready = [index for index, degree in enumerate(indegree) if degree == 0]
    heapq.heapify(ready)
    processed = 0
    accumulation = [1.0] * count
    stream_order = [1] * count
    maximum_upstream_order = [0] * count
    maximum_upstream_count = [0] * count
    while ready:
        index = heapq.heappop(ready)
        processed += 1
        if maximum_upstream_order[index] > 0:
            stream_order[index] = maximum_upstream_order[index] + (
                1 if maximum_upstream_count[index] >= 2 else 0
            )
        target = receivers[index]
        if target >= 0:
            accumulation[target] += accumulation[index]
            upstream_order = stream_order[index]
            if upstream_order > maximum_upstream_order[target]:
                maximum_upstream_order[target] = upstream_order
                maximum_upstream_count[target] = 1
            elif upstream_order == maximum_upstream_order[target]:
                maximum_upstream_count[target] += 1
            indegree[target] -= 1
            if indegree[target] == 0:
                heapq.heappush(ready, target)
    if processed != count:
        raise RuntimeError("Watershed D8 receiver graph contains a cycle")

    outlet_for = [-1] * count
    for index in range(count):
        if outlet_for[index] >= 0:
            continue
        path = []
        current = index
        while outlet_for[current] < 0 and receivers[current] >= 0:
            path.append(current)
            current = receivers[current]
        outlet = current if receivers[current] < 0 else outlet_for[current]
        outlet_for[current] = outlet
        for item in reversed(path):
            outlet_for[item] = outlet

    terminal_indices = sorted(set(outlet_for))
    outlet_ids = {index: number + 1 for number, index in enumerate(terminal_indices)}
    basin_ids = [
        [outlet_ids[outlet_for[y * columns + x]] for x in range(columns)]
        for y in range(rows)
    ]
    accumulation_grid = [
        [accumulation[y * columns + x] for x in range(columns)]
        for y in range(rows)
    ]
    stream_order_grid = [
        [stream_order[y * columns + x] for x in range(columns)]
        for y in range(rows)
    ]
    mfd_grid = [[float(value) for value in row] for row in mfd_accumulation]
    outlets = []
    for index in terminal_indices:
        y, x = divmod(index, columns)
        outlets.append({
            "basin_id": outlet_ids[index], "x": x, "y": y,
            "area_cells": float(accumulation[index]),
            "stream_order": int(stream_order[index]),
        })
    outlets.sort(key=lambda item: (-item["area_cells"], item["basin_id"]))
    return {
        "width": columns, "height": rows, "filled_grid": filled,
        "receivers": receivers, "flow_directions": directions,
        "accumulation": accumulation_grid, "mfd_accumulation": mfd_grid,
        "stream_order": stream_order_grid, "basin_ids": basin_ids,
        "outlets": outlets, "basin_count": len(outlets),
    }


def trace_downstream(analysis, start_x, start_y, max_steps=None):
    """Trace a sample downstream to its boundary outlet as (x, y) cell pairs."""
    width, height = int(analysis["width"]), int(analysis["height"])
    x, y = int(start_x), int(start_y)
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError("Downstream start cell is outside the analysed heightfield")
    receivers = analysis["receivers"]
    limit = height * width if max_steps is None else max(1, int(max_steps))
    path, visited = [], set()
    current = y * width + x
    while current >= 0 and len(path) < limit:
        if current in visited:
            raise RuntimeError("Watershed receiver graph contains a cycle")
        visited.add(current)
        cy, cx = divmod(current, width)
        path.append((cx, cy))
        current = int(receivers[current])
    if current >= 0:
        raise RuntimeError("Downstream path exceeded its safe traversal limit")
    return path


def extract_river_network(
    analysis,
    minimum_accumulation_cells=24,
    minimum_order=1,
    basin_id=None,
    mandatory_paths=None,
):
    """Extract connected channel reaches; confluences split reaches but share endpoints.

    ``mandatory_paths`` may contain traced D8 cell paths, such as a lake spillway.
    Those cells are included even when they do not meet the normal flow threshold.
    """
    width, height = int(analysis["width"]), int(analysis["height"])
    minimum_accumulation = float(minimum_accumulation_cells)
    minimum_order = int(minimum_order)
    if not math.isfinite(minimum_accumulation) or minimum_accumulation < 1.0:
        raise ValueError("Minimum river accumulation must be at least one cell")
    if minimum_order < 1 or minimum_order > 32:
        raise ValueError("Minimum Strahler order must be from 1 to 32")
    accumulation, orders, basins = (
        analysis["accumulation"], analysis["stream_order"], analysis["basin_ids"]
    )
    receivers = analysis["receivers"]
    channel = [False] * (width * height)
    upstream_count = [0] * (width * height)
    for y in range(height):
        for x in range(width):
            if (float(accumulation[y][x]) >= minimum_accumulation
                    and int(orders[y][x]) >= minimum_order
                    and (basin_id is None or int(basins[y][x]) == int(basin_id))):
                channel[y * width + x] = True
    for path in mandatory_paths or ():
        previous = None
        for cell in path:
            if len(cell) != 2:
                raise ValueError("Mandatory hydrology paths must contain (x, y) cell pairs")
            x, y = int(cell[0]), int(cell[1])
            if not (0 <= x < width and 0 <= y < height):
                raise ValueError("Mandatory hydrology path contains an out-of-range cell")
            index = y * width + x
            if basin_id is not None and int(basins[y][x]) != int(basin_id):
                raise ValueError("Mandatory hydrology path leaves the selected watershed basin")
            if previous is not None and int(receivers[previous]) != index:
                raise ValueError("Mandatory hydrology path must follow the D8 downstream receiver graph")
            channel[index] = True
            previous = index
    channel_cells = [index for index, included in enumerate(channel) if included]
    for index in channel_cells:
        target = int(receivers[index])
        if target >= 0 and channel[target]:
            upstream_count[target] += 1

    starts = [
        index for index in channel_cells
        if upstream_count[index] != 1 or receivers[index] < 0
        or not channel[int(receivers[index])]
    ]
    starts.sort(key=lambda index: (
        -float(accumulation[index // width][index % width]), index
    ))
    visited, reaches = set(), []
    for start in starts:
        if start in visited:
            continue
        path = [start]
        current = start
        while True:
            target = int(receivers[current])
            if target < 0 or not channel[target]:
                break
            if upstream_count[target] != 1:
                path.append(target)
                break
            if target in visited:
                break
            path.append(target)
            current = target
        if len(path) >= 2:
            for item in path:
                if item == path[-1] and upstream_count[item] > 1:
                    continue
                visited.add(item)
            cells = [(item % width, item // width) for item in path]
            reaches.append({
                "id": "reach_%04d" % (len(reaches) + 1),
                "cells": cells,
                "upstream_count": int(upstream_count[path[0]]),
                "downstream_cell": list(cells[-1]),
                "basin_id": int(basins[cells[0][1]][cells[0][0]]),
                "maximum_accumulation_cells": max(
                    float(accumulation[y][x]) for x, y in cells
                ),
                "stream_order": max(int(orders[y][x]) for x, y in cells),
            })

    for start in channel_cells:
        if start in visited:
            continue
        cells = [
            cell for cell in trace_downstream(
                analysis, start % width, start // width
            ) if channel[cell[1] * width + cell[0]]
        ]
        if len(cells) >= 2:
            reaches.append({
                "id": "reach_%04d" % (len(reaches) + 1),
                "cells": cells, "upstream_count": int(upstream_count[start]),
                "downstream_cell": list(cells[-1]),
                "basin_id": int(basins[cells[0][1]][cells[0][0]]),
                "maximum_accumulation_cells": max(
                    float(accumulation[y][x]) for x, y in cells
                ),
                "stream_order": max(int(orders[y][x]) for x, y in cells),
            })
            visited.update(cell[1] * width + cell[0] for cell in cells)

    reaches.sort(key=lambda item: (
        item["basin_id"], -item["stream_order"],
        -item["maximum_accumulation_cells"],
        item["cells"][0][1], item["cells"][0][0],
    ))
    for index, reach in enumerate(reaches, 1):
        reach["id"] = "reach_%04d" % index
    return {
        "reaches": reaches,
        "channel_cell_count": len(channel_cells),
        "confluence_count": sum(1 for index in channel_cells if upstream_count[index] > 1),
        "headwater_count": sum(1 for index in channel_cells if upstream_count[index] == 0),
        "maximum_order": max((reach["stream_order"] for reach in reaches), default=0),
    }


def carve_river_network(
    grid, reaches, spacing_x_studs, spacing_y_studs, vertical_range_studs,
    *, channel_width_studs=10.0, channel_depth_studs=5.0,
    valley_width_studs=96.0, valley_depth_studs=12.0,
):
    """Carve channel beds and broad valleys around extracted D8 reaches.

    Overlapping tributaries/confluences are combined into a maximum cut field
    and applied once per terrain sample, preventing repeated depth subtraction
    where several channel shoulders overlap.
    """
    rows, columns = len(grid), len(grid[0]) if grid else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in grid):
        raise ValueError("River-network carving needs a rectangular heightfield")
    sx, sy = float(spacing_x_studs), float(spacing_y_studs)
    vertical = float(vertical_range_studs)
    width, depth = float(channel_width_studs), float(channel_depth_studs)
    valley_width, valley_depth = float(valley_width_studs), float(valley_depth_studs)
    numeric = (sx, sy, vertical, width, depth, valley_width, valley_depth)
    if not all(math.isfinite(value) for value in numeric) or min(sx, sy, vertical) <= 0:
        raise ValueError("River-network dimensions and scales must be finite and positive")
    if min(width, depth, valley_width, valley_depth) < 0 or width <= 0 or valley_width < width:
        raise ValueError("River channel/valley widths and depths are invalid")
    maximum_order = max((int(reach.get("stream_order", 1)) for reach in reaches), default=1)
    removal_grid = [[0.0 for _ in range(columns)] for _ in range(rows)]
    for reach in reaches:
        cells = reach.get("cells", ())
        if len(cells) < 2:
            continue
        order_scale = min(
            2.5,
            1.0 + 0.22 * (max(1, int(reach.get("stream_order", 1))) - 1),
        )
        reach_width, reach_depth = width * order_scale, depth * order_scale
        reach_valley_width = valley_width * order_scale
        reach_valley_depth = valley_depth * min(1.8, order_scale)
        for first, second in zip(cells, cells[1:]):
            ax, ay = float(first[0]) * sx, float(first[1]) * sy
            bx, by = float(second[0]) * sx, float(second[1]) * sy
            dx, dy = bx - ax, by - ay
            length_sq = dx * dx + dy * dy
            if length_sq <= 1e-12:
                continue
            radius = reach_valley_width * 0.5
            x0 = max(0, int(math.floor((min(ax, bx) - radius) / sx)))
            x1 = min(columns - 1, int(math.ceil((max(ax, bx) + radius) / sx)))
            y0 = max(0, int(math.floor((min(ay, by) - radius) / sy)))
            y1 = min(rows - 1, int(math.ceil((max(ay, by) + radius) / sy)))
            for y in range(y0, y1 + 1):
                pz = y * sy
                for x in range(x0, x1 + 1):
                    px = x * sx
                    amount = max(
                        0.0,
                        min(1.0, ((px-ax)*dx + (pz-ay)*dy) / length_sq),
                    )
                    distance = math.hypot(px-(ax+amount*dx), pz-(ay+amount*dy))
                    if distance > radius:
                        continue
                    channel_factor = max(
                        0.0, 1.0-distance/max(reach_width*0.5, 1e-6)
                    ) ** 2
                    valley_factor = math.exp(
                        -2.75 * (distance/max(radius, 1e-6)) ** 2
                    )
                    removal = (
                        reach_depth * channel_factor
                        + reach_valley_depth * valley_factor
                    )
                    if removal > removal_grid[y][x]:
                        removal_grid[y][x] = removal
    changed_cells = 0
    total_carve = 0.0
    for y in range(rows):
        for x in range(columns):
            removal = removal_grid[y][x]
            if removal <= 0.0:
                continue
            grid[y][x] = float(grid[y][x]) - removal
            changed_cells += 1
            total_carve += removal
    return {
        "changed_cells": changed_cells,
        "total_carve_studs_sample": total_carve,
        "maximum_order": maximum_order,
        "river_reach_count": len(reaches),
    }


def _coastal_distance_field(
    grid, sea_level_studs, spacing_x_studs, spacing_y_studs,
    boundary_is_shore=False,
):
    """Distance from land samples to the nearest shoreline, restricted to land."""
    import heapq
    rows, columns = len(grid), len(grid[0]) if grid else 0
    sx, sy, sea = float(spacing_x_studs), float(spacing_y_studs), float(sea_level_studs)
    distances = [[float("inf")] * columns for _ in range(rows)]
    queue = []
    neighbors = ((-1, 0, sx), (1, 0, sx), (0, -1, sy), (0, 1, sy))
    for y in range(rows):
        for x in range(columns):
            if float(grid[y][x]) <= sea:
                continue
            touches_boundary = (
                bool(boundary_is_shore)
                and (x == 0 or x == columns - 1 or y == 0 or y == rows - 1)
            )
            if touches_boundary or any(
                0 <= x+ox < columns and 0 <= y+oy < rows
                and float(grid[y+oy][x+ox]) <= sea
                for ox, oy, _ in neighbors
            ):
                distances[y][x] = 0.0
                heapq.heappush(queue, (0.0, y, x))
    while queue:
        distance, y, x = heapq.heappop(queue)
        if distance != distances[y][x]:
            continue
        for ox, oy, step in neighbors:
            nx, ny = x+ox, y+oy
            if not (0 <= nx < columns and 0 <= ny < rows):
                continue
            if float(grid[ny][nx]) <= sea:
                continue
            candidate = distance + step
            if candidate < distances[ny][nx]:
                distances[ny][nx] = candidate
                heapq.heappush(queue, (candidate, ny, nx))
    return distances


def apply_coastal_shaping(
    grid, spacing_x_studs, spacing_y_studs, sea_level_studs,
    *, beach_width_studs=48.0, beach_height_studs=2.0,
    tidal_flat_width_studs=36.0, tidal_flat_depth_studs=1.25,
    cliff_band_width_studs=24.0, cliff_lip_height_studs=18.0,
    island_spacing_studs=900.0, island_radius_studs=72.0,
    island_peak_height_studs=28.0, island_seed=42, generate_islands=True,
    origin_x_studs=0.0, origin_y_studs=0.0, boundary_is_shore=False,
):
    """Shape beaches, shallow tidal shelves, cliff lips and seeded offshore islets."""
    rows, columns = len(grid), len(grid[0]) if grid else 0
    if rows < 3 or columns < 3 or any(len(row) != columns for row in grid):
        raise ValueError("Coastal shaping requires a rectangular heightfield of at least 3 x 3")
    sx, sy, sea = float(spacing_x_studs), float(spacing_y_studs), float(sea_level_studs)
    beach_width, beach_height = float(beach_width_studs), float(beach_height_studs)
    tidal_width, tidal_depth = float(tidal_flat_width_studs), float(tidal_flat_depth_studs)
    cliff_width, cliff_lip = float(cliff_band_width_studs), float(cliff_lip_height_studs)
    island_spacing, island_radius = float(island_spacing_studs), float(island_radius_studs)
    island_peak = float(island_peak_height_studs)
    numeric = (
        sx, sy, sea, beach_width, beach_height, tidal_width, tidal_depth,
        cliff_width, cliff_lip, island_spacing, island_radius, island_peak,
    )
    if not all(math.isfinite(value) for value in numeric) or min(sx, sy) <= 0:
        raise ValueError("Coastal shaping values must be finite and sample spacing positive")
    if min(beach_width, tidal_width, cliff_width, island_spacing, island_radius) < 0:
        raise ValueError("Coastal widths and island spacing cannot be negative")
    if min(beach_height, tidal_depth, cliff_lip, island_peak) < 0:
        raise ValueError("Coastal elevation values cannot be negative")

    origin_x = float(origin_x_studs)
    origin_y = float(origin_y_studs)
    if not math.isfinite(origin_x) or not math.isfinite(origin_y):
        raise ValueError("Coastal world origin must be finite")
    distances = _coastal_distance_field(
        grid, sea, sx, sy, boundary_is_shore=bool(boundary_is_shore)
    )
    changed = set()
    for y in range(rows):
        for x in range(columns):
            value = float(grid[y][x])
            distance = distances[y][x]
            if not math.isfinite(distance):
                continue
            if beach_width > 0.0 and distance <= beach_width:
                t = max(0.0, min(1.0, distance / beach_width))
                smooth = t*t*(3.0-2.0*t)
                target = sea + beach_height*smooth
                blend = 0.8*(1.0-smooth) + 0.35*smooth
                revised = value*(1.0-blend) + target*blend
                if abs(revised-value) > 1e-9:
                    grid[y][x] = revised
                    changed.add((x, y))
            if cliff_width > 0.0 and cliff_lip > 0.0:
                center = beach_width + cliff_width*0.5
                band = math.exp(
                    -2.5*((distance-center)/max(cliff_width*0.5, 1e-6))**2
                )
                if band > 0.01:
                    grid[y][x] = float(grid[y][x]) + cliff_lip*band
                    changed.add((x, y))

    if tidal_width > 0.0 and tidal_depth > 0.0:
        for y in range(rows):
            for x in range(columns):
                if float(grid[y][x]) >= sea:
                    continue
                nearest = float("inf")
                for oy in (-1, 0, 1):
                    for ox in (-1, 0, 1):
                        nx, ny = x+ox, y+oy
                        if 0 <= nx < columns and 0 <= ny < rows:
                            nearest = min(nearest, distances[ny][nx])
                if math.isfinite(nearest) and nearest <= tidal_width:
                    target = sea - tidal_depth * (
                        0.35 + 0.65*nearest/max(tidal_width, 1e-6)
                    )
                    if float(grid[y][x]) < target:
                        grid[y][x] = target
                        changed.add((x, y))

    islands = []
    if generate_islands and island_spacing > 0.0 and island_radius > 0.0 and island_peak > 0.0:
        rx = max(1, int(math.ceil(island_radius/sx)))
        ry = max(1, int(math.ceil(island_radius/sy)))
        world_max_x = origin_x + (columns - 1) * sx
        world_max_y = origin_y + (rows - 1) * sy
        first_lattice_x = math.floor(origin_x / island_spacing) - 1
        last_lattice_x = math.ceil(world_max_x / island_spacing) + 1
        first_lattice_y = math.floor(origin_y / island_spacing) - 1
        last_lattice_y = math.ceil(world_max_y / island_spacing) + 1
        for lattice_y in range(first_lattice_y, last_lattice_y + 1):
            for lattice_x in range(first_lattice_x, last_lattice_x + 1):
                token = (
                    lattice_x*73856093 ^ lattice_y*19349663 ^ int(island_seed)*83492791
                ) & 0xFFFFFFFF
                token ^= token >> 13
                token = (token*1274126177) & 0xFFFFFFFF
                jitter_x = ((token & 0xFFFF)/65535.0 - 0.5)*0.5
                jitter_y = (((token >> 16) & 0xFFFF)/65535.0 - 0.5)*0.5
                world_cx = (lattice_x + 0.5 + jitter_x) * island_spacing
                world_cy = (lattice_y + 0.5 + jitter_y) * island_spacing
                cx = int(round((world_cx - origin_x) / sx))
                cy = int(round((world_cy - origin_y) / sy))
                if not (
                    -rx <= cx <= columns - 1 + rx
                    and -ry <= cy <= rows - 1 + ry
                ):
                    continue
                sample_x = max(0, min(columns - 1, cx))
                sample_y = max(0, min(rows - 1, cy))
                base = float(grid[sample_y][sample_x])
                if not sea-island_peak*1.25 <= base <= sea-1.0:
                    continue
                islands.append((cx, cy))
                for y in range(max(0, cy-ry), min(rows, cy+ry+1)):
                    for x in range(max(0, cx-rx), min(columns, cx+rx+1)):
                        distance = math.hypot((x-cx)*sx, (y-cy)*sy)
                        if distance > island_radius*2.2:
                            continue
                        mound = island_peak*math.exp(-2.5*(distance/island_radius)**2)
                        if mound > 1e-8:
                            grid[y][x] = float(grid[y][x]) + mound
                            changed.add((x, y))
    return {
        "changed_cells": len(changed),
        "beach_cells": sum(
            1 for row in distances for value in row
            if math.isfinite(value) and value <= beach_width
        ),
        "tidal_flat_depth_studs": tidal_depth,
        "cliff_lip_height_studs": cliff_lip,
        "offshore_islands": len(islands),
        "island_centers": islands,
    }
