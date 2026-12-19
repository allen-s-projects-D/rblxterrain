# SPDX-License-Identifier: MIT
"""Blender operators and Asset Browser integration for reusable terrain presets."""
import json
import math
import os
import re
import uuid

import bpy
from mathutils import Vector
from bpy.props import EnumProperty, StringProperty

from .rblxterrain.presets import (
    CATEGORY_ITEMS,
    CATEGORY_PARAMETER_KEYS,
    create_preset,
    delete_user_preset,
    find_user_preset_path,
    load_builtin_catalog,
    list_user_preset_paths,
    load_preset_json,
    new_preset_id,
    save_user_preset,
    slugify,
    validate_preset,
    write_preset_json,
)


_PRESET_ENUM_CACHE = []
_PRESET_LOAD_WARNINGS = []
_ASSET_LIBRARY_NAME = "RBLX Terrain Presets"
_ASSET_OBJECT_PREFIX = "RBLX Preset Asset "
_NAMESPACE = uuid.UUID("fa75db24-b1a7-4d60-9f39-a149a0f8b1ca")


def preset_user_root():
    root = bpy.utils.user_resource(
        "CONFIG", path="rblx_terrain_studio", create=True
    )
    if not root:
        raise RuntimeError("Blender could not resolve the RBLX Terrain Studio user configuration directory")
    os.makedirs(root, exist_ok=True)
    return root


def preset_storage_root():
    path = os.path.join(preset_user_root(), "presets")
    os.makedirs(path, exist_ok=True)
    return path


def preset_asset_library_path():
    path = os.path.join(preset_user_root(), "asset_library")
    os.makedirs(path, exist_ok=True)
    return path


def builtin_catalog_path():
    return os.path.join(os.path.dirname(__file__), "data", "terrain_presets.json")


def _presets_for_ui():
    global _PRESET_LOAD_WARNINGS
    presets = load_builtin_catalog(builtin_catalog_path())
    identifiers = {item["id"] for item in presets}
    warnings = []
    for path in list_user_preset_paths(preset_storage_root()):
        try:
            preset = load_preset_json(path)
            if preset["id"] in identifiers:
                raise ValueError("duplicate preset ID")
            identifiers.add(preset["id"])
            presets.append(preset)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            warnings.append("%s: %s" % (os.path.basename(path), exc))
    _PRESET_LOAD_WARNINGS = warnings
    return sorted(presets, key=lambda item: (
        item["category"], item["name"].casefold(), item["id"]
    ))



def _update_preset_category(settings, context):
    items = _preset_enum_items(settings, context)
    available = {item[0] for item in items}
    if settings.selected_preset not in available:
        settings.selected_preset = items[0][0] if items else ""


def _preset_enum_items(settings, _context):
    global _PRESET_ENUM_CACHE
    category = str(settings.category)
    presets = [item for item in _presets_for_ui() if item["category"] == category]
    _PRESET_ENUM_CACHE = [
        (
            item["id"],
            item["name"],
            (item["description"] or item["category"].replace("_", " ").title())[:240],
        )
        for item in presets
    ]
    if not _PRESET_ENUM_CACHE:
        _PRESET_ENUM_CACHE = [("__none__", "No presets in this category", "Import or save a preset to populate this category")]
    return _PRESET_ENUM_CACHE


def _selected_preset(settings):
    preset_id = str(settings.selected_preset)
    if not preset_id or preset_id == "__none__":
        raise ValueError("Select a preset first")
    for preset in _presets_for_ui():
        if preset["id"] == preset_id:
            return preset
    raise ValueError("The selected preset is no longer in the library; refresh the preset list")


def _set_if_supported(target, values, skip=()):
    for key, value in values.items():
        if key in skip or not hasattr(target, key):
            continue
        setattr(target, key, value)


