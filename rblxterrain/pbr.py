# SPDX-License-Identifier: MIT
"""Deterministic palette-driven PBR texture maps for Roblox MeshParts."""
import math

TEXTURE_MAX_DIMENSION = 256
PBR_MAP_NAMES = ("normal", "roughness", "metalness")
MATERIAL_DEFAULTS = {
    "Air": {"roughness": 1.0, "metalness": 0.0, "normal_strength": 0.0},
    "Water": {"roughness": 0.18, "metalness": 0.0, "normal_strength": 0.08},
    "Grass": {"roughness": 0.9, "metalness": 0.0, "normal_strength": 0.34},
    "LeafyGrass": {"roughness": 0.88, "metalness": 0.0, "normal_strength": 0.32},
    "Ground": {"roughness": 0.94, "metalness": 0.0, "normal_strength": 0.23},
    "Mud": {"roughness": 0.92, "metalness": 0.0, "normal_strength": 0.24},
    "Sand": {"roughness": 0.96, "metalness": 0.0, "normal_strength": 0.18},
    "Rock": {"roughness": 0.84, "metalness": 0.0, "normal_strength": 0.62},
    "Basalt": {"roughness": 0.76, "metalness": 0.0, "normal_strength": 0.64},
    "Sandstone": {"roughness": 0.86, "metalness": 0.0, "normal_strength": 0.48},
    "Limestone": {"roughness": 0.82, "metalness": 0.0, "normal_strength": 0.45},
    "Slate": {"roughness": 0.8, "metalness": 0.0, "normal_strength": 0.44},
    "Concrete": {"roughness": 0.86, "metalness": 0.0, "normal_strength": 0.3},
    "Asphalt": {"roughness": 0.8, "metalness": 0.0, "normal_strength": 0.18},
    "Pavement": {"roughness": 0.78, "metalness": 0.0, "normal_strength": 0.2},
    "Cobblestone": {"roughness": 0.88, "metalness": 0.0, "normal_strength": 0.6},
    "Brick": {"roughness": 0.84, "metalness": 0.0, "normal_strength": 0.42},
    "WoodPlanks": {"roughness": 0.76, "metalness": 0.0, "normal_strength": 0.32},
    "Snow": {"roughness": 0.84, "metalness": 0.0, "normal_strength": 0.12},
    "Glacier": {"roughness": 0.48, "metalness": 0.0, "normal_strength": 0.12},
    "Ice": {"roughness": 0.22, "metalness": 0.0, "normal_strength": 0.08},
    "Salt": {"roughness": 0.9, "metalness": 0.0, "normal_strength": 0.14},
    "CrackedLava": {"roughness": 0.72, "metalness": 0.0, "normal_strength": 0.58},
}
DEFAULT_PBR = {"roughness": 0.84, "metalness": 0.0, "normal_strength": 0.28}


def validate_pbr_settings(settings):
    """Return validated roughness, metalness and normal-strength overrides."""
    if settings is None:
        return {}
    if not isinstance(settings, dict):
        raise ValueError("PBR material settings must be an object")
    allowed = {"roughness", "metalness", "normal_strength"}
    unknown = set(settings) - allowed
    if unknown:
        raise ValueError("Unknown PBR material setting(s): %s" % ", ".join(sorted(unknown)))
    result = {}
    for name, value in settings.items():
        if isinstance(value, bool):
            raise ValueError("PBR %s must be a finite number from 0 to 1" % name)
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError("PBR %s must be a finite number from 0 to 1" % name)
        if not math.isfinite(number) or not 0.0 <= number <= 1.0:
            raise ValueError("PBR %s must be a finite number from 0 to 1" % name)
        result[name] = number
    return result


def _lattice_noise(x, z, salt):
    """Smooth deterministic value noise in the range -1..1."""
    x0, z0 = math.floor(x), math.floor(z)
    tx, tz = x - x0, z - z0
    tx = tx * tx * (3.0 - 2.0 * tx)
    tz = tz * tz * (3.0 - 2.0 * tz)

    def value(ix, iz):
        n = (int(ix) * 374761393 + int(iz) * 668265263 + int(salt) * 1442695041) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        n ^= n >> 16
        return (n / 2147483647.5) - 1.0

    a = value(x0, z0) * (1.0 - tx) + value(x0 + 1, z0) * tx
    b = value(x0, z0 + 1) * (1.0 - tx) + value(x0 + 1, z0 + 1) * tx
    return a * (1.0 - tz) + b * tz


def _material_salt(name):
    return sum((index + 1) * ord(character) for index, character in enumerate(name))


def _settings_for(name, overrides):
    values = dict(MATERIAL_DEFAULTS.get(name, DEFAULT_PBR))
    values.update(validate_pbr_settings(overrides.get(name, {})))
    return values


