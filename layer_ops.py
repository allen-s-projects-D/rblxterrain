# SPDX-License-Identifier: MIT
"""Blender UI data and persistence for the non-destructive terrain layer stack."""
import json
import re
import uuid
from datetime import datetime, timezone

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from .rblxterrain.layers import DEFAULT_LAYER_STACK, LAYER_TYPES


_KIND_ITEMS = tuple(
    (kind, data["label"], "%s procedural layer" % data["category"].title())
    for kind, data in LAYER_TYPES.items()
)
_BLEND_ITEMS = (
    ("MIX", "Mix", "Blend the candidate result with the accumulated terrain"),
    ("MAX", "Maximum", "Only apply upward changes from this layer"),
    ("MIN", "Minimum", "Only apply downward changes from this layer"),
    ("SUBTRACT", "Subtract", "Subtract the magnitude of this layer's elevation change"),
)
_MASK_ITEMS = (
    ("NONE", "No Mask", "Apply across the complete terrain field"),
    ("INCLUDE", "Include Regions", "Apply only inside the named World Designer regions"),
    ("EXCLUDE", "Exclude Regions", "Apply everywhere except the named World Designer regions"),
)

LAYER_FIELDS = (
    "layer_id", "name", "kind", "enabled", "opacity", "blend_mode", "mask_mode",
    "mask_regions", "use_scene_settings", "strength", "frequency",
    "iterations", "rain", "sediment_capacity", "deposition", "inertia",
    "evaporation", "minimum_slope", "threshold", "river_strength",
    "talus", "thermal_iterations",
    "thermal_strength", "seed_offset", "landmass", "continent_scale",
    "continent_power", "macro_amplitude", "hills_amplitude",
    "detail_amplitude", "temperature_offset", "moisture_offset",
)

VERSIONED_SCENE_PROPERTIES = (
    "width", "depth", "world_span", "origin_x", "origin_y", "height",
    "ocean_depth", "sea_level_y", "resolution", "seed", "region_profile",
    "biome", "landmass", "continent_scale", "continent_power",
    "warp_strength", "macro_amplitude", "hills_amplitude", "detail_amplitude",
    "mountain_amplitude", "mountain_scale", "mountain_ridge_width",
    "range_angle", "range_frequency", "valley_strength", "plateau_strength",
    "terrace_steps", "coastal_shelf", "edge_falloff", "erosion_iterations",
    "erosion_rain", "erosion_inertia", "erosion_evaporation",
    "erosion_min_slope", "erosion_capacity", "erosion_deposition",
    "river_strength", "river_threshold", "thermal_iterations",
    "thermal_talus", "thermal_strength", "biome_temperature_offset",
    "biome_moisture_offset", "scree_enabled", "scree_iterations",
    "scree_talus_angle_degrees", "scree_strength",
    "reference_blend_strength", "reference_height_scale",
    "reference_elevation_offset_studs",
)
VERSION_TEXT_PREFIX = "RBLX_TerrainLayerVersion_"
VERSION_SCHEMA = 1


