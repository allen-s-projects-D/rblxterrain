# SPDX-License-Identifier: MIT
"""Watertight volumetric collision mesh extraction for regular heightfield chunks.

The signed field represents the solid below a heightfield and above a bottom
plane. Generated overhangs are unioned into the solid; cave capsules and
chambers are subtracted before marching tetrahedra extracts its boundary.
"""
import math

MAX_VOLUME_TRIANGLES = 19998
MAX_VOLUME_VERTICES = 30000
MAX_VOLUME_GRID_POINTS = 1500000
MAX_COLLISION_PIECES_PER_CHUNK = 128

_CUBE_CORNERS = (
    (0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1),
    (0, 1, 0), (1, 1, 0), (1, 1, 1), (0, 1, 1),
)
_TETRAHEDRA = (
    (0, 5, 1, 6), (0, 1, 2, 6), (0, 2, 3, 6),
    (0, 3, 7, 6), (0, 7, 4, 6), (0, 4, 5, 6),
)


def _height_sample(grid, fx, fz):
    rows = len(grid)
    columns = len(grid[0])
    fx = max(0.0, min(columns - 1.0, fx))
    fz = max(0.0, min(rows - 1.0, fz))
    x0, z0 = int(math.floor(fx)), int(math.floor(fz))
    x1, z1 = min(columns - 1, x0 + 1), min(rows - 1, z0 + 1)
    tx, tz = fx - x0, fz - z0
    top = float(grid[z0][x0]) * (1.0 - tx) + float(grid[z0][x1]) * tx
    bottom = float(grid[z1][x0]) * (1.0 - tx) + float(grid[z1][x1]) * tx
    return top * (1.0 - tz) + bottom * tz




def rasterize_displaced_heightfield(world_vertices, samples_x, samples_z,
                                    coverage_tolerance=1e-5,
                                    maximum_triangle_tests=25000000):
    """Rasterize a horizontally sculpted, single-valued regular-topology mesh.

    Each source quad is split into two triangles in X/Z. The triangles are
    sampled onto a regular grid spanning the projected mesh bounds. Overlapping
    triangles that produce materially different heights are rejected as folds;
    uncovered samples are rejected as holes. Returns (grid, width, depth,
    center_x, center_z).
    """
    nx, nz = int(samples_x), int(samples_z)
    if nx < 2 or nz < 2 or len(world_vertices) != nx * nz:
        raise ValueError("Displaced heightfield rasterization requires matching regular-grid vertices")
    if not all(math.isfinite(float(component)) for position in world_vertices for component in position):
        raise ValueError("Displaced heightfield contains non-finite positions")
    minimum_x = min(float(position[0]) for position in world_vertices)
    maximum_x = max(float(position[0]) for position in world_vertices)
    minimum_z = min(float(position[2]) for position in world_vertices)
    maximum_z = max(float(position[2]) for position in world_vertices)
    width, depth = maximum_x - minimum_x, maximum_z - minimum_z
    if width <= 1e-5 or depth <= 1e-5:
        raise ValueError("Displaced heightfield has a degenerate horizontal extent")
    spacing_x, spacing_z = width / (nx - 1), depth / (nz - 1)
    grid = [[None] * nx for _ in range(nz)]
    triangle_tests = 0

    def rasterize_triangle(i0, i1, i2):
        nonlocal triangle_tests
        a, b, c = world_vertices[i0], world_vertices[i1], world_vertices[i2]
        ax, az, ay = float(a[0]), float(a[2]), float(a[1])
        bx, bz, by = float(b[0]), float(b[2]), float(b[1])
        cx, cz, cy = float(c[0]), float(c[2]), float(c[1])
        denominator = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz)
        if abs(denominator) <= 1e-10:
            return
        lower_x = max(0, int(math.floor((min(ax, bx, cx) - minimum_x) / spacing_x)))
        upper_x = min(nx - 1, int(math.ceil((max(ax, bx, cx) - minimum_x) / spacing_x)))
        lower_z = max(0, int(math.floor((min(az, bz, cz) - minimum_z) / spacing_z)))
        upper_z = min(nz - 1, int(math.ceil((max(az, bz, cz) - minimum_z) / spacing_z)))
        triangle_tests += max(0, upper_x - lower_x + 1) * max(0, upper_z - lower_z + 1)
        if triangle_tests > int(maximum_triangle_tests):
            raise ValueError("Horizontal sculpt rasterization exceeds its bounded sample budget")
        for iz in range(lower_z, upper_z + 1):
            z = minimum_z + iz * spacing_z
            for ix in range(lower_x, upper_x + 1):
                x = minimum_x + ix * spacing_x
                w0 = ((bz - cz) * (x - cx) + (cx - bx) * (z - cz)) / denominator
                w1 = ((cz - az) * (x - cx) + (ax - cx) * (z - cz)) / denominator
                w2 = 1.0 - w0 - w1
                if min(w0, w1, w2) < -coverage_tolerance:
                    continue
                height = w0 * ay + w1 * by + w2 * cy
                previous = grid[iz][ix]
                if previous is not None and abs(previous - height) > 0.25:
                    raise ValueError(
                        "Horizontal sculpting creates overlapping or folded surfaces; "
                        "collision requires one height per X/Z location"
                    )
                grid[iz][ix] = height if previous is None else (previous + height) * 0.5

    for z in range(nz - 1):
        for x in range(nx - 1):
            a = z * nx + x
            b = a + 1
            d = a + nx
            c = d + 1
            rasterize_triangle(a, b, c)
            rasterize_triangle(a, c, d)

    missing = sum(value is None for row in grid for value in row)
    if missing:
        raise ValueError(
            "Horizontal sculpting leaves %d samples outside the projected surface; "
            "keep the outer boundary covered and avoid folds or holes" % missing
        )
    return grid, width, depth, (minimum_x + maximum_x) * 0.5, (minimum_z + maximum_z) * 0.5


