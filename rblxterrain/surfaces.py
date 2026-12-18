# SPDX-License-Identifier: MIT
"""Continuous terrain surface composition for Blender meshes and Roblox exports.

The solver stores two palette material IDs plus one blend weight per sample.
Mesh surfaces use the continuous color/PBR blend. Native Terrain exports use
a world-anchored dither between exact palette keys, never arbitrary RGB values.
"""
import math

from .noise import fbm

_GEOLOGY_IDS = {"SEDIMENTARY": 0, "IGNEOUS": 1, "METAMORPHIC": 2}
_SEASON_FACTORS = {
    "SPRING": (0.92, 0.90),
    "SUMMER": (0.72, 1.00),
    "AUTUMN": (0.82, 0.78),
    "WINTER": (1.28, 0.48),
}


def _clamp(value, lower=0.0, upper=1.0):
    return max(lower, min(upper, float(value)))


def _validate_grid(value, shape, label):
    if value is None:
        return
    rows, columns = shape
    if len(value) != rows or any(len(row) != columns for row in value):
        raise ValueError("%s grid must match the terrain dimensions" % label)
    try:
        import numpy as np
        if not np.isfinite(np.asarray(value, dtype=np.float64)).all():
            raise ValueError("%s grid contains non-finite values" % label)
    except ImportError:
        for row in value:
            if any(not math.isfinite(float(item)) for item in row):
                raise ValueError("%s grid contains non-finite values" % label)


