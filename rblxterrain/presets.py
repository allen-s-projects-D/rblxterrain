# SPDX-License-Identifier: MIT
"""Portable, schema-versioned JSON terrain presets.

Preset files contain authoring parameters and optional guide geometry only. They
never execute code or deserialize arbitrary Blender datablocks.
"""
import json
import math
import os
import re
import uuid
from datetime import datetime, timezone


PRESET_SCHEMA_VERSION = 1
LIBRARY_FORMAT = "RBLX Terrain Studio Preset Library"
PRESET_FORMAT = "RBLX Terrain Studio Preset"

CATEGORY_ITEMS = (
    ("MOUNTAIN_FORMATION", "Mountain Formations", "Reusable ridge, massif, glacier, volcano and other landform guides"),
    ("RIVER_CONFIGURATION", "River Configurations", "Reusable river channel, valley, discharge and water settings"),
    ("LAKE_CONFIGURATION", "Lake Configurations", "Reusable lake basin, shoreline, island and outlet settings"),
    ("REGIONAL_TERRAIN", "Regional Terrain", "Reusable World Designer region profiles and boundary shapes"),
    ("BIOME_CONFIGURATION", "Biome Configurations", "Reusable climate, temperature and moisture profiles"),
    ("ENVIRONMENT_COLLECTION", "Environmental Asset Collections", "Curated collections of supported environmental asset keys"),
    ("CAVE_CONFIGURATION", "Cave Configurations", "Reusable cave network, radius and cliff-overhang settings"),
    ("MATERIAL_PROFILE", "Material Profiles", "Reusable Roblox terrain palette and material assignment rules"),
)
CATEGORY_IDS = {item[0] for item in CATEGORY_ITEMS}

LANDFORM_KINDS = {
    "RIDGE", "MASSIF", "VALLEY", "PLATEAU",
    "CLIFF", "GLACIER", "VOLCANO", "BARRIER",
}
REGION_PROFILES = {
    "CUSTOM", "SNOWY_MOUNTAINS", "HIGHLANDS", "RIVER_VALLEY",
    "PLAINS", "SWAMPLANDS", "SOUTHERN_COAST", "VOLCANIC_RANGES",
}
CLIMATE_PROFILES = {"TEMPERATE", "ALPINE", "ARID", "TROPICAL", "VOLCANIC"}
BIOMES = {
    "AUTO", "GRASSLAND", "TEMPERATE_FOREST", "WETLAND", "DESERT",
    "TROPICAL_FOREST", "ALPINE", "TUNDRA", "VOLCANIC", "COASTAL",
}
REGION_FEATURES = {
    "GENERAL", "MOUNTAIN_RANGE", "LAKE", "SWAMP", "FOREST", "PLATEAU", "COASTLINE",
}
OUTLET_MODES = {"AUTOMATIC", "CURSOR"}
CLIFF_SIDES = {"LEFT", "RIGHT"}

