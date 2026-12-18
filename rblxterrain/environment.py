# SPDX-License-Identifier: MIT
"""Deterministic, ecological and collision-aware Roblox environment placement."""
import math

from .biomes import BIOME_NAMES

# 20 four-stud samples give an 80-stud halo around each tile. The interaction
# model uses at most 64 studs, leaving room for normal sampling at the edge.
ENVIRONMENT_HALO_PIXELS = 20
ENVIRONMENT_INTERACTION_BUFFER_STUDS = 64.0
MAX_ENVIRONMENT_INSTANCES_PER_TILE = 50000
_COLLISION_BUCKET_STUDS = 32.0
_ECOLOGY_BUCKET_STUDS = 52.0
_ECOLOGY_INFLUENCE_STUDS = 48.0
_ECOLOGY_SHADE_RADIUS_STUDS = 52.0
_FIRE_SPREAD_RADIUS_STUDS = 16.0
_FIRE_SPREAD_WAVES = 4

ASSET_CATALOG = {
    "tree_deciduous": {"category": "tree", "description": "Temperate broadleaf tree", "collision_radius_studs": 7.0, "collision_half_width_studs": 6.8, "collision_half_depth_studs": 5.4, "maturity_years": 42.0, "canopy_radius_studs": 7.2},
    "tree_pine": {"category": "tree", "description": "Conifer or alpine pine", "collision_radius_studs": 6.0, "collision_half_width_studs": 5.6, "collision_half_depth_studs": 4.8, "maturity_years": 55.0, "canopy_radius_studs": 5.2},
    "tree_tropical": {"category": "tree", "description": "Tropical broadleaf tree", "collision_radius_studs": 8.0, "collision_half_width_studs": 7.8, "collision_half_depth_studs": 6.4, "maturity_years": 36.0, "canopy_radius_studs": 7.8},
    "tree_willow": {"category": "tree", "description": "Wetland willow tree", "collision_radius_studs": 7.5, "collision_half_width_studs": 7.2, "collision_half_depth_studs": 6.8, "maturity_years": 32.0, "canopy_radius_studs": 8.0},
    "tree_dead": {"category": "tree", "description": "Dead or fire-scarred tree", "collision_radius_studs": 5.0, "collision_half_width_studs": 4.5, "collision_half_depth_studs": 4.2, "maturity_years": 48.0, "canopy_radius_studs": 3.0},
    "tree_cedar": {"category": "tree", "description": "Japanese cedar or sugi conifer", "collision_radius_studs": 6.5, "collision_half_width_studs": 5.7, "collision_half_depth_studs": 5.2, "maturity_years": 62.0, "canopy_radius_studs": 6.0},
    "tree_birch": {"category": "tree", "description": "Light-barked birch woodland tree", "collision_radius_studs": 6.2, "collision_half_width_studs": 6.0, "collision_half_depth_studs": 5.0, "maturity_years": 38.0, "canopy_radius_studs": 7.0},
    "tree_maple": {"category": "tree", "description": "Broad-crowned Japanese maple", "collision_radius_studs": 6.8, "collision_half_width_studs": 6.7, "collision_half_depth_studs": 6.1, "maturity_years": 46.0, "canopy_radius_studs": 8.0},
    "rock_boulder": {"category": "rock", "description": "General weathered boulder", "collision_radius_studs": 4.0, "collision_half_width_studs": 3.8, "collision_half_depth_studs": 3.5},
    "rock_basalt": {"category": "rock", "description": "Dark volcanic basalt boulder", "collision_radius_studs": 4.2, "collision_half_width_studs": 4.0, "collision_half_depth_studs": 3.8},
    "rock_scree": {"category": "rock", "description": "Angular alpine scree or exposed rock", "collision_radius_studs": 2.2, "collision_half_width_studs": 2.2, "collision_half_depth_studs": 1.4},
    "rock_sandstone": {"category": "rock", "description": "Desert sandstone formation", "collision_radius_studs": 4.5, "collision_half_width_studs": 4.5, "collision_half_depth_studs": 3.8},
    "rock_granite": {"category": "rock", "description": "Weathered granite outcrop", "collision_radius_studs": 5.4, "collision_half_width_studs": 5.0, "collision_half_depth_studs": 4.6},
    "rock_limestone": {"category": "rock", "description": "Layered limestone and karst boulder", "collision_radius_studs": 5.1, "collision_half_width_studs": 4.8, "collision_half_depth_studs": 4.5},
    "rock_mossy": {"category": "rock", "description": "Moss-covered forest boulder", "collision_radius_studs": 4.2, "collision_half_width_studs": 4.1, "collision_half_depth_studs": 3.8},
    "rock_columnar_basalt": {"category": "rock", "description": "Columnar volcanic basalt formation", "collision_radius_studs": 6.0, "collision_half_width_studs": 5.4, "collision_half_depth_studs": 4.8},
    "vegetation_bush": {"category": "vegetation", "description": "Temperate shrub or bush", "collision_radius_studs": 2.3, "collision_half_width_studs": 2.3, "collision_half_depth_studs": 1.8, "maturity_years": 5.0, "shade_tolerance": 0.42},
    "vegetation_fern": {"category": "vegetation", "description": "Forest fern cluster", "collision_radius_studs": 1.7, "collision_half_width_studs": 1.7, "collision_half_depth_studs": 1.3, "maturity_years": 4.0, "shade_tolerance": 0.92},
    "vegetation_reeds": {"category": "vegetation", "description": "Wetland reeds", "collision_radius_studs": 1.6, "collision_half_width_studs": 1.5, "collision_half_depth_studs": 1.1, "maturity_years": 3.0, "shade_tolerance": 0.22},
    "vegetation_grass": {"category": "vegetation", "description": "Small grass or flower clump", "collision_radius_studs": 1.3, "collision_half_width_studs": 1.25, "collision_half_depth_studs": 1.0, "maturity_years": 2.5, "shade_tolerance": 0.12},
    "vegetation_cactus": {"category": "vegetation", "description": "Dryland cactus or succulent", "collision_radius_studs": 1.8, "collision_half_width_studs": 1.6, "collision_half_depth_studs": 1.4, "maturity_years": 8.0, "shade_tolerance": 0.08},
    "vegetation_tropical": {"category": "vegetation", "description": "Tropical understory cluster", "collision_radius_studs": 2.1, "collision_half_width_studs": 2.1, "collision_half_depth_studs": 1.7, "maturity_years": 4.5, "shade_tolerance": 0.82},
    "vegetation_alpine": {"category": "vegetation", "description": "Low alpine or tundra shrub", "collision_radius_studs": 1.8, "collision_half_width_studs": 1.8, "collision_half_depth_studs": 1.3, "maturity_years": 6.0, "shade_tolerance": 0.35},
    "vegetation_volcanic": {"category": "vegetation", "description": "Sparse volcanic scrub", "collision_radius_studs": 1.6, "collision_half_width_studs": 1.6, "collision_half_depth_studs": 1.2, "maturity_years": 5.0, "shade_tolerance": 0.10},
    "vegetation_moss": {"category": "vegetation", "description": "Moist forest-floor moss mat", "collision_radius_studs": 1.5, "collision_half_width_studs": 1.5, "collision_half_depth_studs": 1.4, "maturity_years": 5.0, "shade_tolerance": 0.98},
    "vegetation_wildflowers": {"category": "vegetation", "description": "Seasonal wildflower and grass cluster", "collision_radius_studs": 1.8, "collision_half_width_studs": 1.7, "collision_half_depth_studs": 1.6, "maturity_years": 2.0, "shade_tolerance": 0.18},
    "vegetation_bamboo": {"category": "vegetation", "description": "Temperate bamboo grove clump", "collision_radius_studs": 2.8, "collision_half_width_studs": 2.6, "collision_half_depth_studs": 2.2, "maturity_years": 7.0, "shade_tolerance": 0.48},
    "vegetation_forest_floor": {"category": "vegetation", "description": "Layered forest-floor fern and leaf-cover cluster", "collision_radius_studs": 2.0, "collision_half_width_studs": 1.9, "collision_half_depth_studs": 1.7, "maturity_years": 4.0, "shade_tolerance": 0.94},
    "riverbank_reeds": {"category": "riverbank", "description": "Tall river and lake-edge reeds", "collision_radius_studs": 1.8, "collision_half_width_studs": 1.7, "collision_half_depth_studs": 1.2, "maturity_years": 3.0, "shade_tolerance": 0.22},
    "riverbank_cattails": {"category": "riverbank", "description": "Wetland cattail clump", "collision_radius_studs": 1.9, "collision_half_width_studs": 1.8, "collision_half_depth_studs": 1.2, "maturity_years": 3.5, "shade_tolerance": 0.18},
    "riverbank_sedge": {"category": "riverbank", "description": "Low sedge and rush bank cover", "collision_radius_studs": 1.5, "collision_half_width_studs": 1.4, "collision_half_depth_studs": 1.2, "maturity_years": 2.8, "shade_tolerance": 0.35},
    "riverbank_willow_shrub": {"category": "riverbank", "description": "Low willow and riparian shrub", "collision_radius_studs": 2.4, "collision_half_width_studs": 2.3, "collision_half_depth_studs": 2.0, "maturity_years": 6.0, "shade_tolerance": 0.72},
    "debris_fallen_log": {"category": "debris", "description": "Fallen forest trunk with broken limbs", "collision_radius_studs": 4.5, "collision_half_width_studs": 5.8, "collision_half_depth_studs": 1.4, "decay_years": 120.0},
    "debris_stump": {"category": "debris", "description": "Weathered cut or broken stump", "collision_radius_studs": 2.0, "collision_half_width_studs": 1.8, "collision_half_depth_studs": 1.8, "decay_years": 90.0},
    "debris_branch_pile": {"category": "debris", "description": "Natural branch and woody debris pile", "collision_radius_studs": 2.8, "collision_half_width_studs": 2.6, "collision_half_depth_studs": 2.4, "decay_years": 45.0},
    "debris_driftwood": {"category": "debris", "description": "Weathered driftwood at a shore or river edge", "collision_radius_studs": 3.0, "collision_half_width_studs": 4.2, "collision_half_depth_studs": 1.0, "decay_years": 70.0},
    "ice_boulder": {"category": "ice", "description": "Blue-white glacial ice boulder", "collision_radius_studs": 4.5, "collision_half_width_studs": 4.3, "collision_half_depth_studs": 3.8},
    "ice_spire": {"category": "ice", "description": "Tall fractured ice spire", "collision_radius_studs": 3.0, "collision_half_width_studs": 2.3, "collision_half_depth_studs": 2.1},
    "ice_scree": {"category": "ice", "description": "Small ice and firn debris mound", "collision_radius_studs": 2.4, "collision_half_width_studs": 2.2, "collision_half_depth_studs": 1.8},
}

