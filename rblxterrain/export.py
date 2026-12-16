# SPDX-License-Identifier: MIT
"""Color-management-independent PNG encoders for Roblox terrain interchange."""
import json
import math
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

def _row_gray16(row, minimum, maximum, value_scale=1.0, value_offset=0.0):
    span = maximum - minimum
    if span <= 0:
        span = 1.0
    if hasattr(row, "astype") and hasattr(row, "__array__"):
        import numpy as np
        values = np.asarray(row, dtype=np.float64) * value_scale + value_offset
        values = np.clip((values - minimum) / span, 0.0, 1.0)
        return np.rint(values * 65535.0).astype(">u2").tobytes()
    values = [max(0, min(65535, int(round((((float(value)*value_scale+value_offset) - minimum) / span) * 65535.0)))) for value in row]
    return struct.pack(">" + ("H" * len(values)), *values)

def _row_gray8(row, minimum, maximum, value_scale=1.0, value_offset=0.0):
    span = maximum - minimum
    if span <= 0:
        span = 1.0
    if hasattr(row, "astype") and hasattr(row, "__array__"):
        import numpy as np
        values = np.asarray(row, dtype=np.float64) * value_scale + value_offset
        values = np.clip((values - minimum) / span, 0.0, 1.0)
        return np.rint(values * 255.0).astype(np.uint8).tobytes()
    values = [
        max(0, min(255, int(round(
            (((float(value) * value_scale + value_offset) - minimum) / span) * 255.0
        ))))
        for value in row
    ]
    return bytes(values)


def write_heightmap_png(path, grid, minimum=0.0, maximum=None, value_scale=1.0, value_offset=0.0):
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
    rows = (_row_gray16(row, float(minimum), float(maximum), float(value_scale), float(value_offset)) for row in reversed(grid))
    _write_png(path, width, height, 16, 0, rows)
    return {"width": width, "height": height, "bit_depth": 16, "minimum": float(minimum), "maximum": float(maximum)}


