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


def resample_color_grid(color_grid, target_width, target_height):
    """Bilinearly resample a row-major RGBA paint field."""
    target_width = max(1, int(target_width))
    target_height = max(1, int(target_height))
    try:
        import numpy as np
        source = np.asarray(color_grid, dtype=np.float32)
        if source.ndim != 3 or source.shape[2] != 4 or source.shape[0] < 1 or source.shape[1] < 1:
            raise ValueError("Paint color grid must have shape (height, width, 4)")
        source_height, source_width = source.shape[:2]
        if source_width == target_width and source_height == target_height:
            return source.copy()
        x = np.linspace(0.0, source_width - 1.0, target_width, dtype=np.float32)
        y = np.linspace(0.0, source_height - 1.0, target_height, dtype=np.float32)
        x0, y0 = np.floor(x).astype(np.intp), np.floor(y).astype(np.intp)
        x1, y1 = np.minimum(source_width - 1, x0 + 1), np.minimum(source_height - 1, y0 + 1)
        fx = (x - x0)[None, :, None]
        fy = (y - y0)[:, None, None]
        top = source[y0[:, None], x0[None, :]] * (1.0 - fx) + source[y0[:, None], x1[None, :]] * fx
        bottom = source[y1[:, None], x0[None, :]] * (1.0 - fx) + source[y1[:, None], x1[None, :]] * fx
        return top * (1.0 - fy) + bottom * fy
    except ImportError:
        source_height = len(color_grid)
        source_width = len(color_grid[0]) if source_height else 0
        if source_width < 1 or source_height < 1:
            raise ValueError("Paint color grid cannot be empty")
        if source_width == target_width and source_height == target_height:
            return [[tuple(color) for color in row] for row in color_grid]
        result = []
        for y in range(target_height):
            sy = 0.0 if target_height == 1 else y * (source_height - 1) / float(target_height - 1)
            y0, y1 = int(sy), min(source_height - 1, int(sy) + 1)
            ty = sy - y0
            row = []
            for x in range(target_width):
                sx = 0.0 if target_width == 1 else x * (source_width - 1) / float(target_width - 1)
                x0, x1 = int(sx), min(source_width - 1, int(sx) + 1)
                tx = sx - x0
                top_a, top_b = color_grid[y0][x0], color_grid[y0][x1]
                bottom_a, bottom_b = color_grid[y1][x0], color_grid[y1][x1]
                channels = []
                for channel in range(4):
                    top = float(top_a[channel]) * (1.0 - tx) + float(top_b[channel]) * tx
                    bottom = float(bottom_a[channel]) * (1.0 - tx) + float(bottom_b[channel]) * tx
                    channels.append(top * (1.0 - ty) + bottom * ty)
                row.append(tuple(channels))
            result.append(row)
        return result