_TREE_ASSETS = {
    1: (("tree_deciduous", 0.52), ("tree_birch", 0.18), ("tree_pine", 0.18), ("tree_cedar", 0.12)),
    2: (("tree_deciduous", 0.32), ("tree_birch", 0.20), ("tree_maple", 0.20), ("tree_pine", 0.15), ("tree_cedar", 0.13)),
    3: (("tree_willow", 0.66), ("tree_cedar", 0.16), ("tree_deciduous", 0.18)),
    4: (), 5: (("tree_tropical", 1.0),),
    6: (("tree_cedar", 0.38), ("tree_pine", 0.62)),
    7: (("tree_cedar", 0.22), ("tree_pine", 0.78)),
    8: (("tree_dead", 0.82), ("tree_pine", 0.18)), 9: (),
}
_ROCK_ASSETS = {
    1: (("rock_boulder", 0.48), ("rock_granite", 0.32), ("rock_mossy", 0.20)),
    2: (("rock_boulder", 0.36), ("rock_granite", 0.28), ("rock_mossy", 0.22), ("rock_scree", 0.14)),
    3: (("rock_mossy", 0.48), ("rock_boulder", 0.32), ("rock_limestone", 0.20)),
    4: (("rock_sandstone", 0.72), ("rock_limestone", 0.18), ("rock_boulder", 0.10)),
    5: (("rock_boulder", 0.50), ("rock_mossy", 0.24), ("rock_granite", 0.26)),
    6: (("rock_granite", 0.42), ("rock_scree", 0.40), ("rock_boulder", 0.18)),
    7: (("rock_granite", 0.32), ("rock_scree", 0.48), ("rock_boulder", 0.20)),
    8: (("rock_columnar_basalt", 0.62), ("rock_basalt", 0.30), ("rock_scree", 0.08)),
    9: (("rock_sandstone", 0.30), ("rock_boulder", 0.40), ("rock_mossy", 0.30)),
}
_VEGETATION_ASSETS = {
    1: (("vegetation_grass", 0.40), ("vegetation_wildflowers", 0.30), ("vegetation_bush", 0.18), ("vegetation_moss", 0.12)),
    2: (("vegetation_fern", 0.34), ("vegetation_forest_floor", 0.28), ("vegetation_moss", 0.18), ("vegetation_bush", 0.12), ("vegetation_wildflowers", 0.08)),
    3: (("vegetation_reeds", 0.34), ("vegetation_fern", 0.24), ("vegetation_moss", 0.18), ("vegetation_forest_floor", 0.24)),
    4: (("vegetation_cactus", 0.50), ("vegetation_grass", 0.30), ("vegetation_wildflowers", 0.20)),
    5: (("vegetation_tropical", 0.38), ("vegetation_fern", 0.25), ("vegetation_forest_floor", 0.22), ("vegetation_bamboo", 0.15)),
    6: (("vegetation_alpine", 0.55), ("vegetation_wildflowers", 0.25), ("vegetation_moss", 0.20)),
    7: (("vegetation_alpine", 0.68), ("vegetation_moss", 0.32)),
    8: (("vegetation_volcanic", 0.72), ("vegetation_grass", 0.18), ("vegetation_moss", 0.10)),
    9: (("vegetation_grass", 0.42), ("vegetation_wildflowers", 0.28), ("vegetation_moss", 0.18), ("vegetation_bush", 0.12)),
}
_DEBRIS_ASSETS = {
    1: (("debris_branch_pile", 0.42), ("debris_fallen_log", 0.32), ("debris_stump", 0.26)),
    2: (("debris_fallen_log", 0.46), ("debris_stump", 0.30), ("debris_branch_pile", 0.24)),
    3: (("debris_fallen_log", 0.30), ("debris_driftwood", 0.36), ("debris_branch_pile", 0.34)),
    4: (), 5: (("debris_fallen_log", 0.54), ("debris_branch_pile", 0.46)),
    6: (("debris_fallen_log", 0.40), ("debris_branch_pile", 0.60)),
    7: (("debris_branch_pile", 0.66), ("debris_fallen_log", 0.34)),
    8: (("debris_branch_pile", 0.62), ("debris_fallen_log", 0.38)),
    9: (("debris_driftwood", 0.74), ("debris_branch_pile", 0.26)),
}
_RIVERBANK_ASSETS = {
    1: (("riverbank_sedge", 0.56), ("riverbank_willow_shrub", 0.24), ("riverbank_reeds", 0.20)),
    2: (("riverbank_sedge", 0.38), ("riverbank_willow_shrub", 0.36), ("riverbank_reeds", 0.26)),
    3: (("riverbank_reeds", 0.38), ("riverbank_cattails", 0.34), ("riverbank_sedge", 0.28)),
    4: (("riverbank_sedge", 0.70), ("riverbank_reeds", 0.30)),
    5: (("riverbank_reeds", 0.44), ("riverbank_willow_shrub", 0.30), ("riverbank_sedge", 0.26)),
    6: (("riverbank_sedge", 0.55), ("riverbank_reeds", 0.45)),
    7: (("riverbank_sedge", 0.62), ("riverbank_reeds", 0.38)),
    8: (("riverbank_sedge", 0.72), ("riverbank_reeds", 0.28)),
    9: (("riverbank_reeds", 0.48), ("riverbank_sedge", 0.36), ("riverbank_willow_shrub", 0.16)),
}
_ICE_ASSETS = {
    1: (), 2: (), 3: (), 4: (), 5: (),
    6: (("ice_boulder", 0.48), ("ice_spire", 0.30), ("ice_scree", 0.22)),
    7: (("ice_boulder", 0.34), ("ice_scree", 0.42), ("ice_spire", 0.24)),
    8: (("ice_scree", 0.68), ("ice_boulder", 0.32)), 9: (),
}
_GEOLOGY_ROCK_ASSETS = {
    0: (("rock_sandstone", 0.32), ("rock_limestone", 0.30), ("rock_boulder", 0.22), ("rock_mossy", 0.16)),
    1: (("rock_basalt", 0.34), ("rock_columnar_basalt", 0.34), ("rock_boulder", 0.20), ("rock_scree", 0.12)),
    2: (("rock_granite", 0.34), ("rock_mossy", 0.26), ("rock_boulder", 0.24), ("rock_scree", 0.16)),
}
_CATEGORY_DEFAULTS = {
    "tree": {"spacing": 88.0, "density": 0.12, "salt": 101},
    "rock": {"spacing": 64.0, "density": 0.055, "salt": 211},
    "vegetation": {"spacing": 28.0, "density": 0.012, "salt": 307},
    "debris": {"spacing": 52.0, "density": 0.022, "salt": 419},
    "riverbank": {"spacing": 24.0, "density": 0.032, "salt": 523},
    "ice": {"spacing": 56.0, "density": 0.012, "salt": 631},
}


def _finite(value, label):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(label + " must be finite")
    return value


def _hash32(x, z, seed, salt):
    value = (int(x) * 374761393 + int(z) * 668265263
             + int(seed) * 1442695041 + int(salt) * 2246822519) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    value ^= value >> 16
    return value & 0xFFFFFFFF


def _random01(x, z, seed, salt):
    return _hash32(x, z, seed, salt) / 4294967296.0


def _fade(value):
    return value * value * (3.0 - 2.0 * value)


def _cluster_noise(world_x, world_z, seed, salt, scale=420.0):
    x, z = world_x / scale, world_z / scale
    x0, z0 = math.floor(x), math.floor(z)
    tx, tz = _fade(x - x0), _fade(z - z0)
    a = _random01(x0, z0, seed, salt)
    b = _random01(x0 + 1, z0, seed, salt)
    c = _random01(x0, z0 + 1, seed, salt)
    d = _random01(x0 + 1, z0 + 1, seed, salt)
    top, bottom = a + (b - a) * tx, c + (d - c) * tx
    return top + (bottom - top) * tz


def _sample_grid(grid, world_x, world_z, origin_x, origin_z, width, depth):
    """Bilinearly sample a pixel-centred field with an optional multi-cell halo."""
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 2 or columns < 2:
        raise ValueError("Environmental sampling needs matching grids of at least 2x2")
    min_x, min_z = origin_x - width * 0.5, origin_z - depth * 0.5
    fx = max(0.0, min(columns - 1.0, (world_x - min_x) * columns / width - 0.5))
    fz = max(0.0, min(rows - 1.0, (world_z - min_z) * rows / depth - 0.5))
    x0, z0 = int(math.floor(fx)), int(math.floor(fz))
    x1, z1 = min(columns - 1, x0 + 1), min(rows - 1, z0 + 1)
    tx, tz = fx - x0, fz - z0
    top = float(grid[z0][x0]) * (1.0 - tx) + float(grid[z0][x1]) * tx
    bottom = float(grid[z1][x0]) * (1.0 - tx) + float(grid[z1][x1]) * tx
    return top * (1.0 - tz) + bottom * tz


def _nearest_grid(grid, world_x, world_z, origin_x, origin_z, width, depth):
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    min_x, min_z = origin_x - width * 0.5, origin_z - depth * 0.5
    fx = (world_x - min_x) * columns / width - 0.5
    fz = (world_z - min_z) * rows / depth - 0.5
    x = max(0, min(columns - 1, int(math.floor(fx + 0.5))))
    z = max(0, min(rows - 1, int(math.floor(fz + 0.5))))
    return int(grid[z][x])