FIELD_SPECS = {
    # Advanced landform guide settings.
    "width_studs": ("number", 8.0, 8192.0),
    "height_studs": ("number", -2048.0, 4096.0),
    "depth_studs": ("number", 0.0, 2048.0),
    "valley_bank_lift_studs": ("number", 0.0, 512.0),
    "shoulder_studs": ("number", 0.0, 4096.0),
    "transition_studs": ("number", 0.0, 2048.0),
    "peak_count": ("integer", 1, 24),
    "branch_spurs": ("integer", 0, 32),
    "branch_length_studs": ("number", 8.0, 4096.0),
    "cliff_side": ("enum", CLIFF_SIDES),
    "cliff_face_width_studs": ("number", 0.5, 256.0),
    "crater_radius": ("number", 0.05, 0.65),
    "crater_depth_studs": ("number", 0.0, 1024.0),
    "moraine_height_studs": ("number", 0.0, 512.0),
    "ice_field_height_studs": ("number", 0.0, 1024.0),
    "barrier_gap_spacing_studs": ("number", 0.0, 8192.0),
    "barrier_gap_width_studs": ("number", 0.0, 1024.0),
    "lava_channels": ("integer", 0, 16),
    "lava_field_relief_studs": ("number", 0.0, 256.0),
    "seed_offset": ("integer", -2147483647, 2147483647),
    # World Designer region settings.
    "enabled": ("boolean",),
    "region_profile": ("enum", REGION_PROFILES),
    "climate_profile": ("enum", CLIMATE_PROFILES),
    "biome": ("enum", BIOMES),
    "feature_type": ("enum", REGION_FEATURES),
    "lake_level_offset_studs": ("number", -2048.0, 4096.0),
    "lake_depth_studs": ("number", 4.0, 1024.0),
    "lake_outlet_enabled": ("boolean",),
    "lake_outlet_mode": ("enum", OUTLET_MODES),
    "lake_shoreline_inset_studs": ("number", 0.0, 512.0),
    "lake_island_count": ("integer", 0, 16),
    "lake_island_radius_studs": ("number", 4.0, 256.0),
    "lake_island_height_studs": ("number", 0.0, 256.0),
    "feature_elevation_studs": ("number", -1024.0, 4096.0),
    "flatten_strength": ("number", 0.0, 1.0),
    "priority": ("integer", -1000, 1000),
    "elevation_offset_studs": ("number", -4000.0, 4000.0),
    "transition_distance_studs": ("number", 0.0, 8192.0),
    "noise_amplitude_studs": ("number", 0.0, 2000.0),
    "noise_frequency": ("number", 0.05, 24.0),
    "macro_relief": ("number", 0.0, 3.0),
    "hill_relief": ("number", 0.0, 3.0),
    "mountain_relief": ("number", 0.0, 3.0),
    "ridge_frequency": ("number", 0.05, 24.0),
    "range_direction": ("number", -180.0, 180.0),
    "ridge_sharpness": ("number", 0.25, 1.5),
    "valley_strength": ("number", 0.0, 1.0),
    # River settings.
    "river_discharge_m3_s": ("number", 0.01, 1000.0),
    "river_manning_roughness": ("number", 0.005, 0.2),
    "river_time_step_seconds": ("number", 0.01, 60.0),
    "river_simulation_steps": ("integer", 1, 4096),
    "river_sediment_capacity": ("number", 0.0, 2.0),
    "river_erosion_rate_m_per_hour": ("number", 0.0, 100.0),
    "river_deposition_rate_m_per_hour": ("number", 0.0, 100.0),
    "hydrology_channel_threshold_cells": ("number", 2.0, 1000000.0),
    "hydrology_minimum_stream_order": ("integer", 1, 32),
    "hydrology_channel_width_studs": ("number", 2.0, 512.0),
    "hydrology_channel_depth_studs": ("number", 0.25, 128.0),
    "hydrology_valley_width_studs": ("number", 8.0, 4096.0),
    "hydrology_valley_depth_studs": ("number", 0.0, 256.0),
    "hydrology_water_base_depth_studs": ("number", 0.1, 64.0),
    "hydrology_water_depth_scale_studs": ("number", 0.0, 64.0),
    "hydrology_waterfall_drop_threshold_studs": ("number", 0.5, 512.0),
    "hydrology_create_water_geometry": ("boolean",),
    # Global climate settings.
    "biome_temperature_offset": ("number", -0.5, 0.5),
    "biome_moisture_offset": ("number", -0.5, 0.5),
    # Environmental settings.
    "environment_enabled": ("boolean",),
    "tree_density": ("number", 0.0, 0.45),
    "rock_density": ("number", 0.0, 0.45),
    "vegetation_density": ("number", 0.0, 0.25),
    "tree_spacing_studs": ("number", 16.0, 512.0),
    "rock_spacing_studs": ("number", 16.0, 512.0),
    "vegetation_spacing_studs": ("number", 8.0, 256.0),
    "environment_min_scale": ("number", 0.25, 2.5),
    "environment_max_scale": ("number", 0.25, 2.5),
    "environment_max_instances_per_tile": ("integer", 1, 50000),
    # Cave and strata settings.
    "cave_count": ("integer", 0, 8),
    "cave_radius_studs": ("number", 4.0, 64.0),
    "overhang_density": ("number", 0.0, 1.0),
    "overhang_length_studs": ("number", 8.0, 128.0),
    "topsoil_depth_studs": ("number", 4.0, 256.0),
    "subsoil_depth_studs": ("number", 4.0, 512.0),
}