def build_pbr_paint_grid(primary_material_ids, secondary_material_ids,
                          blend_weights, palette):
    """Build a paintable RGBA grid encoding palette-derived PBR defaults.

    RGB stores roughness, metalness and normal strength respectively. Values
    are encoded as Blender-linear color channels so the visible Vertex Paint
    color picker can be used as a normalized numeric editor.
    """
    from .materials import srgb_channel_to_linear

    materials = palette.get("materials", []) if isinstance(palette, dict) else palette
    if not isinstance(materials, (list, tuple)) or not materials:
        raise ValueError("PBR paint defaults require a non-empty material palette")
    names = [str(item.get("name", "")) for item in materials]
    if any(not name for name in names):
        raise ValueError("PBR paint palette contains an unnamed material")
    overrides = {
        name: item.get("pbr", {})
        for name, item in zip(names, materials)
    }
    # Resolve each palette entry once. Terrain authoring grids can contain
    # hundreds of thousands of samples, so doing dictionary validation inside
    # the vertex loop would make a simple attribute build disproportionately
    # expensive.
    table = [
        tuple(
            _settings_for(name, overrides)[key]
            for key in ("roughness", "metalness", "normal_strength")
        )
        for name in names
    ]
    try:
        import numpy as np
        primary = np.asarray(primary_material_ids, dtype=np.intp)
        secondary = np.asarray(secondary_material_ids, dtype=np.intp)
        weights = np.asarray(blend_weights, dtype=np.float32)
        if (
            primary.ndim != 2 or primary.size < 1
            or secondary.shape != primary.shape or weights.shape != primary.shape
        ):
            raise ValueError("PBR material ID and blend grids must be matching 2D arrays")
        if (
            np.any(primary < 0) or np.any(primary >= len(names))
            or np.any(secondary < 0) or np.any(secondary >= len(names))
        ):
            raise ValueError("PBR surface material ID is outside the active palette")
        if not np.isfinite(weights).all() or np.any(weights < 0.0) or np.any(weights > 0.5):
            raise ValueError("PBR surface blend weight must be finite and from 0 to 0.5")
        settings = np.asarray(table, dtype=np.float32)
        values = (
            settings[primary] * (1.0 - weights[:, :, None])
            + settings[secondary] * weights[:, :, None]
        )
        values = np.clip(values, 0.0, 1.0)
        encoded = np.where(
            values <= 0.04045,
            values / 12.92,
            ((values + 0.055) / 1.055) ** 2.4,
        )
        result = np.ones((*primary.shape, 4), dtype=np.float32)
        result[:, :, :3] = encoded
        return result
    except ImportError:
        rows = len(primary_material_ids)
        if rows < 1 or len(secondary_material_ids) != rows or len(blend_weights) != rows:
            raise ValueError("PBR material ID and blend grids must have matching rows")
        result = []
        for y in range(rows):
            width = len(primary_material_ids[y])
            if (width < 1 or len(secondary_material_ids[y]) != width
                    or len(blend_weights[y]) != width):
                raise ValueError("PBR material ID and blend grids must be rectangular and match")
            row = []
            for x in range(width):
                primary_id = int(primary_material_ids[y][x])
                secondary_id = int(secondary_material_ids[y][x])
                weight = float(blend_weights[y][x])
                if not 0 <= primary_id < len(names) or not 0 <= secondary_id < len(names):
                    raise ValueError("PBR surface material ID is outside the active palette")
                if not math.isfinite(weight) or not 0.0 <= weight <= 0.5:
                    raise ValueError("PBR surface blend weight must be finite and from 0 to 0.5")
                values = tuple(
                    table[primary_id][index] * (1.0 - weight)
                    + table[secondary_id][index] * weight
                    for index in range(3)
                )
                row.append(tuple(srgb_channel_to_linear(value) for value in values) + (1.0,))
            result.append(row)
        return result


