# SPDX-License-Identifier: MIT
"""D8 flow accumulation and procedural river-channel carving."""
import math

def apply_river_carving(grid, strength=0.035, threshold_ratio=0.002):
    """Carve a deterministic drainage network from steepest-descent flow accumulation.

    Each sample contributes one unit of runoff. Flow is propagated in descending
    elevation order, so every cell is processed before its downstream receiver.
    """
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 3 or height < 3 or strength <= 0:
        return grid
    count = width * height
    accumulation = [1.0] * count
    order = sorted(range(count), key=lambda idx: grid[idx // width][idx % width], reverse=True)
    for idx in order:
        x, y = idx % width, idx // width
        current = grid[y][x]
        lowest = current
        receiver = -1
        for oy in (-1, 0, 1):
            ny = y + oy
            if ny < 0 or ny >= height:
                continue
            for ox in (-1, 0, 1):
                if ox == 0 and oy == 0:
                    continue
                nx = x + ox
                if nx < 0 or nx >= width:
                    continue
                neighbor = grid[ny][nx]
                if neighbor < lowest:
                    lowest = neighbor
                    receiver = ny * width + nx
        if receiver >= 0:
            accumulation[receiver] += accumulation[idx]
    threshold = max(4.0, count * max(0.0001, min(0.1, threshold_ratio)))
    scale = max(1.0, math.log1p(count / threshold))
    for idx, flow in enumerate(accumulation):
        if flow <= threshold:
            continue
        x, y = idx % width, idx // width
        if grid[y][x] <= 0.0:
            continue
        strength_factor = min(1.0, math.log1p(flow / threshold) / scale)
        grid[y][x] = max(0.0, grid[y][x] - strength * strength_factor)
    return grid
