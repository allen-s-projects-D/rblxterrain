# SPDX-License-Identifier: MIT
"""Roblox mesh chunk planning and export preflight checks."""
import math

MAX_MESH_TRIANGLES = 19998
MAX_MESH_SIDE_STUDS = 2048.0
MAX_MESH_CHUNKS = 1000

def plan_grid_chunks(samples_x, samples_z, width_studs, depth_studs,
                     max_triangles=MAX_MESH_TRIANGLES,
                     max_side_studs=MAX_MESH_SIDE_STUDS,
                     max_chunks=MAX_MESH_CHUNKS):
    """Partition a rectangular regular heightfield into crack-free overlapping vertex patches.

    Each patch owns its faces and reuses the exact source boundary samples. Adjacent
    patches therefore share identical border coordinates after export. The returned
    ranges are inclusive vertex bounds and exclusive cell bounds.
    """
    nx, nz = int(samples_x), int(samples_z)
    if nx < 2 or nz < 2:
        raise ValueError("A chunked heightfield needs at least 2x2 samples")
    if width_studs <= 0 or depth_studs <= 0 or max_triangles < 2 or max_side_studs <= 0 or max_chunks < 1:
        raise ValueError("Chunk limits and dimensions must be positive")
    dx = float(width_studs) / (nx - 1)
    dz = float(depth_studs) / (nz - 1)
    max_cells_x = min(nx - 1, max(1, int(math.floor(max_side_studs / dx + 1e-9))))
    max_cells_z = min(nz - 1, max(1, int(math.floor(max_side_studs / dz + 1e-9))))
    # Keep the number of grid cells per patch near-square, then obey the triangle cap.
    while 2 * max_cells_x * max_cells_z > max_triangles:
        if max_cells_x / float(max_cells_z) >= dx / dz:
            max_cells_x -= 1
        else:
            max_cells_z -= 1
        if max_cells_x < 1 or max_cells_z < 1:
            raise ValueError("Triangle budget is too small for a single quad")
    planned_count = int(math.ceil((nz - 1) / float(max_cells_z))) * int(
        math.ceil((nx - 1) / float(max_cells_x))
    )
    if planned_count > int(max_chunks):
        raise ValueError(
            "Terrain requires %d mesh chunks; the supported package limit is %d. "
            "Increase source spacing or export a smaller region."
            % (planned_count, int(max_chunks))
        )
    chunks = []
    z0 = 0
    while z0 < nz - 1:
        z1 = min(nz - 1, z0 + max_cells_z)
        x0 = 0
        while x0 < nx - 1:
            x1 = min(nx - 1, x0 + max_cells_x)
            cells_x, cells_z = x1 - x0, z1 - z0
            triangles = 2 * cells_x * cells_z
            chunk_width = cells_x * dx
            chunk_depth = cells_z * dz
            chunks.append({
                "x_vertex_start": x0,
                "x_vertex_end": x1,
                "z_vertex_start": z0,
                "z_vertex_end": z1,
                "samples_x": cells_x + 1,
                "samples_z": cells_z + 1,
                "triangles": triangles,
                "width_studs": chunk_width,
                "depth_studs": chunk_depth
            })
            x0 = x1
        z0 = z1
    return chunks

def triangle_count(mesh):
    """Count triangulated surface faces without mutating the mesh."""
    return sum(max(0, len(poly.vertices) - 2) for poly in mesh.polygons)

def preflight_mesh_metrics(name, dimensions, triangles, material_slots=0,
                           scale=(1.0, 1.0, 1.0), rotation=(0.0, 0.0, 0.0), max_triangles=MAX_MESH_TRIANGLES,
                           max_side_studs=MAX_MESH_SIDE_STUDS):
    """Return structured errors/warnings for Roblox mesh export readiness."""
    errors, warnings = [], []
    dims = tuple(float(v) for v in dimensions)
    scl = tuple(float(v) for v in scale)
    rot = tuple(float(v) for v in rotation)
    if triangles <= 0:
        errors.append("Mesh has no triangles")
    if triangles > max_triangles:
        errors.append("Triangle count %d exceeds limit %d" % (triangles, max_triangles))
    if any(value > max_side_studs + 1e-5 for value in dims):
        errors.append("A mesh dimension exceeds %.0f studs" % max_side_studs)
    if any(abs(value - 1.0) > 1e-5 for value in scl):
        errors.append("Object scale is unapplied")
    if any(abs(value) > 1e-5 for value in rot):
        errors.append("Object rotation is unapplied")
    if material_slots > 1:
        errors.append("Mesh has %d material slots; Roblox export requires one material per mesh" % material_slots)
    if max(dims) > max_side_studs * 0.95:
        warnings.append("Mesh is close to the 2048-stud dimension ceiling")
    return {
        "name": str(name),
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "triangles": int(triangles),
        "dimensions_studs": dims,
        "material_slots": int(material_slots),
        "scale": scl,
        "rotation_radians": rot
    }