def _build_signed_field(top_grid, width, depth, origin, bottom_depth, voxel_size,
                        cave_segments, cave_chambers, overhangs):
    rows = len(top_grid)
    columns = len(top_grid[0])
    minimum_x = float(origin[0]) - float(width) * 0.5
    maximum_x = float(origin[0]) + float(width) * 0.5
    minimum_z = float(origin[2]) - float(depth) * 0.5
    maximum_z = float(origin[2]) + float(depth) * 0.5
    minimum_y = min(float(value) for row in top_grid for value in row) - float(bottom_depth)
    maximum_y = max(float(value) for row in top_grid for value in row)
    step = float(voxel_size)
    nx = max(3, int(math.ceil(float(width) / step)) + 3)
    nz = max(3, int(math.ceil(float(depth) / step)) + 3)
    ny = max(3, int(math.ceil((maximum_y - minimum_y) / step)) + 3)
    x_values = [minimum_x - step + i * (float(width) + 2.0 * step) / (nx - 1) for i in range(nx)]
    z_values = [minimum_z - step + i * (float(depth) + 2.0 * step) / (nz - 1) for i in range(nz)]
    y_values = [minimum_y - step + i * (maximum_y - minimum_y + 2.0 * step) / (ny - 1) for i in range(ny)]
    dx = float(width) / (columns - 1)
    dz = float(depth) / (rows - 1)

    try:
        import numpy as np
        xx, zz = np.meshgrid(np.asarray(x_values), np.asarray(z_values))
        fx = np.clip((xx - minimum_x) / dx, 0.0, columns - 1.0)
        fz = np.clip((zz - minimum_z) / dz, 0.0, rows - 1.0)
        x0, z0 = np.floor(fx).astype(np.intp), np.floor(fz).astype(np.intp)
        x1 = np.minimum(columns - 1, x0 + 1)
        z1 = np.minimum(rows - 1, z0 + 1)
        tx, tz = fx - x0, fz - z0
        source = np.asarray(top_grid, dtype=np.float64)
        top = source[z0, x0] * (1.0 - tx) + source[z0, x1] * tx
        bottom = source[z1, x0] * (1.0 - tx) + source[z1, x1] * tx
        surface = top * (1.0 - tz) + bottom * tz
        boundary = np.minimum.reduce((
            xx - minimum_x, maximum_x - xx,
            zz - minimum_z, maximum_z - zz,
        ))
        field = np.empty((ny, nz, nx), dtype=np.float32)
        segment_data = []
        for segment in cave_segments:
            start, end = segment.get("start"), segment.get("end")
            radius = float(segment.get("radius", 0.0))
            if radius <= 0 or not start or not end:
                continue
            a = np.asarray(start, dtype=np.float64)
            b = np.asarray(end, dtype=np.float64)
            vector = b - a
            segment_data.append((a, vector, float(np.dot(vector, vector)), radius))
        chamber_data = [
            (np.asarray(item["center"], dtype=np.float64), float(item["radius"]))
            for item in cave_chambers
            if item.get("center") and float(item.get("radius", 0.0)) > 0
        ]
        overhang_data = []
        for item in overhangs:
            point, direction = item.get("origin"), item.get("direction")
            if not point or not direction:
                continue
            dx, dz = float(direction[0]), float(direction[1])
            magnitude = math.sqrt(dx * dx + dz * dz)
            if magnitude <= 1e-8:
                continue
            overhang_data.append((
                float(point[0]), float(point[1]), float(point[2]),
                dx / magnitude, dz / magnitude,
                max(0.1, float(item.get("length", 0.0))) * 0.5,
                max(0.1, float(item.get("half_width", 0.0))),
                max(0.1, float(item.get("thickness", 0.0))) * 0.5,
            ))
        for iy, y in enumerate(y_values):
            envelope = np.minimum.reduce((
                np.full_like(surface, y - minimum_y),
                np.full_like(surface, maximum_y - y),
                boundary,
            ))
            layer = np.minimum(envelope, surface - y)
            for ox, oy, oz, direction_x, direction_z, half_length, half_width, half_thickness in overhang_data:
                relative_x = xx - ox
                relative_z = zz - oz
                along = np.abs(relative_x * direction_x + relative_z * direction_z) - half_length
                across = np.abs(-relative_x * direction_z + relative_z * direction_x) - half_width
                vertical = abs(y - oy) - half_thickness
                outside = np.sqrt(np.maximum(along, 0.0) ** 2 +
                                  np.maximum(across, 0.0) ** 2 +
                                  max(vertical, 0.0) ** 2)
                shelf_distance = outside + np.minimum(np.maximum(np.maximum(along, across), vertical), 0.0)
                # The terrain field is positive inside; invert the conventional
                # box SDF before unioning the shelf into the terrain solid.
                layer = np.minimum(np.maximum(layer, -shelf_distance), envelope)
            for a, vector, denominator, radius in segment_data:
                if denominator > 1e-12:
                    projection = np.clip(((xx - a[0]) * vector[0] +
                                          (y - a[1]) * vector[1] +
                                          (zz - a[2]) * vector[2]) / denominator, 0.0, 1.0)
                    closest_x = a[0] + projection * vector[0]
                    closest_y = a[1] + projection * vector[1]
                    closest_z = a[2] + projection * vector[2]
                else:
                    closest_x = a[0]
                    closest_y = a[1]
                    closest_z = a[2]
                distance = np.sqrt((xx - closest_x) ** 2 +
                                   (y - closest_y) ** 2 +
                                   (zz - closest_z) ** 2)
                layer = np.minimum(layer, distance - radius)
            for center, radius in chamber_data:
                distance = np.sqrt((xx - center[0]) ** 2 +
                                   (y - center[1]) ** 2 +
                                   (zz - center[2]) ** 2)
                layer = np.minimum(layer, distance - radius)
            field[iy] = layer.astype(np.float32)
        return field, x_values, y_values, z_values
    except ImportError:
        field = [[[0.0] * nx for _ in range(nz)] for _ in range(ny)]
        for iy, y in enumerate(y_values):
            for iz, z in enumerate(z_values):
                for ix, x in enumerate(x_values):
                    surface_y = _height_sample(
                        top_grid, (x - minimum_x) / dx, (z - minimum_z) / dz
                    )
                    envelope = min(
                        y - minimum_y, maximum_y - y,
                        x - minimum_x, maximum_x - x,
                        z - minimum_z, maximum_z - z,
                    )
                    value = min(envelope, surface_y - y)
                    point = (x, y, z)
                    for item in overhangs:
                        shelf_origin = item.get("origin")
                        direction = item.get("direction")
                        if not shelf_origin or not direction:
                            continue
                        direction_x = float(direction[0])
                        direction_z = float(direction[1])
                        magnitude = math.sqrt(direction_x * direction_x + direction_z * direction_z)
                        if magnitude <= 1e-8:
                            continue
                        direction_x, direction_z = direction_x / magnitude, direction_z / magnitude
                        rx, rz = x - float(shelf_origin[0]), z - float(shelf_origin[2])
                        along = abs(rx * direction_x + rz * direction_z) - float(item.get("length", 0.0)) * 0.5
                        across = abs(-rx * direction_z + rz * direction_x) - float(item.get("half_width", 0.0))
                        vertical = abs(y - float(shelf_origin[1])) - float(item.get("thickness", 0.0)) * 0.5
                        outside = math.sqrt(max(along, 0.0) ** 2 + max(across, 0.0) ** 2 + max(vertical, 0.0) ** 2)
                        shelf_distance = outside + min(max(along, across, vertical), 0.0)
                        value = min(max(value, -shelf_distance), envelope)
                    for segment in cave_segments:
                        a, b = segment.get("start"), segment.get("end")
                        radius = float(segment.get("radius", 0.0))
                        if radius <= 0 or not a or not b:
                            continue
                        vx, vy, vz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
                        denominator = vx * vx + vy * vy + vz * vz
                        t = 0.0 if denominator <= 1e-12 else max(0.0, min(1.0,
                            ((x-a[0])*vx + (y-a[1])*vy + (z-a[2])*vz) / denominator))
                        distance = math.sqrt(
                            (x-a[0]-t*vx)**2 + (y-a[1]-t*vy)**2 + (z-a[2]-t*vz)**2
                        )
                        value = min(value, distance - radius)
                    for chamber in cave_chambers:
                        center = chamber.get("center")
                        radius = float(chamber.get("radius", 0.0))
                        if center and radius > 0:
                            distance = math.sqrt(sum((point[i] - center[i])**2 for i in range(3)))
                            value = min(value, distance - radius)
                    field[iy][iz][ix] = value
        return field, x_values, y_values, z_values


