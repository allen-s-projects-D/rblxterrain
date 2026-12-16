# SPDX-License-Identifier: MIT
"""Tiled Roblox Terrain Importer package generation."""
import json
import math
import os
from dataclasses import replace

from .engine import generate_heightfield, apply_hydraulic_erosion, apply_thermal_erosion
from .hydrology import apply_river_carving
from .materials import load_palette
from .export import (
    write_heightmap_png, write_material_colormap_from_fields,
    write_roblox_studio_instructions, write_heightmap_metadata, write_colormap_png,
    write_heightmap_raw16, write_material_raw24_from_fields, write_material_raw24_grid
)

STUDS_PER_PIXEL = 4
MAX_IMAGE_PIXELS = 4096
MAX_TILE_STUDS = STUDS_PER_PIXEL * MAX_IMAGE_PIXELS

def compute_slope_field(height_grid, vertical_range_studs, sample_spacing=4.0):
    """Calculate normalized slope angle from the actual scaled heightfield."""
    height = len(height_grid)
    width = len(height_grid[0]) if height else 0
    if width < 2 or height < 2:
        raise ValueError("Slope calculation needs at least a 2x2 heightfield")
    try:
        import numpy as np
        values = np.asarray(height_grid, dtype=np.float64) * float(vertical_range_studs)
        if height > 2 and width > 2:
            dz, dx = np.gradient(values, float(sample_spacing), float(sample_spacing))
        else:
            dz = np.zeros_like(values)
            dx = np.zeros_like(values)
            dx[:, 1:-1] = (values[:, 2:] - values[:, :-2]) / (2.0 * sample_spacing)
            dx[:, 0] = (values[:, 1] - values[:, 0]) / sample_spacing
            dx[:, -1] = (values[:, -1] - values[:, -2]) / sample_spacing
            dz[1:-1, :] = (values[2:, :] - values[:-2, :]) / (2.0 * sample_spacing)
            dz[0, :] = (values[1, :] - values[0, :]) / sample_spacing
            dz[-1, :] = (values[-1, :] - values[-2, :]) / sample_spacing
        return np.arctan(np.sqrt(dx * dx + dz * dz)) / (math.pi * 0.5)
    except ImportError:
        result = []
        for y in range(height):
            row = []
            for x in range(width):
                left = float(height_grid[y][max(0, x - 1)]) * vertical_range_studs
                right = float(height_grid[y][min(width - 1, x + 1)]) * vertical_range_studs
                down = float(height_grid[max(0, y - 1)][x]) * vertical_range_studs
                up = float(height_grid[min(height - 1, y + 1)][x]) * vertical_range_studs
                dx = (right - left) / (sample_spacing * (2 if 0 < x < width - 1 else 1))
                dz = (up - down) / (sample_spacing * (2 if 0 < y < height - 1 else 1))
                row.append(math.atan(math.sqrt(dx * dx + dz * dz)) / (math.pi * 0.5))
            result.append(row)
        return result

def _resample_coarse_delta(delta_grid, target_width, target_height):
    source_height = len(delta_grid)
    source_width = len(delta_grid[0]) if source_height else 0
    try:
        import numpy as np
        source = np.asarray(delta_grid, dtype=np.float32)
        x = np.linspace(0.0, source_width - 1.0, int(target_width), dtype=np.float32)
        y = np.linspace(0.0, source_height - 1.0, int(target_height), dtype=np.float32)
        x0 = np.floor(x).astype(np.intp)
        y0 = np.floor(y).astype(np.intp)
        x1 = np.minimum(source_width - 1, x0 + 1)
        y1 = np.minimum(source_height - 1, y0 + 1)
        fx = (x - x0)[None, :]
        fy = (y - y0)[:, None]
        top = source[y0[:, None], x0[None, :]] * (1.0 - fx) + source[y0[:, None], x1[None, :]] * fx
        bottom = source[y1[:, None], x0[None, :]] * (1.0 - fx) + source[y1[:, None], x1[None, :]] * fx
        return top * (1.0 - fy) + bottom * fy
    except ImportError:
        from .overrides import resample_delta_grid
        return resample_delta_grid(delta_grid, target_width, target_height)

