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