def bake_pbr_texture_maps(material_names, samples_x, samples_z, world_positions,
                          material_overrides=None, max_dimension=TEXTURE_MAX_DIMENSION,
                          secondary_material_names=None, blend_weights=None,
                          pbr_paint_colors=None):
    """Bake aligned tangent-space normal, roughness and metalness RGBA8 maps.

    The regular terrain UV convention is U=+world X and V=-world Z. Normal
    channels therefore encode tangent X, tangent V, and the surface normal.
    Procedural micro-relief is world-coordinate deterministic, so adjoining
    chunks sample the same pattern at shared world positions.
    """
    nx, nz = int(samples_x), int(samples_z)
    if nx < 2 or nz < 2 or len(material_names) != nx * nz or len(world_positions) != nx * nz:
        raise ValueError("PBR baking requires matching material and world-position grids")
    limit = int(max_dimension)
    if limit < 2 or limit > 1024:
        raise ValueError("PBR texture maximum dimension must be from 2 to 1024")
    positions = []
    for position in world_positions:
        if len(position) != 3:
            raise ValueError("PBR world positions must be XYZ triplets")
        values = tuple(float(component) for component in position)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("PBR world positions contain a non-finite component")
        positions.append(values)
    names = [str(name) for name in material_names]
    if any(not name for name in names):
        raise ValueError("PBR material names cannot be empty")
    overrides = material_overrides or {}
    secondary_names = (
        [str(name) for name in secondary_material_names]
        if secondary_material_names is not None else list(names)
    )
    weights = (
        [float(value) for value in blend_weights]
        if blend_weights is not None else [0.0] * len(names)
    )
    if len(secondary_names) != len(names) or len(weights) != len(names):
        raise ValueError("PBR secondary materials and blend weights must match the source grid")
    if any(not name for name in secondary_names):
        raise ValueError("PBR secondary material names cannot be empty")
    if any(not math.isfinite(value) or value < 0.0 or value > 0.5 for value in weights):
        raise ValueError("PBR blend weights must be finite values from zero to 0.5")
    paint_values = None
    if pbr_paint_colors is not None:
        if len(pbr_paint_colors) != len(names):
            raise ValueError("PBR paint colors must match the source material grid")
        paint_values = []
        for color in pbr_paint_colors:
            if len(color) < 3:
                raise ValueError("Each PBR paint sample needs roughness, metalness and normal strength")
            values = tuple(float(value) for value in color[:3])
            if any(not math.isfinite(value) or not 0.0 <= value <= 1.0 for value in values):
                raise ValueError("PBR paint channels must be finite values from zero to one")
            paint_values.append(values)
    settings = {
        name: _settings_for(name, overrides)
        for name in set(names + secondary_names)
    }
    if paint_values is not None:
        from .materials import linear_channel_to_srgb

    width, height = min(nx, limit), min(nz, limit)
    normal = bytearray(width * height * 4)
    roughness = bytearray(width * height * 4)
    metalness = bytearray(width * height * 4)
    pixel = 0
    frequency = 0.19
    for row in range(height):
        source_z = int(round(row * (nz - 1) / max(1, height - 1)))
        for column in range(width):
            source_x = int(round(column * (nx - 1) / max(1, width - 1)))
            source_index = source_z * nx + source_x
            name = names[source_index]
            secondary_name = secondary_names[source_index]
            weight = weights[source_index]
            first = settings[name]
            second = settings[secondary_name]
            if paint_values is None:
                material = {
                    key: first[key] * (1.0 - weight) + second[key] * weight
                    for key in ("roughness", "metalness", "normal_strength")
                }
            else:
                painted = paint_values[source_index]
                material = {
                    "roughness": linear_channel_to_srgb(painted[0]),
                    "metalness": linear_channel_to_srgb(painted[1]),
                    "normal_strength": linear_channel_to_srgb(painted[2]),
                }
            world_x, _, world_z = positions[source_index]
            salt = int(round(
                _material_salt(name) * (1.0 - weight)
                + _material_salt(secondary_name) * weight
            ))
            u, v = world_x * frequency, -world_z * frequency
            height_scale = 0.55
            du = (
                _lattice_noise((world_x + 0.5) * frequency, v, salt) -
                _lattice_noise((world_x - 0.5) * frequency, v, salt)
            ) * height_scale
            dv = (
                _lattice_noise(u, (v + 0.5) * frequency, salt) -
                _lattice_noise(u, (v - 0.5) * frequency, salt)
            ) * height_scale
            normal_x = -du * material["normal_strength"] * 3.5
            normal_y = -dv * material["normal_strength"] * 3.5
            length = math.sqrt(normal_x * normal_x + normal_y * normal_y + 1.0)
            channels = (
                max(0, min(255, int(round(127.0 + normal_x / length * 127.0)))),
                max(0, min(255, int(round(127.0 + normal_y / length * 127.0)))),
                max(0, min(255, int(round(127.0 + (1.0 / length) * 128.0)))),
                255,
            )
            rough_byte = int(round(material["roughness"] * 255.0))
            metal_byte = int(round(material["metalness"] * 255.0))
            offset = pixel * 4
            normal[offset:offset + 4] = bytes(channels)
            roughness[offset:offset + 4] = bytes((rough_byte, rough_byte, rough_byte, 255))
            metalness[offset:offset + 4] = bytes((metal_byte, metal_byte, metal_byte, 255))
            pixel += 1
    return {
        "normal": (bytes(normal), width, height),
        "roughness": (bytes(roughness), width, height),
        "metalness": (bytes(metalness), width, height),
    }