def _apply_export_erosion(grid, cfg):
    """Run expensive erosion on a coarse field and transfer its broad-form delta."""
    erosion_enabled = bool(cfg.erosion_iterations or cfg.thermal_iterations or cfg.river_strength)
    if not erosion_enabled:
        return grid
    target_height = len(grid)
    target_width = len(grid[0]) if target_height else 0
    coarse_width = min(257, max(17, target_width))
    coarse_height = min(257, max(17, target_height))
    coarse_cfg = replace(
        cfg, resolution=(coarse_width, coarse_height), sample_spacing=0.0,
        erosion_iterations=0, thermal_iterations=0, river_strength=0.0
    )
    coarse = generate_heightfield(coarse_cfg)
    try:
        import numpy as np
        before = np.asarray(coarse, dtype=np.float32).copy()
    except ImportError:
        before = [list(row) for row in coarse]
    if cfg.erosion_iterations:
        apply_hydraulic_erosion(
            coarse, min(int(cfg.erosion_iterations), 50000),
            cfg.erosion_rain, cfg.erosion_capacity, cfg.erosion_deposition, cfg.seed
        )
    if cfg.river_strength:
        apply_river_carving(coarse, cfg.river_strength, cfg.river_threshold)
    if cfg.thermal_iterations:
        apply_thermal_erosion(coarse, min(int(cfg.thermal_iterations), 8),
                              cfg.thermal_talus, cfg.thermal_strength)
    if hasattr(before, "__array__"):
        delta = before - np.asarray(coarse, dtype=np.float32)
    else:
        delta = [[before[y][x] - coarse[y][x] for x in range(coarse_width)]
                 for y in range(coarse_height)]
    expanded = _resample_coarse_delta(delta, target_width, target_height)
    if hasattr(grid, "__array__"):
        grid -= expanded
    else:
        for y in range(target_height):
            for x in range(target_width):
                grid[y][x] -= expanded[y][x]
    return grid

def _validate_export_dimensions(width_studs, depth_studs, tile_size_studs):
    for label, value in (("width", width_studs), ("depth", depth_studs), ("tile size", tile_size_studs)):
        if int(value) != value or value <= 0 or value % STUDS_PER_PIXEL:
            raise ValueError("%s must be a positive whole number divisible by 4 studs" % label)
    tile_size_studs = min(int(tile_size_studs), MAX_TILE_STUDS)
    if tile_size_studs < STUDS_PER_PIXEL * 2:
        raise ValueError("Tile size must be at least 8 studs")
    return tile_size_studs

def write_orientation_test(output_dir, palette):
    """Create an unmistakable raised L landmark to verify import image orientation."""
    os.makedirs(output_dir, exist_ok=True)
    side = 64
    heights = [[0.20 for _ in range(side)] for _ in range(side)]
    materials = [["Grass" for _ in range(side)] for _ in range(side)]
    # Grid row 0 is world -Z (south); the PNG encoder places it at the image bottom.
    for y in range(side):
        for x in range(side):
            if x < 7 or (y < 7 and x < 36):
                heights[y][x] = 0.90
                materials[y][x] = "Rock"
    colors = {entry["name"] for entry in palette["materials"]}
    if not {"Grass", "Rock"}.issubset(colors):
        raise ValueError("Orientation fixture requires Grass and Rock palette entries")
    height_path = os.path.join(output_dir, "Height_L_Test.png")
    color_path = os.path.join(output_dir, "Colormap_L_Test.png")
    write_heightmap_png(height_path, heights, minimum=0.0, maximum=1.0)
    write_colormap_png(color_path, materials, palette)
    write_roblox_studio_instructions(
        os.path.join(output_dir, "Studio_L_Test.txt"),
        side * STUDS_PER_PIXEL, side * STUDS_PER_PIXEL, 1.0,
        0.0, 0.0, 0.0, "Orientation L Test"
    )
    with open(os.path.join(output_dir, "EXPECTED_ORIENTATION.txt"), "w", encoding="utf-8") as stream:
        stream.write(
            "After importing the test tile in Studio, the raised Rock L must appear in the southwest corner: "
            "the vertical stroke is on negative X (left), and the horizontal foot is on negative Z (south/bottom). "
            "If it appears mirrored or rotated, record the observed transform before exporting the production map.\n"
        )
    return {"heightmap": height_path, "colormap": color_path}