def _capture_landform(guide):
    from .landform_ops import _guide_parameters

    if guide is None or guide.type != "CURVE" or not guide.get("rblxterrain_landform_guide", False):
        raise ValueError("Select an RBLX Terrain landform guide to save a mountain formation preset")
    props = guide.rblx_landform
    if not props.is_guide or len(guide.data.splines) != 1:
        raise ValueError("The selected mountain guide is malformed")
    spline = guide.data.splines[0]
    if spline.type == "BEZIER":
        evaluated = guide.evaluated_get(bpy.context.evaluated_depsgraph_get())
        evaluated_points = evaluated.data.splines[0].evaluated_points
        local_points = [
            Vector((point.co.x, point.co.y, point.co.z))
            for point in evaluated_points
        ]
        matrix = evaluated.matrix_world
    elif spline.type == "POLY":
        local_points = [
            Vector((point.co[0], point.co[1], point.co[2]))
            for point in spline.points
        ]
        matrix = guide.matrix_world
    else:
        raise ValueError("Only Poly and Bezier landform guides can be saved as presets")
    pivot = matrix.translation.copy()
    points = [
        [float(value) for value in (matrix @ point - pivot)]
        for point in local_points
    ]
    return {
        "kind": str(props.kind),
        "parameters": _guide_parameters(props),
        "geometry": {"points": points, "cyclic": bool(spline.use_cyclic_u)},
    }


def _capture_region(region_object, category):
    from .world_designer import _curve_world_polygon

    if (region_object is None or region_object.type != "CURVE"
            or not getattr(region_object, "rblx_world_region", None)
            or not region_object.rblx_world_region.is_region):
        raise ValueError("Select a World Designer region boundary to save this preset")
    props = region_object.rblx_world_region
    points = _curve_world_polygon(region_object)
    center_x = sum(point[0] for point in points) / len(points)
    center_y = sum(point[1] for point in points) / len(points)
    geometry_points = [
        [float(x - center_x), float(y - center_y), 0.0]
        for x, y in points
    ]
    fields = (
        "enabled", "region_profile", "climate_profile", "biome", "feature_type",
        "lake_level_offset_studs", "lake_depth_studs", "lake_outlet_enabled",
        "lake_outlet_mode", "lake_shoreline_inset_studs", "lake_island_count",
        "lake_island_radius_studs", "lake_island_height_studs",
        "feature_elevation_studs", "flatten_strength", "priority",
        "elevation_offset_studs", "transition_distance_studs",
        "noise_amplitude_studs", "noise_frequency", "macro_relief",
        "hill_relief", "mountain_relief", "ridge_frequency", "ridge_sharpness",
        "valley_strength", "seed_offset",
    )
    all_parameters = {key: getattr(props, key) for key in fields}
    all_parameters["range_direction"] = math.degrees(float(props.range_direction))
    if category == "LAKE_CONFIGURATION":
        all_parameters["feature_type"] = "LAKE"
    parameters = {
        key: value for key, value in all_parameters.items()
        if key in CATEGORY_PARAMETER_KEYS[category]
    }
    return {
        "region_parameters": parameters,
        "geometry": {"points": geometry_points, "cyclic": True},
    }


def _capture_current_preset(context, category):
    settings = context.scene.rblx_terrain
    active = context.view_layer.objects.active
    if category == "MOUNTAIN_FORMATION":
        return _capture_landform(active)
    if category in {"LAKE_CONFIGURATION", "REGIONAL_TERRAIN"}:
        return _capture_region(active, category)
    if category == "RIVER_CONFIGURATION":
        keys = CATEGORY_PARAMETER_KEYS[category]
        return {"parameters": {key: getattr(settings, key) for key in keys}}
    if category == "BIOME_CONFIGURATION":
        return {"parameters": {
            "climate_profile": settings.biome,
            "biome_temperature_offset": settings.biome_temperature_offset,
            "biome_moisture_offset": settings.biome_moisture_offset,
        }}
    if category == "ENVIRONMENT_COLLECTION":
        from .rblxterrain.environment import ASSET_CATALOG
        selected = [
            key.strip() for key in settings.environment_asset_keys.split(",")
            if key.strip()
        ]
        if not selected:
            selected = sorted(ASSET_CATALOG)
        return {
            "asset_keys": selected,
            "parameters": {
                key: getattr(settings, key)
                for key in CATEGORY_PARAMETER_KEYS[category]
                if hasattr(settings, key)
            },
        }
    if category == "CAVE_CONFIGURATION":
        return {"parameters": {
            key: getattr(settings, key)
            for key in CATEGORY_PARAMETER_KEYS[category]
        }}
    if category == "MATERIAL_PROFILE":
        from .rblxterrain.materials import load_palette
        palette_path = bpy.path.abspath(settings.palette_file) if settings.palette_file else None
        return {"palette": load_palette(palette_path)}
    raise ValueError("The selected preset category cannot be captured")