def _weighted_asset(options, value):
    if not options:
        return None
    target = value * sum(weight for _, weight in options)
    for key, weight in options:
        target -= weight
        if target < 0:
            return key
    return options[-1][0]


def _biome_transition_weights(biome_grid, world_x, world_z, origin_x, origin_z,
                              sample_width, sample_depth, radius_studs=24.0):
    """Return a smoothed neighborhood mix so species fade across biome borders."""
    samples = (
        (0.0, 0.0, 0.28),
        (-radius_studs, 0.0, 0.09), (radius_studs, 0.0, 0.09),
        (0.0, -radius_studs, 0.09), (0.0, radius_studs, 0.09),
        (-radius_studs, -radius_studs, 0.09), (radius_studs, -radius_studs, 0.09),
        (-radius_studs, radius_studs, 0.09), (radius_studs, radius_studs, 0.09),
    )
    weights = {}
    for offset_x, offset_z, weight in samples:
        biome = _nearest_grid(
            biome_grid, world_x + offset_x, world_z + offset_z,
            origin_x, origin_z, sample_width, sample_depth,
        )
        weights[biome] = weights.get(biome, 0.0) + weight
    total = sum(weights.values()) or 1.0
    return {key: value / total for key, value in weights.items()}


def _blend_asset_options(asset_table, biome_weights):
    """Blend per-biome asset choices into a stable species distribution."""
    combined = {}
    for biome_id, biome_weight in biome_weights.items():
        for asset_key, asset_weight in asset_table.get(biome_id, ()):
            combined[asset_key] = combined.get(asset_key, 0.0) + biome_weight * asset_weight
    return tuple(sorted(
        ((key, weight) for key, weight in combined.items() if weight > 1.0e-8),
        key=lambda pair: pair[0],
    ))


def _blend_geology_asset_options(biome_options, geology_id, allowed_asset_keys):
    """Blend surface-geology rock families with the local biome rock pool."""
    geology_options = tuple(
        (key, weight)
        for key, weight in _GEOLOGY_ROCK_ASSETS.get(int(geology_id), ())
        if key in allowed_asset_keys
    )
    if not geology_options:
        return biome_options
    combined = {}
    for key, weight in biome_options:
        combined[key] = combined.get(key, 0.0) + weight * 0.35
    for key, weight in geology_options:
        combined[key] = combined.get(key, 0.0) + weight * 0.65
    total = sum(combined.values()) or 1.0
    return tuple(sorted(
        ((key, weight / total) for key, weight in combined.items() if weight > 1.0e-8),
        key=lambda pair: pair[0],
    ))


def _suitability(category, biome_id, slope, water_influence=0.0, snow_cover=0.0, glacier_ice=0.0):
    if category == "tree":
        biome_weight = {1: 0.32, 2: 1.0, 3: 0.84, 4: 0.0, 5: 1.0,
                        6: 0.46, 7: 0.16, 8: 0.06, 9: 0.0}.get(biome_id, 0.0)
        slope_weight = max(0.0, min(1.0, (0.58 - slope) / 0.34))
    elif category == "rock":
        biome_weight = {1: 0.55, 2: 0.48, 3: 0.60, 4: 0.86, 5: 0.52,
                        6: 1.0, 7: 0.92, 8: 1.0, 9: 0.30}.get(biome_id, 0.0)
        slope_weight = 0.22 + 0.78 * max(0.0, min(1.0, slope))
    elif category == "riverbank":
        biome_weight = {1: 0.46, 2: 0.74, 3: 1.0, 4: 0.08, 5: 0.82,
                        6: 0.38, 7: 0.30, 8: 0.22, 9: 0.72}.get(biome_id, 0.0)
        slope_weight = max(0.0, min(1.0, (0.72 - slope) / 0.56))
        return biome_weight * slope_weight * max(0.0, min(1.0, water_influence))
    elif category == "ice":
        biome_weight = {6: 0.78, 7: 1.0, 8: 0.12}.get(biome_id, 0.0)
        cryosphere = max(float(snow_cover), float(glacier_ice) * 1.18)
        slope_weight = 0.36 + 0.64 * max(0.0, min(1.0, slope))
        return biome_weight * slope_weight * max(0.0, min(1.0, cryosphere))
    elif category == "debris":
        biome_weight = {1: 0.36, 2: 1.0, 3: 0.78, 4: 0.08, 5: 0.90,
                        6: 0.58, 7: 0.48, 8: 0.40, 9: 0.62}.get(biome_id, 0.0)
        slope_weight = max(0.0, min(1.0, 0.88 - slope * 0.52))
        return biome_weight * slope_weight
    else:
        biome_weight = {1: 1.0, 2: 0.78, 3: 1.0, 4: 0.42, 5: 1.0,
                        6: 0.48, 7: 0.24, 8: 0.10, 9: 0.30}.get(biome_id, 0.0)
        slope_weight = max(0.0, min(1.0, (0.78 - slope) / 0.48))
    return biome_weight * slope_weight


def _normal_at(height_grid, world_x, world_z, origin_x, origin_z,
               sample_width, sample_depth, vertical_range):
    step = 2.0
    left = _sample_grid(height_grid, world_x - step, world_z, origin_x, origin_z,
                        sample_width, sample_depth) * vertical_range
    right = _sample_grid(height_grid, world_x + step, world_z, origin_x, origin_z,
                         sample_width, sample_depth) * vertical_range
    south = _sample_grid(height_grid, world_x, world_z - step, origin_x, origin_z,
                         sample_width, sample_depth) * vertical_range
    north = _sample_grid(height_grid, world_x, world_z + step, origin_x, origin_z,
                         sample_width, sample_depth) * vertical_range
    dx, dz = (right - left) / (2.0 * step), (north - south) / (2.0 * step)
    nx, ny, nz = -dx, 1.0, -dz
    magnitude = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (nx / magnitude, ny / magnitude, nz / magnitude)


def _spatial_buckets(instances, bucket_size):
    buckets = {}
    for item in instances:
        x, _, z = item["position"]
        key = (math.floor(x / bucket_size), math.floor(z / bucket_size))
        buckets.setdefault(key, []).append(item)
    return buckets


def _footprint_half_extents(item):
    """Return scaled X/Z half-extents for an asset's authored scatter footprint."""
    extents = item.get("collision_footprint_half_extents_studs")
    if extents is not None:
        if len(extents) != 2:
            raise ValueError("Collision footprint must contain two half-extents")
        width, depth = float(extents[0]), float(extents[1])
    else:
        asset = ASSET_CATALOG[item["asset_key"]]
        scale = float(item.get("_base_scale", item.get("scale", 1.0)))
        width = float(asset.get("collision_half_width_studs", asset["collision_radius_studs"])) * scale
        depth = float(asset.get("collision_half_depth_studs", asset["collision_radius_studs"])) * scale
    if not all(math.isfinite(value) and value > 0.0 for value in (width, depth)):
        raise ValueError("Collision footprint half-extents must be finite and positive")
    return width, depth


def _footprints_overlap(left, right, margin_studs):
    """Use a yaw-oriented rectangle SAT test instead of rejecting by a circle."""
    left_x, _, left_z = left["position"]
    right_x, _, right_z = right["position"]
    delta_x, delta_z = right_x - left_x, right_z - left_z
    left_width, left_depth = _footprint_half_extents(left)
    right_width, right_depth = _footprint_half_extents(right)
    left_yaw = float(left.get("yaw_radians", 0.0))
    right_yaw = float(right.get("yaw_radians", 0.0))
    if not all(math.isfinite(value) for value in (left_yaw, right_yaw)):
        raise ValueError("Collision footprint yaw must be finite")

    def basis(yaw):
        # Match environmentPlacementCFrame(): local X is the right vector
        # and local Z is the back vector, using its +Z-facing yaw convention.
        cosine, sine = math.cos(yaw), math.sin(yaw)
        return ((cosine, -sine), (sine, cosine))

    left_axes, right_axes = basis(left_yaw), basis(right_yaw)
    for axis in left_axes + right_axes:
        distance = abs(delta_x * axis[0] + delta_z * axis[1])
        left_projection = (
            abs(axis[0] * left_axes[0][0] + axis[1] * left_axes[0][1]) * left_width +
            abs(axis[0] * left_axes[1][0] + axis[1] * left_axes[1][1]) * left_depth
        )
        right_projection = (
            abs(axis[0] * right_axes[0][0] + axis[1] * right_axes[0][1]) * right_width +
            abs(axis[0] * right_axes[1][0] + axis[1] * right_axes[1][1]) * right_depth
        )
        if distance >= left_projection + right_projection + float(margin_studs):
            return False
    return True


def _collision_filter(candidates, margin_studs):
    """Keep local priority minima using yaw-aware oriented footprint exclusion."""
    if not candidates:
        return [], 0
    buckets = _spatial_buckets(candidates, _COLLISION_BUCKET_STUDS)
    max_extent = max(math.hypot(*_footprint_half_extents(item)) for item in candidates)
    survivors, rejected = [], 0
    for candidate in candidates:
        x, _, z = candidate["position"]
        bx, bz = math.floor(x / _COLLISION_BUCKET_STUDS), math.floor(z / _COLLISION_BUCKET_STUDS)
        key = (candidate["_priority"], candidate["id"])
        width, depth = _footprint_half_extents(candidate)
        candidate_extent = math.hypot(width, depth)
        bucket_range = int(math.ceil((candidate_extent + max_extent + margin_studs) /
                                     _COLLISION_BUCKET_STUDS)) + 1
        blocked = False
        for dz in range(-bucket_range, bucket_range + 1):
            for dx in range(-bucket_range, bucket_range + 1):
                for other in buckets.get((bx + dx, bz + dz), ()):
                    if other is candidate or (other["_priority"], other["id"]) >= key:
                        continue
                    if _footprints_overlap(candidate, other, margin_studs):
                        blocked = True
                        break
                if blocked:
                    break
            if blocked:
                break
        if blocked:
            rejected += 1
        else:
            survivors.append(candidate)
    return survivors, rejected



