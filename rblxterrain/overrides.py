# SPDX-License-Identifier: MIT
"""Non-destructive mesh edit layers that survive procedural regeneration."""

def resample_delta_grid(delta_grid, target_width, target_height):
    """Bilinearly resample a row-major sculpt-delta field."""
    source_height = len(delta_grid)
    source_width = len(delta_grid[0]) if source_height else 0
    if source_width < 1 or source_height < 1:
        raise ValueError("Sculpt delta grid cannot be empty")
    target_width = max(1, int(target_width))
    target_height = max(1, int(target_height))
    if source_width == target_width and source_height == target_height:
        return [list(row) for row in delta_grid]
    output = []
    for y in range(target_height):
        sy = 0.0 if target_height == 1 else y * (source_height - 1) / float(target_height - 1)
        y0 = int(sy)
        y1 = min(source_height - 1, y0 + 1)
        ty = sy - y0
        row = []
        for x in range(target_width):
            sx = 0.0 if target_width == 1 else x * (source_width - 1) / float(target_width - 1)
            x0 = int(sx)
            x1 = min(source_width - 1, x0 + 1)
            tx = sx - x0
            top = float(delta_grid[y0][x0]) * (1.0 - tx) + float(delta_grid[y0][x1]) * tx
            bottom = float(delta_grid[y1][x0]) * (1.0 - tx) + float(delta_grid[y1][x1]) * tx
            row.append(top * (1.0 - ty) + bottom * ty)
        output.append(row)
    return output

def apply_sculpt_delta(height_grid, delta_grid, height_scale=1.0):
    """Apply stored mesh-local sculpt offsets to a freshly generated heightfield."""
    if height_scale == 0:
        raise ValueError("Height scale cannot be zero")
    target_height = len(height_grid)
    target_width = len(height_grid[0]) if target_height else 0
    delta = resample_delta_grid(delta_grid, target_width, target_height)
    for y in range(target_height):
        for x in range(target_width):
            height_grid[y][x] += delta[y][x] / float(height_scale)
    return height_grid