CATEGORY_PAYLOAD_KEYS = {
    "MOUNTAIN_FORMATION": {"kind", "parameters", "geometry"},
    "RIVER_CONFIGURATION": {"parameters"},
    "LAKE_CONFIGURATION": {"region_parameters", "geometry"},
    "REGIONAL_TERRAIN": {"region_parameters", "geometry"},
    "BIOME_CONFIGURATION": {"parameters"},
    "ENVIRONMENT_COLLECTION": {"asset_keys", "parameters"},
    "CAVE_CONFIGURATION": {"parameters"},
    "MATERIAL_PROFILE": {"palette"},
}
CATEGORY_PARAMETER_KEYS = {
    "MOUNTAIN_FORMATION": {
        "width_studs", "height_studs", "depth_studs", "valley_bank_lift_studs",
        "shoulder_studs", "transition_studs", "peak_count", "branch_spurs",
        "branch_length_studs", "cliff_side", "cliff_face_width_studs",
        "crater_radius", "crater_depth_studs", "moraine_height_studs",
        "ice_field_height_studs", "barrier_gap_spacing_studs",
        "barrier_gap_width_studs", "lava_channels", "lava_field_relief_studs",
        "seed_offset",
    },
    "RIVER_CONFIGURATION": {
        "river_discharge_m3_s", "river_manning_roughness", "river_time_step_seconds",
        "river_simulation_steps", "river_sediment_capacity",
        "river_erosion_rate_m_per_hour", "river_deposition_rate_m_per_hour",
        "hydrology_channel_threshold_cells", "hydrology_minimum_stream_order",
        "hydrology_channel_width_studs", "hydrology_channel_depth_studs",
        "hydrology_valley_width_studs", "hydrology_valley_depth_studs",
        "hydrology_water_base_depth_studs", "hydrology_water_depth_scale_studs",
        "hydrology_waterfall_drop_threshold_studs", "hydrology_create_water_geometry",
    },
    "LAKE_CONFIGURATION": {
        "enabled", "region_profile", "climate_profile", "biome", "feature_type",
        "lake_level_offset_studs", "lake_depth_studs", "lake_outlet_enabled",
        "lake_outlet_mode", "lake_shoreline_inset_studs", "lake_island_count",
        "lake_island_radius_studs", "lake_island_height_studs", "priority",
        "transition_distance_studs", "elevation_offset_studs", "flatten_strength",
        "noise_amplitude_studs", "noise_frequency", "seed_offset",
    },
    "REGIONAL_TERRAIN": {
        "enabled", "region_profile", "climate_profile", "biome", "feature_type",
        "feature_elevation_studs", "flatten_strength", "priority",
        "elevation_offset_studs", "transition_distance_studs",
        "noise_amplitude_studs", "noise_frequency", "macro_relief",
        "hill_relief", "mountain_relief", "ridge_frequency", "range_direction",
        "ridge_sharpness", "valley_strength", "seed_offset",
    },
    "BIOME_CONFIGURATION": {
        "climate_profile", "biome_temperature_offset", "biome_moisture_offset",
    },
    "ENVIRONMENT_COLLECTION": {
        "environment_enabled", "tree_density", "rock_density", "vegetation_density",
        "tree_spacing_studs", "rock_spacing_studs", "vegetation_spacing_studs",
        "environment_min_scale", "environment_max_scale",
        "environment_max_instances_per_tile",
    },
    "CAVE_CONFIGURATION": {
        "cave_count", "cave_radius_studs", "overhang_density",
        "overhang_length_studs", "topsoil_depth_studs", "subsoil_depth_studs",
    },
}


