# SPDX-License-Identifier: MIT
"""Roblox-friendly 16-bit grayscale PNG heightmap writer (stdlib only)."""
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