_BIOME_MOISTURE = {
    1: 0.48, 2: 0.56, 3: 0.88, 4: 0.15, 5: 0.82,
    6: 0.42, 7: 0.24, 8: 0.18, 9: 0.08,
}
_BIOME_FIRE_RISK = {
    1: 0.42, 2: 0.58, 3: 0.30, 4: 0.68, 5: 0.18,
    6: 0.24, 7: 0.34, 8: 0.52, 9: 0.0,
}
_ASSET_MOISTURE_PREFERENCE = {
    "tree_deciduous": 0.62, "tree_pine": 0.38, "tree_tropical": 0.78,
    "tree_willow": 0.92, "tree_dead": 0.25, "tree_cedar": 0.58,
    "tree_birch": 0.62, "tree_maple": 0.70,
    "vegetation_bush": 0.55, "vegetation_fern": 0.82,
    "vegetation_reeds": 0.95, "vegetation_grass": 0.42,
    "vegetation_cactus": 0.14, "vegetation_tropical": 0.78,
    "vegetation_alpine": 0.34, "vegetation_volcanic": 0.18,
    "vegetation_moss": 0.96, "vegetation_wildflowers": 0.48,
    "vegetation_bamboo": 0.76, "vegetation_forest_floor": 0.90,
    "riverbank_reeds": 0.96, "riverbank_cattails": 0.98,
    "riverbank_sedge": 0.88, "riverbank_willow_shrub": 0.90,
}
_ASSET_FIRE_TOLERANCE = {
    "tree_deciduous": 0.24, "tree_pine": 0.42, "tree_tropical": 0.30,
    "tree_willow": 0.16, "tree_dead": 0.88, "tree_cedar": 0.48,
    "tree_birch": 0.30, "tree_maple": 0.22,
    "vegetation_bush": 0.34, "vegetation_fern": 0.12,
    "vegetation_reeds": 0.20, "vegetation_grass": 0.58,
    "vegetation_cactus": 0.88, "vegetation_tropical": 0.30,
    "vegetation_alpine": 0.36, "vegetation_volcanic": 0.82,
    "vegetation_moss": 0.12, "vegetation_wildflowers": 0.42,
    "vegetation_bamboo": 0.24, "vegetation_forest_floor": 0.10,
    "riverbank_reeds": 0.18, "riverbank_cattails": 0.16,
    "riverbank_sedge": 0.42, "riverbank_willow_shrub": 0.20,
}


def _ecological_climate(item, seasonal_variability):
    moisture = max(0.0, min(1.0, float(item.get("_water_availability", 0.5))))
    nutrient = max(0.0, min(1.0, float(item.get("_soil_nutrient", 0.65))))
    preference = _ASSET_MOISTURE_PREFERENCE.get(item["asset_key"], 0.5)
    moisture_fit = max(0.12, 1.0 - abs(moisture - preference) * 0.92)
    drought_stress = max(0.0, preference - moisture) * float(seasonal_variability)
    nutrient_fit = 0.48 + nutrient * 0.52
    return moisture, nutrient, moisture_fit, nutrient_fit, drought_stress


def _generate_seed_dispersal_candidates(
    parents, height_grid, slope_grid, biome_grid, origin_x, origin_z,
    sample_width, sample_depth, vertical_range, sea_level_y, seed,
    water_below, minimum_scale, maximum_scale, ecology_years,
    soil_fertility, seasonal_variability, dispersal_distance,
    dispersal_probability, maximum_seedlings, work_bounds,
    generation_index=1, generation_count=3, occupied_cells=None,
):
    """Generate deterministic new tree cohorts around mature viable parent trees."""
    if maximum_seedlings <= 0 or dispersal_probability <= 0.0:
        return []
    work_min_x, work_max_x, work_min_z, work_max_z = work_bounds
    result = []
    occupied = occupied_cells if occupied_cells is not None else set()
    for parent in parents:
        maturity = float(ASSET_CATALOG[parent["asset_key"]].get("maturity_years", 40.0))
        if float(parent.get("_age_years", 0)) < maturity * 0.62:
            continue
        parent_x, _, parent_z = parent["position"]
        root_x = float(parent.get("_root_seed_x", parent_x))
        root_z = float(parent.get("_root_seed_z", parent_z))
        cell_x, cell_z = parent["_cell_x"], parent["_cell_z"]
        local_nutrient = float(parent.get("_soil_nutrient", soil_fertility))
        for attempt in range(8):
            salt = 1401 + generation_index * 1009 + attempt * 17
            if _random01(cell_x, cell_z, seed, salt) >= dispersal_probability:
                continue
            angle = _random01(cell_x, cell_z, seed, salt + 1) * math.tau
            direction_x, direction_z = math.cos(angle), math.sin(angle)
            root_offset_x, root_offset_z = parent_x - root_x, parent_z - root_z
            root_distance_sq = root_offset_x * root_offset_x + root_offset_z * root_offset_z
            remaining_sq = dispersal_distance * dispersal_distance - root_distance_sq
            if remaining_sq <= 0.0:
                continue
            projection = root_offset_x * direction_x + root_offset_z * direction_z
            maximum_hop = -projection + math.sqrt(max(0.0, projection * projection + remaining_sq))
            maximum_hop = min(float(dispersal_distance), maximum_hop)
            if maximum_hop < 8.0:
                continue
            distance = 8.0 + _random01(cell_x, cell_z, seed, salt + 2) * (maximum_hop - 8.0)
            world_x = parent_x + direction_x * distance
            world_z = parent_z + direction_z * distance
            if not (work_min_x <= world_x < work_max_x and work_min_z <= world_z < work_max_z):
                continue
            if math.hypot(world_x - root_x, world_z - root_z) > dispersal_distance + 1.0e-6:
                continue
            cell_key = (math.floor(world_x / 12.0), math.floor(world_z / 12.0))
            if cell_key in occupied:
                continue
            biome_id = int(_nearest_grid(
                biome_grid, world_x, world_z, origin_x, origin_z, sample_width, sample_depth
            ))
            options = _TREE_ASSETS.get(biome_id, ())
            if not options:
                continue
            height_value = _sample_grid(
                height_grid, world_x, world_z, origin_x, origin_z, sample_width, sample_depth
            )
            if height_value <= water_below:
                continue
            slope = _sample_grid(
                slope_grid, world_x, world_z, origin_x, origin_z, sample_width, sample_depth
            )
            normal = _normal_at(
                height_grid, world_x, world_z, origin_x, origin_z,
                sample_width, sample_depth, vertical_range,
            )
            normalized_slope = max(0.0, min(1.0, float(slope)))
            suitability = _suitability("tree", biome_id, normalized_slope)
            if suitability < 0.16:
                continue
            if _random01(cell_x, cell_z, seed, salt + 3) > suitability:
                continue
            asset_key = _weighted_asset(options, _random01(cell_x, cell_z, seed, salt + 4))
            if asset_key not in ASSET_CATALOG:
                continue
            local_soil = max(0.0, min(1.0, local_nutrient * (
                0.78 + 0.22 * _random01(cell_x, cell_z, seed, salt + 5)
            )))
            moisture = _BIOME_MOISTURE.get(biome_id, 0.5)
            moisture = max(0.0, min(1.0, moisture + (
                _cluster_noise(world_x, world_z, seed, salt + 6) - 0.5
            ) * 0.16))
            if moisture < 0.08 and asset_key not in ("tree_pine", "tree_dead"):
                continue
            scale = minimum_scale + (maximum_scale - minimum_scale) * _random01(
                cell_x, cell_z, seed, salt + 7
            )
            remaining_age_window = ecology_years * (
                generation_count - generation_index + 1
            ) / float(generation_count + 1)
            seed_age = int(math.floor(
                remaining_age_window * (
                    0.4 + 0.6 * _random01(cell_x, cell_z, seed, salt + 8)
                )
            ))
            radius = ASSET_CATALOG[asset_key]["collision_radius_studs"] * scale
            footprint_width = ASSET_CATALOG[asset_key].get(
                "collision_half_width_studs", ASSET_CATALOG[asset_key]["collision_radius_studs"]
            ) * scale
            footprint_depth = ASSET_CATALOG[asset_key].get(
                "collision_half_depth_studs", ASSET_CATALOG[asset_key]["collision_radius_studs"]
            ) * scale
            seed_cell_x = math.floor(world_x / 12.0)
            seed_cell_z = math.floor(world_z / 12.0)
            occupied.add(cell_key)
            result.append({
                "_priority": _hash32(seed_cell_x, seed_cell_z, seed, salt + 9),
                "_cell_x": seed_cell_x, "_cell_z": seed_cell_z, "_seed": seed,
                "_base_scale": scale, "_age_years": seed_age,
                "_root_seed_x": root_x, "_root_seed_z": root_z,
                "_seedling_generation": generation_index,
                "_quality": max(0.05, min(1.0, suitability * local_soil)),
                "_soil_nutrient": local_soil,
                "_water_availability": moisture,
                "_fire_risk": _BIOME_FIRE_RISK.get(biome_id, 0.3),
                "_seedling": True,
                "id": "seed:%s:g%d:%d" % (parent["id"], generation_index, attempt),
                "category": "tree", "asset_key": asset_key,
                "position": [
                    round(world_x, 4),
                    round(sea_level_y + height_value * vertical_range, 4),
                    round(world_z, 4),
                ],
                "normal": [round(value, 7) for value in normal],
                "yaw_radians": round(_random01(seed_cell_x, seed_cell_z, seed, salt + 10) * math.tau, 7),
                "scale": round(scale, 5),
                "collision_radius_studs": round(radius, 4),
                "collision_footprint_half_extents_studs": [
                    round(footprint_width, 4), round(footprint_depth, 4)
                ],
                "biome_id": biome_id, "biome": BIOME_NAMES.get(biome_id, "UNKNOWN"),
                "surface_slope": round(normalized_slope, 6),
                "ecology": {"age_years": seed_age, "growth": 0.0, "health": 0.5,
                            "biomass": 0.0, "shade": 0.0},
            })
            if len(result) >= maximum_seedlings:
                return result
    return result