class _MeshPieceLimitError(RuntimeError):
    """Raised when one spatially connected surface patch exceeds mesh limits."""


def _extract_surface_single(field, x_values, y_values, z_values, origin,
                            max_triangles=MAX_VOLUME_TRIANGLES,
                            max_vertices=MAX_VOLUME_VERTICES):
    ny, nz, nx = field.shape if hasattr(field, "shape") else (
        len(field), len(field[0]), len(field[0][0])
    )
    def sample(iy, iz, ix):
        return float(field[iy, iz, ix] if hasattr(field, "shape") else field[iy][iz][ix])

    vertices = []
    triangles = []
    vertex_cache = {}
    origin_x, origin_y, origin_z = map(float, origin)

    def node_data(iy, iz, ix):
        node_id = (iy * nz + iz) * nx + ix
        return node_id, (
            float(x_values[ix]) - origin_x,
            float(y_values[iy]) - origin_y,
            float(z_values[iz]) - origin_z,
        ), sample(iy, iz, ix)

    def edge_vertex(first, second):
        id_a, point_a, value_a = first
        id_b, point_b, value_b = second
        epsilon = 1e-8
        if abs(value_a) <= epsilon:
            key = (id_a, id_a)
            point = point_a
        elif abs(value_b) <= epsilon:
            key = (id_b, id_b)
            point = point_b
        else:
            key = (min(id_a, id_b), max(id_a, id_b))
            amount = value_a / (value_a - value_b)
            point = tuple(point_a[i] + (point_b[i] - point_a[i]) * amount for i in range(3))
        cached = vertex_cache.get(key)
        if cached is not None:
            return cached
        if len(vertices) >= int(max_vertices):
            raise _MeshPieceLimitError("Collision surface exceeds the vertex limit")
        index = len(vertices)
        vertices.append(point)
        vertex_cache[key] = index
        return index

    if hasattr(field, "shape"):
        import numpy as np
        corner_slices = (
            field[:-1, :-1, :-1], field[:-1, :-1, 1:],
            field[:-1, 1:, 1:], field[:-1, 1:, :-1],
            field[1:, :-1, :-1], field[1:, :-1, 1:],
            field[1:, 1:, 1:], field[1:, 1:, :-1],
        )
        cell_minimum = corner_slices[0].copy()
        cell_maximum = corner_slices[0].copy()
        for corner in corner_slices[1:]:
            np.minimum(cell_minimum, corner, out=cell_minimum)
            np.maximum(cell_maximum, corner, out=cell_maximum)
        active_cells = np.argwhere((cell_minimum < 0.0) & (cell_maximum >= 0.0))
        cell_iterator = ((int(cell[0]), int(cell[1]), int(cell[2])) for cell in active_cells)
    else:
        cell_iterator = (
            (iy, iz, ix)
            for iy in range(ny - 1)
            for iz in range(nz - 1)
            for ix in range(nx - 1)
        )

    for iy, iz, ix in cell_iterator:
        corners = []
        values = []
        for ox, oy, oz in _CUBE_CORNERS:
            item = node_data(iy + oy, iz + oz, ix + ox)
            corners.append(item)
            values.append(item[2])
        if min(values) >= 0.0 or max(values) < 0.0:
            continue
        for tetra in _TETRAHEDRA:
            inside = [corners[index] for index in tetra if corners[index][2] > 0.0]
            outside = [corners[index] for index in tetra if corners[index][2] <= 0.0]
            if not inside or not outside:
                continue
            inside_center = tuple(sum(point[1][axis] for point in inside) / len(inside) for axis in range(3))
            outside_center = tuple(sum(point[1][axis] for point in outside) / len(outside) for axis in range(3))
            direction = tuple(outside_center[i] - inside_center[i] for i in range(3))

            def emit_triangle(indices):
                if len(set(indices)) != 3:
                    return
                a, b, c = (vertices[index] for index in indices)
                ux, uy, uz = (b[i] - a[i] for i in range(3))
                vx, vy, vz = (c[i] - a[i] for i in range(3))
                normal = (
                    uy * vz - uz * vy,
                    uz * vx - ux * vz,
                    ux * vy - uy * vx,
                )
                if sum(normal[i] * direction[i] for i in range(3)) < 0.0:
                    indices[1], indices[2] = indices[2], indices[1]
                if len(triangles) >= int(max_triangles):
                    raise _MeshPieceLimitError("Collision surface exceeds the triangle limit")
                triangles.append(tuple(indices))

            if len(inside) == 1:
                a = inside[0]
                emit_triangle([edge_vertex(a, b) for b in outside])
            elif len(inside) == 3:
                a = outside[0]
                emit_triangle([edge_vertex(a, b) for b in inside])
            else:
                a, b = inside
                c, d = outside
                ac = edge_vertex(a, c)
                ad = edge_vertex(a, d)
                bc = edge_vertex(b, c)
                bd = edge_vertex(b, d)
                emit_triangle([ac, ad, bd])
                emit_triangle([ac, bd, bc])

    if not triangles:
        return None
    return {
        "vertices": vertices,
        "triangles": triangles,
        "colors": [(128, 128, 128)] * len(vertices),
    }


