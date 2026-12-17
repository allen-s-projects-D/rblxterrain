# SPDX-License-Identifier: MIT
"""Roblox terrain material keys and editable palette loading."""
import json
import math
import os

DEFAULT_PALETTE_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "roblox_material_palette.json")

def validate_palette(data):
    if not isinstance(data, dict) or not isinstance(data.get("materials"), list):
        raise ValueError("Palette must contain a materials array")
    seen_names, seen_colors = set(), set()
    normalized = []

    def add_material(item, custom=False):
        if not isinstance(item, dict):
            raise ValueError("Each material entry must be an object")
        name = str(item.get("name", "")).strip()
        rgb = item.get("rgb")
        if not name or not isinstance(rgb, (list, tuple)) or len(rgb) != 3:
            raise ValueError("Each material needs a name and three RGB channels")
        if any(
            isinstance(channel, bool) or not isinstance(channel, (int, float)) or
            not math.isfinite(float(channel)) or int(channel) != channel or
            channel < 0 or channel > 255
            for channel in rgb
        ):
            raise ValueError("RGB channels must be integer bytes from 0 through 255: " + name)
        color = tuple(int(channel) for channel in rgb)
        if name in seen_names:
            raise ValueError("Duplicate material name: " + name)
        if color in seen_colors:
            raise ValueError("Duplicate RGB key: " + name)
        seen_names.add(name)
        seen_colors.add(color)
        normalized_item = {
            "name": name,
            "enum": str(item.get("enum", item.get("base_material", name))),
            "rgb": color,
            "slot_index": item.get("slot_index"),
            "base_material": item.get("base_material", item.get("enum", name)),
            "material_variant": item.get("material_variant", ""),
            "custom": bool(custom or item.get("custom", False))
        }
        if "pbr" in item:
            from .pbr import validate_pbr_settings
            normalized_item["pbr"] = validate_pbr_settings(item.get("pbr"))
        normalized.append(normalized_item)

    for item in data["materials"]:
        add_material(item, False)

    custom_materials = data.get("custom_materials", [])
    if not isinstance(custom_materials, list) or len(custom_materials) > 41:
        raise ValueError("Expanded Terrain has 41 additional custom material slots (23-63)")
    slots = set()
    stock_materials = {entry["name"] for entry in normalized}
    for item in custom_materials:
        if not isinstance(item, dict):
            raise ValueError("Each custom material slot must be an object")
        slot = item.get("slot_index")
        if type(slot) is not int or slot < 23 or slot > 63:
            raise ValueError("Additional custom terrain material slot_index must be between 23 and 63")
        if slot in slots:
            raise ValueError("Duplicate custom terrain material slot: %s" % slot)
        slots.add(slot)
        base = str(item.get("base_material", "Grass"))
        if base not in stock_materials or base in ("Air", "Water"):
            raise ValueError("Custom material base must be a solid stock terrain material: " + base)
        add_material(item, True)
        normalized[-1]["slot_index"] = slot
        normalized[-1]["base_material"] = base

    if not normalized:
        raise ValueError("Palette cannot be empty")
    rules = data.get("rules", {})
    if not isinstance(rules, dict):
        raise ValueError("Palette rules must be a JSON object")
    return {"materials": normalized, "rules": rules, "custom_materials": custom_materials}

def load_palette(path=None):
    selected = path or DEFAULT_PALETTE_PATH
    with open(selected, "r", encoding="utf-8") as stream:
        return validate_palette(json.load(stream))

def material_by_name(palette):
    return {entry["name"]: entry for entry in palette["materials"]}

def classify_material_name(height, slope, rules):
    """Hard-edged stock-material classification; heights are normalized 0..1."""
    if height <= float(rules.get("water_below", -1.0)):
        return "Water"
    if height >= float(rules.get("snow_above", 0.84)):
        return "Snow"
    if slope >= float(rules.get("rock_slope_above", 0.56)):
        return "Rock"
    if height >= float(rules.get("rock_height_above", 0.70)):
        return "Basalt"
    if height <= float(rules.get("sand_below", 0.10)):
        return "Sand"
    return "Grass"

