# SPDX-License-Identifier: MIT
"""World-coordinate climate fields and deterministic multi-biome classification."""
import math

from .noise import fbm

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

# Discrete linear vertex colors used by the optional manual biome-paint layer.
# ID 0 is black/automatic and leaves the climate classifier unchanged.
BIOME_PAINT_COLORS = {
    0: (0.0, 0.0, 0.0, 1.0),
    1: (1.0, 0.0, 0.0, 1.0),
    2: (0.0, 1.0, 0.0, 1.0),
    3: (0.0, 0.0, 1.0, 1.0),
    4: (1.0, 1.0, 0.0, 1.0),
    5: (0.0, 1.0, 1.0, 1.0),
    6: (1.0, 0.0, 1.0, 1.0),
    7: (1.0, 0.5, 0.0, 1.0),
    8: (0.5, 0.0, 1.0, 1.0),
    9: (0.0, 0.5, 1.0, 1.0),
}


def biome_paint_color(biome_id):
    """Return the exact linear RGBA brush color for a biome paint ID."""
    try:
        return BIOME_PAINT_COLORS[int(biome_id)]
    except (KeyError, TypeError, ValueError):
        raise ValueError("Unsupported biome paint ID: %r" % (biome_id,)) from None


def biome_paint_grid_to_ids(color_grid):
    """Decode the discrete vertex-paint layer; black or weak strokes mean automatic."""
    rows = len(color_grid)
    columns = len(color_grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in color_grid):
        raise ValueError("Biome paint must be a rectangular grid of at least 2x2")
    result = []
    candidates = tuple((key, color[:3]) for key, color in BIOME_PAINT_COLORS.items() if key)
    for row in color_grid:
        output = []
        for color in row:
            rgb = tuple(float(channel) for channel in color[:3])
            if not all(math.isfinite(channel) for channel in rgb):
                raise ValueError("Biome paint contains non-finite color components")
            best_id, distance = min(
                ((key, sum((rgb[i] - candidate[i]) ** 2 for i in range(3)))
                 for key, candidate in candidates),
                key=lambda item: item[1],
            )
            output.append(best_id if distance <= 0.75 else 0)
        result.append(output)
    return result


