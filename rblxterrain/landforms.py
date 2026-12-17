# SPDX-License-Identifier: MIT
"""Deterministic, Blender-independent large landform generators.

Landforms are stored as editable Blender guide curves. This module evaluates a
guide into a world-space elevation-delta field so guide edits can be reapplied
without accumulating deformation.
"""
import math
import random

LANDFORM_KINDS = (
    "RIDGE", "MASSIF", "VALLEY", "PLATEAU",
    "CLIFF", "GLACIER", "VOLCANO", "BARRIER",
)
AREA_KINDS = {"MASSIF", "PLATEAU", "VOLCANO"}
LINE_KINDS = set(LANDFORM_KINDS) - AREA_KINDS

DEFAULTS = {
    "width_studs": 320.0,
    "height_studs": 96.0,
    "depth_studs": 48.0,
    "valley_bank_lift_studs": 12.0,
    "shoulder_studs": 96.0,
    "transition_studs": 48.0,
    "peak_count": 5,
    "branch_spurs": 4,
    "branch_spacing_studs": 180.0,
    "branch_length_studs": 120.0,
    "cliff_side": "LEFT",
    "cliff_face_width_studs": 8.0,
    "crater_radius": 0.24,
    "crater_depth_studs": 42.0,
    "moraine_height_studs": 18.0,
    "ice_field_height_studs": 72.0,
    "barrier_gap_spacing_studs": 0.0,
    "barrier_gap_width_studs": 24.0,
    "lava_channels": 5,
    "lava_field_relief_studs": 12.0,
    "seed_offset": 0,
}


def _finite(value, label):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("%s must be finite" % label)
    return value


def _smoothstep(a, b, value):
    if b <= a:
        return 1.0 if value >= b else 0.0
    t = max(0.0, min(1.0, (value - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def _normalize_points(points, closed):
    result = []
    for point in points or ():
        if len(point) < 2:
            raise ValueError("Landform guide points must contain X and Y coordinates")
        x = _finite(point[0], "Landform guide X")
        y = _finite(point[1], "Landform guide Y")
        if not result or math.hypot(x - result[-1][0], y - result[-1][1]) > 1.0e-6:
            result.append((x, y))
    if closed and len(result) > 2 and math.hypot(
        result[0][0] - result[-1][0], result[0][1] - result[-1][1]
    ) <= 1.0e-6:
        result.pop()
    minimum = 3 if closed else 2
    if len(result) < minimum:
        raise ValueError(
            "This landform requires at least %d distinct guide points" % minimum
        )
    return result


def _segments(points, closed=False):
    pairs = list(zip(points[:-1], points[1:]))
    if closed:
        pairs.append((points[-1], points[0]))
    offsets = [0.0]
    for first, second in pairs:
        offsets.append(offsets[-1] + math.hypot(
            second[0] - first[0], second[1] - first[1]
        ))
    return pairs, offsets


def _closest_path(x, y, points, pairs, offsets):
    best_sq = float("inf")
    best_station = 0.0
    best_side = 0.0
    for index, (first, second) in enumerate(pairs):
        ax, ay = first
        bx, by = second
        vx, vy = bx - ax, by - ay
        length_sq = vx * vx + vy * vy
        length = math.sqrt(length_sq)
        if length_sq <= 1.0e-12:
            continue
        t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / length_sq))
        px, py = ax + vx * t, ay + vy * t
        dx, dy = x - px, y - py
        distance_sq = dx * dx + dy * dy
        if distance_sq < best_sq:
            best_sq = distance_sq
            best_station = offsets[index] + length * t
            cross = vx * dy - vy * dx
            best_side = 1.0 if cross >= 0.0 else -1.0
    return math.sqrt(best_sq), best_station, best_side


def _point_in_polygon(x, y, polygon):
    inside = False
    for index, (x1, y1) in enumerate(polygon):
        x2, y2 = polygon[(index + 1) % len(polygon)]
        if (y1 > y) != (y2 > y):
            cross_x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < cross_x:
                inside = not inside
    return inside


def _edge_distance(x, y, polygon):
    best_sq = float("inf")
    for index, (ax, ay) in enumerate(polygon):
        bx, by = polygon[(index + 1) % len(polygon)]
        vx, vy = bx - ax, by - ay
        length_sq = vx * vx + vy * vy
        t = 0.0 if length_sq <= 1.0e-12 else max(
            0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / length_sq)
        )
        dx, dy = x - (ax + vx * t), y - (ay + vy * t)
        best_sq = min(best_sq, dx * dx + dy * dy)
    return math.sqrt(best_sq)


