# SPDX-License-Identifier: MIT
"""Bounded performance helpers for large terrain authoring sessions."""
import math
import sys
import time


DEFAULT_MAX_GENERATION_VERTICES = 1100000
ADAPTIVE_SAMPLE_SPACING = {
    "PREVIEW": 256.0,
    "AUTHORING": 64.0,
    "DETAIL": 16.0,
}


def resolve_resolution(width, depth, manual_resolution, mode="MANUAL",
                       max_vertices=DEFAULT_MAX_GENERATION_VERTICES):
    """Return an odd square mesh resolution, adapting density to world size."""
    width, depth = float(width), float(depth)
    if not all(math.isfinite(value) and value > 0.0 for value in (width, depth)):
        raise ValueError("World dimensions must be positive and finite")
    mode = str(mode).upper()
    if mode == "MANUAL":
        requested = int(manual_resolution)
        if requested < 3:
            raise ValueError("Manual terrain resolution must be at least 3")
        resolution = requested + (1 if requested % 2 == 0 else 0)
    elif mode in ADAPTIVE_SAMPLE_SPACING:
        spacing = ADAPTIVE_SAMPLE_SPACING[mode]
        resolution = int(math.ceil(max(width, depth) / spacing)) + 1
        resolution = max(17, resolution)
        if resolution % 2 == 0:
            resolution += 1
    else:
        raise ValueError("Unknown terrain resolution mode: " + mode)
    max_vertices = int(max_vertices)
    if max_vertices < 9:
        raise ValueError("Generation vertex budget must be at least 9")
    maximum = int(math.floor(math.sqrt(max_vertices)))
    if maximum % 2 == 0:
        maximum -= 1
    maximum = max(3, maximum)
    if resolution > maximum:
        resolution = maximum
    return resolution


def estimate_generation_memory(samples_x, samples_z, numpy_available=True, calibration_ratio=1.0):
    """Conservative peak-RAM estimate for field evaluation and Blender mesh data.

    This is a planning estimate, not a measurement of Blender's allocator.
    Python-list fallback storage is deliberately budgeted more generously.
    """
    calibration_ratio = float(calibration_ratio)
    if not math.isfinite(calibration_ratio) or not 0.5 <= calibration_ratio <= 8.0:
        raise ValueError("Memory calibration ratio must be finite and between 0.5 and 8")
    nx, nz = int(samples_x), int(samples_z)
    if nx < 2 or nz < 2:
        raise ValueError("Terrain sample dimensions must each be at least 2")
    samples = nx * nz
    cells = (nx - 1) * (nz - 1)
    # Numeric scratch covers active layers, morphology, physical snow/firn/ice
    # state, glacier-flow buffers and the two-material surface solver's
    # climate, geology, soil, vegetation and blend intermediates.
    numeric_bytes = 256 if numpy_available else 640
    heightfield_bytes = samples * (4 if numpy_available else 32)
    numeric_scratch_bytes = samples * numeric_bytes
    # Blender mesh vertices, quads, attributes, paint and Python construction lists.
    mesh_bytes = samples * 192 + cells * 96
    construction_bytes = samples * 160 + cells * 120
    total = heightfield_bytes + numeric_scratch_bytes + mesh_bytes + construction_bytes
    return {
        "samples_x": nx,
        "samples_z": nz,
        "vertices": samples,
        "quads": cells,
        "heightfield_bytes": heightfield_bytes,
        "numeric_scratch_bytes": numeric_scratch_bytes,
        "mesh_bytes": mesh_bytes,
        "construction_bytes": construction_bytes,
        "estimated_peak_bytes": total,
        "estimated_peak_mb": total / (1024.0 * 1024.0),
        "calibration_ratio": calibration_ratio,
        "calibrated_peak_bytes": int(math.ceil(total * calibration_ratio)),
        "calibrated_peak_mb": (total * calibration_ratio) / (1024.0 * 1024.0),
        "numpy_available": bool(numpy_available),
        "is_estimate": True,
    }



def _normalize_peak_rss(value, platform):
    value = int(value)
    return value if platform == "darwin" else value * 1024