class RBLX_PG_TerrainLayer(bpy.types.PropertyGroup):
    layer_id: StringProperty(name="Layer ID", default="")
    name: StringProperty(name="Layer Name", default="Terrain Layer")
    kind: EnumProperty(name="Layer Type", items=_KIND_ITEMS, default="CONTINENTAL_MOUNTAINS")
    enabled: BoolProperty(name="Enabled", default=True)
    opacity: FloatProperty(name="Opacity", default=1.0, min=0.0, max=1.0)
    blend_mode: EnumProperty(name="Blend Mode", items=_BLEND_ITEMS, default="MIX")
    mask_mode: EnumProperty(name="Region Mask", items=_MASK_ITEMS, default="NONE")
    mask_regions: StringProperty(
        name="Region Names",
        description="Comma-separated exact World Designer region object names",
        default="",
    )
    use_scene_settings: BoolProperty(
        name="Use Global Settings",
        description="Use the current terrain settings for this layer instead of its custom parameters",
        default=True,
    )

    strength: FloatProperty(name="Strength", default=1.0, min=0.0, max=8.0)
    frequency: FloatProperty(name="Frequency", default=1.0, min=0.05, max=16.0)
    iterations: IntProperty(name="Iterations", default=2500, min=0, max=200000)
    rain: FloatProperty(name="Rain", default=0.035, min=0.001, max=0.2)
    sediment_capacity: FloatProperty(name="Sediment Capacity", default=3.0, min=0.1, max=10.0)
    deposition: FloatProperty(name="Deposition", default=0.3, min=0.0, max=1.0)
    inertia: FloatProperty(name="Droplet Inertia", default=0.32, min=0.0, max=0.95)
    evaporation: FloatProperty(name="Water Evaporation", default=0.015, min=0.0, max=0.95)
    minimum_slope: FloatProperty(name="Minimum Slope", default=0.01, min=0.0001, max=0.25)
    threshold: FloatProperty(name="Drainage Threshold", default=0.002, min=0.0001, max=0.1)
    river_strength: FloatProperty(name="River Carving Strength", default=0.025, min=0.0, max=0.2)
    talus: FloatProperty(name="Talus Threshold", default=0.035, min=0.0, max=0.5)
    thermal_iterations: IntProperty(name="Thermal Passes", default=2, min=0, max=100)
    thermal_strength: FloatProperty(name="Thermal Strength", default=0.18, min=0.0, max=1.0)
    seed_offset: IntProperty(name="Seed Offset", default=0, min=-2147483647, max=2147483647)

    landmass: FloatProperty(name="Land Coverage", default=0.48, min=0.05, max=1.0)
    continent_scale: FloatProperty(name="Continent Scale", default=1.25, min=0.1, max=8.0)
    continent_power: FloatProperty(name="Continent Shape", default=1.7, min=0.2, max=4.0)
    macro_amplitude: FloatProperty(name="Macro Relief", default=0.42, min=0.0, max=1.5)
    hills_amplitude: FloatProperty(name="Hill Relief", default=0.11, min=0.0, max=0.8)
    detail_amplitude: FloatProperty(name="Surface Detail", default=0.018, min=0.0, max=0.2)
    temperature_offset: FloatProperty(name="Temperature Bias", default=0.0, min=-0.5, max=0.5)
    moisture_offset: FloatProperty(name="Moisture Bias", default=0.0, min=-0.5, max=0.5)


class RBLX_UL_TerrainLayers(bpy.types.UIList):
    bl_idname = "RBLX_UL_terrain_layers"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index=0, flt_flag=0):
        if self.layout_type in {"DEFAULT", "COMPACT"}:
            row = layout.row(align=True)
            if item.kind == "BASE_LANDMASS":
                row.label(text="", icon="CHECKBOX_HLT")
            else:
                row.prop(item, "enabled", text="")
            row.prop(item, "name", text="", emboss=False, icon="NODETREE")
            row.label(text=LAYER_TYPES[item.kind]["category"].title())
        elif self.layout_type == "GRID":
            layout.alignment = "CENTER"
            layout.label(text="", icon="NODETREE")


def ensure_default_layer_stack(settings):
    """Create the example stack once for scenes created before layer support."""
    if len(settings.layers):
        return False
    for spec in DEFAULT_LAYER_STACK:
        layer = settings.layers.add()
        for key, value in spec.items():
            setattr(layer, key, value)
        layer.layer_id = uuid.uuid4().hex
        layer.opacity = 1.0
        layer.blend_mode = "MIX"
        layer.mask_mode = "NONE"
    settings.layer_active_index = 0
    return True


def serialize_layer(layer):
    return {field: getattr(layer, field) for field in LAYER_FIELDS}


def serialize_layer_stack(settings):
    return [serialize_layer(layer) for layer in settings.layers]


def replace_layer_stack(settings, specifications):
    settings.layers.clear()
    for source in specifications:
        spec = dict(source)
        layer = settings.layers.add()
        for field in LAYER_FIELDS:
            if field in spec:
                setattr(layer, field, spec[field])
        if not layer.layer_id:
            layer.layer_id = uuid.uuid4().hex
    settings.layer_active_index = min(
        max(0, int(settings.layer_active_index)),
        max(0, len(settings.layers) - 1),
    )


