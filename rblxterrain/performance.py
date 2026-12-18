# SPDX-License-Identifier: MIT
"""Bounded performance helpers for large terrain authoring sessions."""
import math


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


def estimate_generation_memory(samples_x, samples_z, numpy_available=True):
    """Conservative peak-RAM estimate for field evaluation and Blender mesh data.

    This is a planning estimate, not a measurement of Blender's allocator.
    Python-list fallback storage is deliberately budgeted more generously.
    """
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
        "numpy_available": bool(numpy_available),
        "is_estimate": True,
    }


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