def _propagate_fire_events(candidates):
    """Propagate deterministic surface fire inside the 64-stud tile interaction halo."""
    burnables = [item for item in candidates if item["category"] in ("tree", "vegetation", "riverbank")]
    buckets = _spatial_buckets(burnables, _FIRE_SPREAD_RADIUS_STUDS)
    frontier = [item for item in burnables if item.get("_fire_event", False)]
    ignition_count = len(frontier)
    spread_count = 0
    for wave in range(_FIRE_SPREAD_WAVES):
        next_frontier = []
        for source in frontier:
            x, _, z = source["position"]
            bx = math.floor(x / _FIRE_SPREAD_RADIUS_STUDS)
            bz = math.floor(z / _FIRE_SPREAD_RADIUS_STUDS)
            source_salt = sum(
                (index + 1) * ord(character)
                for index, character in enumerate(source["id"])
            )
            for dz in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    for target in buckets.get((bx + dx, bz + dz), ()):
                        if target is source or target.get("_fire_event", False):
                            continue
                        tx, _, tz = target["position"]
                        distance = math.hypot(x - tx, z - tz)
                        if distance >= _FIRE_SPREAD_RADIUS_STUDS:
                            continue
                        moisture = max(0.0, min(1.0, float(target.get("_water_availability", 0.5))))
                        dryness = 1.0 - moisture
                        risk = max(0.0, min(1.0, float(target.get("_fire_risk", 0.3))))
                        distance_factor = 1.0 - distance / _FIRE_SPREAD_RADIUS_STUDS
                        probability = min(
                            0.92,
                            (0.26 + 0.70 * risk) *
                            (0.40 + 0.60 * dryness) *
                            (0.75 + 0.25 * distance_factor),
                        )
                        salt = 3301 + wave * 977 + (source_salt % 100003)
                        if _random01(
                            target["_cell_x"], target["_cell_z"], target["_seed"], salt
                        ) < probability:
                            target["_fire_event"] = True
                            target["_fire_spread"] = True
                            next_frontier.append(target)
                            spread_count += 1
        frontier = next_frontier
        if not frontier:
            break
    return {"ignitions": ignition_count, "spread": spread_count}


def _ecological_survivor_ids(
    candidates, collision_enabled, collision_margin, ecology_years,
    seasonal_climate_variability, fire_return_interval_years,
    defer_collision_to_studio=False,
):
    """Return the IDs that survive collision exclusion and the ecology snapshot."""
    # _ecological_snapshot replaces top-level fields and adds temporary flags.
    # Shallow copies isolate those changes without copying each position/normal list.
    preview = [dict(item) for item in candidates]
    if collision_enabled and not defer_collision_to_studio:
        preview, _ = _collision_filter(preview, collision_margin)
    survivors, _, _ = _ecological_snapshot(
        preview, True, ecology_years,
        seasonal_climate_variability=seasonal_climate_variability,
        fire_return_interval_years=fire_return_interval_years,
    )
    return {item["id"] for item in survivors}


def _ecological_snapshot(
    candidates, enabled, simulation_years,
    seasonal_climate_variability=0.35, fire_return_interval_years=60.0,
):
    """Apply age-cohort growth, tree competition, shade and vegetation mortality."""
    if not enabled:
        for item in candidates:
            asset = ASSET_CATALOG[item["asset_key"]]
            is_debris = item["category"] == "debris"
            decay_years = float(asset.get("decay_years", 0.0))
            debris_age = float(item.get("_age_years", 0.0)) if is_debris else 0.0
            item["ecology"] = {
                "age_years": int(debris_age) if is_debris else 0,
                "growth": 1.0, "health": 1.0,
                "biomass": 1.0 if item["category"] == "tree" else 0.0,
                "shade": 0.0,
                "canopy_cover": round(min(1.0, float(asset.get("canopy_radius_studs", 4.0)) / 8.0), 5)
                    if item["category"] == "tree" else 0.0,
                "decay": round(max(0.0, min(1.0, 1.0 - debris_age / decay_years)), 5)
                    if is_debris and decay_years > 0 else 0.0,
                "soil_nutrient": item.get("_soil_nutrient", 0.65),
                "water_availability": item.get("_water_availability", 0.5),
                "drought_stress": 0.0, "fire_event": False,
                "seedling": bool(item.get("_seedling", False)),
                "seedling_generation": int(item.get("_seedling_generation", 0)),
            }
            item["scale"] = round(item["_base_scale"], 5)
        return candidates, 0, {"ignitions": 0, "spread": 0}

    burnables = [item for item in candidates if item["category"] in ("tree", "vegetation", "riverbank")]
    for item in burnables:
        age = float(item["_age_years"])
        fire_risk = max(0.0, min(1.0, float(item.get("_fire_risk", 0.3))))
        if item["category"] == "tree":
            fire_probability = (
                0.0 if fire_return_interval_years <= 0.0 else
                1.0 - math.exp(
                    -age * fire_risk * (0.35 + seasonal_climate_variability * 0.65) /
                    float(fire_return_interval_years)
                )
            )
            ignition_salt = 1801
        else:
            fire_probability = (
                0.0 if fire_return_interval_years <= 0.0 else
                1.0 - math.exp(-age * fire_risk / float(fire_return_interval_years))
            )
            ignition_salt = 2801
        item["_fire_event"] = (
            _random01(item["_cell_x"], item["_cell_z"], item["_seed"], ignition_salt)
            < fire_probability
        )
        item["_fire_spread"] = False
    fire_stats = _propagate_fire_events(burnables)
    trees = [item for item in candidates if item["category"] == "tree"]
    tree_buckets = _spatial_buckets(trees, _ECOLOGY_BUCKET_STUDS)
    surviving_trees, rejected = [], 0
    for item in trees:
        age = item["_age_years"]
        maturity = ASSET_CATALOG[item["asset_key"]].get("maturity_years", 40.0)
        growth = 1.0 - math.exp(-float(age) / float(maturity))
        moisture, nutrient, moisture_fit, nutrient_fit, drought_stress = _ecological_climate(
            item, seasonal_climate_variability
        )
        fire_event = bool(item.get("_fire_event", False))
        fire_tolerance = _ASSET_FIRE_TOLERANCE.get(item["asset_key"], 0.25)
        if fire_event and _random01(item["_cell_x"], item["_cell_z"], item["_seed"], 1802) > fire_tolerance:
            rejected += 1
            continue
        competition = 0.0
        x, _, z = item["position"]
        bx, bz = math.floor(x / _ECOLOGY_BUCKET_STUDS), math.floor(z / _ECOLOGY_BUCKET_STUDS)
        for dz in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for other in tree_buckets.get((bx + dx, bz + dz), ()):
                    if other is item:
                        continue
                    ox, _, oz = other["position"]
                    distance = math.hypot(x - ox, z - oz)
                    if distance < _ECOLOGY_INFLUENCE_STUDS:
                        other_maturity = ASSET_CATALOG[other["asset_key"]].get("maturity_years", 40.0)
                        other_growth = 1.0 - math.exp(-float(other["_age_years"]) / float(other_maturity))
                        competition += other_growth * max(0.0, 1.0 - distance / _ECOLOGY_INFLUENCE_STUDS) * 0.55
        competition = min(1.0, competition)
        growth *= (1.0 - 0.34 * competition) * nutrient_fit * moisture_fit * (1.0 - 0.28 * drought_stress)
        fire_damage = 0.58 if fire_event else 1.0
        health = max(0.08, min(1.0, item["_quality"] * nutrient_fit * moisture_fit *
                                (1.0 - 0.42 * drought_stress) * fire_damage *
                                (1.0 - 0.18 * competition)))
        mortality = min(0.88, max(0.0, competition - 0.72) * 0.48 +
                        drought_stress * 0.20 + (0.12 if fire_event else 0.0))
        if _random01(item["_cell_x"], item["_cell_z"], item["_seed"], 919) < mortality:
            rejected += 1
            continue
        canopy_radius = float(ASSET_CATALOG[item["asset_key"]].get("canopy_radius_studs", 4.0))
        canopy_cover = max(0.0, min(1.0, canopy_radius / 8.0 * growth * health))
        item["ecology"] = {"age_years": age, "growth": round(growth, 5),
                           "health": round(health, 5), "biomass": round(growth * health, 5),
                           "shade": 0.0, "canopy_cover": round(canopy_cover, 5),
                           "soil_nutrient": round(nutrient, 5),
                           "water_availability": round(moisture, 5),
                           "drought_stress": round(drought_stress, 5),
                           "fire_event": bool(fire_event),
                           "seedling": bool(item.get("_seedling", False)),
                           "seedling_generation": int(item.get("_seedling_generation", 0))}
        item["scale"] = round(item["_base_scale"] * (0.58 + 0.42 * growth), 5)
        surviving_trees.append(item)

    shade_buckets = _spatial_buckets(surviving_trees, _ECOLOGY_BUCKET_STUDS)
    output = list(surviving_trees)
    for item in candidates:
        if item["category"] == "tree":
            continue
        if item["category"] in ("rock", "debris", "ice"):
            asset = ASSET_CATALOG[item["asset_key"]]
            is_debris = item["category"] == "debris"
            decay_years = float(asset.get("decay_years", 0.0))
            debris_age = float(item.get("_age_years", 0.0)) if is_debris else 0.0
            item["ecology"] = {
                "age_years": int(debris_age) if is_debris else 0,
                "growth": 1.0, "health": 1.0,
                "biomass": 0.0, "shade": 0.0, "canopy_cover": 0.0,
                "decay": round(max(0.0, min(1.0, 1.0 - debris_age / decay_years)), 5)
                    if is_debris and decay_years > 0 else 0.0,
                "soil_nutrient": round(float(item.get("_soil_nutrient", 0.65)), 5),
                "water_availability": round(float(item.get("_water_availability", 0.5)), 5),
                "drought_stress": 0.0, "fire_event": False,
                "seedling": False, "seedling_generation": 0,
            }
            item["scale"] = round(item["_base_scale"], 5)
            output.append(item)
            continue
        maturity = ASSET_CATALOG[item["asset_key"]].get("maturity_years", 5.0)
        growth = 1.0 - math.exp(-float(item["_age_years"]) / float(maturity))
        moisture, nutrient, moisture_fit, nutrient_fit, drought_stress = _ecological_climate(
            item, seasonal_climate_variability
        )
        fire_event = bool(item.get("_fire_event", False))
        fire_tolerance = _ASSET_FIRE_TOLERANCE.get(item["asset_key"], 0.25)
        if fire_event and _random01(item["_cell_x"], item["_cell_z"], item["_seed"], 2802) > fire_tolerance:
            rejected += 1
            continue
        shade = 0.0
        x, _, z = item["position"]
        bx, bz = math.floor(x / _ECOLOGY_BUCKET_STUDS), math.floor(z / _ECOLOGY_BUCKET_STUDS)
        for dz in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for tree in shade_buckets.get((bx + dx, bz + dz), ()):
                    tx, _, tz = tree["position"]
                    distance = math.hypot(x - tx, z - tz)
                    if distance < _ECOLOGY_SHADE_RADIUS_STUDS:
                        canopy_cover = float(tree["ecology"].get(
                            "canopy_cover", tree["ecology"]["biomass"]
                        ))
                        shade += canopy_cover * max(
                            0.0, 1.0 - distance / _ECOLOGY_SHADE_RADIUS_STUDS
                        ) * 0.72
        shade = min(1.0, shade)
        tolerance = ASSET_CATALOG[item["asset_key"]].get("shade_tolerance", 0.25)
        shade_factor = max(0.0, 1.0 - shade * (1.0 - float(tolerance)))
        if shade_factor < 0.16:
            rejected += 1
            continue
        fire_damage = 0.58 if fire_event else 1.0
        health = max(0.08, min(1.0, item["_quality"] * nutrient_fit * moisture_fit *
                                (0.72 + 0.28 * shade_factor) * (1.0 - 0.42 * drought_stress) *
                                fire_damage))
        growth *= shade_factor * nutrient_fit * moisture_fit * (1.0 - 0.28 * drought_stress)
        item["ecology"] = {"age_years": item["_age_years"], "growth": round(growth, 5),
                           "health": round(health, 5), "biomass": round(growth * health, 5),
                           "shade": round(shade, 5), "soil_nutrient": round(nutrient, 5),
                           "water_availability": round(moisture, 5),
                           "drought_stress": round(drought_stress, 5),
                           "fire_event": bool(fire_event),
                           "seedling": bool(item.get("_seedling", False)),
                           "seedling_generation": int(item.get("_seedling_generation", 0))}
        item["scale"] = round(item["_base_scale"] * (0.62 + 0.38 * growth), 5)
        output.append(item)
    for item in candidates:
        item.pop("_fire_event", None)
        item.pop("_fire_spread", None)
    return output, rejected, fire_stats


