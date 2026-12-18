# SPDX-License-Identifier: MIT
"""Tiled Roblox Terrain Importer package generation."""
import json
import math
import os
from dataclasses import replace

from .engine import generate_heightfield, apply_hydraulic_erosion, apply_thermal_erosion
from .hydrology import apply_river_carving
from .materials import load_palette
from .biomes import build_biome_fields
from .geology import compute_surface_morphology
from .surfaces import material_names_from_ids
from .caves import (
    build_geology_features, add_tile_boundary_cave_connections,
    clip_manual_cave_features, validate_voxel_geology_limits,
)
from .strata import build_strata_profiles
from .environment import (
    ENVIRONMENT_HALO_PIXELS, MAX_ENVIRONMENT_INSTANCES_PER_TILE,
    build_environment_manifest, asset_catalog_manifest
)
from .export_validation import (
    plan_export_tiles, estimate_export_size, regions_for_tile,
    audit_export_package, write_export_artifacts, validate_roblox_material_compatibility,
)
from .export import (
    write_heightmap_png, write_heightmap_png_8bit, write_material_colormap_from_fields,
    write_roblox_studio_instructions, write_heightmap_metadata, write_colormap_png,
    write_heightmap_raw16, write_material_raw24_from_fields, write_material_raw24_grid,
    write_biome_raw8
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
        values = np.asarray(height_grid, dtype=np.float32) * float(vertical_range_studs)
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

def _sample_grid_world(source_grid, source_min_x, source_min_z, source_width, source_depth,
                     target_x0, target_z0, target_width, target_height, sample_spacing=STUDS_PER_PIXEL):
    """Bilinearly sample an edge-anchored world grid at target pixel centers.

    Source fields cover the closed world rectangle. Each target pixel represents
    a 4-stud cell and is sampled at its center. This makes the sampled result
    independent of tile size or tile row/column.
    """
    source_height = len(source_grid)
    source_width_samples = len(source_grid[0]) if source_height else 0
    if source_width_samples < 2 or source_height < 2:
        raise ValueError("Source world grid must be at least 2x2")
    if source_width <= 0 or source_depth <= 0 or sample_spacing <= 0:
        raise ValueError("World grid dimensions and sample spacing must be positive")
    try:
        import numpy as np
        source = np.asarray(source_grid, dtype=np.float32)
        world_x = target_x0 + (np.arange(int(target_width), dtype=np.float64) + 0.5) * sample_spacing
        world_z = target_z0 + (np.arange(int(target_height), dtype=np.float64) + 0.5) * sample_spacing
        fx = np.clip((world_x - source_min_x) * (source_width_samples - 1) / source_width,
                     0.0, source_width_samples - 1.0)
        fz = np.clip((world_z - source_min_z) * (source_height - 1) / source_depth,
                     0.0, source_height - 1.0)
        x0 = np.floor(fx).astype(np.intp)
        z0 = np.floor(fz).astype(np.intp)
        x1 = np.minimum(source_width_samples - 1, x0 + 1)
        z1 = np.minimum(source_height - 1, z0 + 1)
        tx = (fx - x0)[None, :]
        tz = (fz - z0)[:, None]
        top = source[z0[:, None], x0[None, :]] * (1.0 - tx) + source[z0[:, None], x1[None, :]] * tx
        bottom = source[z1[:, None], x0[None, :]] * (1.0 - tx) + source[z1[:, None], x1[None, :]] * tx
        return top * (1.0 - tz) + bottom * tz
    except ImportError:
        result = []
        for row in range(int(target_height)):
            world_z = target_z0 + (row + 0.5) * sample_spacing
            fz = max(0.0, min(source_height - 1.0,
                              (world_z - source_min_z) * (source_height - 1.0) / source_depth))
            z0 = int(math.floor(fz))
            z1 = min(source_height - 1, z0 + 1)
            tz = fz - z0
            out_row = []
            for column in range(int(target_width)):
                world_x = target_x0 + (column + 0.5) * sample_spacing
                fx = max(0.0, min(source_width_samples - 1.0,
                                  (world_x - source_min_x) * (source_width_samples - 1.0) / source_width))
                x0 = int(math.floor(fx))
                x1 = min(source_width_samples - 1, x0 + 1)
                tx = fx - x0
                top = float(source_grid[z0][x0]) * (1.0 - tx) + float(source_grid[z0][x1]) * tx
                bottom = float(source_grid[z1][x0]) * (1.0 - tx) + float(source_grid[z1][x1]) * tx
                out_row.append(top * (1.0 - tz) + bottom * tz)
            result.append(out_row)
        return result


def _build_export_erosion_delta(cfg):
    """Build a single coarse erosion field over the complete world domain."""
    if not (cfg.erosion_iterations or cfg.thermal_iterations or cfg.river_strength):
        return None
    coarse_width = min(257, max(3, int(math.ceil(cfg.width / 144.0)) + 1))
    coarse_height = min(257, max(3, int(math.ceil(cfg.depth / 144.0)) + 1))
    coarse_cfg = replace(
        cfg,
        resolution=(coarse_width, coarse_height),
        sample_spacing=0.0,
        erosion_iterations=0,
        thermal_iterations=0,
        river_strength=0.0,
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
            cfg.erosion_rain, cfg.erosion_capacity, cfg.erosion_deposition, cfg.seed,
            cfg.erosion_inertia, cfg.erosion_evaporation, cfg.erosion_min_slope,
        )
    if cfg.river_strength:
        apply_river_carving(coarse, cfg.river_strength, cfg.river_threshold)
    if cfg.thermal_iterations:
        apply_thermal_erosion(
            coarse, min(int(cfg.thermal_iterations), 8),
            cfg.thermal_talus, cfg.thermal_strength,
        )
    if hasattr(before, "__array__"):
        return before - np.asarray(coarse, dtype=np.float32)
    return [
        [float(before[y][x]) - float(coarse[y][x]) for x in range(coarse_width)]
        for y in range(coarse_height)
    ]


def _apply_world_delta(grid, delta_grid, cfg, target_x0, target_z0, multiplier):
    """Apply a shared world-grid delta to a pixel-centered tile or halo."""
    if delta_grid is None:
        return grid
    sampled = _sample_grid_world(
        delta_grid,
        cfg.origin_x - cfg.width * 0.5,
        cfg.origin_y - cfg.depth * 0.5,
        cfg.width,
        cfg.depth,
        target_x0,
        target_z0,
        len(grid[0]),
        len(grid),
        STUDS_PER_PIXEL,
    )
    try:
        import numpy as np
        if hasattr(grid, "__array__"):
            grid += np.asarray(sampled, dtype=np.float32) * float(multiplier)
            return grid
    except ImportError:
        pass
    for y in range(len(grid)):
        for x in range(len(grid[0])):
            grid[y][x] += float(sampled[y][x]) * float(multiplier)
    return grid


def _apply_export_erosion(grid, cfg):
    """Apply the shared export erosion delta to a 4-stud pixel-centered grid.

    Preview samples are generated at pixel centers, matching the tile exporter.
    Keep this compatibility helper here so Blender preview code uses exactly
    the same world-domain erosion field and sampling convention as export.
    """
    erosion_delta = _build_export_erosion_delta(cfg)
    if erosion_delta is None:
        return grid
    return _apply_world_delta(
        grid, erosion_delta, cfg,
        cfg.origin_x - float(cfg.width) * 0.5,
        cfg.origin_y - float(cfg.depth) * 0.5,
        -1.0,
    )


def _crop_halo(grid, padding=1):
    """Return the tile interior after border-aware field evaluation."""
    padding = int(padding)
    if padding < 1:
        raise ValueError("Halo padding must be at least one sample")
    end = -padding
    try:
        import numpy as np
        if hasattr(grid, "__array__"):
            return grid[padding:end, padding:end]
    except ImportError:
        pass
    return [row[padding:end] for row in grid[padding:end]]


def _validate_export_dimensions(width_studs, depth_studs, tile_size_studs, origin_x=0.0, origin_z=0.0):
    for label, value in (("width", width_studs), ("depth", depth_studs), ("tile size", tile_size_studs)):
        if int(value) != value or value <= 0 or value % STUDS_PER_PIXEL:
            raise ValueError("%s must be a positive whole number divisible by 4 studs" % label)
    for axis, origin, extent in (("X", origin_x, width_studs), ("Z", origin_z, depth_studs)):
        minimum = float(origin) - float(extent) * 0.5
        if abs(minimum / STUDS_PER_PIXEL - round(minimum / STUDS_PER_PIXEL)) > 1e-6:
            raise ValueError("World minimum %s bound must align to the 4-stud Terrain voxel grid" % axis)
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
    fallback_height_path = os.path.join(output_dir, "Height_L_Test_8bit.png")
    color_path = os.path.join(output_dir, "Colormap_L_Test.png")
    write_heightmap_png(height_path, heights, minimum=0.0, maximum=1.0)
    write_heightmap_png_8bit(fallback_height_path, heights, minimum=0.0, maximum=1.0)
    write_colormap_png(color_path, materials, palette)
    orientation_height_range = 64.0
    write_roblox_studio_instructions(
        os.path.join(output_dir, "Studio_L_Test.txt"),
        side * STUDS_PER_PIXEL, side * STUDS_PER_PIXEL, orientation_height_range,
        0.0, 0.0, 0.0, "Orientation L Test",
        minimum_y=0.0, maximum_y=orientation_height_range,
        fallback_heightmap="Height_L_Test_8bit.png"
    )
    with open(os.path.join(output_dir, "EXPECTED_ORIENTATION.txt"), "w", encoding="utf-8") as stream:
        stream.write(
            "After importing the test tile in Studio, the raised Rock L must appear in the southwest corner: "
            "the vertical stroke is on negative X (left), and the horizontal foot is on negative Z (south/bottom). "
            "If it appears mirrored or rotated, record the observed transform before exporting the production map.\n"
        )
    return {"heightmap": height_path, "heightmap_8bit_fallback": fallback_height_path, "colormap": color_path}

def export_roblox_tiles_steps(cfg, output_dir, tile_size_studs=MAX_TILE_STUDS, sea_level_y=0.0,
                        palette_path=None, progress=None, include_orientation_test=True,
                        painted_material_grid=None, sculpt_delta_grid=None,
                        biome_override_grid=None, biome_override_strength_grid=None,
                        biome_temperature_offset=0.0, biome_moisture_offset=0.0,
                        cave_count=2, cave_radius_studs=12.0, overhang_density=0.22,
                        overhang_length_studs=48.0, topsoil_depth_studs=8.0,
                        subsoil_depth_studs=32.0,
                        surface_season="SUMMER", surface_geology_profile="AUTO",
                        surface_variation_strength=0.12, surface_blend_strength=1.0,
                        surface_water_proximity_studs=160.0,
                        painted_material_mask_grid=None,
                        manual_cave_segments=None, manual_cave_chambers=None,
                        environment_enabled=True,
                        tree_density=0.12, rock_density=0.055,
                        vegetation_density=0.012,
                        environment_debris_density=0.022,
                        environment_riverbank_density=0.032,
                        environment_ice_density=0.012,
                        tree_spacing_studs=88.0, rock_spacing_studs=64.0,
                        vegetation_spacing_studs=28.0,
                        environment_debris_spacing_studs=52.0,
                        environment_riverbank_spacing_studs=24.0,
                        environment_ice_spacing_studs=56.0,
                        environment_min_scale=0.78, environment_max_scale=1.28,
                        environment_max_instances_per_tile=12000,
                        environment_collision_enabled=True,
                        environment_collision_margin_studs=1.0,
                        environment_collision_use_3d_bounds=True,
                        environment_ecology_enabled=True,
                        environment_runtime_ecology_enabled=False,
                        environment_ecology_years=30,
                        environment_soil_fertility=0.68, environment_seasonal_variability=0.35,
                        environment_fire_return_interval=60.0,
                        environment_seed_dispersal_enabled=True,
                        environment_seed_dispersal_probability=0.32,
                        environment_seed_dispersal_distance=48.0,
                        environment_seed_dispersal_generations=3,
                        environment_max_seedlings=5000,
                        environment_lod_enabled=True,
                        environment_lod_medium_distance=320.0,
                        environment_lod_low_distance=900.0,
                        environment_lod_hysteresis=40.0,
                        environment_asset_keys=None, selected_tile_names=None,
                        region_specs=None, include_caves=True,
                        resume_tiles=None, tile_names_to_export=None,
                        checkpoint_path=None, checkpoint_signature=None):
    """Generate a tiled, fixed-scale, 4-stud-per-pixel Roblox import package.

    cfg.width/depth describe the full map; cfg.origin_x/origin_y are its world-space
    center in Blender X/Y (Roblox X/Z). Tile noise is evaluated at each pixel center.
    """
    tile_size_studs = _validate_export_dimensions(
        cfg.width, cfg.depth, tile_size_studs, cfg.origin_x, cfg.origin_y
    )
    if cfg.height <= 0 or not math.isfinite(float(cfg.height)):
        raise ValueError("Vertical terrain range must be a positive finite value")
    if cfg.width > MAX_TILE_STUDS * 256 or cfg.depth > MAX_TILE_STUDS * 256:
        raise ValueError("Requested world exceeds supported tiling bounds")
    if not 1 <= int(environment_max_instances_per_tile) <= MAX_ENVIRONMENT_INSTANCES_PER_TILE:
        raise ValueError(
            "Maximum environment placements per tile must be from 1 to %d"
            % MAX_ENVIRONMENT_INSTANCES_PER_TILE
        )
    palette = load_palette(palette_path)
    material_compatibility = validate_roblox_material_compatibility(palette)
    if not material_compatibility["valid"]:
        raise ValueError(
            "Roblox material compatibility failed: "
            + "; ".join(material_compatibility["errors"])
        )
    os.makedirs(output_dir, exist_ok=True)
    world_min_x = cfg.origin_x - cfg.width * 0.5
    world_min_z = cfg.origin_y - cfg.depth * 0.5
    if painted_material_grid is not None:
        paint_height = len(painted_material_grid)
        paint_width = len(painted_material_grid[0]) if paint_height else 0
        if (paint_width < 2 or paint_height < 2 or
                any(len(row) != paint_width for row in painted_material_grid)):
            raise ValueError("Painted material field must be a rectangular grid of at least 2x2")
        if painted_material_mask_grid is not None:
            if (len(painted_material_mask_grid) != paint_height or
                    any(len(row) != paint_width for row in painted_material_mask_grid)):
                raise ValueError("Manual paint mask must match the painted material grid")
    if sculpt_delta_grid is not None:
        sculpt_height = len(sculpt_delta_grid)
        sculpt_width = len(sculpt_delta_grid[0]) if sculpt_height else 0
        if (sculpt_width < 2 or sculpt_height < 2 or
                any(len(row) != sculpt_width for row in sculpt_delta_grid)):
            raise ValueError("Sculpt delta field must be a rectangular grid of at least 2x2")
    heightmap_min_y = float(sea_level_y - cfg.ocean_depth * cfg.height)
    heightmap_max_y = float(sea_level_y + cfg.height)
    erosion_delta = _build_export_erosion_delta(cfg)
    export_plan = plan_export_tiles(
        cfg.width, cfg.depth, cfg.origin_x, cfg.origin_y,
        tile_size_studs, environment_enabled, selected_tile_names,
    )
    halo_padding_pixels = export_plan["halo_pixels"]
    maximum_core_pixels = export_plan["maximum_core_pixels"]
    rows, cols = export_plan["rows"], export_plan["columns"]
    selected_names = set(export_plan["selected_tile_names"])
    planned_by_position = {
        (tile["row"], tile["column"]): tile for tile in export_plan["tiles"]
    }
    tiles = [dict(item) for item in (resume_tiles or [])]
    completed_names = {str(item.get("name", "")) for item in tiles}
    selected_order = list(export_plan["selected_tile_names"])
    if completed_names - set(selected_order):
        raise ValueError("Resume checkpoint contains tiles outside the current selection")
    if len(completed_names) != len(tiles):
        raise ValueError("Resume checkpoint contains duplicate tile descriptors")
    requested_work = (
        set(str(name) for name in tile_names_to_export)
        if tile_names_to_export is not None
        else set(selected_order) - completed_names
    )
    if requested_work - set(selected_order) or requested_work.intersection(completed_names):
        raise ValueError("Resume tile work list contains unknown or already completed tile names")
    total = export_plan["selected_tile_count"]
    completed = len(completed_names)
    for row in range(rows):
        for col in range(cols):
            tile_spec = planned_by_position[(row, col)]
            tile_name = tile_spec["name"]
            if tile_name not in selected_names or tile_name not in requested_work:
                continue
            tile_x0 = tile_spec["min_x_studs"]
            tile_z0 = tile_spec["min_z_studs"]
            tile_width = tile_spec["width_studs"]
            tile_depth = tile_spec["depth_studs"]
            pixel_width = int(tile_spec["width_pixels"])
            pixel_height = int(tile_spec["height_pixels"])
            center_x = float(tile_spec["origin_x_studs"])
            center_z = float(tile_spec["origin_z_studs"])
            region_policy = regions_for_tile(tile_spec, region_specs or [])
            tile_caves_enabled = bool(include_caves and region_policy["include_caves"])
            tile_environment_enabled = bool(environment_enabled and region_policy["include_environment"])
            tile_dir = os.path.join(output_dir, tile_name)
            os.makedirs(tile_dir, exist_ok=True)
            # Reserve this many engine samples around every tile. The core
            # tile limit above ensures the generator never clamps the halo.
            halo_margin_studs = halo_padding_pixels * STUDS_PER_PIXEL
            halo_cfg = replace(
                cfg,
                width=tile_width + 2 * halo_margin_studs,
                depth=tile_depth + 2 * halo_margin_studs,
                origin_x=center_x,
                origin_y=center_z,
                resolution=(pixel_width + 2 * halo_padding_pixels,
                            pixel_height + 2 * halo_padding_pixels),
                sample_spacing=float(STUDS_PER_PIXEL),
                erosion_iterations=0,
                thermal_iterations=0,
                river_strength=0.0,
            )
            halo_x0 = tile_x0 - halo_margin_studs
            halo_z0 = tile_z0 - halo_margin_studs
            halo_grid = generate_heightfield(halo_cfg)
            _apply_world_delta(halo_grid, erosion_delta, cfg, halo_x0, halo_z0, -1.0)
            if sculpt_delta_grid is not None:
                # Captured Blender sculpt deltas are measured in world studs.
                _apply_world_delta(
                    halo_grid, sculpt_delta_grid, cfg, halo_x0, halo_z0,
                    1.0 / float(cfg.height),
                )
            slope_halo = compute_slope_field(halo_grid, cfg.height, STUDS_PER_PIXEL)
            grid = _crop_halo(halo_grid, halo_padding_pixels)
            slope = _crop_halo(slope_halo, halo_padding_pixels)
            # Compute climate on the same expanded halo used for collision and
            # ecology so neighboring partitions see the same biome fields.
            tile_biome_override, tile_biome_strength = None, None
            if biome_override_grid is not None:
                source_rows = len(biome_override_grid)
                source_columns = len(biome_override_grid[0]) if source_rows else 0
                if (source_rows < 2 or source_columns < 2 or
                        any(len(row) != source_columns for row in biome_override_grid) or
                        (biome_override_strength_grid is not None and (
                            len(biome_override_strength_grid) != source_rows or
                            any(len(row) != source_columns for row in biome_override_strength_grid)
                        ))):
                    raise ValueError("Biome override fields must be matching rectangular grids")
                tile_biome_override, tile_biome_strength = [], []
                halo_width = tile_width + 2 * halo_margin_studs
                halo_depth = tile_depth + 2 * halo_margin_studs
                for sample_z in range(len(halo_grid)):
                    world_z = center_z - halo_depth * 0.5 + (sample_z + 0.5) * halo_depth / len(halo_grid)
                    source_z = max(0, min(source_rows - 1, int(round(
                        (world_z - world_min_z) / float(cfg.depth) * (source_rows - 1)
                    ))))
                    id_row, strength_row = [], []
                    for sample_x in range(len(halo_grid[0])):
                        world_x = center_x - halo_width * 0.5 + (sample_x + 0.5) * halo_width / len(halo_grid[0])
                        source_x = max(0, min(source_columns - 1, int(round(
                            (world_x - world_min_x) / float(cfg.width) * (source_columns - 1)
                        ))))
                        id_row.append(int(biome_override_grid[source_z][source_x]))
                        strength_row.append(
                            1.0 if biome_override_strength_grid is None
                            else float(biome_override_strength_grid[source_z][source_x])
                        )
                    tile_biome_override.append(id_row)
                    tile_biome_strength.append(strength_row)
            surface_morphology = compute_surface_morphology(
                halo_grid, STUDS_PER_PIXEL, STUDS_PER_PIXEL,
                height_scale=float(cfg.height),
            )
            biome_halo_fields = build_biome_fields(
                halo_grid, slope_halo, seed=cfg.seed, world_span=cfg.world_span,
                origin_x=center_x, origin_z=center_z,
                width_studs=tile_width + 2 * halo_margin_studs,
                depth_studs=tile_depth + 2 * halo_margin_studs,
                climate_profile=cfg.biome,
                temperature_offset=biome_temperature_offset,
                moisture_offset=biome_moisture_offset,
                biome_override_grid=tile_biome_override,
                biome_override_strength_grid=tile_biome_strength,
                slope_degrees_grid=surface_morphology["slope_degrees"],
                aspect_degrees_grid=surface_morphology["aspect_degrees"],
                curvature_index_grid=surface_morphology["curvature_index"],
                pixel_centers=True, palette=palette,
                season=surface_season,
                geology_profile=surface_geology_profile,
                surface_variation_strength=surface_variation_strength,
                surface_blend_strength=surface_blend_strength,
                surface_water_proximity_studs=surface_water_proximity_studs,
                surface_topsoil_depth_studs=topsoil_depth_studs,
                height_range_studs=float(cfg.height),
            )
            biome_fields = {
                key: (_crop_halo(value, halo_padding_pixels) if key in (
                    "temperature", "moisture", "biome_ids", "materials",
                    "surface_export_material_ids"
                ) else value)
                for key, value in biome_halo_fields.items()
            }
            environment = None
            environment_path = os.path.join(tile_dir, "Instances.json")
            if tile_environment_enabled:
                environment = build_environment_manifest(
                    halo_grid, slope_halo, biome_halo_fields["biome_ids"],
                    tile_width, tile_depth, center_x, center_z,
                    cfg.height, sea_level_y, cfg.seed,
                    sample_width_studs=tile_width + 2 * halo_margin_studs,
                    sample_depth_studs=tile_depth + 2 * halo_margin_studs,
                    tree_density=tree_density,
                    rock_density=rock_density,
                    vegetation_density=vegetation_density,
                    debris_density=environment_debris_density,
                    riverbank_density=environment_riverbank_density,
                    ice_density=environment_ice_density,
                    tree_spacing_studs=tree_spacing_studs,
                    rock_spacing_studs=rock_spacing_studs,
                    vegetation_spacing_studs=vegetation_spacing_studs,
                    debris_spacing_studs=environment_debris_spacing_studs,
                    riverbank_spacing_studs=environment_riverbank_spacing_studs,
                    ice_spacing_studs=environment_ice_spacing_studs,
                    minimum_scale=environment_min_scale,
                    maximum_scale=environment_max_scale,
                    max_instances_per_tile=environment_max_instances_per_tile,
                    water_below=float(palette.get("rules", {}).get("water_below", 0.015)),
                    collision_enabled=environment_collision_enabled,
                    collision_margin_studs=environment_collision_margin_studs,
                    defer_collision_to_studio=environment_collision_use_3d_bounds,
                    ecology_enabled=environment_ecology_enabled,
                    runtime_ecology_enabled=environment_runtime_ecology_enabled,
                    ecology_years=environment_ecology_years,
                    soil_fertility=environment_soil_fertility,
                    seasonal_climate_variability=environment_seasonal_variability,
                    fire_return_interval_years=environment_fire_return_interval,
                    seed_dispersal_enabled=environment_seed_dispersal_enabled,
                    seed_dispersal_probability=environment_seed_dispersal_probability,
                    seed_dispersal_distance_studs=environment_seed_dispersal_distance,
                    seed_dispersal_generations=environment_seed_dispersal_generations,
                    max_seedlings_per_tile=environment_max_seedlings,
                    lod_enabled=environment_lod_enabled,
                    lod_medium_distance_studs=environment_lod_medium_distance,
                    lod_low_distance_studs=environment_lod_low_distance,
                    lod_hysteresis_studs=environment_lod_hysteresis,
                    interaction_buffer_studs=64.0,
                    allowed_asset_keys=environment_asset_keys,
                    moisture_grid=biome_halo_fields.get("moisture"),
                    water_proximity_grid=biome_halo_fields.get("water_proximity"),
                    snow_cover_grid=biome_halo_fields.get("snow_cover"),
                    glacier_ice_grid=biome_halo_fields.get("glacier_ice"),
                    vegetation_coverage_grid=biome_halo_fields.get("vegetation_coverage"),
                    geology_id_grid=biome_halo_fields.get("geology_id"),
                )
                environment["tile"]["name"] = tile_name
                with open(environment_path, "w", encoding="utf-8") as stream:
                    json.dump(environment, stream, indent=2)
                    stream.write("\n")
            geology = build_geology_features(
                grid, slope, tile_width, tile_depth, center_x, center_z,
                cfg.height, sea_level_y, cfg.seed,
                cave_count if tile_caves_enabled else 0,
                cave_radius_studs,
                overhang_density if tile_caves_enabled else 0.0,
                overhang_length_studs,
                pixel_centers=True,
            )
            geology["surface_quality"] = {
                "season": str(surface_season).upper(),
                "geology_profile": str(surface_geology_profile).upper(),
                "variation_strength": float(surface_variation_strength),
                "blend_strength": float(surface_blend_strength),
                "water_proximity_falloff_studs": float(surface_water_proximity_studs),
                "native_material_resolution_studs": STUDS_PER_PIXEL,
                "native_material_blending": "world-space deterministic palette dithering",
                "mesh_material_blending": "continuous linear vertex-color and PBR blending",
            }
            if tile_caves_enabled:
                geology = add_tile_boundary_cave_connections(
                    geology, halo_grid, tile_x0, tile_z0, tile_width, tile_depth,
                    cfg.height, sea_level_y, cfg.seed, cave_radius_studs,
                    grid_first_center_x=halo_x0 + STUDS_PER_PIXEL * 0.5,
                    grid_first_center_z=halo_z0 + STUDS_PER_PIXEL * 0.5,
                    connect_west=col > 0 and "Tile_R%03d_C%03d" % (row, col - 1) in selected_names,
                    connect_east=col < cols - 1 and "Tile_R%03d_C%03d" % (row, col + 1) in selected_names,
                    connect_south=row > 0 and "Tile_R%03d_C%03d" % (row - 1, col) in selected_names,
                    connect_north=row < rows - 1 and "Tile_R%03d_C%03d" % (row + 1, col) in selected_names,
                    sample_spacing=STUDS_PER_PIXEL,
                )
            tile_manual_segments, tile_manual_chambers = clip_manual_cave_features(
                (manual_cave_segments or []) if tile_caves_enabled else [],
                (manual_cave_chambers or []) if tile_caves_enabled else [],
                tile_x0, tile_x0 + tile_width, tile_z0, tile_z0 + tile_depth,
            )
            if len(tile_manual_segments) > 512 or len(tile_manual_chambers) > 128:
                raise ValueError(
                    "%s contains more than 512 manual cave segments or 128 chambers; "
                    "split the authored graph or export fewer tiles at once." % tile_name
                )
            geology["cave_segments"].extend(tile_manual_segments)
            geology["cave_chambers"].extend(tile_manual_chambers)
            validate_voxel_geology_limits(geology, tile_name)
            geology["manual_authoring"] = {
                "segment_count": len(tile_manual_segments),
                "chamber_count": len(tile_manual_chambers),
            }
            geology["biome_id_map"] = {
                str(value): name for value, name in biome_fields["biome_names"].items()
            }
            geology["strata_profiles"] = build_strata_profiles(
                palette, topsoil_depth_studs, subsoil_depth_studs
            )
            height_path = os.path.join(tile_dir, "Height.png")
            fallback_height_path = os.path.join(tile_dir, "Height8.png")
            color_path = os.path.join(tile_dir, "Colormap.png")
            raw_height_path = os.path.join(tile_dir, "Height.raw16")
            raw_color_path = os.path.join(tile_dir, "Colormap.raw24")
            biome_path = os.path.join(tile_dir, "Biome.raw8")
            geology_path = os.path.join(tile_dir, "Geology.json")
            studio_path = os.path.join(tile_dir, "Studio.txt")
            metadata_path = os.path.join(tile_dir, "metadata.json")
            write_heightmap_png(
                height_path, grid,
                minimum=heightmap_min_y,
                maximum=heightmap_max_y,
                value_scale=float(cfg.height),
                value_offset=float(sea_level_y)
            )
            write_heightmap_png_8bit(
                fallback_height_path, grid,
                minimum=heightmap_min_y,
                maximum=heightmap_max_y,
                value_scale=float(cfg.height),
                value_offset=float(sea_level_y)
            )
            # The native 4-stud voxel material map accepts only exact palette RGB
            # keys. The blend solver therefore dithers between two valid keys in
            # absolute world space; custom mesh exports keep the continuous blend.
            if biome_fields.get("surface_export_material_ids") is not None:
                tile_materials = material_names_from_ids(
                    biome_fields["surface_export_material_ids"], palette
                )
            else:
                tile_materials = biome_fields["materials"]
            if painted_material_grid is not None:
                source_h = len(painted_material_grid)
                source_w = len(painted_material_grid[0]) if source_h else 0
                if source_w < 2 or source_h < 2:
                    raise ValueError("Painted material field must be at least 2x2")
                merged_materials = []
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
                        is_manual = (
                            True if painted_material_mask_grid is None
                            else bool(painted_material_mask_grid[sy][sx])
                        )
                        row_materials.append(
                            painted_material_grid[sy][sx]
                            if is_manual else tile_materials[py][px]
                        )
                    merged_materials.append(row_materials)
                tile_materials = merged_materials
            write_colormap_png(color_path, tile_materials, palette)
            write_heightmap_raw16(
                raw_height_path, grid,
                minimum=heightmap_min_y, maximum=heightmap_max_y,
                value_scale=float(cfg.height), value_offset=float(sea_level_y)
            )
            if tile_materials is not None:
                write_material_raw24_grid(raw_color_path, tile_materials, palette)
            else:
                write_material_raw24_from_fields(raw_color_path, grid, slope, palette)
            write_biome_raw8(biome_path, biome_fields["biome_ids"])
            with open(geology_path, "w", encoding="utf-8") as stream:
                json.dump(geology, stream, indent=2)
                stream.write("\n")
            write_roblox_studio_instructions(
                studio_path, tile_width, tile_depth, heightmap_max_y - heightmap_min_y,
                center_x, center_z, sea_level_y, tile_name,
                heightmap_min_y, heightmap_max_y,
                fallback_heightmap="Height8.png"
            )
            write_heightmap_metadata(
                height_path, grid, tile_width, tile_depth, cfg.height, cfg.seed,
                cfg.world_span, center_x, center_z, sea_level_y,
                heightmap_min_y, heightmap_max_y,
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
                "regions": region_policy["names"],
                "region_export_policy": region_policy["policy_region"],
                "caves_enabled": tile_caves_enabled,
                "environment_enabled": tile_environment_enabled,
                "row": row,
                "column": col,
                "heightmap": os.path.relpath(height_path, output_dir).replace("\\", "/"),
                "heightmap_8bit_fallback": os.path.relpath(fallback_height_path, output_dir).replace("\\", "/"),
                "colormap": os.path.relpath(color_path, output_dir).replace("\\", "/"),
                "height_raw16": os.path.relpath(raw_height_path, output_dir).replace("\\", "/"),
                "colormap_raw24": os.path.relpath(raw_color_path, output_dir).replace("\\", "/"),
                "biome_raw8": os.path.relpath(biome_path, output_dir).replace("\\", "/"),
                "geology_json": os.path.relpath(geology_path, output_dir).replace("\\", "/"),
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
            if environment is not None:
                tile_info["instances_manifest"] = os.path.relpath(
                    environment_path, output_dir
                ).replace("\\", "/")
                tile_info["environment_instance_count"] = len(environment["instances"])
                tile_info["environment_counts"] = environment["generation"]["counts"]
            tiles.append(tile_info)
            completed += 1
            if checkpoint_path:
                checkpoint_directory = os.path.dirname(os.path.abspath(checkpoint_path))
                os.makedirs(checkpoint_directory, exist_ok=True)
                checkpoint = {
                    "format": "RBLX Terrain Export Checkpoint",
                    "format_version": 1,
                    "signature": str(checkpoint_signature or ""),
                    "expected_tile_names": list(selected_order),
                    "completed_tile_names": [
                        name for name in selected_order
                        if name in {item["name"] for item in tiles}
                    ],
                    "tiles": tiles,
                    "world": {
                        "width_studs": cfg.width, "depth_studs": cfg.depth,
                        "origin_x_studs": cfg.origin_x, "origin_z_studs": cfg.origin_y,
                        "seed": cfg.seed,
                    },
                }
                temporary_path = checkpoint_path + ".tmp"
                with open(temporary_path, "w", encoding="utf-8") as stream:
                    json.dump(checkpoint, stream, indent=2, allow_nan=False)
                    stream.write("\n")
                os.replace(temporary_path, checkpoint_path)
            if progress:
                progress(completed / float(total), "Exported " + tile_name)
            yield {
                "stage": "export_tile",
                "progress": completed / float(max(1, total)),
                "message": "Exported %s (%d/%d tiles); checkpoint saved" % (
                    tile_name, completed, total
                ),
            }
    if include_orientation_test:
        write_orientation_test(os.path.join(output_dir, "OrientationTest"), palette)
    environment_asset_file = None
    environment_exported = any(tile.get("instances_manifest") for tile in tiles)
    if environment_exported:
        environment_asset_file = "EnvironmentAssets.json"
        with open(os.path.join(output_dir, environment_asset_file), "w", encoding="utf-8") as stream:
            json.dump(asset_catalog_manifest(), stream, indent=2)
            stream.write("\n")
    manifest = {
        "format": "RBLX Terrain Studio Roblox Import Package",
        "format_version": 2,
        "studs_per_pixel": STUDS_PER_PIXEL,
        "maximum_tile_pixels": maximum_core_pixels,
        "tile_halo_pixels": halo_padding_pixels,
        "heightmap_primary_encoding": "16-bit grayscale PNG",
        "heightmap_compatibility_fallback": "8-bit grayscale PNG with identical world elevation bounds",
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
        "expected_tile_count": export_plan["expected_tile_count"],
        "expected_tile_names": [tile["name"] for tile in export_plan["tiles"]],
        "expected_tiles": export_plan["tiles"],
        "selected_tile_names": list(export_plan["selected_tile_names"]),
        "missing_tile_names": list(export_plan["missing_tile_names"]),
        "partial_export": bool(export_plan["partial_selection"]),
        "maximum_core_tile_pixels": export_plan["maximum_core_pixels"],
        "tiles": tiles,
        "palette_file": "per-tile palette.json",
        "material_source": "preserved Blender vertex paint" if painted_material_grid is not None else "world-coordinate climate biomes",
        "biome_model": "world-coordinate temperature-moisture-elevation-slope-v1",
        "biome_map": "per-tile unsigned 8-bit Biome.raw8",
        "geology_model": "seeded cave graph, chambers, ledge overhangs and per-biome strata",
        "geology_file": "per-tile Geology.json",
        "caves_enabled": bool(include_caves),
        "region_export_settings": [
            {
                "name": item.get("name", ""),
                "priority": int(item.get("priority", 0)),
                "export_caves": bool(item.get("export_caves", True)),
                "export_environment": bool(item.get("export_environment", True)),
                "export_water": bool(item.get("export_water", True)),
            }
            for item in (region_specs or [])
        ],
        "environment_generation_enabled": bool(environment_exported),
        "environment_instances_file": "per-tile Instances.json" if environment_exported else None,
        "environment_asset_catalog": environment_asset_file,
        "environment_asset_folder": "ServerStorage/RBLXTerrainAssets" if environment_exported else None,
        "environment_generation_model": "world-anchored collision-aware age-cohort ecology with canopy competition and native Roblox LOD v2",
        "sculpted_elevation_applied": sculpt_delta_grid is not None,
        "erosion_mode": "single shared world-domain erosion field with one-sample tile halos",
        "axis_mapping": {"Blender X": "Roblox X", "Blender Y": "Roblox Z", "Blender Z": "Roblox Y"},
        "import_note": "Set each Studio selection size and position from its Studio.txt file. Never rescale the PNGs.",
        "report_file": "ExportReport.json",
        "report_text_file": "ExportReport.txt",
        "studio_handoff_file": "StudioHandoff.json",
        "hydrology_package": None,
        "material_compatibility": material_compatibility,
    }
    estimate = estimate_export_size(
        export_plan,
        include_environment=environment_exported,
        include_caves=include_caves,
        include_water=False,
    )
    manifest["export_estimate"] = estimate
    with open(os.path.join(output_dir, "package.json"), "w", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, allow_nan=False)
        stream.write("\n")
    audit = audit_export_package(output_dir, manifest)
    artifact_paths = write_export_artifacts(
        output_dir, manifest, audit, estimate, region_specs=region_specs,
    )
    manifest.update(artifact_paths)
    with open(os.path.join(output_dir, "package.json"), "w", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, allow_nan=False)
        stream.write("\n")
    with open(os.path.join(output_dir, "IMPORT_README.txt"), "w", encoding="utf-8") as stream:
        stream.write(
            "Import each tile through Terrain Editor > Create > Import. Select Height.png and Colormap.png first; " +
            "if your Studio build rejects the 16-bit heightmap, use Height8.png with the same Colormap.png. "
            "Enter the X/Y/Z selection size and position from the matching Studio.txt file exactly. "
            "Import adjacent tiles without moving or scaling the selection. The OrientationTest folder contains "
            "a raised L-shaped landmark for confirming image orientation before a production import.\n" +
            ("Each tile also has Instances.json. Load it in the Studio companion to place tree, rock and vegetation templates " +
             "from ServerStorage/RBLXTerrainAssets; see EnvironmentAssets.json.\n"
             if environment_enabled else "")
        )
    return manifest

def export_roblox_tiles(*args, **kwargs):
    """Synchronous compatibility wrapper around the resumable tile iterator."""
    steps = export_roblox_tiles_steps(*args, **kwargs)
    while True:
        try:
            next(steps)
        except StopIteration as completed:
            return completed.value