def classify_material_grid(height_grid, slope_grid, palette):
    """Return material names for small/medium grids; large exports use streaming rows."""
    rules = palette["rules"]
    available = set(material_by_name(palette))
    fallback = (
        "Ground" if "Ground" in available else
        "Grass" if "Grass" in available else
        next((entry["name"] for entry in palette["materials"] if entry["name"] not in ("Air", "Water")), None)
    )
    if fallback is None:
        raise ValueError("Palette needs at least one solid material for automatic classification")
    result = []
    for y, row in enumerate(height_grid):
        out_row = []
        for x, value in enumerate(row):
            name = classify_material_name(float(value), float(slope_grid[y][x]), rules)
            out_row.append(name if name in available else fallback)
        result.append(out_row)
    return result


def srgb_channel_to_linear(value):
    """Convert an 8-bit or normalized sRGB channel to linear scene color."""
    value = float(value)
    if value > 1.0:
        value /= 255.0
    value = max(0.0, min(1.0, value))
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4

def linear_channel_to_srgb(value):
    """Convert a linear scene color channel to normalized sRGB."""
    value = max(0.0, min(1.0, float(value)))
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055

def palette_color_linear(entry):
    return tuple(srgb_channel_to_linear(channel) for channel in entry["rgb"])

def nearest_palette_material_name(linear_rgba, palette):
    """Quantize a painted linear color to the nearest exact palette RGB key."""
    if any(not math.isfinite(float(channel)) for channel in linear_rgba[:3]):
        raise ValueError("Paint color contains non-finite components")
    srgb = tuple(int(round(linear_channel_to_srgb(channel) * 255.0)) for channel in linear_rgba[:3])
    best_name, best_distance = None, None
    for entry in palette["materials"]:
        rgb = entry["rgb"]
        distance = sum((srgb[i] - int(rgb[i])) ** 2 for i in range(3))
        if best_distance is None or distance < best_distance:
            best_name, best_distance = entry["name"], distance
    if best_name is None:
        raise ValueError("Cannot quantize paint without a material palette")
    return best_name

def paint_color_grid_to_material_names(color_grid, palette):
    """Convert Blender linear RGBA paint data to nearest exact palette keys."""
    try:
        import numpy as np
        colors = np.asarray(color_grid, dtype=np.float32)
        if colors.ndim != 3 or colors.shape[2] < 3:
            raise ValueError("Paint color grid must have shape (height, width, 3+)")
        if not np.isfinite(colors[:, :, :3]).all():
            raise ValueError("Paint color grid contains non-finite components")
        entries = palette["materials"]
        palette_rgb = np.asarray([entry["rgb"] for entry in entries], dtype=np.float32)
        names = np.asarray([entry["name"] for entry in entries], dtype=object)
        height, width = colors.shape[:2]
        result = np.empty((height, width), dtype=object)
        # Match the scalar path exactly: convert Blender linear colors back to
        # sRGB bytes before nearest-key comparison.
        batch_rows = max(1, min(64, 262144 // max(1, width)))
        for start in range(0, height, batch_rows):
            end = min(height, start + batch_rows)
            chunk = np.clip(colors[start:end, :, :3], 0.0, 1.0)
            srgb = np.where(
                chunk <= 0.0031308,
                chunk * 12.92,
                1.055 * np.power(chunk, 1.0 / 2.4) - 0.055,
            )
            srgb_bytes = np.rint(np.clip(srgb, 0.0, 1.0) * 255.0)
            difference = srgb_bytes[:, :, None, :] - palette_rgb[None, None, :, :]
            distance = np.sum(difference * difference, axis=3)
            nearest = np.argmin(distance, axis=2)
            result[start:end, :] = names[nearest]
        return result
    except ImportError:
        result = []
        for row in color_grid:
            result.append([nearest_palette_material_name(color, palette) for color in row])
        return result