def build_environment_manifest(
    height_grid, slope_grid, biome_grid, width_studs, depth_studs,
    origin_x, origin_z, vertical_range_studs, sea_level_y=0.0, seed=42,
    sample_width_studs=None, sample_depth_studs=None,
    tree_density=None, rock_density=None, vegetation_density=None,
    debris_density=None, riverbank_density=None, ice_density=None,
    tree_spacing_studs=None, rock_spacing_studs=None, vegetation_spacing_studs=None,
    debris_spacing_studs=None, riverbank_spacing_studs=None, ice_spacing_studs=None,
    minimum_scale=0.78, maximum_scale=1.28, max_instances_per_tile=12000,
    water_below=0.015, collision_enabled=True, collision_margin_studs=1.0,
    defer_collision_to_studio=False,
    ecology_enabled=True, runtime_ecology_enabled=False, ecology_years=30, lod_enabled=True,
    interaction_buffer_studs=ENVIRONMENT_INTERACTION_BUFFER_STUDS,
    soil_fertility=0.68, seasonal_climate_variability=0.35,
    fire_return_interval_years=60, seed_dispersal_enabled=True,
    seed_dispersal_probability=0.32, seed_dispersal_distance_studs=48.0,
    seed_dispersal_generations=3, max_seedlings_per_tile=5000,
    lod_medium_distance_studs=320.0,
    lod_low_distance_studs=900.0,
    lod_hysteresis_studs=40.0,
    allowed_asset_keys=None,
    moisture_grid=None, water_proximity_grid=None,
    snow_cover_grid=None, glacier_ice_grid=None,
    vegetation_coverage_grid=None, geology_id_grid=None,
):
    """Build a tile manifest after resolving interactions in a world-space halo.

    Candidates outside the core tile participate in collision and canopy
    calculations. Only after those local interactions are resolved are results
    clipped to the tile's half-open bounds.
    """
    width, depth = _finite(width_studs, "Tile width"), _finite(depth_studs, "Tile depth")
    origin_x, origin_z = _finite(origin_x, "Tile origin X"), _finite(origin_z, "Tile origin Z")
    vertical_range = _finite(vertical_range_studs, "Vertical range")
    sea_level_y = _finite(sea_level_y, "Sea level")
    buffer_studs = _finite(interaction_buffer_studs, "Environment interaction buffer")
    collision_margin = _finite(collision_margin_studs, "Collision margin")
    if width <= 0 or depth <= 0 or vertical_range <= 0:
        raise ValueError("Tile dimensions and vertical range must be positive")
    if not 0 <= buffer_studs <= ENVIRONMENT_INTERACTION_BUFFER_STUDS:
        raise ValueError("Environment interaction buffer must be from 0 to 64 studs")
    if not 0 <= collision_margin <= 8:
        raise ValueError("Collision margin must be from 0 to 8 studs")
    if runtime_ecology_enabled and not ecology_enabled:
        raise ValueError("Runtime ecology requires the environmental ecology system to be enabled")
    sample_width = _finite(sample_width_studs if sample_width_studs is not None else width, "Sample width")
    sample_depth = _finite(sample_depth_studs if sample_depth_studs is not None else depth, "Sample depth")
    required_margin = buffer_studs + 4.0
    if sample_width < width + required_margin * 2 or sample_depth < depth + required_margin * 2:
        raise ValueError("Environmental sample fields must include the tile plus the interaction halo")
    rows = len(height_grid)
    columns = len(height_grid[0]) if rows else 0
    if rows < 2 or columns < 2:
        raise ValueError("Environmental source grids must be at least 2x2")
    for label, grid in (("slope", slope_grid), ("biome", biome_grid)):
        if len(grid) != rows or any(len(row) != columns for row in grid):
            raise ValueError("Environmental %s grid must match the height grid" % label)
    optional_fields = {
        "moisture": moisture_grid, "water proximity": water_proximity_grid,
        "snow cover": snow_cover_grid, "glacier ice": glacier_ice_grid,
        "vegetation coverage": vegetation_coverage_grid, "geology ID": geology_id_grid,
    }
    for label, field in optional_fields.items():
        if field is not None and (
            len(field) != rows or any(len(row) != columns for row in field)
        ):
            raise ValueError("Environmental %s grid must match the height grid" % label)
    minimum_scale, maximum_scale = _finite(minimum_scale, "Minimum scale"), _finite(maximum_scale, "Maximum scale")
    if minimum_scale < 0.25 or maximum_scale > 2.5 or maximum_scale < minimum_scale:
        raise ValueError("Environmental scale range must be ordered within 0.25-2.5")
    max_instances_per_tile = int(max_instances_per_tile)
    if not 1 <= max_instances_per_tile <= MAX_ENVIRONMENT_INSTANCES_PER_TILE:
        raise ValueError(
            "Maximum instances per tile must be from 1 to %d"
            % MAX_ENVIRONMENT_INSTANCES_PER_TILE
        )
    ecology_years = int(ecology_years)
    if not 0 <= ecology_years <= 300:
        raise ValueError("Ecological simulation years must be from 0 to 300")
    soil_fertility = _finite(soil_fertility, "Soil fertility")
    seasonal_climate_variability = _finite(seasonal_climate_variability, "Seasonal climate variability")
    fire_return_interval_years = _finite(fire_return_interval_years, "Fire return interval")
    seed_dispersal_probability = _finite(seed_dispersal_probability, "Seed dispersal probability")
    seed_dispersal_distance_studs = _finite(seed_dispersal_distance_studs, "Seed dispersal distance")
    lod_medium_distance_studs = _finite(lod_medium_distance_studs, "Environment medium LOD distance")
    lod_low_distance_studs = _finite(lod_low_distance_studs, "Environment low LOD distance")
    lod_hysteresis_studs = _finite(lod_hysteresis_studs, "Environment LOD hysteresis")
    if (lod_medium_distance_studs < 50.0 or
            lod_low_distance_studs <= lod_medium_distance_studs + lod_hysteresis_studs * 2.0 or
            lod_low_distance_studs > 10000.0 or
            lod_hysteresis_studs < 5.0 or lod_hysteresis_studs > 500.0):
        raise ValueError("Environment LOD distances must be ordered and hysteresis must be 5-500 studs")
    max_seedlings_per_tile = int(max_seedlings_per_tile)
    if not 0.0 <= soil_fertility <= 1.0:
        raise ValueError("Soil fertility must be between 0 and 1")
    if not 0.0 <= seasonal_climate_variability <= 1.0:
        raise ValueError("Seasonal climate variability must be between 0 and 1")
    if not 0.0 <= fire_return_interval_years <= 1000.0:
        raise ValueError("Fire return interval must be from 0 to 1000 years (0 disables fire)")
    if not 0.0 <= seed_dispersal_probability <= 1.0:
        raise ValueError("Seed dispersal probability must be between 0 and 1")
    if not 8.0 <= seed_dispersal_distance_studs <= 64.0:
        raise ValueError("Seed dispersal distance must be from 8 to 64 studs")
    seed_dispersal_generations = int(seed_dispersal_generations)
    if not 1 <= seed_dispersal_generations <= 4:
        raise ValueError("Seed dispersal generations must be from 1 to 4")
    if not 0 <= max_seedlings_per_tile <= 10000:
        raise ValueError("Maximum new seedling candidates must be from 0 to 10,000")
    water_below, seed = _finite(water_below, "Water threshold"), int(seed)

    supplied = {
        "tree": (tree_density, tree_spacing_studs),
        "rock": (rock_density, rock_spacing_studs),
        "vegetation": (vegetation_density, vegetation_spacing_studs),
        "debris": (debris_density, debris_spacing_studs),
        "riverbank": (riverbank_density, riverbank_spacing_studs),
        "ice": (ice_density, ice_spacing_studs),
    }
    settings = {}
    for category, defaults in _CATEGORY_DEFAULTS.items():
        density_value = defaults["density"] if supplied[category][0] is None else supplied[category][0]
        spacing_value = defaults["spacing"] if supplied[category][1] is None else supplied[category][1]
        density_value = _finite(density_value, category.title() + " density")
        spacing_value = _finite(spacing_value, category.title() + " spacing")
        if not 0.0 <= density_value <= 1.0 or spacing_value < 8.0:
            raise ValueError("%s density must be 0-1 and spacing at least 8 studs" % category.title())
        settings[category] = {"density": density_value, "spacing_studs": spacing_value,
                              "salt": defaults["salt"]}

    min_x, max_x = origin_x - width * 0.5, origin_x + width * 0.5
    min_z, max_z = origin_z - depth * 0.5, origin_z + depth * 0.5
    work_min_x, work_max_x = min_x - buffer_studs, max_x + buffer_studs
    work_min_z, work_max_z = min_z - buffer_studs, max_z + buffer_studs
    emitted = []
    asset_tables = {
        "tree": _TREE_ASSETS, "rock": _ROCK_ASSETS,
        "vegetation": _VEGETATION_ASSETS, "debris": _DEBRIS_ASSETS,
        "riverbank": _RIVERBANK_ASSETS, "ice": _ICE_ASSETS,
    }
    if allowed_asset_keys is None:
        selected_asset_keys = set(ASSET_CATALOG)
    else:
        if (not isinstance(allowed_asset_keys, (list, tuple, set))
                or not allowed_asset_keys
                or any(not isinstance(key, str) or key not in ASSET_CATALOG for key in allowed_asset_keys)
                or len(set(allowed_asset_keys)) != len(allowed_asset_keys)):
            raise ValueError("Environmental asset collection must contain unique supported asset keys")
        selected_asset_keys = set(allowed_asset_keys)
    asset_tables = {
        category: {
            biome_id: tuple((key, weight) for key, weight in options if key in selected_asset_keys)
            for biome_id, options in table.items()
        }
        for category, table in asset_tables.items()
    }

    for category in ("tree", "rock", "vegetation", "debris", "riverbank", "ice"):
        category_settings = settings[category]
        density, spacing, salt = (
            category_settings["density"], category_settings["spacing_studs"],
            category_settings["salt"],
        )
        if density <= 0:
            continue
        start_x, end_x = math.floor(work_min_x / spacing), math.floor(math.nextafter(work_max_x, -math.inf) / spacing)
        start_z, end_z = math.floor(work_min_z / spacing), math.floor(math.nextafter(work_max_z, -math.inf) / spacing)
        for cell_z in range(start_z, end_z + 1):
            for cell_x in range(start_x, end_x + 1):
                jitter_x = (_random01(cell_x, cell_z, seed, salt + 1) - 0.5) * spacing * 0.64
                jitter_z = (_random01(cell_x, cell_z, seed, salt + 2) - 0.5) * spacing * 0.64
                world_x, world_z = (cell_x + 0.5) * spacing + jitter_x, (cell_z + 0.5) * spacing + jitter_z
                if not (work_min_x <= world_x < work_max_x and work_min_z <= world_z < work_max_z):
                    continue
                biome_id = _nearest_grid(biome_grid, world_x, world_z, origin_x, origin_z, sample_width, sample_depth)
                biome_weights = _biome_transition_weights(
                    biome_grid, world_x, world_z, origin_x, origin_z,
                    sample_width, sample_depth,
                )
                options = _blend_asset_options(asset_tables[category], biome_weights)
                geology_id = (
                    _nearest_grid(geology_id_grid, world_x, world_z, origin_x, origin_z,
                                  sample_width, sample_depth)
                    if geology_id_grid is not None else 0
                )
                if category == "rock" and geology_id_grid is not None:
                    options = _blend_geology_asset_options(
                        options, geology_id, selected_asset_keys,
                    )
                if not options:
                    continue
                moisture = (
                    max(0.0, min(1.0, _sample_grid(
                        moisture_grid, world_x, world_z, origin_x, origin_z,
                        sample_width, sample_depth,
                    ))) if moisture_grid is not None else _BIOME_MOISTURE.get(biome_id, 0.5)
                )
                water_influence = (
                    max(0.0, min(1.0, _sample_grid(
                        water_proximity_grid, world_x, world_z, origin_x, origin_z,
                        sample_width, sample_depth,
                    ))) if water_proximity_grid is not None else max(0.0, min(1.0,
                        0.64 * math.exp(-max(0.0, _sample_grid(
                            height_grid, world_x, world_z, origin_x, origin_z,
                            sample_width, sample_depth,
                        ) - water_below) * vertical_range / 160.0) + 0.36 * moisture
                    ))
                )
                snow_cover = (
                    max(0.0, min(1.0, _sample_grid(
                        snow_cover_grid, world_x, world_z, origin_x, origin_z,
                        sample_width, sample_depth,
                    ))) if snow_cover_grid is not None else 0.0
                )
                glacier_ice = (
                    max(0.0, min(1.0, _sample_grid(
                        glacier_ice_grid, world_x, world_z, origin_x, origin_z,
                        sample_width, sample_depth,
                    ))) if glacier_ice_grid is not None else 0.0
                )
                vegetation_coverage = (
                    max(0.0, min(1.0, _sample_grid(
                        vegetation_coverage_grid, world_x, world_z, origin_x, origin_z,
                        sample_width, sample_depth,
                    ))) if vegetation_coverage_grid is not None else
                    {1: 0.72, 2: 0.88, 3: 0.68, 4: 0.10, 5: 0.94,
                     6: 0.24, 7: 0.18, 8: 0.08, 9: 0.34}.get(biome_id, 0.45)
                )
                height_value = _sample_grid(height_grid, world_x, world_z, origin_x, origin_z, sample_width, sample_depth)
                if height_value <= water_below:
                    continue
                normal = _normal_at(height_grid, world_x, world_z, origin_x, origin_z,
                                    sample_width, sample_depth, vertical_range)
                slope = _sample_grid(
                    slope_grid, world_x, world_z, origin_x, origin_z,
                    sample_width, sample_depth,
                )
                slope = max(0.0, min(1.0, float(slope)))
                suitability = _suitability(
                    category, biome_id, slope, water_influence,
                    snow_cover, glacier_ice,
                )
                if suitability <= 0:
                    continue
                if category == "debris":
                    suitability *= 0.25 + 0.75 * vegetation_coverage
                elif category == "tree":
                    suitability *= 0.68 + 0.32 * vegetation_coverage
                cluster = _cluster_noise(world_x, world_z, seed, salt + 13)
                probability = min(1.0, density * suitability * (0.35 + cluster * 1.3))
                if _random01(cell_x, cell_z, seed, salt + 3) >= probability:
                    continue
                asset_key = _weighted_asset(options, _random01(cell_x, cell_z, seed, salt + 4))
                if asset_key not in ASSET_CATALOG:
                    continue
                scale = minimum_scale + (maximum_scale - minimum_scale) * _random01(cell_x, cell_z, seed, salt + 5)
                age = int(math.floor(_random01(cell_x, cell_z, seed, salt + 8) * (ecology_years + 1))) if ecology_enabled else 0
                quality = max(0.05, min(1.0, suitability * (0.82 + cluster * 0.18)))
                radius = ASSET_CATALOG[asset_key]["collision_radius_studs"] * scale
                footprint_width = ASSET_CATALOG[asset_key].get(
                    "collision_half_width_studs", ASSET_CATALOG[asset_key]["collision_radius_studs"]
                ) * scale
                footprint_depth = ASSET_CATALOG[asset_key].get(
                    "collision_half_depth_studs", ASSET_CATALOG[asset_key]["collision_radius_studs"]
                ) * scale
                emitted.append({
                    "_priority": _hash32(cell_x, cell_z, seed, salt + 7),
                    "_cell_x": cell_x, "_cell_z": cell_z, "_seed": seed,
                    "_base_scale": scale, "_age_years": age, "_quality": quality,
                    "_soil_nutrient": max(0.0, min(1.0, soil_fertility * (
                        0.72 + 0.28 * _random01(cell_x, cell_z, seed, salt + 21)
                    ))),
                    "_water_availability": max(0.0, min(1.0,
                        moisture
                        + (_cluster_noise(world_x, world_z, seed, salt + 22) - 0.5) * 0.16
                    )),
                    "_fire_risk": _BIOME_FIRE_RISK.get(biome_id, 0.3),
                    "_seedling": False,
                    "id": "%s:%d:%d" % (category, cell_x, cell_z),
                    "category": category, "asset_key": asset_key,
                    "position": [round(world_x, 4), round(sea_level_y + height_value * vertical_range, 4), round(world_z, 4)],
                    "normal": [round(value, 7) for value in normal],
                    "yaw_radians": round(_random01(cell_x, cell_z, seed, salt + 6) * math.tau, 7),
                    "scale": round(scale, 5), "collision_radius_studs": round(radius, 4),
                    "collision_footprint_half_extents_studs": [
                        round(footprint_width, 4), round(footprint_depth, 4)
                    ],
                    "biome_id": biome_id, "biome": BIOME_NAMES.get(biome_id, "UNKNOWN"),
                    "surface_slope": round(slope, 6),
                    "environmental_context": {
                        "moisture": round(moisture, 5),
                        "water_proximity": round(water_influence, 5),
                        "snow_cover": round(snow_cover, 5),
                        "glacier_ice": round(glacier_ice, 5),
                        "vegetation_coverage": round(vegetation_coverage, 5),
                        "geology_id": int(geology_id),
                        "biome_transition": round(1.0 - max(biome_weights.values()), 5),
                        "biome_blend": [
                            {"biome_id": int(key), "weight": round(value, 5)}
                            for key, value in sorted(biome_weights.items())
                        ],
                    },
                    "ecology": {"age_years": age, "growth": 1.0, "health": round(quality, 5),
                                "biomass": 0.0, "shade": 0.0, "canopy_cover": 0.0},
                })

    seedling_candidates = []
    seedling_generation_counts = []
    if ecology_enabled and seed_dispersal_enabled and max_seedlings_per_tile > 0:
        surviving_source_ids = _ecological_survivor_ids(
            emitted, collision_enabled, collision_margin, ecology_years,
            seasonal_climate_variability, fire_return_interval_years,
            defer_collision_to_studio,
        )
        seedling_parents = [
            item for item in emitted
            if item["category"] == "tree" and item["id"] in surviving_source_ids
        ]
        occupied_seed_cells = set()
        for generation_index in range(1, seed_dispersal_generations + 1):
            remaining_budget = max_seedlings_per_tile - len(seedling_candidates)
            if remaining_budget <= 0 or not seedling_parents:
                break
            generation_candidates = _generate_seed_dispersal_candidates(
                seedling_parents,
                height_grid, slope_grid, biome_grid, origin_x, origin_z,
                sample_width, sample_depth, vertical_range, sea_level_y, seed,
                water_below, minimum_scale, maximum_scale, ecology_years,
                soil_fertility, seasonal_climate_variability,
                seed_dispersal_distance_studs, seed_dispersal_probability,
                remaining_budget, (work_min_x, work_max_x, work_min_z, work_max_z),
                generation_index, seed_dispersal_generations, occupied_seed_cells,
            )
            if not generation_candidates:
                break
            seedling_generation_counts.append(len(generation_candidates))
            seedling_candidates.extend(generation_candidates)

            # A descendant only reproduces after its current cohort survives
            # collision exclusion and the same ecological viability pass used
            # for the final manifest. This prevents dead/fire-killed seedlings
            # from producing later generations.
            generation_ids = {item["id"] for item in generation_candidates}
            surviving_ids = _ecological_survivor_ids(
                emitted + seedling_candidates, collision_enabled, collision_margin,
                ecology_years, seasonal_climate_variability, fire_return_interval_years,
                defer_collision_to_studio,
            )
            surviving_generation_ids = {
                identifier for identifier in generation_ids
                if identifier in surviving_ids
            }
            seedling_parents = [
                item for item in generation_candidates
                if item["id"] in surviving_generation_ids
            ]
        emitted.extend(seedling_candidates)
    candidate_count = len(emitted)
    if collision_enabled and not defer_collision_to_studio:
        collision_survivors, collision_rejected = _collision_filter(emitted, collision_margin)
    else:
        collision_survivors, collision_rejected = emitted, 0
    eco_survivors, ecology_rejected, fire_stats = _ecological_snapshot(
        collision_survivors, bool(ecology_enabled), ecology_years,
        seasonal_climate_variability=seasonal_climate_variability,
        fire_return_interval_years=fire_return_interval_years,
    )
    tile_candidates = []
    for candidate in eco_survivors:
        x, _, z = candidate["position"]
        if min_x <= x < max_x and min_z <= z < max_z:
            item = dict(candidate)
            # Collision uses conservative pre-growth sizes; publish the final
            # post-ecology scale used by the Studio importer.
            asset = ASSET_CATALOG[item["asset_key"]]
            final_scale = float(item["scale"])
            item["collision_radius_studs"] = round(
                float(asset["collision_radius_studs"]) * final_scale, 4
            )
            item["collision_footprint_half_extents_studs"] = [
                round(float(asset.get("collision_half_width_studs", asset["collision_radius_studs"])) * final_scale, 4),
                round(float(asset.get("collision_half_depth_studs", asset["collision_radius_studs"])) * final_scale, 4),
            ]
            for key in (
                "_cell_x", "_cell_z", "_seed", "_base_scale", "_age_years",
                "_quality", "_soil_nutrient", "_water_availability", "_fire_risk", "_seedling",
                "_root_seed_x", "_root_seed_z", "_seedling_generation",
                "_fire_event", "_fire_spread",
            ):
                item.pop(key, None)
            tile_candidates.append(item)

    before_budget = len(tile_candidates)
    if before_budget > max_instances_per_tile:
        tile_candidates.sort(key=lambda item: (int(item.get("_priority", 0)), item["id"]))
        tile_candidates = tile_candidates[:max_instances_per_tile]
    for item in tile_candidates:
        item.pop("_priority", None)
    tile_candidates.sort(key=lambda item: item["id"])
    counts = {category: 0 for category in settings}
    for item in tile_candidates:
        counts[item["category"]] += 1
    return {
        "format": "RBLX Terrain Studio environmental instance manifest",
        "format_version": 2,
        "coordinate_system": "Roblox world studs: X east, Y up, Z north",
        "asset_library": {
            "folder": "ServerStorage/RBLXTerrainAssets",
            "template_types": ["Model", "BasePart"],
            "asset_keys": sorted({item["asset_key"] for item in tile_candidates}),
        },
        "generation": {
            "seed": seed, "world_anchored_lattice": True, "cluster_scale_studs": 420.0,
            "ecosystem_model": "biome-transition species blending, riparian/wetland suitability, age-cohort ecology, deadwood decay, forest canopy and snow/glacier-driven ice features",
            "environmental_fields": {
                "water_proximity": "surface water influence field; riverbank placement is weighted by proximity and moisture",
                "snow_cover": "snow cover classifier field",
                "glacier_ice": "glacier ice classifier field",
                "vegetation_coverage": "continuous surface vegetation coverage field",
                "geology_id": "surface geology class when available",
            },
            "minimum_scale": minimum_scale, "maximum_scale": maximum_scale,
            "max_instances_per_tile": max_instances_per_tile,
            "candidate_count_before_interactions": candidate_count,
            "collision": {
                "enabled": bool(collision_enabled),
                "mode": "studio_3d_oriented_part_bounds" if defer_collision_to_studio and collision_enabled else "offline_2d_footprints",
                "margin_studs": collision_margin,
                "deferred_to_studio": bool(defer_collision_to_studio and collision_enabled),
                "rejected_candidates": collision_rejected,
            },
            "ecology": {
                "enabled": bool(ecology_enabled),
                "runtime_enabled": bool(runtime_ecology_enabled and ecology_enabled),
                "runtime_model": (
                    "server-authoritative growth, drought stress, fire propagation and bounded seed dispersal"
                    if runtime_ecology_enabled and ecology_enabled else "offline snapshot only"
                ),
                "runtime_climate_attributes": {
                    "dryness": "Workspace.RBLXTerrainClimateDryness (0-1)",
                    "fire_pressure": "Workspace.RBLXTerrainFirePressure (0-1)",
                },
                "simulation_years": ecology_years if ecology_enabled else 0,
                "model": "seeded age cohorts, nutrient/moisture stress, seasonal drought, seeded ignition with up to four spatial fire-spread waves, competition, canopy shade and local seed dispersal",
                "soil_fertility": soil_fertility,
                "seasonal_climate_variability": seasonal_climate_variability,
                "fire_return_interval_years": fire_return_interval_years,
                "fire_ignitions": fire_stats["ignitions"],
                "fire_spread_events": fire_stats["spread"],
                "fire_spread_radius_studs": _FIRE_SPREAD_RADIUS_STUDS,
                "fire_spread_waves": _FIRE_SPREAD_WAVES,
                "seed_dispersal_enabled": bool(seed_dispersal_enabled),
                "seed_dispersal_probability": seed_dispersal_probability,
                "seed_dispersal_distance_studs": seed_dispersal_distance_studs,
                "seed_dispersal_generations_requested": seed_dispersal_generations,
                "max_seedlings_per_tile": max_seedlings_per_tile,
                "seed_dispersal_generations_generated": sum(
                    1 for count in seedling_generation_counts if count > 0
                ),
                "seedling_candidates_by_generation": seedling_generation_counts,
                "seedling_candidates_generated": len(seedling_candidates),
                "seedling_candidates_surviving": sum(
                    1 for item in eco_survivors if item.get("_seedling", False)
                ),
                "rejected_candidates": ecology_rejected,
            },
            "lod": {
                "enabled": bool(lod_enabled),
                "model_level_of_detail": "SLIM",
                "requires_instance_streaming": True,
                "meshpart_render_fidelity": "Automatic",
                "custom_template_lod_convention": [
                    "RBLXTerrainLOD0", "RBLXTerrainLOD1", "RBLXTerrainLOD2"
                ],
                "custom_medium_distance_studs": lod_medium_distance_studs,
                "custom_low_distance_studs": lod_low_distance_studs,
                "custom_hysteresis_studs": lod_hysteresis_studs,
                "custom_fallback": "Roblox SLIM/Automatic when a template has no complete custom LOD chain",
            },
            "max_interaction_buffer_studs": buffer_studs,
            "candidate_count_before_budget": before_budget, "counts": counts,
            "ecosystem_groups": {
                "forest": ["tree", "vegetation"],
                "riparian": ["riverbank"],
                "natural_debris": ["debris"],
                "geology": ["rock"],
                "cryosphere": ["ice"],
            },
            "categories": settings,
            "asset_keys": sorted(selected_asset_keys),
        },
        "tile": {"origin_x_studs": origin_x, "origin_z_studs": origin_z,
                 "width_studs": width, "depth_studs": depth},
        "instances": tile_candidates,
    }


def asset_catalog_manifest():
    """Return documented asset keys and Roblox rendering/collision guidance."""
    return {
        "format": "RBLX Terrain Studio environmental asset catalog",
        "format_version": 2,
        "asset_folder": "ServerStorage/RBLXTerrainAssets",
        "automatic_generation": {
            "supported": True,
            "mode": "replaceable parametric reference Models generated by the Studio companion",
            "custom_meshes_and_textures": "developer supplied",
        },
        "rendering": {"model_level_of_detail": "SLIM", "requires_instance_streaming": True,
                      "meshpart_render_fidelity": "Automatic"},
        "assets": [{"asset_key": key, **ASSET_CATALOG[key]} for key in sorted(ASSET_CATALOG)],
    }