def _crop_volume_field(field, bounds):
    y0, y1, z0, z1, x0, x1 = bounds
    if hasattr(field, "shape"):
        return field[y0:y1 + 1, z0:z1 + 1, x0:x1 + 1].copy()
    return [
        [row[x0:x1 + 1] for row in plane[z0:z1 + 1]]
        for plane in field[y0:y1 + 1]
    ]


def _close_partition_boundary(field):
    """Force a strictly negative boundary so marching tetrahedra emits closed caps.

    Zero-valued boundary samples do not satisfy the extractor's strict
    minimum<0 cell test. A tiny negative exterior value creates the required
    sign crossing without materially moving the collision surface.
    """
    ny, nz, nx = field.shape if hasattr(field, "shape") else (
        len(field), len(field[0]), len(field[0][0])
    )
    epsilon = -1.0e-2
    if hasattr(field, "shape"):
        import numpy as np
        field[0, :, :] = np.minimum(field[0, :, :], epsilon)
        field[-1, :, :] = np.minimum(field[-1, :, :], epsilon)
        field[:, 0, :] = np.minimum(field[:, 0, :], epsilon)
        field[:, -1, :] = np.minimum(field[:, -1, :], epsilon)
        field[:, :, 0] = np.minimum(field[:, :, 0], epsilon)
        field[:, :, -1] = np.minimum(field[:, :, -1], epsilon)
        # Internal zero samples lie on the solid surface and are treated
        # as inside. Only the outermost crop faces are outside/capped above.
        field[field == 0.0] = -epsilon
        return field
    for iz in range(nz):
        for ix in range(nx):
            field[0][iz][ix] = min(float(field[0][iz][ix]), epsilon)
            field[ny - 1][iz][ix] = min(float(field[ny - 1][iz][ix]), epsilon)
    for iy in range(ny):
        for ix in range(nx):
            field[iy][0][ix] = min(float(field[iy][0][ix]), epsilon)
            field[iy][nz - 1][ix] = min(float(field[iy][nz - 1][ix]), epsilon)
        for iz in range(nz):
            field[iy][iz][0] = min(float(field[iy][iz][0]), epsilon)
            field[iy][iz][nx - 1] = min(float(field[iy][iz][nx - 1]), epsilon)
    for iy in range(ny):
        for iz in range(nz):
            for ix in range(nx):
                if float(field[iy][iz][ix]) == 0.0:
                    field[iy][iz][ix] = -epsilon
    return field