def slugify(value):
    token = re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")
    if not token:
        raise ValueError("Preset name must contain at least one letter or number")
    return token[:64].rstrip("_")


def new_preset_id():
    return "user_" + uuid.uuid4().hex


def _validate_parameter_map(parameters, allowed, label):
    if not isinstance(parameters, dict):
        raise ValueError(label + " must be a JSON object")
    unknown = set(parameters) - set(allowed)
    if unknown:
        raise ValueError(label + " contains unsupported field(s): " + ", ".join(sorted(unknown)))
    for key, value in parameters.items():
        spec = FIELD_SPECS.get(key)
        if spec is None:
            raise ValueError("Unsupported preset parameter: " + key)
        kind = spec[0]
        if kind == "boolean":
            if type(value) is not bool:
                raise ValueError(key + " must be a boolean")
        elif kind == "enum":
            if not isinstance(value, str) or value not in spec[1]:
                raise ValueError(key + " has an unsupported value")
        elif kind == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(key + " must be an integer")
            if value < spec[1] or value > spec[2]:
                raise ValueError(key + " is outside the supported range")
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(key + " must be numeric")
            number = float(value)
            if not math.isfinite(number) or number < spec[1] or number > spec[2]:
                raise ValueError(key + " is outside the supported finite range")
    return dict(parameters)


def _validate_geometry(geometry, minimum_points=2):
    if geometry is None:
        return None
    if not isinstance(geometry, dict) or set(geometry) - {"points", "cyclic"}:
        raise ValueError("Preset geometry must contain only points and cyclic")
    points = geometry.get("points")
    cyclic = geometry.get("cyclic", False)
    if type(cyclic) is not bool:
        raise ValueError("Geometry cyclic must be a boolean")
    if not isinstance(points, list) or len(points) < minimum_points or len(points) > 4096:
        raise ValueError("Preset geometry needs %d to 4096 control points" % minimum_points)
    normalized = []
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) not in (2, 3):
            raise ValueError("Each preset geometry point must have two or three coordinates")
        values = [float(value) for value in point]
        if any(not math.isfinite(value) or abs(value) > 1000000.0 for value in values):
            raise ValueError("Preset geometry contains an invalid coordinate")
        if len(values) == 2:
            values.append(0.0)
        normalized.append(values)
    if cyclic and len(normalized) < 3:
        raise ValueError("Closed preset geometry needs at least three points")
    return {"points": normalized, "cyclic": cyclic}


