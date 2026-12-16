# SPDX-License-Identifier: MIT
"""Deterministic, world-coordinate environmental instance placement."""
import math

from .biomes import BIOME_NAMES

ASSET_CATALOG = {
    "tree_deciduous": {
        "category": "tree",
        "description": "Temperate broadleaf tree",
    },
    "tree_pine": {
        "category": "tree",
        "description": "Conifer or alpine pine",
    },
    "tree_tropical": {
        "category": "tree",
        "description": "Tropical broadleaf tree",
    },
    "tree_willow": {
        "category": "tree",
        "description": "Wetland willow tree",
    },
    "tree_dead": {
        "category": "tree",
        "description": "Dead or fire-scarred tree",
    },
    "rock_boulder": {
        "category": "rock",
        "description": "General weathered boulder",
    },
    "rock_basalt": {
        "category": "rock",
        "description": "Dark volcanic basalt boulder",
    },
    "rock_scree": {
        "category": "rock",
        "description": "Angular alpine scree or exposed rock",
    },
    "rock_sandstone": {
        "category": "rock",
        "description": "Desert sandstone formation",
    },
    "vegetation_bush": {
        "category": "vegetation",
        "description": "Temperate shrub or bush",
    },
    "vegetation_fern": {
        "category": "vegetation",
        "description": "Forest fern cluster",
    },
    "vegetation_reeds": {
        "category": "vegetation",
        "description": "Wetland reeds",
    },
    "vegetation_grass": {
        "category": "vegetation",
        "description": "Small grass or flower clump",
    },
    "vegetation_cactus": {
        "category": "vegetation",
        "description": "Dryland cactus or succulent",
    },
    "vegetation_tropical": {
        "category": "vegetation",
        "description": "Tropical understory cluster",
    },
    "vegetation_alpine": {
        "category": "vegetation",
        "description": "Low alpine or tundra shrub",
    },
    "vegetation_volcanic": {
        "category": "vegetation",
        "description": "Sparse volcanic scrub",
    },
}

# Each entry is (asset key, relative weight). Empty entries intentionally
# prevent trees or ground cover from appearing in unsuitable biomes.
_TREE_ASSETS = {
    1: (("tree_deciduous", 0.72), ("tree_pine", 0.28)),
    2: (("tree_deciduous", 0.68), ("tree_pine", 0.32)),
    3: (("tree_willow", 0.78), ("tree_deciduous", 0.22)),
    4: (),
    5: (("tree_tropical", 1.0),),
    6: (("tree_pine", 1.0),),
    7: (("tree_pine", 1.0),),
    8: (("tree_dead", 1.0),),
    9: (),
}
_ROCK_ASSETS = {
    1: (("rock_boulder", 1.0),),
    2: (("rock_boulder", 0.8), ("rock_scree", 0.2)),
    3: (("rock_boulder", 0.7), ("rock_scree", 0.3)),
    4: (("rock_sandstone", 0.8), ("rock_boulder", 0.2)),
    5: (("rock_boulder", 1.0),),
    6: (("rock_scree", 0.72), ("rock_boulder", 0.28)),
    7: (("rock_scree", 0.8), ("rock_boulder", 0.2)),
    8: (("rock_basalt", 0.86), ("rock_scree", 0.14)),
    9: (),
}
_VEGETATION_ASSETS = {
    1: (("vegetation_grass", 0.62), ("vegetation_bush", 0.38)),
    2: (("vegetation_fern", 0.66), ("vegetation_bush", 0.34)),
    3: (("vegetation_reeds", 0.62), ("vegetation_fern", 0.38)),
    4: (("vegetation_cactus", 0.55), ("vegetation_grass", 0.45)),
    5: (("vegetation_tropical", 0.72), ("vegetation_fern", 0.28)),
    6: (("vegetation_alpine", 0.78), ("vegetation_grass", 0.22)),
    7: (("vegetation_alpine", 1.0),),
    8: (("vegetation_volcanic", 1.0),),
    9: (),
}

_CATEGORY_DEFAULTS = {
    "tree": {"spacing": 88.0, "density": 0.12, "salt": 101},
    "rock": {"spacing": 64.0, "density": 0.055, "salt": 211},
    "vegetation": {"spacing": 28.0, "density": 0.012, "salt": 307},
}


def _finite(value, label):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(label + " must be finite")
    return value


