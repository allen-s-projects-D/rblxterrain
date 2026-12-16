# SPDX-License-Identifier: MIT
"""Roblox-friendly 16-bit grayscale PNG heightmap writer (stdlib only)."""
import json
import os
import struct
import zlib

def write_heightmap_png(path, grid, vertical_scale=1.0):
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 2 or height < 2:
        raise ValueError("Heightmap must be at least 2x2")
    maximum = max(max(row) for row in grid) or 1.0
    rows = []
    for row in reversed(grid):
        raw = bytearray([0])
        for value in row:
            sample = max(0, min(65535, int(round((value / maximum) * 65535))))
            raw.extend(struct.pack(">H", sample))
        rows.append(bytes(raw))
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 16, 0, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as stream:
        stream.write(png)

def write_heightmap_metadata(path, grid, width_studs, depth_studs, vertical_scale_studs, seed, world_span_studs=0.0, origin_x_studs=0.0, origin_y_studs=0.0):
    """Write a sidecar JSON describing the exact world-space mapping."""
    maximum_fraction = max(max(row) for row in grid) if grid else 0.0
    height, width = len(grid), len(grid[0]) if grid else 0
    metadata = {
        "format": "RBLX Terrain Studio heightmap metadata",
        "format_version": 1,
        "heightmap": os.path.basename(path),
        "encoding": "PNG grayscale unsigned 16-bit",
        "width_samples": width,
        "height_samples": height,
        "width_studs": float(width_studs),
        "depth_studs": float(depth_studs),
        "world_span_studs": float(world_span_studs),
        "tile_origin_x_studs": float(origin_x_studs),
        "tile_origin_y_studs": float(origin_y_studs),
        "vertical_scale_studs": float(vertical_scale_studs),
        "maximum_elevation_fraction": float(maximum_fraction),
        "maximum_elevation_studs": float(maximum_fraction * vertical_scale_studs),
        "seed": int(seed),
        "normalization": "per-tile minimum-to-maximum; see maximum_elevation_studs"
    }
    metadata_path = os.path.splitext(path)[0] + ".json"
    with open(metadata_path, "w", encoding="utf-8") as stream:
        json.dump(metadata, stream, indent=2)
        stream.write("\n")
    return metadata_path