def validate_preset(preset):
    """Validate and normalize a JSON preset without evaluating arbitrary code."""
    if not isinstance(preset, dict):
        raise ValueError("A preset must be a JSON object")
    if preset.get("format") != PRESET_FORMAT:
        raise ValueError("Unsupported terrain preset format")
    if preset.get("schema_version") != PRESET_SCHEMA_VERSION:
        raise ValueError("Unsupported terrain preset schema version")
    preset_id = preset.get("id")
    if not isinstance(preset_id, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", preset_id):
        raise ValueError("Preset ID must contain only letters, numbers, dots, underscores or hyphens")
    category = preset.get("category")
    if category not in CATEGORY_IDS:
        raise ValueError("Unsupported terrain preset category")
    name = str(preset.get("name", "")).strip()
    if not name or len(name) > 96:
        raise ValueError("Preset name must contain 1 to 96 characters")
    description = str(preset.get("description", "")).strip()
    author = str(preset.get("author", "")).strip()
    if len(description) > 1000 or len(author) > 120:
        raise ValueError("Preset description or author exceeds its supported length")
    tags = preset.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 24 or any(
        not isinstance(tag, str) or not tag.strip() or len(tag) > 40 for tag in tags
    ):
        raise ValueError("Preset tags must be up to 24 short non-empty strings")

    payload = preset.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("Preset payload must be a JSON object")
    unknown = set(payload) - CATEGORY_PAYLOAD_KEYS[category]
    required = {
        "MOUNTAIN_FORMATION": {"kind", "parameters", "geometry"},
        "RIVER_CONFIGURATION": {"parameters"},
        "LAKE_CONFIGURATION": {"region_parameters", "geometry"},
        "REGIONAL_TERRAIN": {"region_parameters", "geometry"},
        "BIOME_CONFIGURATION": {"parameters"},
        "ENVIRONMENT_COLLECTION": {"asset_keys"},
        "CAVE_CONFIGURATION": {"parameters"},
        "MATERIAL_PROFILE": {"palette"},
    }[category]
    if unknown or required - set(payload):
        missing = required - set(payload)
        raise ValueError(
            "Invalid %s payload%s%s" % (
                category.replace("_", " ").title(),
                "; missing " + ", ".join(sorted(missing)) if missing else "",
                "; unknown " + ", ".join(sorted(unknown)) if unknown else "",
            )
        )

    normalized_payload = dict(payload)
    if category == "MOUNTAIN_FORMATION":
        kind = payload["kind"]
        if not isinstance(kind, str) or kind not in LANDFORM_KINDS:
            raise ValueError("Unsupported mountain formation type")
        normalized_payload["parameters"] = _validate_parameter_map(
            payload["parameters"], CATEGORY_PARAMETER_KEYS[category], "Mountain parameters"
        )
        geometry = _validate_geometry(payload["geometry"], 2)
        if geometry is None:
            raise ValueError("Mountain formation presets require guide geometry")
        if geometry["cyclic"] != (kind in {"MASSIF", "PLATEAU", "VOLCANO"}):
            raise ValueError("Mountain guide closure does not match the selected formation type")
        normalized_payload["geometry"] = geometry
    elif category in {"LAKE_CONFIGURATION", "REGIONAL_TERRAIN"}:
        allowed = CATEGORY_PARAMETER_KEYS[category]
        normalized_payload["region_parameters"] = _validate_parameter_map(
            payload["region_parameters"], allowed, "Region parameters"
        )
        geometry = _validate_geometry(payload["geometry"], 3)
        if geometry is None or not geometry["cyclic"]:
            raise ValueError("Region presets require a closed polygon boundary")
        if category == "LAKE_CONFIGURATION" and normalized_payload["region_parameters"].get("feature_type", "LAKE") != "LAKE":
            raise ValueError("Lake configuration presets must use the LAKE feature type")
    elif category in {"RIVER_CONFIGURATION", "BIOME_CONFIGURATION", "CAVE_CONFIGURATION"}:
        normalized_payload["parameters"] = _validate_parameter_map(
            payload["parameters"], CATEGORY_PARAMETER_KEYS[category], category.replace("_", " ").title()
        )
    elif category == "ENVIRONMENT_COLLECTION":
        from .environment import ASSET_CATALOG
        asset_keys = payload["asset_keys"]
        if (not isinstance(asset_keys, list) or not asset_keys
                or len(asset_keys) > len(ASSET_CATALOG)
                or any(not isinstance(key, str) or key not in ASSET_CATALOG for key in asset_keys)
                or len(set(asset_keys)) != len(asset_keys)):
            raise ValueError("Environmental collection must contain unique supported asset keys")
        normalized_payload["asset_keys"] = sorted(asset_keys)
        parameters = payload.get("parameters", {})
        normalized_payload["parameters"] = _validate_parameter_map(
            parameters, CATEGORY_PARAMETER_KEYS[category], "Environment parameters"
        )
    elif category == "MATERIAL_PROFILE":
        from .materials import validate_palette
        normalized_payload["palette"] = validate_palette(payload["palette"])

    result = {
        "format": PRESET_FORMAT,
        "schema_version": PRESET_SCHEMA_VERSION,
        "id": preset_id,
        "category": category,
        "name": name,
        "description": description,
        "author": author,
        "tags": list(tags),
        "payload": normalized_payload,
    }
    created = preset.get("created_utc")
    if created is not None:
        if not isinstance(created, str) or len(created) > 64:
            raise ValueError("Preset creation timestamp is invalid")
        result["created_utc"] = created
    json.dumps(result, sort_keys=True, allow_nan=False)
    return result


def create_preset(category, name, payload, description="", author="", tags=None, preset_id=None):
    return validate_preset({
        "format": PRESET_FORMAT,
        "schema_version": PRESET_SCHEMA_VERSION,
        "id": preset_id or new_preset_id(),
        "category": category,
        "name": name,
        "description": description,
        "author": author,
        "tags": list(tags or []),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
    })


def load_preset_json(path):
    with open(path, "r", encoding="utf-8") as stream:
        return validate_preset(json.load(stream))


def write_preset_json(path, preset):
    normalized = validate_preset(preset)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(normalized, stream, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        stream.write("\n")
    os.replace(temporary, path)
    return normalized


def load_builtin_catalog(path):
    with open(path, "r", encoding="utf-8") as stream:
        catalog = json.load(stream)
    if (not isinstance(catalog, dict) or catalog.get("format") != LIBRARY_FORMAT
            or catalog.get("schema_version") != PRESET_SCHEMA_VERSION
            or not isinstance(catalog.get("presets"), list)):
        raise ValueError("Built-in preset catalog has an unsupported format")
    presets = [validate_preset(item) for item in catalog["presets"]]
    ids = [item["id"] for item in presets]
    if len(ids) != len(set(ids)):
        raise ValueError("Built-in preset catalog contains duplicate IDs")
    return presets


def list_user_preset_paths(root):
    result = []
    if not os.path.isdir(root):
        return result
    for category in sorted(os.listdir(root)):
        category_path = os.path.join(root, category)
        if category not in CATEGORY_IDS or not os.path.isdir(category_path):
            continue
        for filename in sorted(os.listdir(category_path)):
            if filename.lower().endswith(".json") and not filename.startswith("."):
                result.append(os.path.join(category_path, filename))
    return result


def load_all_presets(builtin_path, user_root):
    presets = load_builtin_catalog(builtin_path)
    builtin_ids = {item["id"] for item in presets}
    user_presets = [load_preset_json(path) for path in list_user_preset_paths(user_root)]
    user_ids = [item["id"] for item in user_presets]
    if len(user_ids) != len(set(user_ids)) or builtin_ids.intersection(user_ids):
        raise ValueError("User preset library contains duplicate preset IDs")
    presets.extend(user_presets)
    return sorted(presets, key=lambda item: (
        item["category"], item["name"].casefold(), item["id"]
    ))


def save_user_preset(root, preset):
    normalized = validate_preset(preset)
    if not normalized["id"].startswith("user_"):
        normalized["id"] = new_preset_id()
    category_dir = os.path.join(root, normalized["category"])
    filename = slugify(normalized["name"]) + "_" + normalized["id"][-8:] + ".json"
    path = os.path.join(category_dir, filename)
    write_preset_json(path, normalized)
    return path, normalized


def find_user_preset_path(root, preset_id):
    if not isinstance(preset_id, str) or not preset_id.startswith("user_"):
        return None
    for path in list_user_preset_paths(root):
        try:
            if load_preset_json(path)["id"] == preset_id:
                return path
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return None


def delete_user_preset(root, preset_id):
    path = find_user_preset_path(root, preset_id)
    if path is None:
        raise ValueError("The selected preset is built in or no longer exists")
    os.remove(path)
    return path