def process_memory_snapshot():
    """Return best-effort current and peak process RSS in bytes."""
    result = {
        "rss_bytes": None, "peak_rss_bytes": None,
        "measurement_source": "unavailable", "timestamp": time.time(),
    }
    try:
        import psutil
        result["rss_bytes"] = int(psutil.Process().memory_info().rss)
        result["measurement_source"] = "psutil"
    except (ImportError, OSError, AttributeError):
        pass
    try:
        import resource
        result["peak_rss_bytes"] = _normalize_peak_rss(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, sys.platform
        )
        result["measurement_source"] = (
            "resource" if result["measurement_source"] == "unavailable"
            else "psutil+resource"
        )
    except (ImportError, OSError, AttributeError, ValueError):
        pass
    return result


class ProcessMemorySampler:
    """Sample process RSS around a generation/export operation."""

    def __init__(self):
        self.started_at = time.perf_counter()
        self.baseline = process_memory_snapshot()
        self.peak_sampled_rss_bytes = self.baseline.get("rss_bytes") or 0
        self.peak_process_high_water_bytes = self.baseline.get("peak_rss_bytes") or 0
        self.sample_count = 0
        self.last = self.baseline

    def sample(self):
        current = process_memory_snapshot()
        rss = current.get("rss_bytes")
        high_water = current.get("peak_rss_bytes")
        if rss is not None:
            self.peak_sampled_rss_bytes = max(self.peak_sampled_rss_bytes, int(rss))
        if high_water is not None:
            self.peak_process_high_water_bytes = max(
                self.peak_process_high_water_bytes, int(high_water)
            )
        self.last = current
        self.sample_count += 1
        return current

    def finish(self):
        self.sample()
        baseline_rss = self.baseline.get("rss_bytes")
        sampled_growth = (
            max(0, self.peak_sampled_rss_bytes - int(baseline_rss))
            if baseline_rss is not None and self.peak_sampled_rss_bytes else None
        )
        baseline_high_water = self.baseline.get("peak_rss_bytes")
        high_water_growth = (
            max(0, self.peak_process_high_water_bytes - int(baseline_high_water))
            if baseline_high_water is not None and self.peak_process_high_water_bytes else None
        )
        growth_values = [
            value for value in (sampled_growth, high_water_growth)
            if value is not None
        ]
        growth = max(growth_values) if growth_values else None
        absolute_peaks = [
            value for value in (
                self.peak_sampled_rss_bytes,
                self.peak_process_high_water_bytes,
            ) if value
        ]
        return {
            "elapsed_seconds": max(0.0, time.perf_counter() - self.started_at),
            "baseline_rss_bytes": baseline_rss,
            "peak_rss_bytes": max(absolute_peaks) if absolute_peaks else None,
            "peak_sampled_rss_bytes": self.peak_sampled_rss_bytes or None,
            "peak_process_high_water_bytes": self.peak_process_high_water_bytes or None,
            "observed_growth_bytes": growth,
            "sampled_rss_growth_bytes": sampled_growth,
            "high_water_growth_bytes": high_water_growth,
            "measurement_source": self.last.get("measurement_source", "unavailable"),
            "sample_count": self.sample_count,
            "is_measurement": growth is not None,
        }


def calibrate_memory_ratio(previous_ratio, estimate_bytes, observed_growth_bytes,
                           minimum=0.75, maximum=8.0, smoothing=0.25):
    """Move the per-user multiplier toward observed/estimated RAM usage."""
    previous = float(previous_ratio)
    if not math.isfinite(previous):
        previous = 1.0
    previous = max(0.5, min(8.0, previous))
    estimate = int(estimate_bytes)
    observed = None if observed_growth_bytes is None else int(observed_growth_bytes)
    if estimate <= 0 or observed is None or observed <= 0:
        return previous
    target = max(float(minimum), min(float(maximum), observed / float(estimate)))
    alpha = max(0.0, min(1.0, float(smoothing)))
    return max(0.5, min(8.0, previous * (1.0 - alpha) + target * alpha))


