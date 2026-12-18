# SPDX-License-Identifier: MIT
"""World-coordinate climate fields and deterministic multi-biome classification."""
import math

from .noise import fbm
from .geology import build_snow_ice_fields

BIOME_IDS = {
    "GRASSLAND": 1,
    "TEMPERATE_FOREST": 2,
    "WETLAND": 3,
    "DESERT": 4,
    "TROPICAL_FOREST": 5,
    "ALPINE": 6,
    "TUNDRA": 7,
    "VOLCANIC": 8,
    "COASTAL": 9,
}
BIOME_NAMES = {value: key for key, value in BIOME_IDS.items()}
_CLIMATE = {
    "TEMPERATE": (0.56, 0.52),
    "ALPINE": (0.34, 0.48),
    "ARID": (0.68, 0.20),
    "TROPICAL": (0.82, 0.76),
    "VOLCANIC": (0.50, 0.38),
}


def _clamp(value, lower=0.0, upper=1.0):
    return max(lower, min(upper, float(value)))


def _np_hash(ix, iy, seed, np):
    value = (
        ix.astype(np.int64) * 374761393
        + iy.astype(np.int64) * 668265263
        + int(seed) * 1442695041
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    value ^= value >> 16
    return value.astype(np.float64) / 2147483647.5 - 1.0


def _np_fade(value):
    return value * value * value * (value * (value * 6.0 - 15.0) + 10.0)


def _np_value_noise(x, y, seed, np):
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    tx = _np_fade(x - x0)
    ty = _np_fade(y - y0)
    a = _np_hash(x0, y0, seed, np)
    b = _np_hash(x0 + 1, y0, seed, np)
    c = _np_hash(x0, y0 + 1, seed, np)
    d = _np_hash(x0 + 1, y0 + 1, seed, np)
    top = a + (b - a) * tx
    bottom = c + (d - c) * tx
    return top + (bottom - top) * ty


def _np_fbm(x, y, seed, np, octaves=4):
    # Climate noise is commonly evaluated from an X row and a Z column.
    # Allocate for their broadcasted world grid, not the shape of X alone.
    x, y = np.broadcast_arrays(x, y)
    total = np.zeros_like(x, dtype=np.float64)
    amplitude = 1.0
    frequency = 1.0
    normalization = 0.0
    for octave in range(octaves):
        total += _np_value_noise(
            x * frequency, y * frequency, seed + octave * 1013, np
        ) * amplitude
        normalization += amplitude
        amplitude *= 0.5
        frequency *= 2.0
    return total / max(normalization, 1e-12)


def _classify_scalar(elevation, slope, temperature, moisture, climate, rules, available):
    volcanic = climate == "VOLCANIC"
    if elevation <= float(rules.get("water_below", 0.015)):
        biome = "COASTAL"
    elif volcanic:
        biome = "VOLCANIC"
    elif temperature < 0.24:
        biome = "ALPINE" if elevation >= 0.56 else "TUNDRA"
    elif temperature > 0.66 and moisture < 0.31:
        biome = "DESERT"
    elif moisture > 0.76 and elevation < 0.43 and slope < 0.48:
        biome = "WETLAND"
    elif temperature > 0.61 and moisture > 0.55:
        biome = "TROPICAL_FOREST"
    elif moisture > 0.48:
        biome = "TEMPERATE_FOREST"
    else:
        biome = "GRASSLAND"

    fallback = (
        "Ground" if "Ground" in available else
        "Grass" if "Grass" in available else
        next((name for name in sorted(available) if name not in ("Air", "Water")), None)
    )
    if fallback is None:
        raise ValueError("Palette needs at least one solid material")
    if biome == "COASTAL":
        material = "Water" if elevation <= float(rules.get("water_below", 0.015)) else "Sand"
    elif biome == "DESERT":
        material = "Sand"
    elif biome == "WETLAND":
        material = "Mud"
    elif biome in ("TEMPERATE_FOREST", "TROPICAL_FOREST"):
        material = "LeafyGrass"
    elif biome in ("ALPINE", "TUNDRA"):
        material = "Snow" if elevation >= 0.56 or temperature < 0.16 else "Ground"
    elif biome == "VOLCANIC":
        material = "Basalt"
    else:
        material = "Grass"
    if slope >= float(rules.get("rock_slope_above", 0.56)) and biome not in ("COASTAL", "VOLCANIC"):
        material = "Rock"
    if material not in available:
        material = fallback
    return BIOME_IDS[biome], biome, material


def build_biome_fields(
    height_grid,
    slope_grid,
    seed=42,
    world_span=36864.0,
    origin_x=0.0,
    origin_z=0.0,
    width_studs=None,
    depth_studs=None,
    climate_profile="TEMPERATE",
    temperature_offset=0.0,
    moisture_offset=0.0,
    water_threshold=0.015,
    pixel_centers=False,
    palette=None,
    biome_override_grid=None,
    biome_override_strength_grid=None,
    temperature_bias_grid=None,
    moisture_bias_grid=None,
    snow_coverage_bias_grid=None,
    slope_degrees_grid=None,
    aspect_degrees_grid=None,
    curvature_index_grid=None,
    season="SUMMER",
    geology_profile="AUTO",
    surface_variation_strength=0.12,
    surface_blend_strength=1.0,
    surface_water_proximity_studs=160.0,
    surface_topsoil_depth_studs=8.0,
    height_range_studs=900.0,
):
    """Return temperature, moisture, biome IDs/names and surface material keys.

    Coordinates are derived from the absolute world envelope. Adjacent tiles
    therefore evaluate identical climate values on shared world samples.
    Inputs are row-major elevation and normalized slope fields.
    """
    rows = len(height_grid)
    columns = len(height_grid[0]) if rows else 0
    if rows < 2 or columns < 2 or len(slope_grid) != rows:
        raise ValueError("Biome classification needs matching grids of at least 2x2")
    if any(len(row) != columns for row in height_grid) or any(len(row) != columns for row in slope_grid):
        raise ValueError("Biome elevation and slope fields must be rectangular and equal-sized")
    if biome_override_grid is not None:
        if (len(biome_override_grid) != rows or
                any(len(row) != columns for row in biome_override_grid)):
            raise ValueError("Biome override grids must match the terrain grid dimensions")
        for row in biome_override_grid:
            for value in row:
                numeric = float(value)
                if (not math.isfinite(numeric) or not numeric.is_integer() or
                        numeric < 0 or numeric > max(BIOME_NAMES)):
                    raise ValueError("Biome overrides contain invalid IDs")
        if biome_override_strength_grid is not None:
            if (len(biome_override_strength_grid) != rows or
                    any(len(row) != columns for row in biome_override_strength_grid)):
                raise ValueError("Biome override strength grids must match the terrain grid dimensions")
            for row in biome_override_strength_grid:
                for value in row:
                    numeric = float(value)
                    if not math.isfinite(numeric) or not 0.0 <= numeric <= 1.0:
                        raise ValueError("Biome override strengths must be between zero and one")
    morphology_available = any(
        field is not None
        for field in (slope_degrees_grid, aspect_degrees_grid, curvature_index_grid)
    )
    for label, field in (
        ("Temperature bias", temperature_bias_grid),
        ("Moisture bias", moisture_bias_grid),
        ("Snow coverage bias", snow_coverage_bias_grid),
        ("Slope degrees", slope_degrees_grid),
        ("Aspect degrees", aspect_degrees_grid),
        ("Curvature index", curvature_index_grid),
    ):
        if field is not None:
            if len(field) != rows or any(len(row) != columns for row in field):
                raise ValueError("%s grid must match the terrain dimensions" % label)
            for row in field:
                if any(not math.isfinite(float(value)) for value in row):
                    raise ValueError("%s grid contains non-finite values" % label)
    world_span = float(world_span)
    width_studs = float(width_studs if width_studs is not None else world_span)
    depth_studs = float(depth_studs if depth_studs is not None else world_span)
    if not all(math.isfinite(value) for value in (world_span, width_studs, depth_studs, float(origin_x), float(origin_z))):
        raise ValueError("Biome world dimensions and origins must be finite")
    if min(world_span, width_studs, depth_studs) <= 0:
        raise ValueError("Biome world dimensions must be positive")
    climate = str(climate_profile).upper()
    if climate not in _CLIMATE:
        raise ValueError("Unsupported climate profile: " + climate)
    base_temperature, base_moisture = _CLIMATE[climate]
    temperature_offset = float(temperature_offset)
    moisture_offset = float(moisture_offset)
    if not math.isfinite(temperature_offset) or not math.isfinite(moisture_offset):
        raise ValueError("Biome offsets must be finite")
    rules = (palette or {}).get("rules", {})
    available = {entry["name"] for entry in (palette or {}).get("materials", [])}
    if not available:
        available = {"Grass", "Ground", "Rock", "Sand", "Snow", "Mud", "LeafyGrass", "Basalt", "Water"}

    try:
        import numpy as np
        heights = np.asarray(height_grid, dtype=np.float64)
        slopes = np.asarray(slope_grid, dtype=np.float64)
        x_offset = 0.5 if pixel_centers else 0.0
        z_offset = 0.5 if pixel_centers else 0.0
        x_divisor = columns if pixel_centers else columns - 1
        z_divisor = rows if pixel_centers else rows - 1
        x_world = float(origin_x) - width_studs * 0.5 + (
            np.arange(columns, dtype=np.float64) + x_offset
        ) * width_studs / x_divisor
        z_world = float(origin_z) - depth_studs * 0.5 + (
            np.arange(rows, dtype=np.float64) + z_offset
        ) * depth_studs / z_divisor
        xx, zz = np.meshgrid(x_world / (world_span * 0.5), z_world / (world_span * 0.5))
        temperature_noise = _np_fbm(xx * 0.58 + 13.7, zz * 0.58 - 5.2, int(seed) + 701, np, 3)
        moisture_noise = _np_fbm(xx * 0.43 - 21.4, zz * 0.43 + 8.6, int(seed) + 907, np, 4)
        latitude = np.clip(np.abs(zz), 0.0, 1.0)
        temperature = np.clip(
            base_temperature - latitude * 0.16 - np.maximum(heights, 0.0) * 0.40
            + temperature_noise * 0.13 + temperature_offset,
            0.0, 1.0,
        )
        slope_degrees = (
            np.maximum(0.0, np.asarray(slope_degrees_grid, dtype=np.float64))
            if slope_degrees_grid is not None else np.clip(slopes, 0.0, 1.0) * 90.0
        )
        aspect_degrees = (
            np.asarray(aspect_degrees_grid, dtype=np.float64)
            if aspect_degrees_grid is not None else np.zeros((rows, columns), dtype=np.float64)
        )
        curvature_index = (
            np.asarray(curvature_index_grid, dtype=np.float64)
            if curvature_index_grid is not None else np.zeros((rows, columns), dtype=np.float64)
        )
        for label, field in (
            ("Slope degrees", slope_degrees),
            ("Aspect degrees", aspect_degrees),
            ("Curvature index", curvature_index),
        ):
            if field.shape != (rows, columns) or not np.isfinite(field).all():
                raise ValueError("%s field must be finite and match the terrain dimensions" % label)
        if morphology_available:
            northness = np.cos(np.radians(aspect_degrees))
            temperature = np.clip(temperature - northness * 0.035, 0.0, 1.0)
        if temperature_bias_grid is not None:
            temperature = np.clip(
                temperature + np.asarray(temperature_bias_grid, dtype=np.float64),
                0.0, 1.0,
            )
        valley_wetness = np.clip(0.55 - np.maximum(heights, 0.0) * 0.32, 0.0, 0.55)
        moisture = np.clip(
            base_moisture + moisture_noise * 0.24 + valley_wetness
            - np.clip(slopes, 0.0, 1.0) * 0.12 + moisture_offset,
            0.0, 1.0,
        )
        if morphology_available:
            moisture = np.clip(
                moisture + np.maximum(curvature_index, 0.0) * 0.09
                - np.maximum(-curvature_index, 0.0) * 0.04,
                0.0, 1.0,
            )
        if moisture_bias_grid is not None:
            moisture = np.clip(
                moisture + np.asarray(moisture_bias_grid, dtype=np.float64),
                0.0, 1.0,
            )
        volcanic_mask = climate == "VOLCANIC"
        cold = temperature < 0.24
        high_cold = cold & (heights >= 0.56)
        dry = (temperature > 0.66) & (moisture < 0.31)
        wet = (moisture > 0.76) & (heights < 0.43) & (slopes < 0.48)
        tropical = (temperature > 0.61) & (moisture > 0.55)
        temperate = moisture > 0.48
        ids = np.full((rows, columns), BIOME_IDS["GRASSLAND"], dtype=np.uint8)
        ids[temperate] = BIOME_IDS["TEMPERATE_FOREST"]
        ids[tropical] = BIOME_IDS["TROPICAL_FOREST"]
        ids[wet] = BIOME_IDS["WETLAND"]
        ids[dry] = BIOME_IDS["DESERT"]
        ids[cold] = BIOME_IDS["TUNDRA"]
        ids[high_cold] = BIOME_IDS["ALPINE"]
        if volcanic_mask:
            ids[heights > float(rules.get("water_below", water_threshold))] = BIOME_IDS["VOLCANIC"]
        ids[heights <= float(rules.get("water_below", water_threshold))] = BIOME_IDS["COASTAL"]
        if biome_override_grid is not None:
            overrides = np.asarray(biome_override_grid, dtype=np.int16)
            strengths = (
                np.ones((rows, columns), dtype=np.float64)
                if biome_override_strength_grid is None
                else np.asarray(biome_override_strength_grid, dtype=np.float64)
            )
            if overrides.shape != (rows, columns) or strengths.shape != (rows, columns):
                raise ValueError("Biome override grids must match the terrain grid dimensions")
            if (not np.isfinite(strengths).all() or np.any(strengths < 0.0) or
                    np.any(strengths > 1.0) or np.any(overrides < 0) or
                    np.any(overrides > max(BIOME_NAMES))):
                raise ValueError("Biome overrides contain invalid IDs or strengths")
            transition_noise = np.clip(
                0.5 + 0.5 * _np_fbm(
                    x_world[None, :] / 160.0 + 19.1,
                    z_world[:, None] / 160.0 - 7.3,
                    int(seed) + 12011, np, 3
                ), 0.0, 1.0
            )
            override_mask = (
                (overrides > 0) & (strengths >= transition_noise) &
                (ids != BIOME_IDS["COASTAL"])
            )
            ids[override_mask] = overrides[override_mask]

        fallback = (
            "Ground" if "Ground" in available else
            "Grass" if "Grass" in available else
            next((name for name in sorted(available) if name not in ("Air", "Water")), None)
        )
        if fallback is None:
            raise ValueError("Palette needs at least one solid material")
        materials = np.empty((rows, columns), dtype=object)
        materials[:] = fallback
        materials[ids == BIOME_IDS["GRASSLAND"]] = "Grass" if "Grass" in available else fallback
        materials[ids == BIOME_IDS["TEMPERATE_FOREST"]] = "LeafyGrass" if "LeafyGrass" in available else fallback
        materials[ids == BIOME_IDS["TROPICAL_FOREST"]] = "LeafyGrass" if "LeafyGrass" in available else fallback
        materials[ids == BIOME_IDS["WETLAND"]] = "Mud" if "Mud" in available else fallback
        materials[ids == BIOME_IDS["DESERT"]] = "Sand" if "Sand" in available else fallback
        materials[ids == BIOME_IDS["TUNDRA"]] = "Ground" if "Ground" in available else fallback
        materials[ids == BIOME_IDS["ALPINE"]] = "Snow" if "Snow" in available else fallback
        materials[ids == BIOME_IDS["VOLCANIC"]] = "Basalt" if "Basalt" in available else fallback
        snow_fields = build_snow_ice_fields(
            temperature, moisture, slope_degrees,
            aspect_degrees if morphology_available else None,
            curvature_index if morphology_available else None,
        )
        snow_cover = snow_fields["snow_cover"]
        if snow_coverage_bias_grid is not None:
            snow_cover = np.clip(snow_cover + np.asarray(snow_coverage_bias_grid, dtype=np.float64), 0.0, 1.0)
        glacier_ice = snow_fields["glacier_ice"]
        snow_present = snow_cover >= 0.10
        if snow_coverage_bias_grid is not None:
            materials[ids == BIOME_IDS["ALPINE"]] = "Ground" if "Ground" in available else fallback
        snow_mask = (temperature < 0.18) & (heights > 0.48) & (ids != BIOME_IDS["VOLCANIC"]) & snow_present
        cold_tundra_mask = (ids == BIOME_IDS["TUNDRA"]) & ((heights >= 0.56) | (temperature < 0.16)) & snow_present
        if "Snow" in available:
            materials[snow_mask | cold_tundra_mask | ((ids == BIOME_IDS["ALPINE"]) & snow_present)] = "Snow"
        rock_mask = (slopes >= float(rules.get("rock_slope_above", 0.56))) & (ids != BIOME_IDS["COASTAL"]) & (ids != BIOME_IDS["VOLCANIC"])
        materials[rock_mask] = "Rock" if "Rock" in available else fallback
        if morphology_available:
            convex_rock_mask = (
                (curvature_index <= -float(rules.get("convex_rock_above", 0.38)))
                & (slope_degrees >= float(rules.get("convex_rock_min_slope_degrees", 18.0)))
                & (ids != BIOME_IDS["COASTAL"])
                & (ids != BIOME_IDS["VOLCANIC"])
                & (materials != "Water")
            )
            materials[convex_rock_mask] = "Rock" if "Rock" in available else fallback
            hollow_mud_mask = (
                (curvature_index >= float(rules.get("hollow_mud_above", 0.34)))
                & (moisture >= float(rules.get("hollow_mud_moisture", 0.68)))
                & (slope_degrees <= float(rules.get("hollow_mud_max_slope_degrees", 25.0)))
                & (ids != BIOME_IDS["COASTAL"])
                & (ids != BIOME_IDS["VOLCANIC"])
                & (ids != BIOME_IDS["ALPINE"])
                & (materials != "Water")
            )
            materials[hollow_mud_mask] = "Mud" if "Mud" in available else materials[hollow_mud_mask]
        if morphology_available and "Snow" in available:
            snow_threshold = float(rules.get("snow_cover_material_threshold", 0.58))
            snow_material = (
                (snow_cover >= snow_threshold)
                & ((slope_degrees <= 58.0) | (glacier_ice >= 0.70))
                & (ids != BIOME_IDS["VOLCANIC"])
                & (ids != BIOME_IDS["COASTAL"])
            )
            materials[snow_material] = "Snow"
        materials[heights <= float(rules.get("water_below", water_threshold))] = "Water" if "Water" in available else fallback
        result = {
            "temperature": temperature.astype(np.float32),
            "moisture": moisture.astype(np.float32),
            "snow_cover": snow_cover.astype(np.float32, copy=False),
            "glacier_ice": glacier_ice.astype(np.float32, copy=False),
            "biome_ids": ids,
            "materials": materials,
            "biome_names": BIOME_NAMES.copy(),
        }
        from .surfaces import build_surface_material_fields
        result.update(build_surface_material_fields(
            height_grid, slope_grid, result["temperature"], result["moisture"],
            result["biome_ids"], result["snow_cover"], result["glacier_ice"],
            palette or {"materials": [{"name": name, "rgb": [128, 128, 128]} for name in sorted(available)]},
            seed=seed, world_span=world_span, origin_x=origin_x, origin_z=origin_z,
            width_studs=width_studs, depth_studs=depth_studs,
            height_range_studs=height_range_studs,
            water_level=water_threshold,
            water_proximity_studs=surface_water_proximity_studs,
            topsoil_depth_studs=surface_topsoil_depth_studs,
            slope_degrees_grid=slope_degrees_grid,
            aspect_degrees_grid=aspect_degrees_grid,
            curvature_index_grid=curvature_index_grid,
            season=season, geology_profile=geology_profile,
            variation_strength=surface_variation_strength,
            blend_strength=surface_blend_strength,
            pixel_centers=pixel_centers,
        ))
        return result
    except ImportError:
        temperatures = []
        moistures = []
        biome_ids = []
        material_grid = []
        slope_degrees_values = []
        aspect_degrees_values = []
        curvature_values = []
        for y in range(rows):
            temperature_row, moisture_row, id_row, material_row = [], [], [], []
            slope_degrees_row, aspect_degrees_row, curvature_row = [], [], []
            z_offset = 0.5 if pixel_centers else 0.0
            z_divisor = rows if pixel_centers else rows - 1
            world_z = float(origin_z) - depth_studs * 0.5 + (y + z_offset) * depth_studs / z_divisor
            z = world_z / (world_span * 0.5)
            for x in range(columns):
                x_offset = 0.5 if pixel_centers else 0.0
                x_divisor = columns if pixel_centers else columns - 1
                world_x = float(origin_x) - width_studs * 0.5 + (x + x_offset) * width_studs / x_divisor
                wx = world_x / (world_span * 0.5)
                temp_noise = fbm(wx * 0.58 + 13.7, z * 0.58 - 5.2, int(seed) + 701, 3)
                wet_noise = fbm(wx * 0.43 - 21.4, z * 0.43 + 8.6, int(seed) + 907, 4)
                elevation = float(height_grid[y][x])
                slope = float(slope_grid[y][x])
                temperature = _clamp(base_temperature - abs(z) * 0.16 - max(elevation, 0.0) * 0.40 + temp_noise * 0.13 + temperature_offset)
                moisture = _clamp(base_moisture + wet_noise * 0.24 + _clamp(0.55 - max(elevation, 0.0) * 0.32, 0.0, 0.55) - _clamp(slope) * 0.12 + moisture_offset)
                slope_degrees = (
                    max(0.0, float(slope_degrees_grid[y][x]))
                    if slope_degrees_grid is not None else _clamp(slope) * 90.0
                )
                aspect_degrees = (
                    float(aspect_degrees_grid[y][x])
                    if aspect_degrees_grid is not None else 0.0
                )
                curvature_index = (
                    float(curvature_index_grid[y][x])
                    if curvature_index_grid is not None else 0.0
                )
                if morphology_available:
                    temperature = _clamp(
                        temperature - math.cos(math.radians(aspect_degrees)) * 0.035
                    )
                    moisture = _clamp(
                        moisture + max(curvature_index, 0.0) * 0.09
                        - max(-curvature_index, 0.0) * 0.04
                    )
                if temperature_bias_grid is not None:
                    temperature = _clamp(temperature + float(temperature_bias_grid[y][x]))
                if moisture_bias_grid is not None:
                    moisture = _clamp(moisture + float(moisture_bias_grid[y][x]))
                scalar_rules = dict(rules)
                scalar_rules.setdefault("water_below", water_threshold)
                biome_id, _, material = _classify_scalar(
                    elevation, slope, temperature, moisture, climate, scalar_rules, available
                )
                if biome_override_grid is not None:
                    if (len(biome_override_grid) != rows or len(biome_override_grid[y]) != columns):
                        raise ValueError("Biome override grids must match the terrain grid dimensions")
                    strength = 1.0 if biome_override_strength_grid is None else float(biome_override_strength_grid[y][x])
                    override_id = int(biome_override_grid[y][x])
                    if (override_id < 0 or override_id > max(BIOME_NAMES) or
                            not math.isfinite(strength) or strength < 0.0 or strength > 1.0):
                        raise ValueError("Biome overrides contain invalid IDs or strengths")
                    transition_noise = 0.5 + 0.5 * fbm(
                        world_x / 160.0 + 19.1, world_z / 160.0 - 7.3,
                        int(seed) + 12011, 3
                    )
                    if override_id > 0 and strength >= transition_noise and biome_id != BIOME_IDS["COASTAL"]:
                        biome_id = override_id
                        material = {
                            BIOME_IDS["GRASSLAND"]: "Grass",
                            BIOME_IDS["TEMPERATE_FOREST"]: "LeafyGrass",
                            BIOME_IDS["TROPICAL_FOREST"]: "LeafyGrass",
                            BIOME_IDS["WETLAND"]: "Mud",
                            BIOME_IDS["DESERT"]: "Sand",
                            BIOME_IDS["ALPINE"]: "Snow",
                            BIOME_IDS["TUNDRA"]: "Ground",
                            BIOME_IDS["VOLCANIC"]: "Basalt",
                        }.get(override_id, "Ground")
                        if (
                            (temperature < 0.18 and elevation > 0.48 and
                             override_id != BIOME_IDS["VOLCANIC"]) or
                            (override_id == BIOME_IDS["TUNDRA"] and
                             (elevation >= 0.56 or temperature < 0.16))
                        ):
                            material = "Snow"
                        if (slope >= float(rules.get("rock_slope_above", 0.56)) and
                                override_id not in (BIOME_IDS["COASTAL"], BIOME_IDS["VOLCANIC"])):
                            material = "Rock"
                        if elevation <= float(rules.get("water_below", water_threshold)):
                            material = "Water"
                        if material not in available:
                            material = "Ground" if "Ground" in available else "Grass"
                temperature_row.append(temperature)
                moisture_row.append(moisture)
                id_row.append(biome_id)
                material_row.append(material)
                slope_degrees_row.append(slope_degrees)
                aspect_degrees_row.append(aspect_degrees)
                curvature_row.append(curvature_index)
            temperatures.append(temperature_row)
            moistures.append(moisture_row)
            biome_ids.append(id_row)
            material_grid.append(material_row)
            slope_degrees_values.append(slope_degrees_row)
            aspect_degrees_values.append(aspect_degrees_row)
            curvature_values.append(curvature_row)
        snow_fields = build_snow_ice_fields(
            temperatures, moistures, slope_degrees_values,
            aspect_degrees_values if morphology_available else None,
            curvature_values if morphology_available else None,
        )
        snow_cover = snow_fields["snow_cover"]
        if snow_coverage_bias_grid is not None:
            for y in range(rows):
                for x in range(columns):
                    snow_cover[y][x] = _clamp(float(snow_cover[y][x]) + float(snow_coverage_bias_grid[y][x]))
                    if snow_cover[y][x] < 0.10 and material_grid[y][x] == "Snow":
                        material_grid[y][x] = {
                            BIOME_IDS["GRASSLAND"]: "Grass", BIOME_IDS["TEMPERATE_FOREST"]: "LeafyGrass",
                            BIOME_IDS["TROPICAL_FOREST"]: "LeafyGrass", BIOME_IDS["WETLAND"]: "Mud",
                            BIOME_IDS["DESERT"]: "Sand", BIOME_IDS["ALPINE"]: "Ground",
                            BIOME_IDS["TUNDRA"]: "Ground", BIOME_IDS["VOLCANIC"]: "Basalt",
                            BIOME_IDS["COASTAL"]: "Sand",
                        }.get(int(biome_ids[y][x]), "Ground")
        glacier_ice = snow_fields["glacier_ice"]
        if morphology_available:
            convex_threshold = float(rules.get("convex_rock_above", 0.38))
            convex_min_slope = float(rules.get("convex_rock_min_slope_degrees", 18.0))
            hollow_threshold = float(rules.get("hollow_mud_above", 0.34))
            hollow_moisture = float(rules.get("hollow_mud_moisture", 0.68))
            hollow_max_slope = float(rules.get("hollow_mud_max_slope_degrees", 25.0))
            for y in range(rows):
                for x in range(columns):
                    if biome_ids[y][x] in (
                        BIOME_IDS["VOLCANIC"], BIOME_IDS["COASTAL"]
                    ) or material_grid[y][x] == "Water":
                        continue
                    curvature = curvature_values[y][x]
                    slope_degrees = slope_degrees_values[y][x]
                    if (
                        curvature <= -convex_threshold
                        and slope_degrees >= convex_min_slope
                    ):
                        material_grid[y][x] = "Rock" if "Rock" in available else material_grid[y][x]
                    elif (
                        curvature >= hollow_threshold
                        and moistures[y][x] >= hollow_moisture
                        and slope_degrees <= hollow_max_slope
                        and biome_ids[y][x] != BIOME_IDS["ALPINE"]
                    ):
                        material_grid[y][x] = "Mud" if "Mud" in available else material_grid[y][x]
        if morphology_available and "Snow" in available:
            snow_threshold = float(rules.get("snow_cover_material_threshold", 0.58))
            for y in range(rows):
                for x in range(columns):
                    if (
                        float(snow_cover[y][x]) >= snow_threshold
                        and (slope_degrees_values[y][x] <= 58.0 or float(glacier_ice[y][x]) >= 0.70)
                        and biome_ids[y][x] not in (BIOME_IDS["VOLCANIC"], BIOME_IDS["COASTAL"])
                        and float(height_grid[y][x]) > float(rules.get("water_below", water_threshold))
                        and material_grid[y][x] != "Water"
                    ):
                        material_grid[y][x] = "Snow"
        result = {
            "temperature": temperatures,
            "moisture": moistures,
            "snow_cover": snow_cover,
            "glacier_ice": glacier_ice,
            "biome_ids": biome_ids,
            "materials": material_grid,
            "biome_names": BIOME_NAMES.copy(),
        }
        from .surfaces import build_surface_material_fields
        result.update(build_surface_material_fields(
            height_grid, slope_grid, result["temperature"], result["moisture"],
            result["biome_ids"], result["snow_cover"], result["glacier_ice"],
            palette or {"materials": [{"name": name, "rgb": [128, 128, 128]} for name in sorted(available)]},
            seed=seed, world_span=world_span, origin_x=origin_x, origin_z=origin_z,
            width_studs=width_studs, depth_studs=depth_studs,
            height_range_studs=height_range_studs,
            water_level=water_threshold,
            water_proximity_studs=surface_water_proximity_studs,
            topsoil_depth_studs=surface_topsoil_depth_studs,
            slope_degrees_grid=slope_degrees_grid,
            aspect_degrees_grid=aspect_degrees_grid,
            curvature_index_grid=curvature_index_grid,
            season=season, geology_profile=geology_profile,
            variation_strength=surface_variation_strength,
            blend_strength=surface_blend_strength,
            pixel_centers=pixel_centers,
        ))
        return result


def paint_colors_from_material_grid(material_grid, palette):
    """Convert exact palette material names to Blender linear RGBA values."""
    from .materials import palette_color_linear
    colors = {entry["name"]: palette_color_linear(entry) for entry in palette["materials"]}
    fallback = colors.get("Ground") or colors.get("Grass") or next(iter(colors.values()))
    try:
        import numpy as np
        names = np.asarray(material_grid, dtype=object)
        rgba = np.empty((names.shape[0], names.shape[1], 4), dtype=np.float32)
        rgba[:] = (fallback[0], fallback[1], fallback[2], 1.0)
        for name, color in colors.items():
            rgba[names == name] = (color[0], color[1], color[2], 1.0)
        return rgba
    except ImportError:
        return [
            [
                tuple(colors.get(name, fallback)) + (1.0,)
                for name in row
            ]
            for row in material_grid
        ]
