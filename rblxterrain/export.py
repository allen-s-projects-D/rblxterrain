# SPDX-License-Identifier: MIT
"""Color-management-independent PNG encoders for Roblox terrain interchange."""
import json
import os
import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

def _chunk(kind, data):
    payload = kind + data
    return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xffffffff)

def _write_png(path, width, height, bit_depth, color_type, rows):
    if width < 1 or height < 1:
        raise ValueError("PNG dimensions must be positive")
    with open(path, "wb") as stream:
        stream.write(PNG_SIGNATURE)
        stream.write(_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0)))
        compressor = zlib.compressobj(6)
        for row in rows:
            encoded = compressor.compress(b"\x00" + row)
            if encoded:
                stream.write(_chunk(b"IDAT", encoded))
        final = compressor.flush()
        if final:
            stream.write(_chunk(b"IDAT", final))
        stream.write(_chunk(b"IEND", b""))

def _row_gray16(row, minimum, maximum):
    span = maximum - minimum
    if span <= 0:
        span = 1.0
    if hasattr(row, "astype") and hasattr(row, "__array__"):
        import numpy as np
        values = np.asarray(row, dtype=np.float64)
        values = np.clip((values - minimum) / span, 0.0, 1.0)
        return np.rint(values * 65535.0).astype(">u2").tobytes()
    values = [max(0, min(65535, int(round(((float(value) - minimum) / span) * 65535.0)))) for value in row]
    return struct.pack(">" + ("H" * len(values)), *values)

def write_heightmap_png(path, grid, minimum=0.0, maximum=None):
    """Write a 16-bit grayscale PNG without passing through Blender color management.

    Minimum and maximum are world-height bounds, not tile-local normalization.
    Use the same bounds for every tile to preserve a common elevation scale.
    """
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 2 or height < 2:
        raise ValueError("Heightmap must be at least 2x2")
    if maximum is None:
        maximum = max(max(float(v) for v in row) for row in grid)
    if maximum <= minimum:
        raise ValueError("Heightmap maximum must exceed minimum")
    rows = (_row_gray16(row, float(minimum), float(maximum)) for row in reversed(grid))
    _write_png(path, width, height, 16, 0, rows)
    return {"width": width, "height": height, "bit_depth": 16, "minimum": float(minimum), "maximum": float(maximum)}

def write_colormap_png(path, material_grid, palette):
    """Write an RGB colormap using exact palette bytes and hard material boundaries."""
    materials = {entry["name"]: entry["rgb"] for entry in palette["materials"]}
    height = len(material_grid)
    width = len(material_grid[0]) if height else 0
    if width < 2 or height < 2:
        raise ValueError("Colormap must be at least 2x2")
    def rows():
        for row in reversed(material_grid):
            raw = bytearray()
            for name in row:
                try:
                    red, green, blue = materials[name]
                except KeyError:
                    raise ValueError("Material has no RGB key in palette: " + str(name))
                raw.extend((red, green, blue))
            yield bytes(raw)
    _write_png(path, width, height, 8, 2, rows())
    return {"width": width, "height": height, "bit_depth": 8, "color_type": "RGB"}

def write_rgb_png(path, rows_rgb):
    """Write explicit RGB tuples, useful for diagnostics and exact-color test fixtures."""
    height = len(rows_rgb)
    width = len(rows_rgb[0]) if height else 0
    if width < 1 or height < 1:
        raise ValueError("RGB image cannot be empty")
    def rows():
        for row in reversed(rows_rgb):
            raw = bytearray()
            for rgb in row:
                if len(rgb) != 3 or any(int(c) < 0 or int(c) > 255 for c in rgb):
                    raise ValueError("RGB values must contain three bytes")
                raw.extend(int(c) for c in rgb)
            yield bytes(raw)
    _write_png(path, width, height, 8, 2, rows())
    return width, height

def write_heightmap_metadata(path, grid, width_studs, depth_studs, vertical_scale_studs, seed,
                             world_span_studs=0.0, origin_x_studs=0.0, origin_y_studs=0.0,
                             sea_level_y=0.0, minimum_height=None, maximum_height=None):
    """Write a sidecar JSON describing the exact Studio selection settings."""
    height, width = len(grid), len(grid[0]) if grid else 0
    observed_min = min(min(float(v) for v in row) for row in grid) if height else 0.0
    observed_max = max(max(float(v) for v in row) for row in grid) if height else 0.0
    metadata = {
        "format": "RBLX Terrain Studio heightmap metadata",
        "format_version": 2,
        "heightmap": os.path.basename(path),
        "encoding": "PNG grayscale unsigned 16-bit big-endian",
        "width_samples": width,
        "height_samples": height,
        "studs_per_pixel": 4,
        "width_studs": float(width_studs),
        "depth_studs": float(depth_studs),
        "world_span_studs": float(world_span_studs),
        "tile_origin_x_studs": float(origin_x_studs),
        "tile_origin_z_studs": float(origin_y_studs),
        "vertical_scale_studs": float(vertical_scale_studs),
        "sea_level_y_studs": float(sea_level_y),
        "heightmap_minimum_y_studs": float(minimum_height if minimum_height is not None else sea_level_y),
        "heightmap_maximum_y_studs": float(maximum_height if maximum_height is not None else sea_level_y + vertical_scale_studs),
        "observed_minimum_y_studs": float(observed_min + sea_level_y),
        "observed_maximum_y_studs": float(observed_max + sea_level_y),
        "seed": int(seed),
        "axes": {"blender_x": "roblox_x", "blender_y": "roblox_z", "blender_z": "roblox_y"},
        "image_orientation": "left_to_right is negative-to-positive X; top_to_bottom is positive-to-negative Z",
        "normalization": "fixed shared world-height range; do not normalize tiles independently"
    }
    metadata_path = os.path.splitext(path)[0] + ".json"
    with open(metadata_path, "w", encoding="utf-8") as stream:
        json.dump(metadata, stream, indent=2)
        stream.write("\n")
    return metadata_path