def adaptive_sample_indices(grid, maximum_samples, axis="X"):
    """Choose preview indices more densely around gradients and curvature."""
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in grid):
        raise ValueError("Adaptive preview requires a rectangular grid of at least 2x2")
    axis = str(axis).upper()
    if axis not in ("X", "Z"):
        raise ValueError("Preview axis must be X or Z")
    length = columns if axis == "X" else rows
    count = min(length, max(2, int(maximum_samples)))
    if count >= length:
        return list(range(length))
    importance = [0.0] * length
    if axis == "X":
        for index in range(length):
            total = samples = 0
            for row in grid:
                value = float(row[index])
                if index > 0:
                    total += abs(value - float(row[index - 1]))
                    samples += 1
                if index + 1 < length:
                    total += abs(float(row[index + 1]) - value)
                    samples += 1
                if 0 < index < length - 1:
                    total += 2.0 * abs(float(row[index - 1]) - 2.0 * value + float(row[index + 1]))
                    samples += 1
            importance[index] = total / max(1, samples)
    else:
        for index in range(length):
            total = samples = 0
            for column in range(columns):
                value = float(grid[index][column])
                if index > 0:
                    total += abs(value - float(grid[index - 1][column])
                    )
                    samples += 1
                if index + 1 < length:
                    total += abs(float(grid[index + 1][column]) - value)
                    samples += 1
                if 0 < index < length - 1:
                    total += 2.0 * abs(float(grid[index - 1][column]) - 2.0 * value + float(grid[index + 1][column]))
                    samples += 1
            importance[index] = total / max(1, samples)
    mean = sum(importance) / float(length)
    weights = [1.0 + math.sqrt(value / max(mean, 1e-12)) for value in importance]
    cumulative = [0.0]
    for weight in weights:
        cumulative.append(cumulative[-1] + weight)
    selected = {0, length - 1}
    total_weight = cumulative[-1]
    for slot in range(1, count - 1):
        target = total_weight * slot / float(count - 1)
        low, high = 0, length
        while low < high:
            middle = (low + high) // 2
            if cumulative[middle + 1] < target:
                low = middle + 1
            else:
                high = middle
        selected.add(max(0, min(length - 1, low)))
    while len(selected) < count:
        ordered = sorted(selected)
        left, right = max(zip(ordered[:-1], ordered[1:]), key=lambda pair: pair[1] - pair[0])
        candidate = (left + right) // 2
        if candidate in selected or right - left <= 1:
            break
        selected.add(candidate)
    return sorted(selected)




def adaptive_sample_indices_flat(values, samples_x, samples_z, maximum_samples, axis="X"):
    """Flat-array counterpart for Blender vertex buffers; avoids Python grid copies."""
    nx, nz = int(samples_x), int(samples_z)
    if nx < 2 or nz < 2 or len(values) != nx * nz:
        raise ValueError("Flat adaptive preview buffer does not match its sample dimensions")
    axis = str(axis).upper()
    if axis not in ("X", "Z"):
        raise ValueError("Preview axis must be X or Z")
    length = nx if axis == "X" else nz
    count = min(length, max(2, int(maximum_samples)))
    if count >= length:
        return list(range(length))
    importance = [0.0] * length
    for index in range(length):
        total = 0.0
        samples = 0
        if axis == "X":
            for z in range(nz):
                value = float(values[z * nx + index])
                if index > 0:
                    total += abs(value - float(values[z * nx + index - 1]))
                    samples += 1
                if index + 1 < nx:
                    total += abs(float(values[z * nx + index + 1]) - value)
                    samples += 1
                if 0 < index < nx - 1:
                    total += 2.0 * abs(float(values[z * nx + index - 1]) - 2.0 * value + float(values[z * nx + index + 1]))
                    samples += 1
        else:
            for x in range(nx):
                value = float(values[index * nx + x])
                if index > 0:
                    total += abs(value - float(values[(index - 1) * nx + x]))
                    samples += 1
                if index + 1 < nz:
                    total += abs(float(values[(index + 1) * nx + x]) - value)
                    samples += 1
                if 0 < index < nz - 1:
                    total += 2.0 * abs(float(values[(index - 1) * nx + x]) - 2.0 * value + float(values[(index + 1) * nx + x]))
                    samples += 1
        importance[index] = total / max(1, samples)
    mean = sum(importance) / float(length)
    weights = [1.0 + math.sqrt(value / max(mean, 1e-12)) for value in importance]
    cumulative = [0.0]
    for weight in weights:
        cumulative.append(cumulative[-1] + weight)
    selected = {0, length - 1}
    for slot in range(1, count - 1):
        target = cumulative[-1] * slot / float(count - 1)
        low, high = 0, length
        while low < high:
            middle = (low + high) // 2
            if cumulative[middle + 1] < target:
                low = middle + 1
            else:
                high = middle
        selected.add(max(0, min(length - 1, low)))
    while len(selected) < count:
        ordered = sorted(selected)
        left, right = max(zip(ordered[:-1], ordered[1:]), key=lambda pair: pair[1] - pair[0])
        candidate = (left + right) // 2
        if candidate in selected or right - left <= 1:
            break
        selected.add(candidate)
    return sorted(selected)

