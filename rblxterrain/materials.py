# SPDX-License-Identifier: MIT
"""Roblox terrain material keys and editable palette loading."""
import json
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
        if not name or not isinstance(rgb, list) or len(rgb) != 3:
            raise ValueError("Each material needs a name and three RGB channels")
        color = tuple(int(channel) for channel in rgb)
        if any(channel < 0 or channel > 255 for channel in color):
            raise ValueError("RGB channels must be between 0 and 255: " + name)
        if name in seen_names:
            raise ValueError("Duplicate material name: " + name)
        if color in seen_colors:
            raise ValueError("Duplicate RGB key: " + name)
        seen_names.add(name)
        seen_colors.add(color)
        normalized.append({
            "name": name,
            "enum": str(item.get("enum", item.get("base_material", name))),
            "rgb": color,
            "slot_index": item.get("slot_index"),
            "base_material": item.get("base_material", item.get("enum", name)),
            "material_variant": item.get("material_variant", ""),
            "custom": bool(custom or item.get("custom", False))
        })

    for item in data["materials"]:
        add_material(item, False)

    custom_materials = data.get("custom_materials", [])
    if not isinstance(custom_materials, list) or len(custom_materials) > 62:
        raise ValueError("Expanded Terrain supports at most 62 custom slot definitions")
    slots = set()
    stock_materials = {entry["name"] for entry in normalized}
    for item in custom_materials:
        if not isinstance(item, dict):
            raise ValueError("Each custom material slot must be an object")
        slot = item.get("slot_index")
        if not isinstance(slot, int) or slot < 2 or slot > 63:
            raise ValueError("Custom terrain material slot_index must be between 2 and 63")
        if slot in slots:
            raise ValueError("Duplicate custom terrain material slot: %s" % slot)
        slots.add(slot)
        base = str(item.get("base_material", "Grass"))
        if base not in stock_materials:
            raise ValueError("Unknown custom material base material: " + base)
        add_material(item, True)
        normalized[-1]["slot_index"] = slot
        normalized[-1]["base_material"] = base

    if not normalized:
        raise ValueError("Palette cannot be empty")
    rules = data.get("rules", {})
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
    fallback = "Ground" if "Ground" in available else palette["materials"][0]["name"]
    result = []
    for y, row in enumerate(height_grid):
        out_row = []
        for x, value in enumerate(row):
            name = classify_material_name(float(value), float(slope_grid[y][x]), rules)
            out_row.append(name if name in available else fallback)
        result.append(out_row)
    return result