def write_heightmap_png_8bit(path, grid, minimum=0.0, maximum=None,
                             value_scale=1.0, value_offset=0.0):
    """Write an 8-bit grayscale compatibility image with the identical height range."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 2 or height < 2:
        raise ValueError("Heightmap must be at least 2x2")
    if maximum is None:
        maximum = max(max(float(v) for v in row) for row in grid)
    if maximum <= minimum:
        raise ValueError("Heightmap maximum must exceed minimum")
    rows = (
        _row_gray8(row, float(minimum), float(maximum), float(value_scale), float(value_offset))
        for row in reversed(grid)
    )
    _write_png(path, width, height, 8, 0, rows)
    return {"width": width, "height": height, "bit_depth": 8,
            "minimum": float(minimum), "maximum": float(maximum)}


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

def write_biome_raw8(path, biome_grid):
    """Write top-down unsigned-byte biome IDs for the companion voxel importer."""
    height = len(biome_grid)
    width = len(biome_grid[0]) if height else 0
    if width < 2 or height < 2 or any(len(row) != width for row in biome_grid):
        raise ValueError("Biome map must be a rectangular grid of at least 2x2")
    with open(path, "wb") as stream:
        for row in reversed(biome_grid):
            values = []
            for value in row:
                numeric = float(value)
                if not math.isfinite(numeric) or int(numeric) != numeric or numeric < 0 or numeric > 255:
                    raise ValueError("Biome IDs must be finite unsigned bytes")
                values.append(int(numeric))
            stream.write(bytes(values))
    return {"width": width, "height": height, "encoding": "unsigned 8-bit biome IDs"}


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
                             sea_level_y=0.0, minimum_height=None, maximum_height=None,
                             value_scale=None, value_offset=None, studs_per_pixel=None,
                             sample_spacing_x_studs=None, sample_spacing_z_studs=None):
    """Write a sidecar JSON describing the exact Studio selection settings."""
    height, width = len(grid), len(grid[0]) if grid else 0
    observed_min = min(min(float(v) for v in row) for row in grid) if height else 0.0
    observed_max = max(max(float(v) for v in row) for row in grid) if height else 0.0
    resolved_scale = float(vertical_scale_studs if value_scale is None else value_scale)
    resolved_offset = float(sea_level_y if value_offset is None else value_offset)
    observed_minimum_world = observed_min * resolved_scale + resolved_offset
    observed_maximum_world = observed_max * resolved_scale + resolved_offset
    metadata = {
        "format": "RBLX Terrain Studio heightmap metadata",
        "format_version": 2,
        "heightmap": os.path.basename(path),
        "encoding": "PNG grayscale unsigned 16-bit big-endian",
        "width_samples": width,
        "height_samples": height,
        "studs_per_pixel": int(studs_per_pixel) if studs_per_pixel is not None else None,
        "sample_spacing_x_studs": float(sample_spacing_x_studs) if sample_spacing_x_studs is not None else None,
        "sample_spacing_z_studs": float(sample_spacing_z_studs) if sample_spacing_z_studs is not None else None,
        "width_studs": float(width_studs),
        "depth_studs": float(depth_studs),
        "world_span_studs": float(world_span_studs),
        "tile_origin_x_studs": float(origin_x_studs),
        "tile_origin_z_studs": float(origin_y_studs),
        "vertical_scale_studs": float(vertical_scale_studs),
        "sea_level_y_studs": float(sea_level_y),
        "heightmap_minimum_y_studs": float(minimum_height if minimum_height is not None else sea_level_y),
        "heightmap_maximum_y_studs": float(maximum_height if maximum_height is not None else sea_level_y + vertical_scale_studs),
        "observed_minimum_y_studs": float(observed_minimum_world),
        "observed_maximum_y_studs": float(observed_maximum_world),
        "maximum_elevation_studs": float(observed_maximum_world),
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


def write_material_colormap_from_fields(path, height_grid, slope_grid, palette):
    """Stream an exact-key Roblox colormap from elevation and slope fields."""
    from .materials import classify_material_name
    colors = {entry["name"]: entry["rgb"] for entry in palette["materials"]}
    names = ("Water", "Snow", "Rock", "Basalt", "Sand", "Grass")
    fallback = (
        "Ground" if "Ground" in colors else
        "Grass" if "Grass" in colors else
        next((entry["name"] for entry in palette["materials"] if entry["name"] not in ("Air", "Water")), None)
    )
    if fallback is None:
        raise ValueError("Palette needs at least one solid material for automatic colormap fallback")
    for name in names:
        if name not in colors:
            colors[name] = colors[fallback]
    height = len(height_grid)
    width = len(height_grid[0]) if height else 0
    if width < 2 or height < 2 or len(slope_grid) != height:
        raise ValueError("Height and slope fields must be matching grids of at least 2x2")
    def rows():
        for y in range(height-1, -1, -1):
            hrow, srow = height_grid[y], slope_grid[y]
            if hasattr(hrow, "__array__"):
                import numpy as np
                h = np.asarray(hrow, dtype=np.float64)
                slope = np.asarray(srow, dtype=np.float64)
                rgb = np.empty((width, 3), dtype=np.uint8)
                rgb[:] = colors.get("Grass", colors[fallback])
                if "Sand" in colors:
                    rgb[h <= float(palette["rules"].get("sand_below", 0.10))] = colors["Sand"]
                if "Basalt" in colors:
                    rgb[h >= float(palette["rules"].get("rock_height_above", 0.70))] = colors["Basalt"]
                if "Rock" in colors:
                    rgb[slope >= float(palette["rules"].get("rock_slope_above", 0.56))] = colors["Rock"]
                if "Snow" in colors:
                    rgb[h >= float(palette["rules"].get("snow_above", 0.84))] = colors["Snow"]
                if "Water" in colors:
                    rgb[h <= float(palette["rules"].get("water_below", -1.0))] = colors["Water"]
                yield rgb.tobytes()
            else:
                raw = bytearray()
                for x in range(width):
                    name = classify_material_name(float(hrow[x]), float(srow[x]), palette["rules"])
                    raw.extend(colors.get(name, colors[fallback]))
                yield bytes(raw)
    _write_png(path, width, height, 8, 2, rows())
    return {"width": width, "height": height, "bit_depth": 8, "color_type": "RGB"}

def write_roblox_studio_instructions(path, width_studs, depth_studs, vertical_range_studs,
                                     origin_x, origin_z, sea_level_y, tile_name,
                                     minimum_y=None, maximum_y=None, fallback_heightmap=None):
    """Write explicit Terrain Editor Import selection and sea-level settings."""
    minimum_y = float(sea_level_y if minimum_y is None else minimum_y)
    maximum_y = float(sea_level_y + vertical_range_studs if maximum_y is None else maximum_y)
    selection_height = maximum_y - minimum_y
    center_y = (minimum_y + maximum_y) * 0.5
    content = [
        "RBLX TERRAIN STUDIO - ROBLOX STUDIO IMPORT",
        "Tile: " + str(tile_name),
        "",
        "Terrain Editor > Create > Import",
        "Heightmap: Height.png",
        "Colormap: Colormap.png",
        "",
        "Enter these values in the Terrain Editor selection settings:",
        "Selection Size X: %.3f" % width_studs,
        "Selection Size Y: %.3f" % selection_height,
        "Selection Size Z: %.3f" % depth_studs,
        "Selection Position X: %.3f" % origin_x,
        "Selection Position Y: %.3f" % center_y,
        "Selection Position Z: %.3f" % origin_z,
        "",
        "Height mapping:",
        "Black = %.3f studs (bottom of the imported elevation range)" % minimum_y,
        "White = %.3f studs (top of the imported elevation range)" % maximum_y,
        "Sea Level Y: %.3f studs" % sea_level_y,
        "",
        "Sampling: 1 pixel = 4 x 4 studs (one Roblox terrain voxel per pixel).",
        "Image axes: left-to-right = negative-to-positive X; top-to-bottom = positive-to-negative Z.",
        "Blender axes: X -> Roblox X, Y -> Roblox Z, Z -> Roblox Y.",
        "Do not resize or resample either PNG before import.",
        "",
        "STUDIO COMPANION - DIRECT VOXEL IMPORT",
        "Select these six terrain files from this same tile folder:",
        "Height.raw16, Colormap.raw24, Height.json, palette.json, Biome.raw8 and Geology.json.",
        "This path writes 4-stud voxels with biome surface materials, depth-based strata, caves, chambers and overhang shelves.",
        "The native PNG heightmap/colormap path above is surface-only and cannot represent caves or overhangs.",
        "Direct voxel import streams bounded write blocks and has no fixed per-tile cell-count ceiling.",
        "Optional environmental placement: also select Instances.json, then use Place environment instances.",
        "The instance manifest references named Model/BasePart templates in ServerStorage/RBLXTerrainAssets."
    ]
    if fallback_heightmap:
        content.insert(6, "Compatibility fallback heightmap (same elevation range): " + str(fallback_heightmap))
    with open(path, "w", encoding="utf-8") as stream:
        stream.write("\n".join(content) + "\n")


def write_heightmap_raw16(path, grid, minimum=0.0, maximum=1.0, value_scale=1.0, value_offset=0.0):
    """Write big-endian unsigned 16-bit samples in the same top-down order as Height.png."""
    if not grid or len(grid) < 2 or len(grid[0]) < 2:
        raise ValueError("Raw heightmap must be at least 2x2")
    if maximum <= minimum:
        raise ValueError("Heightmap maximum must exceed minimum")
    with open(path, "wb") as stream:
        for row in reversed(grid):
            stream.write(_row_gray16(row, minimum, maximum, value_scale, value_offset))

def write_material_raw24_from_fields(path, height_grid, slope_grid, palette):
    """Write exact RGB triplets for the companion Studio plugin, without PNG decoding."""
    from .materials import classify_material_name
    colors = {entry["name"]: bytes(entry["rgb"]) for entry in palette["materials"]}
    fallback = (
        "Ground" if "Ground" in colors else
        "Grass" if "Grass" in colors else
        next((entry["name"] for entry in palette["materials"] if entry["name"] not in ("Air", "Water")), None)
    )
    if fallback is None:
        raise ValueError("Palette needs at least one solid material for automatic colormap fallback")
    height = len(height_grid)
    width = len(height_grid[0]) if height else 0
    if width < 2 or height < 2 or len(slope_grid) != height:
        raise ValueError("Height and slope fields must be matching grids of at least 2x2")
    with open(path, "wb") as stream:
        for y in range(height-1, -1, -1):
            hrow, srow = height_grid[y], slope_grid[y]
            if hasattr(hrow, "__array__"):
                import numpy as np
                h = np.asarray(hrow, dtype=np.float64)
                slope = np.asarray(srow, dtype=np.float64)
                rgb = np.empty((width, 3), dtype=np.uint8)
                rgb[:] = colors.get("Grass", colors[fallback])
                rules = palette["rules"]
                rgb[h <= float(rules.get("sand_below", 0.10))] = colors.get("Sand", colors[fallback])
                rgb[h >= float(rules.get("rock_height_above", 0.70))] = colors.get("Basalt", colors[fallback])
                rgb[slope >= float(rules.get("rock_slope_above", 0.56))] = colors.get("Rock", colors[fallback])
                rgb[h >= float(rules.get("snow_above", 0.84))] = colors.get("Snow", colors[fallback])
                rgb[h <= float(rules.get("water_below", -1.0))] = colors.get("Water", colors[fallback])
                stream.write(rgb.tobytes())
            else:
                raw = bytearray()
                for x in range(width):
                    name = classify_material_name(float(hrow[x]), float(srow[x]), palette["rules"])
                    raw.extend(colors.get(name, colors[fallback]))
                stream.write(raw)


def write_material_raw24_grid(path, material_grid, palette):
    """Write raw RGB triplets from explicit palette material names."""
    colors = {entry["name"]: bytes(entry["rgb"]) for entry in palette["materials"]}
    height = len(material_grid)
    width = len(material_grid[0]) if height else 0
    if width < 2 or height < 2:
        raise ValueError("Raw material grid must be at least 2x2")
    with open(path, "wb") as stream:
        for row in reversed(material_grid):
            raw = bytearray()
            for name in row:
                if name not in colors:
                    raise ValueError("Material has no RGB key in palette: " + str(name))
                raw.extend(colors[name])
            stream.write(raw)