def _unique_object_name(base):
    if bpy.data.objects.get(base) is None:
        return base
    suffix = 1
    while bpy.data.objects.get("%s_%03d" % (base, suffix)) is not None:
        suffix += 1
    return "%s_%03d" % (base, suffix)


def _apply_landform(context, payload, preset):
    from .landform_ops import _guide_collection

    points = payload["geometry"]["points"]
    curve = bpy.data.curves.new(preset["name"] + " Guide", "CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = 16
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for item, point in zip(spline.points, points):
        item.co = (float(point[0]), float(point[1]), float(point[2]), 1.0)
    spline.use_cyclic_u = bool(payload["geometry"]["cyclic"])
    obj = bpy.data.objects.new(_unique_object_name("RBLX " + preset["name"] + " Guide"), curve)
    _guide_collection(context.scene).objects.link(obj)
    cursor = context.scene.cursor.location
    obj.location = (cursor.x, cursor.y, cursor.z)
    obj.show_in_front = True
    obj.hide_render = True
    obj["rblxterrain_landform_guide"] = True
    obj["rblxterrain_landform_guide_id"] = uuid.uuid4().hex[:12]
    props = obj.rblx_landform
    props.is_guide = True
    props.kind = payload["kind"]
    _set_if_supported(props, payload["parameters"])
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    context.view_layer.objects.active = obj
    return obj


def _apply_region(context, payload, preset):
    from .world_designer import _make_region_curve

    geometry = payload["geometry"]
    cursor = context.scene.cursor.location
    points = [
        (
            float(point[0]) + float(cursor.x),
            float(point[1]) + float(cursor.y),
            float(point[2]) + float(cursor.z),
        )
        for point in geometry["points"]
    ]
    name = _unique_object_name("WorldRegion_" + slugify(preset["name"]))
    obj = _make_region_curve(context, points, "POLYGON", name)
    props = obj.rblx_world_region
    values = dict(payload["region_parameters"])
    if "range_direction" in values:
        values["range_direction"] = math.radians(float(values["range_direction"]))
    _set_if_supported(props, values)
    if preset["category"] == "LAKE_CONFIGURATION":
        props.feature_type = "LAKE"
    return obj


def _write_palette_profile(payload, preset):
    directory = os.path.join(preset_storage_root(), "material_profiles")
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, slugify(preset["name"]) + "_" + preset["id"][-8:] + ".json")
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(payload["palette"], stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    os.replace(temporary, path)
    return path


def apply_preset(context, preset):
    """Apply a validated preset to the relevant existing authoring system."""
    preset = validate_preset(preset)
    category = preset["category"]
    payload = preset["payload"]
    settings = context.scene.rblx_terrain

    if category == "MOUNTAIN_FORMATION":
        return _apply_landform(context, payload, preset)
    if category in {"LAKE_CONFIGURATION", "REGIONAL_TERRAIN"}:
        return _apply_region(context, payload, preset)
    if category == "MATERIAL_PROFILE":
        path = _write_palette_profile(payload, preset)
        settings.palette_file = path
        return path

    parameters = payload.get("parameters", {})
    if category == "BIOME_CONFIGURATION":
        settings.biome = parameters.get("climate_profile", settings.biome)
    elif category == "ENVIRONMENT_COLLECTION":
        settings.environment_asset_keys = ",".join(payload["asset_keys"])
    elif category == "CAVE_CONFIGURATION":
        pass
    elif category == "RIVER_CONFIGURATION":
        pass
    else:
        raise ValueError("Unsupported preset category: " + category)
    _set_if_supported(settings, parameters)
    return settings


def _capture_selected_asset_id(context):
    active = context.view_layer.objects.active
    if active is None:
        raise ValueError("Select a terrain preset asset in the Asset Browser or 3D View")
    preset_id = active.get("rblxterrain_preset_id")
    if not preset_id:
        raise ValueError("The active object is not a RBLX Terrain preset asset")
    return str(preset_id)


def _catalog_uuid(category):
    return str(uuid.uuid5(_NAMESPACE, category))


def _asset_catalog_paths():
    return {
        category_id: "%s/%s" % (
            "RBLX Terrain",
            next(item[1] for item in CATEGORY_ITEMS if item[0] == category_id),
        )
        for category_id in (item[0] for item in CATEGORY_ITEMS)
    }


def _write_asset_catalog_file(asset_dir):
    lines = [
        "# This is an Asset Catalog Definition file for Blender.",
        "VERSION 1",
        "",
    ]
    for category_id, catalog_path in _asset_catalog_paths().items():
        lines.append("%s:%s" % (_catalog_uuid(category_id), catalog_path))
    path = os.path.join(asset_dir, "blender_assets.cats.txt")
    with open(path, "w", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")


def _mark_asset_proxy(obj, preset):
    obj["rblxterrain_preset_id"] = preset["id"]
    obj["rblxterrain_preset_category"] = preset["category"]
    obj["rblxterrain_preset_name"] = preset["name"]
    obj["rblxterrain_preset_schema"] = int(preset["schema_version"])
    obj.asset_mark()
    metadata = obj.asset_data
    metadata.description = preset["description"] or preset["name"]
    metadata.catalog_id = _catalog_uuid(preset["category"])
    for tag in preset.get("tags", [])[:8]:
        try:
            metadata.tags.new(name=tag[:32])
        except (TypeError, RuntimeError, AttributeError):
            break


def _make_asset_proxy(preset):
    payload = preset["payload"]
    name = _unique_object_name(_ASSET_OBJECT_PREFIX + slugify(preset["name"]))
    points = None
    geometry = payload.get("geometry")
    if geometry:
        points = geometry["points"]

    if points:
        curve = bpy.data.curves.new(name + " Guide", "CURVE")
        curve.dimensions = "3D"
        curve.resolution_u = 12
        spline = curve.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for item, point in zip(spline.points, points):
            item.co = (float(point[0]), float(point[1]), float(point[2]), 1.0)
        spline.use_cyclic_u = bool(geometry.get("cyclic", False))
        obj = bpy.data.objects.new(name, curve)
    else:
        mesh = bpy.data.meshes.new(name + " PreviewMesh")
        vertices = [
            (-1.0, -1.0, -0.25), (1.0, -1.0, -0.25),
            (1.0, 1.0, -0.25), (-1.0, 1.0, -0.25),
            (-1.0, -1.0, 0.25), (1.0, -1.0, 0.25),
            (1.0, 1.0, 0.25), (-1.0, 1.0, 0.25),
        ]
        faces = [
            (0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
            (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0),
        ]
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
    _mark_asset_proxy(obj, preset)
    return obj


def _register_asset_library(context, asset_dir):
    libraries = context.preferences.filepaths.asset_libraries
    target = os.path.realpath(asset_dir)
    for library in libraries:
        try:
            current = os.path.realpath(bpy.path.abspath(library.path))
        except (AttributeError, TypeError, RuntimeError):
            current = ""
        if current == target:
            return library
    try:
        return libraries.new(name=_ASSET_LIBRARY_NAME, directory=asset_dir)
    except TypeError:
        return libraries.new(_ASSET_LIBRARY_NAME, asset_dir)


def rebuild_asset_browser_library(context, presets=None):
    """Write .blend asset proxies and register the local Asset Browser library."""
    presets = presets if presets is not None else _presets_for_ui()
    if not presets:
        raise ValueError("No valid terrain presets are available to publish to the Asset Browser")
    asset_dir = preset_asset_library_path()
    _write_asset_catalog_file(asset_dir)
    expected = set()
    for preset in presets:
        preset = validate_preset(preset)
        filename = "rblx_preset_" + re.sub(r"[^A-Za-z0-9_.-]", "_", preset["id"]) + ".blend"
        path = os.path.join(asset_dir, filename)
        expected.add(filename)
        obj = _make_asset_proxy(preset)
        temporary_path = path[:-5] + ".tmp.blend"
        try:
            bpy.data.libraries.write(
                temporary_path, {obj}, path_remap="RELATIVE", fake_user=True, compress=True
            )
            os.replace(temporary_path, path)
        finally:
            if os.path.exists(temporary_path):
                os.remove(temporary_path)
            data = obj.data
            data_type = obj.type
            bpy.data.objects.remove(obj, do_unlink=True)
            if data.users == 0:
                if data_type == "MESH":
                    bpy.data.meshes.remove(data)
                elif data_type == "CURVE":
                    bpy.data.curves.remove(data)
    for filename in os.listdir(asset_dir):
        if filename.startswith("rblx_preset_") and filename.endswith(".blend") and filename not in expected:
            try:
                os.remove(os.path.join(asset_dir, filename))
            except OSError:
                pass
    _register_asset_library(context, asset_dir)
    return asset_dir


class RBLX_PG_TerrainPresetSettings(bpy.types.PropertyGroup):
    category: EnumProperty(
        name="Preset Category", items=CATEGORY_ITEMS,
        default="MOUNTAIN_FORMATION", update=_update_preset_category,
    )
    selected_preset: EnumProperty(name="Preset", items=_preset_enum_items)
    preset_name: StringProperty(name="Preset Name", default="My Terrain Preset", maxlen=96)
    preset_description: StringProperty(name="Description", default="", maxlen=1000)
    preset_author: StringProperty(name="Author", default="", maxlen=120)
    preset_tags: StringProperty(name="Tags", description="Comma-separated short tags", default="")
    status: StringProperty(name="Preset Library Status", default="")


class RBLX_OT_refresh_terrain_presets(bpy.types.Operator):
    bl_idname = "rblx_terrain.refresh_terrain_presets"
    bl_label = "Refresh Preset Library"
    bl_description = "Reload JSON presets and rebuild the local Blender Asset Browser library"
    bl_options = {"REGISTER"}

    def execute(self, context):
        try:
            presets = _presets_for_ui()
            if not presets:
                from .rblxterrain.presets import load_builtin_catalog
                presets = load_builtin_catalog(builtin_catalog_path())
            path = rebuild_asset_browser_library(context, presets)
            settings = context.scene.rblx_terrain_presets
            warning_note = (
                " · skipped %d invalid user preset file(s)" % len(_PRESET_LOAD_WARNINGS)
                if _PRESET_LOAD_WARNINGS else ""
            )
            settings.status = "%d preset assets · %s%s" % (len(presets), path, warning_note)
            self.report({"INFO"}, "Published %d terrain presets to the local Asset Browser library" % len(presets))
            return {"FINISHED"}
        except (OSError, ValueError, RuntimeError, TypeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_apply_terrain_preset(bpy.types.Operator):
    bl_idname = "rblx_terrain.apply_terrain_preset"
    bl_label = "Apply Selected Preset"
    bl_description = "Apply the selected JSON preset to the matching existing terrain authoring controls"
    bl_options = {"REGISTER", "UNDO"}

    use_active_asset: bpy.props.BoolProperty(default=False, options={"HIDDEN"})

    def execute(self, context):
        settings = context.scene.rblx_terrain_presets
        try:
            preset_id = _capture_selected_asset_id(context) if self.use_active_asset else settings.selected_preset
            preset = next((item for item in _presets_for_ui() if item["id"] == preset_id), None)
            if preset is None:
                raise ValueError("The selected preset is not present in the current JSON library")
            result = apply_preset(context, preset)
            settings.status = "Applied %s" % preset["name"]
            if isinstance(result, bpy.types.Object):
                self.report({"INFO"}, "Created %s; run its Update tool when ready to modify terrain" % result.name)
            else:
                self.report({"INFO"}, "Applied terrain preset: " + preset["name"])
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_save_current_terrain_preset(bpy.types.Operator):
    bl_idname = "rblx_terrain.save_current_terrain_preset"
    bl_label = "Save Current as JSON Preset"
    bl_description = "Capture the selected authoring setup and save a portable JSON preset"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain_presets
        try:
            category = settings.category
            payload = _capture_current_preset(context, category)
            tags = [item.strip() for item in settings.preset_tags.split(",") if item.strip()]
            preset = create_preset(
                category, settings.preset_name, payload,
                description=settings.preset_description,
                author=settings.preset_author,
                tags=tags,
            )
            path, preset = save_user_preset(preset_storage_root(), preset)
            settings.selected_preset = preset["id"]
            settings.status = "Saved " + path
            rebuild_asset_browser_library(context)
            self.report({"INFO"}, "Saved preset and updated the Asset Browser library")
            return {"FINISHED"}
        except (OSError, ValueError, RuntimeError, TypeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_export_terrain_preset(bpy.types.Operator):
    bl_idname = "rblx_terrain.export_terrain_preset"
    bl_label = "Export Selected Preset JSON"
    bl_description = "Write a shareable, validated JSON preset file"
    bl_options = {"REGISTER"}

    filepath: StringProperty(subtype="FILE_PATH", default="terrain_preset.json")
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def invoke(self, context, _event):
        preset = _selected_preset(context.scene.rblx_terrain_presets)
        self.filepath = slugify(preset["name"]) + ".json"
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        try:
            preset = _selected_preset(context.scene.rblx_terrain_presets)
            path = self.filepath
            if not path.lower().endswith(".json"):
                path += ".json"
            write_preset_json(path, preset)
            context.scene.rblx_terrain_presets.status = "Exported " + path
            self.report({"INFO"}, "Exported shareable preset JSON to " + path)
            return {"FINISHED"}
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_import_terrain_preset(bpy.types.Operator):
    bl_idname = "rblx_terrain.import_terrain_preset"
    bl_label = "Import Preset JSON"
    bl_description = "Validate a shared JSON preset and add it to the user library"
    bl_options = {"REGISTER", "UNDO"}

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        try:
            preset = load_preset_json(self.filepath)
            preset["id"] = new_preset_id()
            path, preset = save_user_preset(preset_storage_root(), preset)
            settings = context.scene.rblx_terrain_presets
            settings.category = preset["category"]
            settings.selected_preset = preset["id"]
            settings.status = "Imported " + path
            rebuild_asset_browser_library(context)
            self.report({"INFO"}, "Imported and published preset to the Asset Browser library")
            return {"FINISHED"}
        except (OSError, ValueError, RuntimeError, TypeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_delete_terrain_preset(bpy.types.Operator):
    bl_idname = "rblx_terrain.delete_terrain_preset"
    bl_label = "Delete User Preset"
    bl_description = "Delete the selected user-owned JSON preset; built-in presets are protected"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain_presets
        try:
            path = delete_user_preset(preset_storage_root(), settings.selected_preset)
            settings.status = "Deleted " + path
            rebuild_asset_browser_library(context)
            self.report({"INFO"}, "Deleted the user preset and refreshed the Asset Browser library")
            return {"FINISHED"}
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


def _preset_is_user_owned(preset):
    """Return whether a selected preset can be removed from the local user library."""
    return bool(preset and str(preset.get("id", "")).startswith("user_"))


def draw_terrain_preset_panel(layout, context):
    settings = context.scene.rblx_terrain_presets
    root = layout.column(align=True)

    chooser = root.box()
    chooser.label(text="Choose a reusable terrain setup", icon="ASSET_MANAGER")
    chooser.prop(settings, "category", text="Category")
    chooser.prop(settings, "selected_preset", text="Preset")

    preset = None
    try:
        preset = _selected_preset(settings)
    except ValueError:
        pass

    if preset is None:
        root.label(text="No preset is selected in this category.", icon="INFO")
    else:
        details = root.box()
        details.label(text=preset["name"], icon="PRESET")
        details.label(
            text="User preset" if _preset_is_user_owned(preset) else "Built-in preset",
            icon="FILE_BLEND" if _preset_is_user_owned(preset) else "DECORATE_LOCKED",
        )
        description = (preset.get("description") or "").strip()
        if description:
            details.label(text=description[:80], icon="INFO")

        apply_row = details.row(align=True)
        apply_row.scale_y = 1.25
        apply_row.operator(
            "rblx_terrain.apply_terrain_preset",
            text="Apply Preset",
            icon="CHECKMARK",
        )
        asset_row = details.row(align=True)
        asset_apply = asset_row.operator(
            "rblx_terrain.apply_terrain_preset",
            text="Apply Active Asset",
            icon="ASSET_MANAGER",
        )
        asset_apply.use_active_asset = True

    save_header, save_body = root.panel(
        "rblx_terrain_preset_save",
        default_closed=True,
    )
    save_header.label(text="Save Current Settings as Preset", icon="FILE_NEW")
    if save_body is not None:
        fields = save_body.column(align=True)
        fields.use_property_split = True
        fields.use_property_decorate = False
        fields.prop(settings, "preset_name", text="Name")
        fields.prop(settings, "preset_description", text="Description")
        fields.prop(settings, "preset_author", text="Author")
        fields.prop(settings, "preset_tags", text="Tags")
        save_row = save_body.row(align=True)
        save_row.scale_y = 1.15
        save_row.operator(
            "rblx_terrain.save_current_terrain_preset",
            text="Save Preset",
            icon="FILE_TICK",
        )

    library_header, library_body = root.panel(
        "rblx_terrain_preset_library",
        default_closed=True,
    )
    library_header.label(text="Library Management", icon="PREFERENCES")
    if library_body is not None:
        import_export = library_body.row(align=True)
        import_export.operator(
            "rblx_terrain.import_terrain_preset",
            text="Import JSON",
            icon="IMPORT",
        )
        export_button = import_export.row(align=True)
        export_button.enabled = preset is not None
        export_button.operator(
            "rblx_terrain.export_terrain_preset",
            text="Export JSON",
            icon="EXPORT",
        )

        refresh_row = library_body.row(align=True)
        refresh_row.operator(
            "rblx_terrain.refresh_terrain_presets",
            text="Refresh Asset Browser",
            icon="FILE_REFRESH",
        )
        delete_row = library_body.row(align=True)
        delete_row.enabled = _preset_is_user_owned(preset)
        delete_row.operator(
            "rblx_terrain.delete_terrain_preset",
            text="Delete User Preset",
            icon="TRASH",
        )

    if settings.status:
        status = root.box()
        status.label(text=settings.status[:120], icon="INFO")


CLASSES = (
    RBLX_PG_TerrainPresetSettings,
    RBLX_OT_refresh_terrain_presets,
    RBLX_OT_apply_terrain_preset,
    RBLX_OT_save_current_terrain_preset,
    RBLX_OT_export_terrain_preset,
    RBLX_OT_import_terrain_preset,
    RBLX_OT_delete_terrain_preset,
)