def _area_layout(polygon):
    min_x = min(point[0] for point in polygon)
    max_x = max(point[0] for point in polygon)
    min_y = min(point[1] for point in polygon)
    max_y = max(point[1] for point in polygon)
    center_x = sum(point[0] for point in polygon) / len(polygon)
    center_y = sum(point[1] for point in polygon) / len(polygon)
    radius = max(1.0, min(max_x - min_x, max_y - min_y) * 0.5)
    return min_x, max_x, min_y, max_y, center_x, center_y, radius


def _build_branches(points, branch_count, branch_length, seed):
    if branch_count <= 0 or branch_length <= 0.0:
        return []
    pairs, offsets = _segments(points)
    total = offsets[-1]
    if total <= 1.0e-6:
        return []
    branches = []
    rng = random.Random(seed)
    for index in range(branch_count):
        station = total * (index + 0.5) / branch_count
        segment = min(len(pairs) - 1, max(0, next(
            (i for i in range(len(pairs)) if offsets[i + 1] >= station),
            len(pairs) - 1,
        )))
        first, second = pairs[segment]
        ax, ay = first
        bx, by = second
        length = math.hypot(bx - ax, by - ay)
        if length <= 1.0e-8:
            continue
        t = max(0.0, min(1.0, (station - offsets[segment]) / length))
        cx, cy = ax + (bx - ax) * t, ay + (by - ay) * t
        side = -1.0 if index % 2 else 1.0
        side *= -1.0 if rng.random() < 0.18 else 1.0
        angle = math.atan2(by - ay, bx - ax) + side * math.radians(rng.uniform(28.0, 58.0))
        length = branch_length * rng.uniform(0.65, 1.15)
        branches.append(((cx, cy), (cx + math.cos(angle) * length,
                                    cy + math.sin(angle) * length)))
    return branches


def _line_bounds(points, radius):
    return (
        min(p[0] for p in points) - radius,
        max(p[0] for p in points) + radius,
        min(p[1] for p in points) - radius,
        max(p[1] for p in points) + radius,
    )


