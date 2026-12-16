# SPDX-License-Identifier: MIT
"""D8 flow accumulation and procedural river-channel carving."""
import math
from array import array

def apply_river_carving(grid, strength=0.035, threshold_ratio=0.002):
    """Carve a deterministic drainage network from steepest-descent flow accumulation.

    Each sample contributes one unit of runoff. Flow is propagated in descending
    elevation order, so every cell is processed before its downstream receiver.
    """
    n = len(grid)
    if n < 3 or strength <= 0:
        return grid
    count = n * n
    downstream = array("i", [-1]) * count
    accumulation = [1.0] * count
    order = sorted(range(count), key=lambda idx: grid[idx // n][idx % n], reverse=True)
    for idx in order:
        x, y = idx % n, idx // n
        current = grid[y][x]
        lowest = current
        receiver = -1
        for oy in (-1, 0, 1):
            ny = y + oy
            if ny < 0 or ny >= n:
                continue
            for ox in (-1, 0, 1):
                if ox == 0 and oy == 0:
                    continue
                nx = x + ox
                if nx < 0 or nx >= n:
                    continue
                neighbor = grid[ny][nx]
                if neighbor < lowest:
                    lowest = neighbor
                    receiver = ny * n + nx
        downstream[idx] = receiver
        if receiver >= 0:
            accumulation[receiver] += accumulation[idx]
    threshold = max(4.0, count * max(0.0001, min(0.1, threshold_ratio)))
    scale = max(1.0, math.log1p(count / threshold))
    for idx, flow in enumerate(accumulation):
        if flow <= threshold:
            continue
        x, y = idx % n, idx // n
        strength_factor = min(1.0, math.log1p(flow / threshold) / scale)
        grid[y][x] = max(0.0, grid[y][x] - strength * strength_factor)
    return grid