def _hash32(x, z, seed, salt):
    value = (
        int(x) * 374761393
        + int(z) * 668265263
        + int(seed) * 1442695041
        + int(salt) * 2246822519
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    value ^= value >> 16
    return value & 0xFFFFFFFF


def _random01(x, z, seed, salt):
    return _hash32(x, z, seed, salt) / 4294967296.0


def _fade(value):
    return value * value * (3.0 - 2.0 * value)


def _cluster_noise(world_x, world_z, seed, salt, scale=420.0):
    """Smooth deterministic value noise used to form broad natural clusters."""
    x = world_x / scale
    z = world_z / scale
    x0, z0 = math.floor(x), math.floor(z)
    tx, tz = _fade(x - x0), _fade(z - z0)
    a = _random01(x0, z0, seed, salt)
    b = _random01(x0 + 1, z0, seed, salt)
    c = _random01(x0, z0 + 1, seed, salt)
    d = _random01(x0 + 1, z0 + 1, seed, salt)
    top = a + (b - a) * tx
    bottom = c + (d - c) * tx
    return top + (bottom - top) * tz


def _sample_grid(grid, world_x, world_z, origin_x, origin_z, width, depth):
    """Bilinearly sample a pixel-centred field with optional one-cell halo."""
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 2 or columns < 2:
        raise ValueError("Environmental sampling needs matching grids of at least 2x2")
    min_x = origin_x - width * 0.5
    min_z = origin_z - depth * 0.5
    fx = (world_x - min_x) * columns / width - 0.5
    fz = (world_z - min_z) * rows / depth - 0.5
    fx = max(0.0, min(columns - 1.0, fx))
    fz = max(0.0, min(rows - 1.0, fz))
    x0, z0 = int(math.floor(fx)), int(math.floor(fz))
    x1, z1 = min(columns - 1, x0 + 1), min(rows - 1, z0 + 1)
    tx, tz = fx - x0, fz - z0
    top = float(grid[z0][x0]) * (1.0 - tx) + float(grid[z0][x1]) * tx
    bottom = float(grid[z1][x0]) * (1.0 - tx) + float(grid[z1][x1]) * tx
    return top * (1.0 - tz) + bottom * tz


def _nearest_grid(grid, world_x, world_z, origin_x, origin_z, width, depth):
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    min_x = origin_x - width * 0.5
    min_z = origin_z - depth * 0.5
    fx = (world_x - min_x) * columns / width - 0.5
    fz = (world_z - min_z) * rows / depth - 0.5
    x = max(0, min(columns - 1, int(math.floor(fx + 0.5))))
    z = max(0, min(rows - 1, int(math.floor(fz + 0.5))))
    return int(grid[z][x])


def _weighted_asset(options, value):
    if not options:
        return None
    total = sum(weight for _, weight in options)
    target = value * total
    for key, weight in options:
        target -= weight
        if target < 0:
            return key
    return options[-1][0]


def _suitability(category, biome_id, slope):
    if category == "tree":
        biome_weight = {
            1: 0.32, 2: 1.0, 3: 0.84, 4: 0.0, 5: 1.0,
            6: 0.46, 7: 0.16, 8: 0.06, 9: 0.0,
        }.get(biome_id, 0.0)
        slope_weight = max(0.0, min(1.0, (0.58 - slope) / 0.34))
    elif category == "rock":
        biome_weight = {
            1: 0.55, 2: 0.48, 3: 0.60, 4: 0.86, 5: 0.52,
            6: 1.0, 7: 0.92, 8: 1.0, 9: 0.0,
        }.get(biome_id, 0.0)
        slope_weight = 0.22 + 0.78 * max(0.0, min(1.0, slope))
    else:
        biome_weight = {
            1: 1.0, 2: 0.78, 3: 1.0, 4: 0.42, 5: 1.0,
            6: 0.48, 7: 0.24, 8: 0.10, 9: 0.0,
        }.get(biome_id, 0.0)
        slope_weight = max(0.0, min(1.0, (0.78 - slope) / 0.48))
    return biome_weight * slope_weight


def _normal_at(height_grid, world_x, world_z, origin_x, origin_z,
               sample_width, sample_depth, vertical_range):
    step = 2.0
    left = _sample_grid(
        height_grid, world_x - step, world_z, origin_x, origin_z,
        sample_width, sample_depth
    ) * vertical_range
    right = _sample_grid(
        height_grid, world_x + step, world_z, origin_x, origin_z,
        sample_width, sample_depth
    ) * vertical_range
    south = _sample_grid(
        height_grid, world_x, world_z - step, origin_x, origin_z,
        sample_width, sample_depth
    ) * vertical_range
    north = _sample_grid(
        height_grid, world_x, world_z + step, origin_x, origin_z,
        sample_width, sample_depth
    ) * vertical_range
    dx = (right - left) / (2.0 * step)
    dz = (north - south) / (2.0 * step)
    nx, ny, nz = -dx, 1.0, -dz
    magnitude = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (nx / magnitude, ny / magnitude, nz / magnitude)


def build_environment_manifest(
    height_grid,
    slope_grid,
    biome_grid,
    width_studs,
    depth_studs,
    origin_x,
    origin_z,
    vertical_range_studs,
    sea_level_y=0.0,
    seed=42,
    sample_width_studs=None,
    sample_depth_studs=None,
    tree_density=None,
    rock_density=None,
    vegetation_density=None,
    tree_spacing_studs=None,
    rock_spacing_studs=None,
    vegetation_spacing_studs=None,
    minimum_scale=0.78,
    maximum_scale=1.28,
    max_instances_per_tile=12000,
    water_below=0.015,
):
    """Build a portable per-tile Roblox instance manifest.

    The scatter lattice is anchored to absolute world coordinates, not tile
    origins. A one-cell input halo lets instances close to tile borders sample
    the same height and normal when exports are tiled differently.
    """
    width = _finite(width_studs, "Tile width")
    depth = _finite(depth_studs, "Tile depth")
    origin_x = _finite(origin_x, "Tile origin X")
    origin_z = _finite(origin_z, "Tile origin Z")
    vertical_range = _finite(vertical_range_studs, "Vertical range")
    sea_level_y = _finite(sea_level_y, "Sea level")
    if width <= 0 or depth <= 0 or vertical_range <= 0:
        raise ValueError("Tile dimensions and vertical range must be positive")
    sample_width = _finite(sample_width_studs if sample_width_studs is not None else width,
                           "Sample width")
    sample_depth = _finite(sample_depth_studs if sample_depth_studs is not None else depth,
                           "Sample depth")
    if sample_width < width or sample_depth < depth:
        raise ValueError("Environmental sample fields must cover the complete tile")
    rows = len(height_grid)
    columns = len(height_grid[0]) if rows else 0
    if rows < 2 or columns < 2:
        raise ValueError("Environmental source grids must be at least 2x2")
    for label, grid in (("slope", slope_grid), ("biome", biome_grid)):
        if len(grid) != rows or any(len(row) != columns for row in grid):
            raise ValueError("Environmental %s grid must match the height grid" % label)
    minimum_scale = _finite(minimum_scale, "Minimum scale")
    maximum_scale = _finite(maximum_scale, "Maximum scale")
    if minimum_scale <= 0 or maximum_scale < minimum_scale:
        raise ValueError("Environmental scale range must be positive and ordered")
    max_instances_per_tile = int(max_instances_per_tile)
    if max_instances_per_tile < 0:
        raise ValueError("Maximum instances per tile cannot be negative")
    water_below = _finite(water_below, "Water threshold")
    seed = int(seed)

    settings = {}
    for category, values in _CATEGORY_DEFAULTS.items():
        density_value = values["density"] if (
            {"tree": tree_density, "rock": rock_density,
             "vegetation": vegetation_density}[category] is None
        ) else {"tree": tree_density, "rock": rock_density,
                "vegetation": vegetation_density}[category]
        spacing_value = values["spacing"] if (
            {"tree": tree_spacing_studs, "rock": rock_spacing_studs,
             "vegetation": vegetation_spacing_studs}[category] is None
        ) else {"tree": tree_spacing_studs, "rock": rock_spacing_studs,
                "vegetation": vegetation_spacing_studs}[category]
        density_value = _finite(density_value, category.title() + " density")
        spacing_value = _finite(spacing_value, category.title() + " spacing")
        if not 0.0 <= density_value <= 1.0 or spacing_value < 8.0:
            raise ValueError("%s density must be 0-1 and spacing at least 8 studs" % category.title())
        settings[category] = {
            "density": density_value,
            "spacing_studs": spacing_value,
            "salt": values["salt"],
        }

    min_x, max_x = origin_x - width * 0.5, origin_x + width * 0.5
    min_z, max_z = origin_z - depth * 0.5, origin_z + depth * 0.5
    emitted = []
    names = BIOME_NAMES
    for category in ("tree", "rock", "vegetation"):
        category_settings = settings[category]
        density = category_settings["density"]
        if density <= 0:
            continue
        spacing = category_settings["spacing_studs"]
        salt = category_settings["salt"]
        start_x = math.floor(min_x / spacing)
        end_x = math.floor(math.nextafter(max_x, -math.inf) / spacing)
        start_z = math.floor(min_z / spacing)
        end_z = math.floor(math.nextafter(max_z, -math.inf) / spacing)
        asset_table = {
            "tree": _TREE_ASSETS,
            "rock": _ROCK_ASSETS,
            "vegetation": _VEGETATION_ASSETS,
        }[category]
        for cell_z in range(start_z, end_z + 1):
            for cell_x in range(start_x, end_x + 1):
                jitter_x = (_random01(cell_x, cell_z, seed, salt + 1) - 0.5) * spacing * 0.64
                jitter_z = (_random01(cell_x, cell_z, seed, salt + 2) - 0.5) * spacing * 0.64
                world_x = (cell_x + 0.5) * spacing + jitter_x
                world_z = (cell_z + 0.5) * spacing + jitter_z
                if not (min_x <= world_x < max_x and min_z <= world_z < max_z):
                    continue
                biome_id = _nearest_grid(
                    biome_grid, world_x, world_z, origin_x, origin_z,
                    sample_width, sample_depth
                )
                options = asset_table.get(biome_id, ())
                if not options:
                    continue
                height_value = _sample_grid(
                    height_grid, world_x, world_z, origin_x, origin_z,
                    sample_width, sample_depth
                )
                if height_value <= water_below:
                    continue
                normal = _normal_at(
                    height_grid, world_x, world_z, origin_x, origin_z,
                    sample_width, sample_depth, vertical_range
                )
                gradient = math.sqrt(
                    (normal[0] / normal[1]) ** 2 + (normal[2] / normal[1]) ** 2
                )
                slope = math.atan(gradient) / (math.pi * 0.5)
                suitability = _suitability(category, biome_id, slope)
                if suitability <= 0:
                    continue
                cluster = _cluster_noise(world_x, world_z, seed, salt + 13)
                cluster_factor = 0.35 + cluster * 1.3
                probability = min(1.0, density * suitability * cluster_factor)
                if _random01(cell_x, cell_z, seed, salt + 3) >= probability:
                    continue
                asset_key = _weighted_asset(
                    options, _random01(cell_x, cell_z, seed, salt + 4)
                )
                if asset_key not in ASSET_CATALOG:
                    continue
                random_scale = _random01(cell_x, cell_z, seed, salt + 5)
                scale = minimum_scale + (maximum_scale - minimum_scale) * random_scale
                yaw = _random01(cell_x, cell_z, seed, salt + 6) * math.tau
                priority = _hash32(cell_x, cell_z, seed, salt + 7)
                emitted.append((priority, {
                    "id": "%s:%d:%d" % (category, cell_x, cell_z),
                    "category": category,
                    "asset_key": asset_key,
                    "position": [
                        round(world_x, 4),
                        round(sea_level_y + height_value * vertical_range, 4),
                        round(world_z, 4),
                    ],
                    "normal": [round(value, 7) for value in normal],
                    "yaw_radians": round(yaw, 7),
                    "scale": round(scale, 5),
                    "biome_id": biome_id,
                    "biome": names.get(biome_id, "UNKNOWN"),
                    "surface_slope": round(slope, 6),
                }))

    total_candidates = len(emitted)
    if max_instances_per_tile and total_candidates > max_instances_per_tile:
        emitted.sort(key=lambda item: (item[0], item[1]["id"]))
        emitted = emitted[:max_instances_per_tile]
    instances = [item[1] for item in emitted]
    instances.sort(key=lambda item: item["id"])
    counts = {category: 0 for category in ("tree", "rock", "vegetation")}
    for item in instances:
        counts[item["category"]] += 1
    return {
        "format": "RBLX Terrain Studio environmental instance manifest",
        "format_version": 1,
        "coordinate_system": "Roblox world studs: X east, Y up, Z north",
        "asset_library": {
            "folder": "ServerStorage/RBLXTerrainAssets",
            "template_types": ["Model", "BasePart"],
            "asset_keys": sorted({item["asset_key"] for item in instances}),
        },
        "generation": {
            "seed": seed,
            "world_anchored_lattice": True,
            "cluster_scale_studs": 420.0,
            "minimum_scale": minimum_scale,
            "maximum_scale": maximum_scale,
            "max_instances_per_tile": max_instances_per_tile,
            "candidate_count_before_budget": total_candidates,
            "counts": counts,
            "categories": settings,
        },
        "tile": {
            "origin_x_studs": origin_x,
            "origin_z_studs": origin_z,
            "width_studs": width,
            "depth_studs": depth,
        },
        "instances": instances,
    }


def asset_catalog_manifest():
    """Return stable, documented template keys expected by the Studio plugin."""
    return {
        "format": "RBLX Terrain Studio environmental asset catalog",
        "format_version": 1,
        "asset_folder": "ServerStorage/RBLXTerrainAssets",
        "assets": [
            {"asset_key": key, **ASSET_CATALOG[key]}
            for key in sorted(ASSET_CATALOG)
        ],
    }