def apply_biome_id_overrides(fields, overrides, height_grid, slope_grid, palette=None):
    """Apply nonzero hand-painted biome IDs to climate fields and surface materials."""
    rows = len(overrides)
    columns = len(overrides[0]) if rows else 0
    if (rows < 2 or columns < 2 or len(height_grid) != rows or len(slope_grid) != rows or
            any(len(row) != columns for row in overrides) or
            any(len(row) != columns for row in height_grid) or
            any(len(row) != columns for row in slope_grid)):
        raise ValueError("Biome override, height and slope grids must have identical rectangular dimensions")
    allowed = set(BIOME_NAMES)
    available = {entry["name"] for entry in (palette or {}).get("materials", [])}
    if not available:
        available = {"Grass", "Ground", "Rock", "Sand", "Snow", "Mud", "LeafyGrass", "Basalt", "Water"}
    rules = (palette or {}).get("rules", {})
    water_below = float(rules.get("water_below", 0.015))
    rock_slope = float(rules.get("rock_slope_above", 0.56))
    names = {
        1: "Grass", 2: "LeafyGrass", 3: "Mud", 4: "Sand", 5: "LeafyGrass",
        6: "Snow", 7: "Ground", 8: "Basalt", 9: "Sand",
    }
    fallback = (
        "Ground" if "Ground" in available else
        "Grass" if "Grass" in available else
        next((name for name in sorted(available) if name not in ("Air", "Water")), None)
    )
    if fallback is None:
        raise ValueError("Palette needs at least one solid material")
    try:
        import numpy as np
        override_array = np.asarray(overrides, dtype=np.uint8)
        if np.any(override_array > max(allowed)):
            raise ValueError("Biome paint contains an unknown biome ID")
        ids = np.asarray(fields["biome_ids"], dtype=np.uint8).copy()
        materials = np.asarray(fields["materials"], dtype=object).copy()
        if ids.shape != override_array.shape or materials.shape != override_array.shape:
            raise ValueError("Biome override fields must have identical dimensions")
        mask = override_array > 0
        ids[mask] = override_array[mask]
        for biome_id, material in names.items():
            selected = mask & (override_array == biome_id)
            materials[selected] = material if material in available else fallback
        coastal = mask & (override_array == 9)
        heights = np.asarray(height_grid)
        materials[coastal & (heights <= water_below)] = "Water" if "Water" in available else fallback
        slopes = np.asarray(slope_grid)
        steep = mask & (slopes >= rock_slope) & (override_array != 9) & (override_array != 8)
        materials[steep] = "Rock" if "Rock" in available else fallback
        fields["biome_ids"] = ids
        fields["materials"] = materials
        return fields
    except ImportError:
        ids = fields["biome_ids"]
        materials = fields["materials"]
        for y in range(rows):
            for x in range(columns):
                biome_id = int(overrides[y][x])
                if biome_id == 0:
                    continue
                if biome_id not in allowed:
                    raise ValueError("Biome paint contains an unknown biome ID")
                ids[y][x] = biome_id
                material = names[biome_id]
                if biome_id == 9 and float(height_grid[y][x]) <= water_below:
                    material = "Water"
                elif (biome_id not in (8, 9) and float(slope_grid[y][x]) >= rock_slope):
                    material = "Rock"
                if material not in available:
                    material = "Ground" if "Ground" in available else "Grass"
                materials[y][x] = material
        return fields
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
    world_span=8192.0,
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
        valley_wetness = np.clip(0.55 - np.maximum(heights, 0.0) * 0.32, 0.0, 0.55)
        moisture = np.clip(
            base_moisture + moisture_noise * 0.24 + valley_wetness
            - np.clip(slopes, 0.0, 1.0) * 0.12 + moisture_offset,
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
        snow_mask = (temperature < 0.18) & (heights > 0.48) & (ids != BIOME_IDS["VOLCANIC"])
        cold_tundra_mask = (ids == BIOME_IDS["TUNDRA"]) & ((heights >= 0.56) | (temperature < 0.16))
        if "Snow" in available:
            materials[snow_mask | cold_tundra_mask | (ids == BIOME_IDS["ALPINE"])] = "Snow"
        rock_mask = (slopes >= float(rules.get("rock_slope_above", 0.56))) & (ids != BIOME_IDS["COASTAL"]) & (ids != BIOME_IDS["VOLCANIC"])
        materials[rock_mask] = "Rock" if "Rock" in available else fallback
        materials[heights <= float(rules.get("water_below", water_threshold))] = "Water" if "Water" in available else fallback
        return {
            "temperature": temperature.astype(np.float32),
            "moisture": moisture.astype(np.float32),
            "biome_ids": ids,
            "materials": materials,
            "biome_names": BIOME_NAMES.copy(),
        }
    except ImportError:
        temperatures = []
        moistures = []
        biome_ids = []
        material_grid = []
        for y in range(rows):
            temperature_row, moisture_row, id_row, material_row = [], [], [], []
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
                scalar_rules = dict(rules)
                scalar_rules.setdefault("water_below", water_threshold)
                biome_id, _, material = _classify_scalar(
                    elevation, slope, temperature, moisture, climate, scalar_rules, available
                )
                temperature_row.append(temperature)
                moisture_row.append(moisture)
                id_row.append(biome_id)
                material_row.append(material)
            temperatures.append(temperature_row)
            moistures.append(moisture_row)
            biome_ids.append(id_row)
            material_grid.append(material_row)
        return {
            "temperature": temperatures,
            "moisture": moistures,
            "biome_ids": biome_ids,
            "materials": material_grid,
            "biome_names": BIOME_NAMES.copy(),
        }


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