def build_landform_delta(
    grid, min_x, min_y, spacing_x, spacing_y, points, kind,
    parameters=None, seed=42,
):
    """Return a grid of additive elevation deltas in world studs.

    The input height grid is never mutated. All distances and dimensional
    settings are world-space studs, not normalized terrain coordinates.
    """
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in grid):
        raise ValueError("Landform shaping requires a rectangular grid of at least 2 x 2")
    min_x = _finite(min_x, "Grid minimum X")
    min_y = _finite(min_y, "Grid minimum Y")
    spacing_x = _finite(spacing_x, "Grid X spacing")
    spacing_y = _finite(spacing_y, "Grid Y spacing")
    if spacing_x <= 0.0 or spacing_y <= 0.0:
        raise ValueError("Landform sample spacing must be positive")
    for row_index, row in enumerate(grid):
        for column_index, value in enumerate(row):
            _finite(value, "Terrain elevation[%d][%d]" % (row_index, column_index))

    kind = str(kind).upper()
    if kind not in LANDFORM_KINDS:
        raise ValueError("Unsupported landform kind: " + kind)
    params = dict(DEFAULTS)
    params.update(parameters or {})
    width = max(1.0, _finite(params["width_studs"], "Landform width"))
    height = _finite(params["height_studs"], "Landform height")
    depth = max(0.0, _finite(params["depth_studs"], "Landform depth"))
    shoulder = max(0.0, _finite(params["shoulder_studs"], "Landform shoulder"))
    transition = max(0.0, _finite(params["transition_studs"], "Landform transition"))
    seed = int(seed) + int(params["seed_offset"])
    rng = random.Random(seed)
    closed = kind in AREA_KINDS
    guide = _normalize_points(points, closed)
    pairs, offsets = _segments(guide, closed)
    total_length = offsets[-1]

    branch_count = 0
    branch_length = 0.0
    if kind == "RIDGE":
        branch_count = max(0, min(32, int(params["branch_spurs"])))
        branch_length = max(
            0.0, _finite(params["branch_length_studs"], "Branch length")
        )

    if closed:
        bounds = _area_layout(guide)
        min_px, max_px, min_py, max_py = bounds[:4]
        margin = max(transition, shoulder, width * 0.05, 1.0)
        if kind == "VOLCANO":
            margin = max(margin, bounds[6] * 0.4)
        x0 = max(0, int(math.floor((min_px - margin - min_x) / spacing_x)))
        x1 = min(columns - 1, int(math.ceil((max_px + margin - min_x) / spacing_x)))
        y0 = max(0, int(math.floor((min_py - margin - min_y) / spacing_y)))
        y1 = min(rows - 1, int(math.ceil((max_py + margin - min_y) / spacing_y)))
    else:
        radius = width * 0.5 + shoulder + transition + depth
        if kind == "RIDGE":
            radius += branch_length
        bx0, bx1, by0, by1 = _line_bounds(guide, radius)
        x0 = max(0, int(math.floor((bx0 - min_x) / spacing_x)))
        x1 = min(columns - 1, int(math.ceil((bx1 - min_x) / spacing_x)))
        y0 = max(0, int(math.floor((by0 - min_y) / spacing_y)))
        y1 = min(rows - 1, int(math.ceil((by1 - min_y) / spacing_y)))

    delta = [[0.0] * columns for _ in range(rows)]
    if x0 > x1 or y0 > y1:
        return delta

    branches = []
    if kind == "RIDGE":
        branches = _build_branches(guide, branch_count, branch_length, seed + 1907)

    massif_peaks = []
    volcano_layout = None
    if kind == "MASSIF":
        min_px, max_px, min_py, max_py, cx, cy, radius = bounds
        count = max(1, min(24, int(params["peak_count"])))
        attempts = 0
        while len(massif_peaks) < count and attempts < count * 80:
            attempts += 1
            px = rng.uniform(min_px, max_px)
            py = rng.uniform(min_py, max_py)
            if _point_in_polygon(px, py, guide):
                massif_peaks.append((px, py, rng.uniform(0.55, 1.0), rng.uniform(0.24, 0.42) * radius))
        if not massif_peaks:
            massif_peaks.append((cx, cy, 1.0, radius * 0.32))
    if kind == "VOLCANO":
        min_px, max_px, min_py, max_py, cx, cy, radius = bounds
        volcano_layout = (cx, cy, radius, max(0.05, min(0.65, float(params["crater_radius"]))))

    cliff_side = -1.0 if str(params["cliff_side"]).upper() == "RIGHT" else 1.0
    cliff_face = max(0.5, _finite(params["cliff_face_width_studs"], "Cliff face width"))
    barrier_gap_spacing = max(0.0, _finite(params["barrier_gap_spacing_studs"], "Barrier gap spacing"))
    barrier_gap_width = max(0.0, _finite(params["barrier_gap_width_studs"], "Barrier gap width"))
    branch_pairs = branches

    for z in range(y0, y1 + 1):
        world_y = min_y + z * spacing_y
        output_row = delta[z]
        for x in range(x0, x1 + 1):
            world_x = min_x + x * spacing_x
            if kind in AREA_KINDS:
                inside = _point_in_polygon(world_x, world_y, guide)
                edge = _edge_distance(world_x, world_y, guide)
                if kind == "MASSIF":
                    if not inside:
                        continue
                    edge_weight = _smoothstep(0.0, max(transition, width * 0.12), edge)
                    peak_value = 0.0
                    for px, py, peak_scale, peak_radius in massif_peaks:
                        distance = math.hypot(world_x - px, world_y - py)
                        peak_radius = max(width * 0.10, peak_radius)
                        peak_value = max(
                            peak_value,
                            peak_scale * math.exp(-((distance / peak_radius) ** 2) * 1.4),
                        )
                    shoulder_value = 0.22 + 0.28 * edge_weight
                    noise = (
                        math.sin(world_x * 0.0081 + seed * 0.17)
                        * math.cos(world_y * 0.0067 - seed * 0.11)
                    )
                    output_row[x] = height * edge_weight * (
                        shoulder_value + 0.68 * peak_value + 0.045 * noise
                    )
                elif kind == "PLATEAU":
                    if not inside and edge > transition:
                        continue
                    if transition > 0.0:
                        signed_edge = edge if inside else -edge
                        amount = _smoothstep(-transition, transition, signed_edge)
                    else:
                        amount = 1.0 if inside else 0.0
                    target = height
                    current = float(grid[z][x])
                    output_row[x] = (target - current) * amount
                elif kind == "VOLCANO":
                    cx, cy, radius, crater_radius = volcano_layout
                    distance = math.hypot(world_x - cx, world_y - cy)
                    radial = distance / max(radius, 1.0)
                    if radial > 1.35:
                        continue
                    cone = height * max(0.0, 1.0 - radial) ** 1.35
                    crater = 0.0
                    if radial < crater_radius:
                        crater = max(0.0, _finite(params["crater_depth_studs"], "Crater depth")) * (
                            1.0 - _smoothstep(0.0, crater_radius, radial)
                        )
                    rim = height * 0.12 * math.exp(-(((radial - crater_radius) / 0.045) ** 2))
                    flow_count = max(0, min(16, int(params["lava_channels"])))
                    flow = 0.0
                    lava_lobes = 0.0
                    if flow_count:
                        angle = math.atan2(world_y - cy, world_x - cx)
                        flow_angle = ((angle + math.pi) / (2.0 * math.pi)) * flow_count
                        angular_pitch = 2.0 * math.pi / flow_count
                        nearest_ray = abs(
                            (flow_angle - round(flow_angle)) * angular_pitch
                        )
                        if radial > crater_radius and radial < 1.35:
                            radial_gate = 1.0 - _smoothstep(0.85, 1.35, radial)
                            flow = depth * 0.18 * math.exp(
                                -((nearest_ray / 0.075) ** 2)
                            ) * radial_gate
                            field_start = min(0.78, crater_radius + 0.04)
                            field_gate = _smoothstep(field_start, 0.62, radial) * (
                                1.0 - _smoothstep(0.98, 1.35, radial)
                            )
                            lava_lobes = max(
                                0.0, _finite(
                                    params["lava_field_relief_studs"],
                                    "Lava-field relief",
                                )
                            ) * math.exp(-(((nearest_ray - 0.14) / 0.075) ** 2)) * field_gate
                    edge_weight = 1.0 if inside else (1.0 - _smoothstep(1.0, 1.35, radial))
                    output_row[x] = (cone + rim - crater - flow + lava_lobes) * edge_weight
                continue

            distance, station, side = _closest_path(
                world_x, world_y, guide, pairs, offsets
            )
            half_width = max(1.0, width * 0.5)
            if kind == "RIDGE":
                main = math.exp(-((distance / max(half_width * 0.36, 1.0)) ** 2) * 1.6)
                shoulder_value = math.exp(-((distance / max(half_width + shoulder, 1.0)) ** 2) * 1.8)
                along = 1.0 + 0.10 * math.sin(station * 0.018 + seed * 0.1)
                value = height * (0.72 * main + 0.28 * shoulder_value) * along
                for first, second in branch_pairs:
                    branch_distance, _, _ = _closest_path(
                        world_x, world_y, [first, second], [(first, second)], [0.0, math.dist(first, second)]
                    )
                    value = max(value, height * 0.52 * math.exp(
                        -((branch_distance / max(half_width * 0.22, 1.0)) ** 2) * 1.7
                    ))
                output_row[x] = value
            elif kind == "VALLEY":
                floor = 1.0 - _smoothstep(half_width * 0.12, half_width, distance)
                bank = math.exp(-(((distance - half_width * 1.16) / max(shoulder * 0.26, 1.0)) ** 2))
                bank_lift = max(0.0, _finite(
                    params["valley_bank_lift_studs"], "Valley bank lift"
                ))
                output_row[x] = -depth * floor + bank_lift * bank
            elif kind == "CLIFF":
                signed = side * cliff_side * distance
                noise = (
                    math.sin(station * 0.022 + seed * 0.3)
                    + 0.45 * math.sin(station * 0.061 - seed * 0.13)
                ) * cliff_face * 0.28
                boundary = signed + noise
                drop = _smoothstep(-cliff_face, cliff_face, boundary)
                influence = 1.0 - _smoothstep(width * 0.7, width * 0.7 + shoulder, distance)
                output_row[x] = -depth * drop * influence
            elif kind == "GLACIER":
                trough = 1.0 - _smoothstep(half_width * 0.22, half_width, distance)
                moraine_center = half_width * 0.72
                moraine = math.exp(-(((distance - moraine_center) / max(shoulder * 0.16, 1.0)) ** 2))
                cirque = math.exp(-((station / max(half_width * 1.1, 1.0)) ** 2)) * math.exp(
                    -((distance / max(half_width * 1.15, 1.0)) ** 2)
                )
                ice_field = max(
                    0.0, _finite(params["ice_field_height_studs"], "Ice-field height")
                ) * math.exp(
                    -((station / max(half_width * 1.4, 1.0)) ** 2)
                    -((distance / max(half_width * 1.6, 1.0)) ** 2)
                )
                output_row[x] = (
                    -depth * max(trough, cirque)
                    + max(0.0, float(params["moraine_height_studs"])) * moraine
                    + ice_field
                )
            elif kind == "BARRIER":
                gap_mask = 1.0
                if barrier_gap_spacing > 0.0 and barrier_gap_width > 0.0:
                    phase = (station + seed * 13.0) % barrier_gap_spacing
                    gap_distance = min(phase, barrier_gap_spacing - phase)
                    gap_mask = _smoothstep(
                        barrier_gap_width * 0.5,
                        barrier_gap_width * 0.5 + max(spacing_x, spacing_y),
                        gap_distance,
                    )
                ridge = math.exp(-((distance / max(half_width * 0.32, 1.0)) ** 2) * 1.5)
                bank = math.exp(-((distance / max(half_width + shoulder, 1.0)) ** 2) * 1.5)
                output_row[x] = height * (0.78 * ridge + 0.22 * bank) * gap_mask

    return delta


def apply_landform_delta(grid, delta):
    """Apply an additive delta grid in-place and return the changed sample count."""
    if len(grid) != len(delta) or not grid or any(
        len(grid[row]) != len(delta[row]) for row in range(len(grid))
    ):
        raise ValueError("Landform delta grid must match the terrain grid")
    changed = 0
    for z, row in enumerate(grid):
        for x, value in enumerate(delta[z]):
            value = _finite(value, "Landform delta")
            if abs(value) > 1.0e-9:
                row[x] = _finite(row[x], "Terrain elevation") + value
                changed += 1
    return changed