def validate_tile_boundaries(tiles, tolerance=1.0e-4):
    """Compare touching tile edges without allocating data for unrelated pairs.

    Tile mappings contain grid, origin_x/origin_y, width and depth. Returns
    diagnostics for shared edges, including sample-lattice compatibility.
    """
    tolerance = float(tolerance)
    if not math.isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("Tile boundary tolerance must be finite and non-negative")
    prepared = []
    for index, tile in enumerate(tiles):
        grid = tile.get("grid")
        rows = len(grid) if grid is not None else 0
        columns = len(grid[0]) if rows else 0
        if rows < 2 or columns < 2 or any(len(row) != columns for row in grid):
            raise ValueError("Tile %d requires a rectangular grid of at least 2 x 2 samples" % (index + 1))
        width, depth = float(tile["width"]), float(tile["depth"])
        ox, oy = float(tile["origin_x"]), float(tile["origin_y"])
        if not all(math.isfinite(value) for value in (width, depth, ox, oy)) or min(width, depth) <= 0:
            raise ValueError("Tile dimensions and origins must be finite; dimensions must be positive")
        prepared.append({
            "name": str(tile.get("name", "Tile %d" % (index + 1))),
            "grid": grid, "rows": rows, "columns": columns,
            "dx": width / (columns - 1), "dz": depth / (rows - 1),
            "min_x": ox - width * 0.5, "max_x": ox + width * 0.5,
            "min_y": oy - depth * 0.5, "max_y": oy + depth * 0.5,
        })

    diagnostics = []

    def record_edge(a, b, side, compatible, values_a, values_b):
        differences = (
            [abs(float(x) - float(y)) for x, y in zip(values_a, values_b)]
            if compatible else []
        )
        maximum_error = max(differences, default=None)
        diagnostics.append({
            "tiles": (a["name"], b["name"]),
            "side": side,
            "valid": bool(compatible and maximum_error is not None and maximum_error <= tolerance),
            "sample_count": len(differences),
            "max_error": maximum_error,
            "reason": None if compatible else "Touching tile edges use different sample lattices",
        })

    for index, a in enumerate(prepared):
        for b in prepared[index + 1:]:
            same_z_span = (
                abs(a["min_y"] - b["min_y"]) <= tolerance
                and abs(a["max_y"] - b["max_y"]) <= tolerance
            )
            same_x_span = (
                abs(a["min_x"] - b["min_x"]) <= tolerance
                and abs(a["max_x"] - b["max_x"]) <= tolerance
            )

            if same_z_span and abs(a["max_x"] - b["min_x"]) <= tolerance:
                compatible = (
                    a["rows"] == b["rows"]
                    and abs(a["dz"] - b["dz"]) <= tolerance
                )
                record_edge(
                    a, b, "EAST/WEST", compatible,
                    (row[-1] for row in a["grid"]),
                    (row[0] for row in b["grid"]),
                )
            if same_z_span and abs(b["max_x"] - a["min_x"]) <= tolerance:
                compatible = (
                    a["rows"] == b["rows"]
                    and abs(a["dz"] - b["dz"]) <= tolerance
                )
                record_edge(
                    a, b, "WEST/EAST", compatible,
                    (row[0] for row in a["grid"]),
                    (row[-1] for row in b["grid"]),
                )
            if same_x_span and abs(a["max_y"] - b["min_y"]) <= tolerance:
                compatible = (
                    a["columns"] == b["columns"]
                    and abs(a["dx"] - b["dx"]) <= tolerance
                )
                record_edge(a, b, "NORTH/SOUTH", compatible, a["grid"][-1], b["grid"][0])
            if same_x_span and abs(b["max_y"] - a["min_y"]) <= tolerance:
                compatible = (
                    a["columns"] == b["columns"]
                    and abs(a["dx"] - b["dx"]) <= tolerance
                )
                record_edge(a, b, "SOUTH/NORTH", compatible, a["grid"][0], b["grid"][-1])

    return {
        "valid": all(item["valid"] for item in diagnostics),
        "shared_edge_count": len(diagnostics),
        "mismatched_edge_count": sum(not item["valid"] for item in diagnostics),
        "edges": diagnostics,
    }