def _extract_surface(field, x_values, y_values, z_values, origin,
                     max_triangles=MAX_VOLUME_TRIANGLES,
                     max_vertices=MAX_VOLUME_VERTICES,
                     max_pieces=MAX_COLLISION_PIECES_PER_CHUNK):
    """Extract individually closed pieces by clipping the signed field at split planes."""
    ny, nz, nx = field.shape if hasattr(field, "shape") else (
        len(field), len(field[0]), len(field[0][0])
    )
    initial = (0, ny - 1, 0, nz - 1, 0, nx - 1)
    pieces = []

    def recurse(bounds, depth=0):
        if depth > 32:
            raise ValueError("Collision volume partitioning exceeded its recursion safety limit")
        subfield = _close_partition_boundary(_crop_volume_field(field, bounds))
        y0, y1, z0, z1, x0, x1 = bounds
        sub_x = x_values[x0:x1 + 1]
        sub_y = y_values[y0:y1 + 1]
        sub_z = z_values[z0:z1 + 1]
        try:
            piece = _extract_surface_single(
                subfield, sub_x, sub_y, sub_z, origin,
                max_triangles=max_triangles, max_vertices=max_vertices,
            )
        except _MeshPieceLimitError:
            spans = [
                (abs(float(sub_y[-1]) - float(sub_y[0])), 0, y0, y1),
                (abs(float(sub_z[-1]) - float(sub_z[0])), 1, z0, z1),
                (abs(float(sub_x[-1]) - float(sub_x[0])), 2, x0, x1),
            ]
            _, axis, lower, upper = max(spans, key=lambda item: item[0])
            if upper - lower < 2:
                raise ValueError(
                    "A collision surface cannot fit within the per-mesh vertex/triangle limits, "
                    "even after spatial subdivision"
                )
            middle = (lower + upper) // 2
            left, right = list(bounds), list(bounds)
            start_slot, end_slot = ((0, 1), (2, 3), (4, 5))[axis]
            left[end_slot] = middle
            right[start_slot] = middle
            recurse(tuple(left), depth + 1)
            recurse(tuple(right), depth + 1)
            return
        if piece is not None:
            pieces.append(piece)
            if len(pieces) > int(max_pieces):
                raise ValueError(
                    "Collision volume requires more than %d independently closed pieces per chunk; "
                    "increase the collision voxel size or reduce bottom depth"
                    % int(max_pieces)
                )

    recurse(initial)
    if not pieces:
        raise ValueError("Volumetric collision extraction produced no surface triangles")
    return pieces



