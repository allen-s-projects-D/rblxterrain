# SPDX-License-Identifier: MIT
"""Priority-flood, multiple-flow-direction drainage and channel carving."""
import heapq
import math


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
    """Distribute runoff to every lower filled neighbor using slope-weighted flow."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    accumulation = [[1.0] * width for _ in range(height)]
    order = sorted(
        range(width * height),
        key=lambda index: filled[index // width][index % width],
        reverse=True,
    )
    for index in order:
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
                lower.append((ny, nx, weight))
                total_weight += weight
        if not lower:
            parent = receiver[y][x]
            if parent >= 0:
                ny, nx = divmod(parent, width)
                accumulation[ny][nx] += accumulation[y][x]
            continue
        amount = accumulation[y][x]
        for ny, nx, weight in lower:
            accumulation[ny][nx] += amount * (weight / total_weight)
    return accumulation


def apply_river_carving(grid, strength=0.035, threshold_ratio=0.002, bank_width=1.6):
    """Carve a deterministic drainage network using priority-flood MFD routing.

    Closed depressions are routed to the boundary for flow accumulation; the
    original heightfield is never raised. Runoff is split among lower filled
    neighbors, producing tributaries rather than a single brittle D8 tree.
    """
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 3 or height < 3 or strength <= 0:
        return grid
    if any(len(row) != width for row in grid):
        raise ValueError("River carving requires a rectangular heightfield")
    strength = max(0.0, min(0.2, float(strength)))
    threshold_ratio = max(0.0001, min(0.1, float(threshold_ratio)))
    bank_width = max(0.25, min(8.0, float(bank_width)))
    filled, receiver = _priority_flood(grid)
    accumulation = _multiple_flow_accumulation(grid, filled, receiver)
    count = width * height
    threshold = max(4.0, count * threshold_ratio)
    log_scale = max(1.0, math.log1p(count / threshold))
    carve = [[0.0] * width for _ in range(height)]
    for y in range(height):
        for x in range(width):
            flow = accumulation[y][x]
            if flow <= threshold or float(grid[y][x]) <= 0.0:
                continue
            strength_factor = min(1.0, math.log1p(flow / threshold) / log_scale)
            carve[y][x] = strength * strength_factor
    # A small bank response broadens only high-accumulation channels. It is
    # computed from the untouched carve field so row order cannot affect output.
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
    for y in range(height):
        for x in range(width):
            grid[y][x] = max(0.0, float(grid[y][x]) - carve[y][x])
    return grid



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
    return {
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
