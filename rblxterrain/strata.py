# SPDX-License-Identifier: MIT
"""Biome-dependent subsurface material stratigraphy for Roblox voxel exports."""

_DEFAULT_PROFILES = {
    "GRASSLAND": ("Ground", "Sandstone", "Limestone", "Rock"),
    "TEMPERATE_FOREST": ("Ground", "Limestone", "Sandstone", "Rock"),
    "WETLAND": ("Mud", "Ground", "Limestone", "Rock"),
    "DESERT": ("Sandstone", "Sandstone", "Limestone", "Rock"),
    "TROPICAL_FOREST": ("Ground", "Mud", "Limestone", "Rock"),
    "ALPINE": ("Ground", "Rock", "Basalt", "Basalt"),
    "TUNDRA": ("Ground", "Ground", "Rock", "Basalt"),
    "VOLCANIC": ("Basalt", "Basalt", "CrackedLava", "Basalt"),
    "COASTAL": ("Sandstone", "Sandstone", "Limestone", "Rock"),
}


def build_strata_profiles(palette, topsoil_depth_studs=8.0, subsoil_depth_studs=32.0):
    """Create validated depth bands, replacing unavailable keys with solid fallbacks.

    The surface voxel remains controlled by the colormap. The first subsurface
    band starts below four studs so the surface read-back contract is unchanged.
    """
    topsoil = float(topsoil_depth_studs)
    subsoil = float(subsoil_depth_studs)
    if topsoil < 4.0 or subsoil < 4.0:
        raise ValueError("Topsoil and subsoil depths must each be at least 4 studs")
    if topsoil > 256.0 or subsoil > 512.0:
        raise ValueError("Topsoil or subsoil depth exceeds the supported geology range")
    available = {entry["name"] for entry in palette.get("materials", [])}
    fallback = next(
        (name for name in ("Ground", "Rock", "Grass", "Basalt") if name in available),
        next((name for name in sorted(available) if name not in ("Air", "Water")), None),
    )
    if fallback is None:
        raise ValueError("Palette needs a solid material for subsurface strata")
    profiles = {}
    for biome, names in _DEFAULT_PROFILES.items():
        selected = [name if name in available else fallback for name in names]
        profiles[biome] = [
            {"max_depth_studs": 4.0, "material": None, "layer": "surface"},
            {"max_depth_studs": topsoil, "material": selected[0], "layer": "topsoil"},
            {"max_depth_studs": topsoil + subsoil, "material": selected[1], "layer": "subsoil"},
            {"max_depth_studs": topsoil + subsoil * 3.0, "material": selected[2], "layer": "fractured"},
            {"max_depth_studs": 1.0e9, "material": selected[3], "layer": "bedrock"},
        ]
    return profiles


def material_for_depth(profile, depth_studs, surface_material=None):
    """Return the solid material appropriate to depth below the terrain surface."""
    depth = float(depth_studs)
    if depth < 0:
        raise ValueError("Subsurface depth cannot be negative")
    if not profile:
        return surface_material
    for layer in profile:
        if depth <= float(layer["max_depth_studs"]):
            material = layer.get("material")
            return surface_material if material is None else material
    material = profile[-1].get("material")
    return surface_material if material is None else material


def strata_layer_for_depth(profile, depth_studs):
    """Return a stable layer label for diagnostics and tests."""
    depth = float(depth_studs)
    for layer in profile or ():
        if depth <= float(layer["max_depth_studs"]):
            return str(layer["layer"])
    return str(profile[-1]["layer"]) if profile else "surface"