def validate_closed_triangle_mesh(vertices, triangles, *, area_tolerance=1e-10):
    """Validate an authored collision surface as a finite, oriented 2-manifold.

    Every undirected edge must occur exactly twice, once in each direction.
    Self-intersections are not inferred here; callers should keep authored
    collision surfaces geometrically valid and use Studio visual/physics review.
    """
    points = []
    for vertex in vertices:
        if len(vertex) != 3:
            raise ValueError("Authored collision vertices must contain XYZ triplets")
        point = tuple(float(value) for value in vertex)
        if not all(math.isfinite(value) for value in point):
            raise ValueError("Authored collision mesh contains non-finite vertices")
        points.append(point)
    if len(points) < 4:
        raise ValueError("Authored collision mesh needs at least four vertices")

    faces = []
    edges = {}
    for triangle_index, triangle in enumerate(triangles):
        if len(triangle) != 3:
            raise ValueError("Authored collision faces must be triangles")
        indices = tuple(int(value) for value in triangle)
        if len(set(indices)) != 3 or any(value < 0 or value >= len(points) for value in indices):
            raise ValueError("Authored collision face %d has invalid vertex indices" % triangle_index)
        a, b, c = (points[index] for index in indices)
        ab = tuple(b[axis] - a[axis] for axis in range(3))
        ac = tuple(c[axis] - a[axis] for axis in range(3))
        cross = (
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        )
        if sum(value * value for value in cross) <= float(area_tolerance) ** 2:
            raise ValueError("Authored collision mesh contains a degenerate triangle")
        faces.append(indices)
        for start, end in ((indices[0], indices[1]), (indices[1], indices[2]), (indices[2], indices[0])):
            key = (min(start, end), max(start, end))
            count, direction = edges.get(key, (0, 0))
            edges[key] = (count + 1, direction + (1 if start < end else -1))
    if not faces:
        raise ValueError("Authored collision mesh contains no triangles")
    invalid = [edge for edge, (count, direction) in edges.items() if count != 2 or direction != 0]
    if invalid:
        raise ValueError(
            "Authored collision mesh must be watertight and consistently oriented; "
            "%d edge(s) are open, duplicated or inconsistently wound" % len(invalid)
        )
    return {
        "vertex_count": len(points),
        "triangle_count": len(faces),
        "edge_count": len(edges),
        "watertight": True,
        "consistently_oriented": True,
    }