def _version_text_name(name):
    token = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name).strip()).strip("._-")
    if not token:
        raise ValueError("Enter a non-empty layer version name")
    return VERSION_TEXT_PREFIX + token


def save_layer_version(settings, scene, name):
    text_name = _version_text_name(name)
    if bpy.data.texts.get(text_name) is not None:
        raise ValueError("A layer version named '%s' already exists; choose a different name" % name)
    ensure_default_layer_stack(settings)
    from .rblxterrain.layers import validate_layer_stack
    specifications = serialize_layer_stack(settings)
    validate_layer_stack(specifications)
    snapshot = {
        "schema_version": VERSION_SCHEMA,
        "name": str(name).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "active_index": int(settings.layer_active_index),
        "layers": specifications,
        "scene_settings": {
            key: getattr(settings, key)
            for key in VERSIONED_SCENE_PROPERTIES
            if hasattr(settings, key)
        },
    }
    text_block = bpy.data.texts.new(text_name)
    text_block.use_fake_user = True
    text_block.write(json.dumps(snapshot, sort_keys=True, indent=2, allow_nan=False))
    return text_name


def restore_layer_version(settings, name):
    text_name = _version_text_name(name)
    text_block = bpy.data.texts.get(text_name)
    if text_block is None:
        raise ValueError("Layer version '%s' was not found in this Blender project" % name)
    try:
        snapshot = json.loads(text_block.as_string())
    except (TypeError, ValueError) as exc:
        raise ValueError("The saved layer version is not valid JSON: %s" % exc)
    if snapshot.get("schema_version") != VERSION_SCHEMA:
        raise ValueError("Unsupported terrain layer version schema")
    layers = snapshot.get("layers")
    if not isinstance(layers, list):
        raise ValueError("Saved layer version has no valid layer list")
    from .rblxterrain.layers import validate_layer_stack
    validate_layer_stack(layers)
    for key, value in snapshot.get("scene_settings", {}).items():
        if key in VERSIONED_SCENE_PROPERTIES and hasattr(settings, key):
            setattr(settings, key, value)
    replace_layer_stack(settings, layers)
    settings.layer_active_index = min(
        max(0, int(snapshot.get("active_index", 0))),
        max(0, len(settings.layers) - 1),
    )
    settings.layer_version_name = str(snapshot.get("name", name))
    return len(layers)


def _schedule_auto_regeneration(context):
    try:
        from .operators import schedule_auto_regeneration_for_scene
        schedule_auto_regeneration_for_scene(context.scene)
    except (ImportError, AttributeError, RuntimeError):
        return


def _report_error(operator, callback):
    try:
        return callback()
    except (ValueError, TypeError, RuntimeError, KeyError) as exc:
        operator.report({"ERROR"}, str(exc))
        return None


class RBLX_OT_add_terrain_layer(bpy.types.Operator):
    bl_idname = "rblx_terrain.add_terrain_layer"
    bl_label = "Add Procedural Layer"
    bl_options = {"REGISTER", "UNDO"}

    kind: EnumProperty(name="Layer Type", items=_KIND_ITEMS, default="CONTINENTAL_MOUNTAINS")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        self.layout.prop(self, "kind")

    def execute(self, context):
        settings = context.scene.rblx_terrain
        ensure_default_layer_stack(settings)
        if self.kind == "BASE_LANDMASS":
            self.report({"ERROR"}, "The stack already has its required Base Landmass layer")
            return {"CANCELLED"}
        layer = settings.layers.add()
        layer.kind = self.kind
        layer.name = LAYER_TYPES[self.kind]["label"]
        layer.layer_id = uuid.uuid4().hex
        layer.enabled = True
        layer.use_scene_settings = True
        layer.opacity = 1.0
        settings.layer_active_index = len(settings.layers) - 1
        _schedule_auto_regeneration(context)
        self.report({"INFO"}, "Added %s layer" % layer.name)
        return {"FINISHED"}