def export_roblox_tiles(cfg, output_dir, tile_size_studs=MAX_TILE_STUDS, sea_level_y=0.0,
                        palette_path=None, progress=None, include_orientation_test=True,
                        painted_material_grid=None):
    """Generate a tiled, fixed-scale, 4-stud-per-pixel Roblox import package.

    cfg.width/depth describe the full map; cfg.origin_x/origin_y are its world-space
    center in Blender X/Y (Roblox X/Z). Tile noise is evaluated at each pixel center.
    """
    tile_size_studs = _validate_export_dimensions(cfg.width, cfg.depth, tile_size_studs)
    if cfg.width > MAX_TILE_STUDS * 256 or cfg.depth > MAX_TILE_STUDS * 256:
        raise ValueError("Requested world exceeds supported tiling bounds")
    palette = load_palette(palette_path)
    os.makedirs(output_dir, exist_ok=True)
    world_min_x = cfg.origin_x - cfg.width * 0.5
    world_min_z = cfg.origin_y - cfg.depth * 0.5
    max_pixels = tile_size_studs // STUDS_PER_PIXEL
    total_pixels_x = int(cfg.width // STUDS_PER_PIXEL)
    total_pixels_z = int(cfg.depth // STUDS_PER_PIXEL)
    cols = int(math.ceil(total_pixels_x / float(max_pixels)))
    rows = int(math.ceil(total_pixels_z / float(max_pixels)))
    base_w, extra_w = divmod(total_pixels_x, cols)
    base_d, extra_d = divmod(total_pixels_z, rows)
    tile_widths = [(base_w + (1 if col < extra_w else 0)) * STUDS_PER_PIXEL for col in range(cols)]
    tile_depths = [(base_d + (1 if row < extra_d else 0)) * STUDS_PER_PIXEL for row in range(rows)]
    x_offsets = []
    cursor = world_min_x
    for tile_width_value in tile_widths:
        x_offsets.append(cursor)
        cursor += tile_width_value
    z_offsets = []
    cursor = world_min_z
    for tile_depth_value in tile_depths:
        z_offsets.append(cursor)
        cursor += tile_depth_value
    tiles = []
    total = rows * cols
    completed = 0
    for row in range(rows):
        tile_z0 = z_offsets[row]
        tile_depth = tile_depths[row]
        for col in range(cols):
            tile_x0 = x_offsets[col]
            tile_width = tile_widths[col]
            if tile_width % STUDS_PER_PIXEL or tile_depth % STUDS_PER_PIXEL:
                raise ValueError("Every tile dimension must align to the 4-stud terrain voxel grid")
            pixel_width = int(tile_width // STUDS_PER_PIXEL)
            pixel_height = int(tile_depth // STUDS_PER_PIXEL)
            center_x = tile_x0 + tile_width * 0.5
            center_z = tile_z0 + tile_depth * 0.5
            tile_name = "Tile_R%03d_C%03d" % (row, col)
            tile_dir = os.path.join(output_dir, tile_name)
            os.makedirs(tile_dir, exist_ok=True)
            tile_cfg = replace(
                cfg, width=tile_width, depth=tile_depth,
                origin_x=center_x, origin_y=center_z,
                resolution=(pixel_width, pixel_height), sample_spacing=float(STUDS_PER_PIXEL)
            )
            grid = generate_heightfield(tile_cfg)
            _apply_export_erosion(grid, tile_cfg)
            slope = compute_slope_field(grid, cfg.height, STUDS_PER_PIXEL)
            height_path = os.path.join(tile_dir, "Height.png")
            color_path = os.path.join(tile_dir, "Colormap.png")
            raw_height_path = os.path.join(tile_dir, "Height.raw16")
            raw_color_path = os.path.join(tile_dir, "Colormap.raw24")
            studio_path = os.path.join(tile_dir, "Studio.txt")
            metadata_path = os.path.join(tile_dir, "metadata.json")
            write_heightmap_png(
                height_path, grid,
                minimum=float(sea_level_y - cfg.ocean_depth * cfg.height),
                maximum=float(sea_level_y + cfg.height),
                value_scale=float(cfg.height),
                value_offset=float(sea_level_y)
            )
            tile_materials = None
            if painted_material_grid is not None:
                source_h = len(painted_material_grid)
                source_w = len(painted_material_grid[0]) if source_h else 0
                if source_w < 2 or source_h < 2:
                    raise ValueError("Painted material field must be at least 2x2")
                tile_materials = []
                for py in range(pixel_height):
                    world_z = tile_z0 + (py + 0.5) * STUDS_PER_PIXEL
                    sy = max(0, min(source_h - 1, int(round(
                        ((world_z - world_min_z) / float(cfg.depth)) * (source_h - 1)
                    ))))
                    row_materials = []
                    for px in range(pixel_width):
                        world_x = tile_x0 + (px + 0.5) * STUDS_PER_PIXEL
                        sx = max(0, min(source_w - 1, int(round(
                            ((world_x - world_min_x) / float(cfg.width)) * (source_w - 1)
                        ))))
                        row_materials.append(painted_material_grid[sy][sx])
                    tile_materials.append(row_materials)
                write_colormap_png(color_path, tile_materials, palette)
            else:
                write_material_colormap_from_fields(color_path, grid, slope, palette)
            write_heightmap_raw16(
                raw_height_path, grid,
                minimum=float(sea_level_y - cfg.ocean_depth * cfg.height), maximum=float(sea_level_y + cfg.height),
                value_scale=float(cfg.height), value_offset=float(sea_level_y)
            )
            if tile_materials is not None:
                write_material_raw24_grid(raw_color_path, tile_materials, palette)
            else:
                write_material_raw24_from_fields(raw_color_path, grid, slope, palette)
            write_roblox_studio_instructions(
                studio_path, tile_width, tile_depth, cfg.height * (1.0 + cfg.ocean_depth),
                center_x, center_z, sea_level_y, tile_name,
                sea_level_y - cfg.ocean_depth * cfg.height, sea_level_y + cfg.height
            )
            write_heightmap_metadata(
                height_path, grid, tile_width, tile_depth, cfg.height, cfg.seed,
                cfg.world_span, center_x, center_z, sea_level_y,
                sea_level_y - cfg.ocean_depth * cfg.height, sea_level_y + cfg.height,
                value_scale=cfg.height, value_offset=sea_level_y,
                studs_per_pixel=STUDS_PER_PIXEL,
                sample_spacing_x_studs=STUDS_PER_PIXEL,
                sample_spacing_z_studs=STUDS_PER_PIXEL
            )
            # Store the exact palette snapshot with each tile so later edits do not
            # silently change the meaning of previously exported colors.
            with open(os.path.join(tile_dir, "palette.json"), "w", encoding="utf-8") as stream:
                json.dump(palette, stream, indent=2)
                stream.write("\n")
            tile_info = {
                "name": tile_name,
                "row": row,
                "column": col,
                "heightmap": os.path.relpath(height_path, output_dir).replace("\\", "/"),
                "colormap": os.path.relpath(color_path, output_dir).replace("\\", "/"),
                "height_raw16": os.path.relpath(raw_height_path, output_dir).replace("\\", "/"),
                "colormap_raw24": os.path.relpath(raw_color_path, output_dir).replace("\\", "/"),
                "studio_instructions": os.path.relpath(studio_path, output_dir).replace("\\", "/"),
                "metadata": os.path.relpath(os.path.splitext(height_path)[0] + ".json", output_dir).replace("\\", "/"),
                "width_pixels": pixel_width,
                "height_pixels": pixel_height,
                "width_studs": tile_width,
                "depth_studs": tile_depth,
                "origin_x_studs": center_x,
                "origin_z_studs": center_z,
                "sea_level_y_studs": sea_level_y
            }
            tiles.append(tile_info)
            completed += 1
            if progress:
                progress(completed / float(total), "Exported " + tile_name)
    if include_orientation_test:
        write_orientation_test(os.path.join(output_dir, "OrientationTest"), palette)
    manifest = {
        "format": "RBLX Terrain Studio Roblox Import Package",
        "format_version": 1,
        "studs_per_pixel": STUDS_PER_PIXEL,
        "maximum_tile_pixels": MAX_IMAGE_PIXELS,
        "world_width_studs": cfg.width,
        "world_depth_studs": cfg.depth,
        "world_origin_x_studs": cfg.origin_x,
        "world_origin_z_studs": cfg.origin_y,
        "world_envelope_studs": cfg.world_span,
        "vertical_range_studs": cfg.height,
        "ocean_depth_studs": cfg.ocean_depth * cfg.height,
        "sea_level_y_studs": sea_level_y,
        "seed": cfg.seed,
        "tile_count": len(tiles),
        "tiles": tiles,
        "palette_file": "per-tile palette.json",
        "material_source": "preserved Blender vertex paint" if painted_material_grid is not None else "automatic height-and-slope classification",
        "axis_mapping": {"Blender X": "Roblox X", "Blender Y": "Roblox Z", "Blender Z": "Roblox Y"},
        "import_note": "Set each Studio selection size and position from its Studio.txt file. Never rescale the PNGs."
    }
    with open(os.path.join(output_dir, "package.json"), "w", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2)
        stream.write("\n")
    with open(os.path.join(output_dir, "IMPORT_README.txt"), "w", encoding="utf-8") as stream:
        stream.write(
            "Import each tile through Terrain Editor > Create > Import. Select both Height.png and Colormap.png. "
            "Enter the X/Y/Z selection size and position from the matching Studio.txt file exactly. "
            "Import adjacent tiles without moving or scaling the selection. The OrientationTest folder contains "
            "a raised L-shaped landmark for confirming image orientation before a production import.\n"
        )
    return manifest