def _np_hash(ix, iz, seed, np):
    value = (
        ix.astype(np.int64) * 374761393
        + iz.astype(np.int64) * 668265263
        + int(seed) * 1442695041
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    value ^= value >> 16
    return value.astype(np.float64) / 2147483647.5 - 1.0


def _np_noise(x, z, seed, np):
    x0, z0 = np.floor(x).astype(np.int64), np.floor(z).astype(np.int64)
    tx, tz = x - x0, z - z0
    tx = tx * tx * tx * (tx * (tx * 6.0 - 15.0) + 10.0)
    tz = tz * tz * tz * (tz * (tz * 6.0 - 15.0) + 10.0)
    a = _np_hash(x0, z0, seed, np)
    b = _np_hash(x0 + 1, z0, seed, np)
    c = _np_hash(x0, z0 + 1, seed, np)
    d = _np_hash(x0 + 1, z0 + 1, seed, np)
    top = a + (b - a) * tx
    bottom = c + (d - c) * tx
    return top + (bottom - top) * tz


def _np_fbm(x, z, seed, np, octaves=3):
    total = np.zeros_like(x, dtype=np.float64)
    amplitude, frequency, normalization = 1.0, 1.0, 0.0
    for octave in range(octaves):
        total += _np_noise(
            x * frequency, z * frequency, seed + octave * 1013, np
        ) * amplitude
        normalization += amplitude
        amplitude *= 0.5
        frequency *= 2.0
    return total / max(normalization, 1e-12)


def _fallback_material_id(names):
    for candidate in ("Ground", "Grass", "Rock", "Basalt", "Sand"):
        if candidate in names:
            return names.index(candidate)
    for index, name in enumerate(names):
        if name not in ("Air", "Water"):
            return index
    raise ValueError("Surface palette needs at least one solid terrain material")


def _material_scores_numpy(
    heights, slopes, curvature, northness, temperatures, moistures, snow_cover,
    glacier_ice, biome_ids, water_proximity, water_level, height_range,
    topsoil_depth, season, geology_profile, noise, noise_secondary,
    variation_strength,
):
    np = __import__("numpy")
    slope = np.clip(np.maximum(slopes, 0.0) / 70.0, 0.0, 1.0)
    convexity = np.clip(-curvature, 0.0, 1.0)
    concavity = np.clip(curvature, 0.0, 1.0)
    # Compass aspect is clockwise from north. North-facing terrain is cooler
    # and retains moisture; south-facing terrain receives more solar exposure.
    exposure_moisture = np.clip(
        moistures + np.maximum(northness, 0.0) * 0.08
        - np.maximum(-northness, 0.0) * 0.04,
        0.0, 1.0,
    )
    biome = biome_ids.astype(np.int16, copy=False)
    grassland, forest = biome == 1, (biome == 2) | (biome == 5)
    wetland, desert = biome == 3, biome == 4
    alpine, tundra, volcanic, coastal = biome == 6, biome == 7, biome == 8, biome == 9
    wetness = np.clip(
        exposure_moisture * 0.62 + concavity * 0.12
        + np.clip(1.0 - slope, 0.0, 1.0) * 0.18,
        0.0, 1.0,
    )

    vegetation_base = np.full(heights.shape, 0.58, dtype=np.float32)
    vegetation_base[grassland] = 0.72
    vegetation_base[forest] = 0.96
    vegetation_base[wetland] = 0.68
    vegetation_base[desert] = 0.10
    vegetation_base[alpine] = 0.20
    vegetation_base[tundra] = 0.25
    vegetation_base[volcanic] = 0.06
    vegetation_base[coastal] = 0.30
    snow_factor, leaf_factor = _SEASON_FACTORS[season]
    vegetation = np.clip(
        vegetation_base * (0.42 + 0.58 * exposure_moisture)
        * (1.0 - 0.58 * slope)
        * (1.0 - np.clip(snow_cover * snow_factor, 0.0, 1.0))
        * leaf_factor,
        0.0, 1.0,
    )
    erosion = np.clip(
        slope * 0.42 + convexity * 0.24
        + (1.0 - exposure_moisture) * 0.12
        + (1.0 - vegetation) * 0.22,
        0.0, 1.0,
    )
    soil_capacity = np.clip(
        0.35 + exposure_moisture * 0.27 + concavity * 0.19
        + vegetation * 0.24 - slope * 0.36 - erosion * 0.30,
        0.05, 1.0,
    )
    soil_depth = soil_capacity * topsoil_depth
    cold_snow = np.clip((0.34 - temperatures) / 0.28, 0.0, 1.0)
    snow = np.clip(
        np.maximum(snow_cover * snow_factor, cold_snow * 0.56)
        * (0.82 + 0.18 * exposure_moisture)
        * np.clip(1.0 + northness * 0.14, 0.78, 1.18),
        0.0, 1.0,
    )
    glacier = np.clip(glacier_ice * (0.85 + 0.15 * snow), 0.0, 1.0)

    if geology_profile == "AUTO":
        igneous = np.clip(
            volcanic.astype(np.float32) * 0.95
            + slope * 0.18 + alpine.astype(np.float32) * 0.10,
            0.0, 1.0,
        )
        metamorphic = np.clip(
            alpine.astype(np.float32) * 0.58
            + slope * 0.30 + convexity * 0.12,
            0.0, 1.0,
        ) * (1.0 - igneous * 0.72)
        sedimentary = np.clip(
            1.0 - np.maximum(igneous, metamorphic) * 0.82, 0.0, 1.0
        )
    else:
        igneous = np.full(heights.shape, float(geology_profile == "IGNEOUS"), dtype=np.float32)
        metamorphic = np.full(heights.shape, float(geology_profile == "METAMORPHIC"), dtype=np.float32)
        sedimentary = np.full(heights.shape, float(geology_profile == "SEDIMENTARY"), dtype=np.float32)
    geology_stack = np.stack((sedimentary, igneous, metamorphic), axis=0)
    geology_ids = np.argmax(geology_stack, axis=0).astype(np.int16)

    dry = np.clip((0.48 - moistures) / 0.48, 0.0, 1.0)
    exposed = erosion
    flatness = 1.0 - slope
    water_mask = heights <= water_level
    snow = np.where(water_mask | volcanic | coastal, 0.0, snow)
    wet = np.clip(wetness * (0.55 + 0.45 * flatness) * (1.0 - snow), 0.0, 1.0)
    sand = np.clip(
        dry * (0.56 + 0.28 * desert.astype(np.float32))
        + water_proximity * 0.30 * (1.0 - wetness * 0.50),
        0.0, 1.0,
    )
    rock = np.clip(
        exposed * (0.74 + 0.26 * np.maximum(igneous, metamorphic))
        * (1.0 - snow * 0.45),
        0.0, 1.0,
    )
    basalt = np.clip(
        rock * igneous * (0.72 + 0.28 * volcanic.astype(np.float32)),
        0.0, 1.0,
    )
    sandstone = np.clip(exposed * sedimentary * 0.56 + sand * sedimentary * 0.24, 0.0, 1.0)
    limestone = np.clip(
        sedimentary * (0.18 + concavity * 0.22) * (1.0 - exposed),
        0.0, 1.0,
    )
    grass = np.clip(
        vegetation * (1.0 - forest.astype(np.float32) * 0.72)
        * (1.0 - wet * 0.42),
        0.0, 1.0,
    )
    leafy = np.clip(
        vegetation * (0.78 * forest.astype(np.float32) + 0.10 * wetland.astype(np.float32)),
        0.0, 1.0,
    )
    ground = np.clip(
        (1.0 - vegetation) * (0.30 + 0.36 * soil_capacity)
        + soil_capacity * 0.16,
        0.0, 1.0,
    )
    mud = np.clip(wet * (0.56 + 0.44 * concavity) + wetland.astype(np.float32) * 0.30, 0.0, 1.0)
    rock_score = rock * (1.0 - volcanic.astype(np.float32) * 0.78)
    variation_a = noise * variation_strength
    variation_b = noise_secondary * variation_strength
    scores = (
        ("Grass", grass * (1.0 + variation_a * 0.34)),
        ("LeafyGrass", leafy * (1.0 - variation_b * 0.26)),
        ("Ground", ground * (1.0 - variation_a * 0.18)),
        ("Mud", mud * (1.0 + variation_b * 0.22)),
        ("Sand", sand * (1.0 - variation_b * 0.25)),
        ("Rock", rock_score * (1.0 + variation_a * 0.24)),
        ("Basalt", basalt * (1.0 - variation_b * 0.18)),
        ("Sandstone", sandstone * (1.0 + variation_b * 0.14)),
        ("Limestone", limestone * (1.0 - variation_a * 0.12)),
        ("Snow", snow * (1.0 + variation_a * 0.06)),
        ("Glacier", glacier * (1.0 - variation_b * 0.08)),
        ("Ice", glacier * 0.76),
        ("Water", water_mask.astype(np.float32)),
    )
    return scores, vegetation, soil_depth, erosion, geology_ids


def build_surface_material_fields(
    height_grid, slope_grid, temperature_grid, moisture_grid, biome_id_grid,
    snow_cover_grid, glacier_ice_grid, palette, *,
    seed=42, world_span=36864.0, origin_x=0.0, origin_z=0.0,
    width_studs=None, depth_studs=None, height_range_studs=900.0,
    water_level=0.015, water_proximity_studs=160.0,
    topsoil_depth_studs=8.0, slope_degrees_grid=None,
    aspect_degrees_grid=None, curvature_index_grid=None,
    water_distance_grid=None, season="SUMMER", geology_profile="AUTO",
    variation_strength=0.12, blend_strength=1.0, pixel_centers=False,
):
    """Calculate blended material IDs and surface-quality fields for each sample.

    An explicit water-distance grid is used when available. Otherwise the
    water-proximity index combines sea-level elevation, moisture and hollows.
    Every noise sample is anchored to absolute world X/Z coordinates.
    """
    rows = len(height_grid)
    columns = len(height_grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in height_grid):
        raise ValueError("Surface system requires a rectangular height grid of at least 2x2")
    for label, grid in (
        ("slope", slope_grid), ("temperature", temperature_grid),
        ("moisture", moisture_grid), ("biome ID", biome_id_grid),
        ("snow cover", snow_cover_grid), ("glacier ice", glacier_ice_grid),
        ("slope degrees", slope_degrees_grid), ("aspect", aspect_degrees_grid),
        ("curvature", curvature_index_grid), ("water distance", water_distance_grid),
    ):
        _validate_grid(grid, (rows, columns), label)

    season = str(season).upper()
    geology_profile = str(geology_profile).upper()
    if season not in _SEASON_FACTORS:
        raise ValueError("Unsupported surface season: " + season)
    if geology_profile not in _GEOLOGY_IDS and geology_profile != "AUTO":
        raise ValueError("Unsupported geology profile: " + geology_profile)
    width_studs = float(width_studs if width_studs is not None else world_span)
    depth_studs = float(depth_studs if depth_studs is not None else world_span)
    parameters = (
        float(world_span), width_studs, depth_studs, float(height_range_studs),
        float(water_level), float(water_proximity_studs), float(topsoil_depth_studs),
        float(variation_strength), float(blend_strength), float(origin_x), float(origin_z),
    )
    if not all(math.isfinite(value) for value in parameters):
        raise ValueError("Surface dimensions and controls must be finite")
    world_span, width_studs, depth_studs, height_range_studs, water_level, water_proximity_studs, topsoil_depth_studs, variation_strength, blend_strength, origin_x, origin_z = parameters
    if min(world_span, width_studs, depth_studs, height_range_studs, water_proximity_studs, topsoil_depth_studs) <= 0:
        raise ValueError("Surface dimensions, proximity radius and soil depth must be positive")
    if not 0.0 <= variation_strength <= 0.5 or not 0.0 <= blend_strength <= 1.0:
        raise ValueError("Surface variation and blend strength must be between zero and one")
    entries = palette.get("materials", [])
    names = [str(item["name"]) for item in entries]
    if not names or len(set(names)) != len(names):
        raise ValueError("Surface palette needs unique material names")
    available = set(names)
    fallback_id = _fallback_material_id(names)
    water_level = float(palette.get("rules", {}).get("water_below", water_level))

    try:
        import numpy as np
        heights = np.asarray(height_grid, dtype=np.float32)
        normalized_slope = np.asarray(slope_grid, dtype=np.float32)
        physical_slope = (
            np.asarray(slope_degrees_grid, dtype=np.float32)
            if slope_degrees_grid is not None else normalized_slope * 90.0
        )
        temperatures = np.asarray(temperature_grid, dtype=np.float32)
        moistures = np.clip(np.asarray(moisture_grid, dtype=np.float32), 0.0, 1.0)
        biome_ids = np.asarray(biome_id_grid, dtype=np.int16)
        snow = np.clip(np.asarray(snow_cover_grid, dtype=np.float32), 0.0, 1.0)
        ice = np.clip(np.asarray(glacier_ice_grid, dtype=np.float32), 0.0, 1.0)
        curvature = (
            np.asarray(curvature_index_grid, dtype=np.float32)
            if curvature_index_grid is not None else np.zeros((rows, columns), dtype=np.float32)
        )
        if aspect_degrees_grid is not None:
            aspect = np.asarray(aspect_degrees_grid, dtype=np.float32)
            northness = np.cos(np.radians(aspect))
        else:
            aspect = np.zeros((rows, columns), dtype=np.float32)
            northness = np.zeros((rows, columns), dtype=np.float32)
        for field in (heights, physical_slope, temperatures, moistures, biome_ids, snow, ice, curvature, aspect):
            if field.shape != (rows, columns):
                raise ValueError("Surface fields must have matching dimensions")
        if not all(np.isfinite(field).all() for field in (heights, physical_slope, temperatures, moistures, snow, ice, curvature)):
            raise ValueError("Surface inputs contain non-finite samples")
        x_offset = 0.5 if pixel_centers else 0.0
        z_offset = 0.5 if pixel_centers else 0.0
        x_divisor = columns if pixel_centers else columns - 1
        z_divisor = rows if pixel_centers else rows - 1
        x_world = origin_x - width_studs * 0.5 + (np.arange(columns) + x_offset) * width_studs / x_divisor
        z_world = origin_z - depth_studs * 0.5 + (np.arange(rows) + z_offset) * depth_studs / z_divisor
        xx, zz = np.meshgrid(x_world, z_world)
        scale = max(32.0, min(width_studs, depth_studs) / 90.0)
        noise = _np_fbm(xx / scale + 9.7, zz / scale - 3.1, int(seed) + 3301, np, 3)
        noise_secondary = _np_fbm(xx / (scale * 0.43) - 17.2, zz / (scale * 0.43) + 21.5, int(seed) + 6703, np, 2)
        if water_distance_grid is not None:
            water_distance = np.maximum(np.asarray(water_distance_grid, dtype=np.float32), 0.0)
            water_proximity = np.exp(-water_distance / water_proximity_studs)
        else:
            water_proximity = np.clip(
                np.exp(-np.maximum(heights - water_level, 0.0) * height_range_studs / water_proximity_studs) * 0.70
                + moistures * 0.20 + np.maximum(curvature, 0.0) * 0.10,
                0.0, 1.0,
            )
        scores, vegetation, soil_depth, erosion, geology_ids = _material_scores_numpy(
            heights, physical_slope, curvature, northness, temperatures, moistures,
            snow, ice, biome_ids, water_proximity, water_level,
            height_range_studs, topsoil_depth_studs, season, geology_profile,
            noise, noise_secondary, variation_strength,
        )
        best = np.full((rows, columns), -1.0, dtype=np.float32)
        second = np.full((rows, columns), -1.0, dtype=np.float32)
        best_ids = np.full((rows, columns), fallback_id, dtype=np.int16)
        second_ids = np.full((rows, columns), fallback_id, dtype=np.int16)
        for name, score in scores:
            if name not in available:
                continue
            score = np.asarray(score, dtype=np.float32)
            better = score > best
            between = (~better) & (score > second)
            second[better] = best[better]
            second_ids[better] = best_ids[better]
            best[better] = score[better]
            best_ids[better] = names.index(name)
            second[between] = score[between]
            second_ids[between] = names.index(name)
        total = np.maximum(best + np.maximum(second, 0.0), 1e-8)
        blend = np.clip(np.maximum(second, 0.0) / total * blend_strength, 0.0, 0.5).astype(np.float32)
        # Water is a voxel occupancy/material state, not a decorative soil
        # blend. Force submerged samples to the exact Water palette ID, even
        # when another material candidate happens to tie its score.
        water_mask = heights <= water_level
        water_id = names.index("Water") if "Water" in names else None
        if water_id is not None:
            best_ids[water_mask] = water_id
            second_ids[water_mask] = water_id
        else:
            second_ids[water_mask] = best_ids[water_mask]
        blend[water_mask] = 0.0
        export_ids = np.where((0.5 + 0.5 * noise) < blend, second_ids, best_ids).astype(np.int16)
        return {
            "surface_primary_material_ids": best_ids,
            "surface_secondary_material_ids": second_ids,
            "surface_blend": blend,
            "surface_export_material_ids": export_ids,
            "vegetation_coverage": vegetation.astype(np.float32),
            "soil_depth_studs": soil_depth.astype(np.float32),
            "erosion_exposure": erosion.astype(np.float32),
            "water_proximity": np.asarray(water_proximity, dtype=np.float32),
            "geology_id": geology_ids,
        }
    except ImportError:
        primary, secondary, blends, export_ids = [], [], [], []
        vegetation_grid, soil_grid, erosion_grid, water_grid, geology_grid = [], [], [], [], []
        x_offset = 0.5 if pixel_centers else 0.0
        z_offset = 0.5 if pixel_centers else 0.0
        for y in range(rows):
            p_row, s_row, b_row, e_row = [], [], [], []
            v_row, soil_row, erosion_row, water_row, geology_row = [], [], [], [], []
            world_z = origin_z - depth_studs * 0.5 + (y + z_offset) * depth_studs / (rows if pixel_centers else rows - 1)
            for x in range(columns):
                world_x = origin_x - width_studs * 0.5 + (x + x_offset) * width_studs / (columns if pixel_centers else columns - 1)
                height = float(height_grid[y][x])
                slope_degrees = float(slope_degrees_grid[y][x]) if slope_degrees_grid is not None else float(slope_grid[y][x]) * 90.0
                temperature = float(temperature_grid[y][x])
                moisture = _clamp(moisture_grid[y][x])
                biome = int(biome_id_grid[y][x])
                snow_cover, glacier = _clamp(snow_cover_grid[y][x]), _clamp(glacier_ice_grid[y][x])
                curvature = float(curvature_index_grid[y][x]) if curvature_index_grid is not None else 0.0
                aspect = float(aspect_degrees_grid[y][x]) if aspect_degrees_grid is not None else 0.0
                northness = (
                    math.cos(math.radians(aspect))
                    if aspect_degrees_grid is not None else 0.0
                )
                exposure_moisture = _clamp(
                    moisture + max(northness, 0.0) * 0.08
                    - max(-northness, 0.0) * 0.04
                )
                proximity = (
                    math.exp(-max(0.0, float(water_distance_grid[y][x])) / water_proximity_studs)
                    if water_distance_grid is not None else _clamp(
                        math.exp(-max(0.0, height - water_level) * height_range_studs / water_proximity_studs) * 0.70
                        + moisture * 0.20 + max(curvature, 0.0) * 0.10
                    )
                )
                slope = _clamp(slope_degrees / 70.0)
                convexity, concavity = _clamp(-curvature), _clamp(curvature)
                wetness = _clamp(exposure_moisture * 0.62 + concavity * 0.12 + (1.0 - slope) * 0.18)
                volcanic, forest = biome == 8, biome in (2, 5)
                snow_factor, leaf_factor = _SEASON_FACTORS[season]
                base_vegetation = {1: 0.72, 2: 0.96, 3: 0.68, 4: 0.10, 5: 0.96, 6: 0.20, 7: 0.25, 8: 0.06, 9: 0.30}.get(biome, 0.58)
                vegetation = _clamp(base_vegetation * (0.42 + 0.58 * exposure_moisture) * (1.0 - 0.58 * slope) * (1.0 - _clamp(snow_cover * snow_factor)) * leaf_factor)
                erosion = _clamp(slope * 0.42 + convexity * 0.24 + (1.0 - exposure_moisture) * 0.12 + (1.0 - vegetation) * 0.22)
                soil_capacity = _clamp(0.35 + exposure_moisture * 0.27 + concavity * 0.19 + vegetation * 0.24 - slope * 0.36 - erosion * 0.30, 0.05, 1.0)
                soil_depth = soil_capacity * topsoil_depth_studs
                snow = _clamp(
                    max(snow_cover * snow_factor, _clamp((0.34 - temperature) / 0.28) * 0.56)
                    * (0.82 + 0.18 * exposure_moisture)
                    * _clamp(1.0 + northness * 0.14, 0.78, 1.18)
                )
                if height <= water_level or volcanic or biome == 9:
                    snow = 0.0
                glacier = _clamp(glacier * (0.85 + 0.15 * snow))
                if geology_profile == "AUTO":
                    igneous = _clamp((0.95 if volcanic else 0.0) + slope * 0.18 + (0.10 if biome == 6 else 0.0))
                    metamorphic = _clamp(((0.58 if biome == 6 else 0.0) + slope * 0.30 + convexity * 0.12) * (1.0 - igneous * 0.72))
                    sedimentary = _clamp(1.0 - max(igneous, metamorphic) * 0.82)
                else:
                    igneous = float(geology_profile == "IGNEOUS")
                    metamorphic = float(geology_profile == "METAMORPHIC")
                    sedimentary = float(geology_profile == "SEDIMENTARY")
                geology_id = max(range(3), key=lambda i: (sedimentary, igneous, metamorphic)[i])
                dry, flatness = _clamp((0.48 - moisture) / 0.48), 1.0 - slope
                wet = _clamp(wetness * (0.55 + 0.45 * flatness) * (1.0 - snow))
                scores = {
                    "Grass": vegetation * (1.0 - (0.72 if forest else 0.0)) * (1.0 - wet * 0.42),
                    "LeafyGrass": vegetation * (0.78 if forest else 0.10 if biome == 3 else 0.0),
                    "Ground": (1.0 - vegetation) * (0.30 + 0.36 * soil_capacity) + soil_capacity * 0.16,
                    "Mud": wet * (0.56 + 0.44 * concavity) + (0.30 if biome == 3 else 0.0),
                    "Sand": _clamp(dry * (0.56 + (0.28 if biome == 4 else 0.0)) + proximity * 0.30 * (1.0 - wetness * 0.50)),
                    "Rock": erosion * (0.74 + 0.26 * max(igneous, metamorphic)) * (1.0 - snow * 0.45) * (1.0 - (0.78 if volcanic else 0.0)),
                    "Basalt": erosion * igneous * (0.72 + (0.28 if volcanic else 0.0)),
                    "Sandstone": erosion * sedimentary * 0.56 + dry * sedimentary * 0.24,
                    "Limestone": sedimentary * (0.18 + concavity * 0.22) * (1.0 - erosion),
                    "Snow": snow, "Glacier": glacier, "Ice": glacier * 0.76,
                    "Water": 1.0 if height <= water_level else 0.0,
                }
                scale = max(32.0, min(width_studs, depth_studs) / 90.0)
                noise_a = fbm(world_x / scale + 9.7, world_z / scale - 3.1, int(seed) + 3301, 3)
                noise_b = fbm(world_x / (scale * 0.43) - 17.2, world_z / (scale * 0.43) + 21.5, int(seed) + 6703, 2)
                ordered = []
                for index, (name, score) in enumerate(scores.items()):
                    if name not in available:
                        continue
                    modulation = (noise_a * 0.34 if index in (0, 5, 9) else -noise_b * 0.25 if index in (1, 4, 6, 10, 11) else noise_b * 0.20)
                    ordered.append((max(0.0, score * (1.0 + modulation * variation_strength)), names.index(name)))
                ordered.sort(key=lambda item: (item[0], -item[1]), reverse=True)
                if not ordered:
                    ordered = [(1.0, fallback_id)]
                first = ordered[0]
                second_item = ordered[1] if len(ordered) > 1 else first
                blend = _clamp(max(0.0, second_item[0]) / max(1e-8, first[0] + max(0.0, second_item[0])) * blend_strength, 0.0, 0.5)
                if height <= water_level:
                    water_id = names.index("Water") if "Water" in names else None
                    if water_id is not None:
                        first = (1.0, water_id)
                    second_item = first
                    blend = 0.0
                p_row.append(first[1])
                s_row.append(second_item[1])
                b_row.append(blend)
                e_row.append(second_item[1] if (0.5 + 0.5 * noise_a) < blend else first[1])
                v_row.append(vegetation)
                soil_row.append(soil_depth)
                erosion_row.append(erosion)
                water_row.append(proximity)
                geology_row.append(geology_id)
            primary.append(p_row)
            secondary.append(s_row)
            blends.append(b_row)
            export_ids.append(e_row)
            vegetation_grid.append(v_row)
            soil_grid.append(soil_row)
            erosion_grid.append(erosion_row)
            water_grid.append(water_row)
            geology_grid.append(geology_row)
        return {
            "surface_primary_material_ids": primary,
            "surface_secondary_material_ids": secondary,
            "surface_blend": blends,
            "surface_export_material_ids": export_ids,
            "vegetation_coverage": vegetation_grid,
            "soil_depth_studs": soil_grid,
            "erosion_exposure": erosion_grid,
            "water_proximity": water_grid,
            "geology_id": geology_grid,
        }


def paint_colors_from_surface_fields(surface_fields, palette):
    """Blend two palette colors in Blender's linear color space."""
    from .materials import palette_color_linear
    colors = [palette_color_linear(entry) for entry in palette["materials"]]
    primary = surface_fields.get("surface_primary_material_ids")
    secondary = surface_fields.get("surface_secondary_material_ids")
    blend = surface_fields.get("surface_blend")
    if primary is None or secondary is None or blend is None:
        from .biomes import paint_colors_from_material_grid
        return paint_colors_from_material_grid(surface_fields["materials"], palette)
    try:
        import numpy as np
        a, b = np.asarray(primary, dtype=np.intp), np.asarray(secondary, dtype=np.intp)
        weight = np.clip(np.asarray(blend, dtype=np.float32), 0.0, 0.5)
        table = np.asarray(colors, dtype=np.float32)
        rgb = table[a] * (1.0 - weight[:, :, None]) + table[b] * weight[:, :, None]
        return np.concatenate((rgb, np.ones((*a.shape, 1), dtype=np.float32)), axis=2)
    except ImportError:
        result = []
        for y, row in enumerate(primary):
            color_row = []
            for x, first_id in enumerate(row):
                second_id = int(secondary[y][x])
                weight = _clamp(blend[y][x], 0.0, 0.5)
                first, second = colors[int(first_id)], colors[second_id]
                color_row.append(tuple(first[c] * (1.0 - weight) + second[c] * weight for c in range(3)) + (1.0,))
            result.append(color_row)
        return result


def material_names_from_ids(material_id_grid, palette):
    """Convert compact palette-index grids to exact Roblox material names."""
    names = [str(item["name"]) for item in palette["materials"]]
    try:
        import numpy as np
        ids = np.asarray(material_id_grid)
        if ids.size and (np.min(ids) < 0 or np.max(ids) >= len(names)):
            raise ValueError("Surface material ID is outside the active palette")
        output = np.empty(ids.shape, dtype=object)
        for index, name in enumerate(names):
            output[ids == index] = name
        return output
    except ImportError:
        return [[names[int(value)] if 0 <= int(value) < len(names) else _raise_bad_id()
                 for value in row] for row in material_id_grid]


def _raise_bad_id():
    raise ValueError("Surface material ID is outside the active palette")