class RBLX_OT_duplicate_terrain_layer(bpy.types.Operator):
    bl_idname = "rblx_terrain.duplicate_terrain_layer"
    bl_label = "Duplicate Layer"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        index = int(settings.layer_active_index)
        if not 0 <= index < len(settings.layers):
            self.report({"ERROR"}, "Select a terrain layer to duplicate")
            return {"CANCELLED"}
        source = settings.layers[index]
        if source.kind == "BASE_LANDMASS":
            self.report({"ERROR"}, "The Base Landmass layer is unique and cannot be duplicated")
            return {"CANCELLED"}
        duplicate = settings.layers.add()
        spec = serialize_layer(source)
        spec["layer_id"] = uuid.uuid4().hex
        spec["name"] = source.name + " Copy"
        for field, value in spec.items():
            setattr(duplicate, field, value)
        settings.layers.move(len(settings.layers) - 1, index + 1)
        settings.layer_active_index = index + 1
        _schedule_auto_regeneration(context)
        return {"FINISHED"}


class RBLX_OT_remove_terrain_layer(bpy.types.Operator):
    bl_idname = "rblx_terrain.remove_terrain_layer"
    bl_label = "Remove Layer"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        index = int(settings.layer_active_index)
        if not 0 <= index < len(settings.layers):
            self.report({"ERROR"}, "Select a terrain layer to remove")
            return {"CANCELLED"}
        if settings.layers[index].kind == "BASE_LANDMASS":
            self.report({"ERROR"}, "The Base Landmass layer cannot be removed")
            return {"CANCELLED"}
        settings.layers.remove(index)
        settings.layer_active_index = min(index, len(settings.layers) - 1)
        _schedule_auto_regeneration(context)
        return {"FINISHED"}


class RBLX_OT_move_terrain_layer(bpy.types.Operator):
    bl_idname = "rblx_terrain.move_terrain_layer"
    bl_label = "Reorder Terrain Layer"
    bl_options = {"REGISTER", "UNDO"}

    direction: EnumProperty(
        name="Direction",
        items=(("UP", "Move Up", "Move layer earlier in the stack"),
               ("DOWN", "Move Down", "Move layer later in the stack")),
    )

    def execute(self, context):
        settings = context.scene.rblx_terrain
        index = int(settings.layer_active_index)
        if not 0 <= index < len(settings.layers):
            return {"CANCELLED"}
        if settings.layers[index].kind == "BASE_LANDMASS":
            return {"CANCELLED"}
        target = index - 1 if self.direction == "UP" else index + 1
        if target <= 0 or target >= len(settings.layers):
            return {"CANCELLED"}
        settings.layers.move(index, target)
        settings.layer_active_index = target
        _schedule_auto_regeneration(context)
        return {"FINISHED"}


class RBLX_OT_save_terrain_layer_version(bpy.types.Operator):
    bl_idname = "rblx_terrain.save_layer_version"
    bl_label = "Save Layer Version"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        try:
            name = save_layer_version(settings, context.scene, settings.layer_version_name)
            self.report({"INFO"}, "Saved terrain layer version: " + name[len(VERSION_TEXT_PREFIX):])
            return {"FINISHED"}
        except (ValueError, TypeError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_restore_terrain_layer_version(bpy.types.Operator):
    bl_idname = "rblx_terrain.restore_layer_version"
    bl_label = "Restore Layer Version"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        try:
            count = restore_layer_version(settings, settings.layer_version_name)
            _schedule_auto_regeneration(context)
            self.report({"INFO"}, "Restored %d terrain layer(s)" % count)
            return {"FINISHED"}
        except (ValueError, TypeError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


CLASSES = (
    RBLX_PG_TerrainLayer,
    RBLX_UL_TerrainLayers,
    RBLX_OT_add_terrain_layer,
    RBLX_OT_duplicate_terrain_layer,
    RBLX_OT_remove_terrain_layer,
    RBLX_OT_move_terrain_layer,
    RBLX_OT_save_terrain_layer_version,
    RBLX_OT_restore_terrain_layer_version,
)