def build_collision_volume(top_grid, width_studs, depth_studs, origin,
                           bottom_depth_studs=256.0, voxel_size_studs=16.0,
                           cave_segments=None, cave_chambers=None, overhangs=None,
                           max_triangles=MAX_VOLUME_TRIANGLES,
                           max_vertices=MAX_VOLUME_VERTICES,
                           max_pieces=MAX_COLLISION_PIECES_PER_CHUNK):
    """Extract a closed solid heightfield volume with optional carved cave paths.

    top_grid is ordered Z rows by X columns and stores Roblox world-Y elevations.
    All returned vertices are local to the supplied Roblox XYZ origin. Cave
    capsules/chambers use absolute Roblox XYZ coordinates.
    """
    rows = len(top_grid)
    columns = len(top_grid[0]) if rows else 0
    numeric = (float(width_studs), float(depth_studs), float(bottom_depth_studs),
               float(voxel_size_studs), *map(float, origin))
    if rows < 2 or columns < 2 or any(len(row) != columns for row in top_grid):
        raise ValueError("Collision volume requires a rectangular height grid of at least 2x2")
    if not all(math.isfinite(value) for value in numeric):
        raise ValueError("Collision volume settings and origin must be finite")
    if width_studs <= 0 or depth_studs <= 0 or bottom_depth_studs <= 0 or voxel_size_studs < 4:
        raise ValueError("Collision width, depth, bottom depth and voxel size must be positive")
    if any(not math.isfinite(float(value)) for row in top_grid for value in row):
        raise ValueError("Collision heightfield contains a non-finite elevation")
    if max_triangles < 1 or max_vertices < 3:
        raise ValueError("Collision mesh piece limits must be positive")
    segments = list(cave_segments or [])
    # Bounding the signed-field grid prevents an aggressive resolution / depth
    # combination from exhausting Blender memory before a chunk is written.
    estimated_nx = max(3, int(math.ceil(float(width_studs) / float(voxel_size_studs))) + 3)
    estimated_nz = max(3, int(math.ceil(float(depth_studs) / float(voxel_size_studs))) + 3)
    estimated_ny = max(3, int(math.ceil(
        (max(float(value) for row in top_grid for value in row) -
         min(float(value) for row in top_grid for value in row) +
         float(bottom_depth_studs)) / float(voxel_size_studs)
    )) + 3)
    grid_points = estimated_nx * estimated_nz * estimated_ny
    if grid_points > MAX_VOLUME_GRID_POINTS:
        raise ValueError(
            "Collision volume needs approximately %d grid points (limit %d); increase Collision Volume Voxel Size or reduce Bottom Depth"
            % (grid_points, MAX_VOLUME_GRID_POINTS)
        )
    chambers = list(cave_chambers or [])
    field, x_values, y_values, z_values = _build_signed_field(
        top_grid, width_studs, depth_studs, origin,
        bottom_depth_studs, voxel_size_studs, segments, chambers, list(overhangs or []),
    )
    return _extract_surface(
        field, x_values, y_values, z_values, origin,
        max_triangles=max_triangles, max_vertices=max_vertices,
        max_pieces=max_pieces,
    )
