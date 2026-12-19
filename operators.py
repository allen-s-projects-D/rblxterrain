# SPDX-License-Identifier: MIT
"""Blender operators and scene settings."""
import hashlib
import json
import math
import os
import secrets
import time
from array import array
from dataclasses import replace

_DEFAULT_RANDOM_SEED = secrets.randbelow(2_147_483_648)

import bpy
from bpy.props import IntProperty, FloatProperty, FloatVectorProperty, EnumProperty, StringProperty, BoolProperty, CollectionProperty, PointerProperty
from .rblxterrain import TerrainConfig, generate_heightfield, apply_hydraulic_erosion, apply_thermal_erosion, apply_river_carving
from .rblxterrain.engine import (
    apply_continental_mountains, generate_heightfield_steps,
    iter_hydraulic_erosion, iter_thermal_erosion,
)
from .rblxterrain.hydrology import iter_river_carving
from .rblxterrain.export import write_heightmap_png, write_heightmap_metadata
from .rblxterrain.roblox_package import export_roblox_tiles, export_roblox_tiles_steps, MAX_TILE_STUDS
from .rblxterrain.export_validation import (
    plan_export_tiles, estimate_export_size, audit_export_package,
    write_export_artifacts, validate_roblox_material_compatibility,
)
from .rblxterrain.mesh_chunks import plan_grid_chunks, triangle_count, preflight_mesh_metrics
from .rblxterrain.mesh_export import (
    grid_lod_indices, write_mesh_binary, encode_texture_rgba,
    write_image_texture_rgba, encode_image_pixels_rgba,
    blend_albedo_rgba8_layers, blend_pbr_rgba8_layers,
    pack_udim_tiles_rgba8, resize_rgba8_image,
    map_udim_uv_to_atlas,
    MAX_MESH_PACKAGE_BYTES, MAX_MESH_PACKAGE_TEXTURE_BYTES,
    validate_mesh_package_budgets,
)
from .rblxterrain.mesh_volume import build_collision_volume, rasterize_displaced_heightfield, validate_closed_triangle_mesh, MAX_VOLUME_GRID_POINTS
from .rblxterrain.pbr import bake_pbr_texture_maps, build_pbr_paint_grid
from .rblxterrain.caves import build_geology_features, clip_manual_cave_features
from .rblxterrain.mesh_chunks import MAX_MESH_TRIANGLES, MAX_MESH_SIDE_STUDS, MAX_MESH_CHUNKS
from .blender_compat import create_point_float_attribute, copy_point_float_attribute, create_point_color_attribute, copy_point_attribute
from .layer_ops import RBLX_PG_TerrainLayer, ensure_default_layer_stack, serialize_layer_stack
from .rblxterrain.layers import evaluate_layer_stack_steps, build_region_mask_grid, clone_grid
from .rblxterrain.performance import (
    resolve_resolution, estimate_generation_memory, ProcessMemorySampler,
    calibrate_memory_ratio,
)
from .rblxterrain.cache import (
    grid_digest, get_cached_key, store_cached_key, cache_info as field_cache_info,
)
from .rblxterrain.overrides import apply_sculpt_delta, resample_color_grid, resample_delta_grid
from .rblxterrain.materials import (
    load_palette, classify_material_name, palette_color_linear,
    linear_channel_to_srgb, srgb_channel_to_linear, paint_color_grid_to_material_names,
)
from .rblxterrain.biomes import build_biome_fields, paint_colors_from_material_grid, BIOME_IDS
from .rblxterrain.surfaces import (
    build_surface_material_fields, paint_colors_from_surface_fields,
)
from .rblxterrain.geology import compute_surface_morphology, iter_scree_transport, simulate_snow_glacier
from .rblxterrain.debris import build_scree_fan_features
from .rblxterrain.reference import (
    read_srtm_hgt, read_esri_ascii_grid, sample_reference_to_target,
    blend_reference_heightfield, read_geospatial_dem_sources,
)
from .rblxterrain.regions import apply_region_layers, combine_biome_overrides
from .world_designer import collect_world_region_specs, collect_world_export_specs, stamp_region_bounds
from .rblxterrain.units import MEASUREMENT_STYLE_ITEMS, unit_settings_for_style

_PAINT_ITEM_CACHE = []


def _terrain_config_signature(cfg, sea_level_y):
    """Stable signature for every setting that changes the generated elevation field."""
    import hashlib
    import json
    from dataclasses import asdict
    payload = asdict(cfg)
    payload["sea_level_y_studs"] = float(sea_level_y)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _terrain_field_signature(cfg, sea_level_y):
    """Signature for generation parameters shared by adjacent authoring tiles."""
    import hashlib
    import json
    from dataclasses import asdict
    payload = asdict(cfg)
    # These vary by tile, mesh tessellation or erosion pass configuration.
    # Erosion controls may be changed when deliberately running a new connected pass.
    for key in (
        "width", "depth", "origin_x", "origin_y", "resolution", "sample_spacing",
        "erosion_iterations", "erosion_rain", "erosion_capacity",
        "erosion_deposition", "river_strength", "river_threshold",
        "thermal_iterations", "thermal_talus", "thermal_strength",
        "erosion_inertia", "erosion_evaporation", "erosion_min_slope",
    ):
        payload.pop(key, None)
    payload["sea_level_y_studs"] = float(sea_level_y)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _terrain_generation_field_signature(settings, scene):
    """Rebuild the exact composite signature written to a generated terrain mesh."""
    ensure_default_layer_stack(settings)
    cfg = _config(settings)
    layer_stack_json = json.dumps(
        serialize_layer_stack(settings),
        sort_keys=True, separators=(",", ":"), allow_nan=False,
    )
    layer_stack_sha256 = hashlib.sha256(layer_stack_json.encode("utf-8")).hexdigest()
    region_specs = collect_world_region_specs(scene)
    region_state_json = json.dumps(
        region_specs,
        sort_keys=True, separators=(",", ":"), allow_nan=False,
    )
    region_state_sha256 = hashlib.sha256(region_state_json.encode("utf-8")).hexdigest()
    base_signature = _terrain_field_signature(cfg, settings.sea_level_y)
    surface_state = json.dumps({
        "season": settings.surface_season,
        "geology_profile": settings.surface_geology_profile,
        "variation_strength": float(settings.surface_variation_strength),
        "blend_strength": float(settings.surface_blend_strength),
        "water_proximity_studs": float(settings.surface_water_proximity_studs),
        "topsoil_depth_studs": float(settings.topsoil_depth_studs),
        "subsoil_depth_studs": float(settings.subsoil_depth_studs),
        "palette_file": str(settings.palette_file),
        "smooth_shading": bool(settings.smooth_shading),
    }, sort_keys=True, separators=(",", ":"), allow_nan=False)
    surface_signature = hashlib.sha256(surface_state.encode("utf-8")).hexdigest()
    return hashlib.sha256(
        (base_signature + ":" + layer_stack_sha256 + ":" + region_state_sha256 + ":" + surface_signature).encode("ascii")
    ).hexdigest()


_AUTOREGEN_PENDING = {}
_AUTOREGEN_GENERATING = set()
_AUTOREGEN_TIMER_REGISTERED = False


def _apply_measurement_style(scene, style):
    """Change Blender's distance display scale without modifying scene geometry."""
    if scene is None:
        return
    preferences = unit_settings_for_style(style)
    unit_settings = scene.unit_settings
    unit_settings.system = preferences["system"]
    unit_settings.length_unit = preferences["length_unit"]
    unit_settings.scale_length = preferences["scale_length"]


def _update_measurement_style(self, context):
    owner = getattr(self, "id_data", None)
    scene = owner if isinstance(owner, bpy.types.Scene) else getattr(context, "scene", None)
    if scene is not None:
        _apply_measurement_style(scene, self.measurement_style)


def _schedule_scene_auto_regeneration(scene):
    """Debounce a terrain rebuild for a scene with an existing generated mesh."""
    global _AUTOREGEN_TIMER_REGISTERED
    if scene is None:
        return
    try:
        settings = scene.rblx_terrain
        pointer = scene.as_pointer()
        if not settings.auto_regenerate:
            _AUTOREGEN_PENDING.pop(pointer, None)
            return
        delay = max(0.2, min(5.0, float(settings.auto_regenerate_delay)))
        _AUTOREGEN_PENDING[pointer] = (time.monotonic() + delay, scene.name)
        if not _AUTOREGEN_TIMER_REGISTERED:
            bpy.app.timers.register(
                _auto_regeneration_timer,
                first_interval=0.15,
                persistent=True,
            )
            _AUTOREGEN_TIMER_REGISTERED = True
    except (AttributeError, ReferenceError, RuntimeError, TypeError) as exc:
        print("RBLX Terrain auto-regeneration could not be scheduled:", exc)


def schedule_auto_regeneration_for_scene(scene):
    """Public hook used by collection operators that add, remove or reorder layers."""
    _schedule_scene_auto_regeneration(scene)


def _schedule_auto_regeneration_from_owner(owner, context):
    data_owner = getattr(owner, "id_data", None)
    if isinstance(data_owner, bpy.types.Scene):
        _schedule_scene_auto_regeneration(data_owner)
        return
    if isinstance(data_owner, bpy.types.Object):
        for scene in data_owner.users_scene:
            _schedule_scene_auto_regeneration(scene)
        return
    scene = getattr(context, "scene", None) if context is not None else None
    if scene is not None:
        _schedule_scene_auto_regeneration(scene)


def _update_auto_regenerate(self, context):
    scene = getattr(self, "id_data", None)
    if not isinstance(scene, bpy.types.Scene):
        scene = getattr(context, "scene", None)
    if scene is None:
        return
    if self.auto_regenerate:
        _schedule_scene_auto_regeneration(scene)
    else:
        _AUTOREGEN_PENDING.pop(scene.as_pointer(), None)


def _update_auto_regenerate_delay(self, context):
    if not self.auto_regenerate:
        return
    scene = getattr(self, "id_data", None)
    if not isinstance(scene, bpy.types.Scene):
        scene = getattr(context, "scene", None)
    _schedule_scene_auto_regeneration(scene)


def _auto_regeneration_timer():
    """Run at most one debounced rebuild per scene and never bypass generation guards."""
    global _AUTOREGEN_TIMER_REGISTERED
    if not _AUTOREGEN_PENDING:
        _AUTOREGEN_TIMER_REGISTERED = False
        return None

    now = time.monotonic()
    scenes = _scene_collection_from_data(bpy.data)
    if scenes is None:
        # Blender can expose _RestrictData while startup scripts register.
        # Keep the pending work queued until the scene database is available.
        return 0.15

    for pointer, (deadline, scene_name) in list(_AUTOREGEN_PENDING.items()):
        scene = next(
            (candidate for candidate in scenes
             if candidate.as_pointer() == pointer),
            None,
        )
        if scene is None:
            _AUTOREGEN_PENDING.pop(pointer, None)
            continue
        settings = scene.rblx_terrain
        if not settings.auto_regenerate:
            _AUTOREGEN_PENDING.pop(pointer, None)
            continue
        if deadline > now:
            continue
        if pointer in _AUTOREGEN_GENERATING:
            _AUTOREGEN_PENDING[pointer] = (now + 0.2, scene_name)
            continue

        _AUTOREGEN_PENDING.pop(pointer, None)
        source = bpy.data.objects.get(settings.output_name)
        if (source is None or source.name not in scene.objects
                or source.type != "MESH"
                or not source.get("rblxterrain_field_signature")):
            continue
        try:
            current_signature = _terrain_generation_field_signature(settings, scene)
        except (ValueError, TypeError, RuntimeError, ReferenceError) as exc:
            print("RBLX Terrain auto-regeneration signature check failed:", exc)
            continue
        if current_signature == str(source.get("rblxterrain_field_signature", "")):
            continue

        try:
            window_manager = bpy.context.window_manager
            window = None
            if window_manager is not None:
                window = next(
                    (candidate for candidate in window_manager.windows
                     if candidate.scene == scene),
                    None,
                )
            if window is not None:
                with bpy.context.temp_override(
                    window=window,
                    scene=scene,
                    view_layer=window.view_layer,
                ):
                    result = bpy.ops.rblx_terrain.generate("INVOKE_DEFAULT")
            else:
                view_layer = scene.view_layers[0] if len(scene.view_layers) else None
                with bpy.context.temp_override(scene=scene, view_layer=view_layer):
                    result = bpy.ops.rblx_terrain.generate("EXEC_DEFAULT")
            if "CANCELLED" in result:
                print(
                    "RBLX Terrain auto-regeneration was refused or cancelled for %s; "
                    "check the generation memory and vertex limits." % scene.name
                )
        except (RuntimeError, TypeError, ReferenceError) as exc:
            print("RBLX Terrain auto-regeneration failed for %s: %s" % (scene.name, exc))

    if not _AUTOREGEN_PENDING:
        _AUTOREGEN_TIMER_REGISTERED = False
        return None
    return 0.15


def _make_auto_regeneration_update(previous):
    """Wrap an existing Blender property update with a strict two-argument callback."""
    def update(owner, context):
        if previous is not None:
            previous(owner, context)
        _schedule_auto_regeneration_from_owner(owner, context)

    update._rblxterrain_auto_regenerate_wrapper = True
    return update


def prepare_auto_regeneration_callbacks(layer_class, region_class):
    """Attach debounced updates to settings, layer fields and World Designer fields."""
    classes = (RBLXTerrainSettings, layer_class, region_class)
    excluded = {
        "measurement_style", "auto_regenerate", "auto_regenerate_delay",
    }
    for property_group in classes:
        annotations = getattr(property_group, "__annotations__", {})
        for name, deferred in annotations.items():
            if name in excluded:
                continue
            function = getattr(deferred, "function", None)
            if getattr(function, "__name__", "") == "CollectionProperty":
                continue
            keywords = getattr(deferred, "keywords", None)
            if not isinstance(keywords, dict):
                continue
            previous = keywords.get("update")
            if getattr(previous, "_rblxterrain_auto_regenerate_wrapper", False):
                continue

            keywords["update"] = _make_auto_regeneration_update(previous)


@bpy.app.handlers.persistent
def _auto_regeneration_depsgraph_update(scene, depsgraph):
    if scene is None:
        return
    try:
        settings = scene.rblx_terrain
        unit_preferences = unit_settings_for_style(settings.measurement_style)
        unit_settings = scene.unit_settings
        if (
            unit_settings.system != unit_preferences["system"]
            or unit_settings.length_unit != unit_preferences["length_unit"]
            or abs(float(unit_settings.scale_length) - unit_preferences["scale_length"]) > 1e-9
        ):
            _apply_measurement_style(scene, settings.measurement_style)
        if not settings.auto_regenerate:
            return
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
        return
    for update in depsgraph.updates:
        updated_id = update.id
        candidates = []
        if isinstance(updated_id, bpy.types.Object):
            candidates.append(updated_id)
        elif isinstance(updated_id, bpy.types.Curve):
            candidates.extend(
                obj for obj in scene.objects
                if obj.type == "CURVE" and obj.data is updated_id
            )
        if not (update.is_updated_geometry or update.is_updated_transform):
            continue
        for obj in candidates:
            if obj.name not in scene.objects or obj.type != "CURVE":
                continue
            region = getattr(obj, "rblx_world_region", None)
            if region is not None and region.is_region:
                _schedule_scene_auto_regeneration(scene)
                return


def _scene_collection_from_data(data):
    """Return the scene collection, or None while Blender data is restricted."""
    try:
        return data.scenes
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        return None


def _apply_saved_measurement_styles_timer():
    """Apply saved unit styles after Blender has finished loading its scene data."""
    scenes = _scene_collection_from_data(bpy.data)
    if scenes is None:
        # The timer will retry after Blender leaves its restricted startup state.
        return 0.1

    for scene in scenes:
        try:
            _apply_measurement_style(scene, scene.rblx_terrain.measurement_style)
        except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
            continue
    return None


def _schedule_saved_measurement_style_sync():
    try:
        if not bpy.app.timers.is_registered(_apply_saved_measurement_styles_timer):
            bpy.app.timers.register(
                _apply_saved_measurement_styles_timer,
                first_interval=0.1,
                persistent=True,
            )
    except (AttributeError, RuntimeError, TypeError, ValueError):
        # The depsgraph and load handlers remain as a fallback if timers are unavailable.
        pass


@bpy.app.handlers.persistent
def _apply_saved_measurement_styles(_unused):
    # load_post can run during startup too; do not inspect bpy.data in the handler.
    _schedule_saved_measurement_style_sync()


def register_auto_regeneration_handlers():
    if _auto_regeneration_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_auto_regeneration_depsgraph_update)
    if _apply_saved_measurement_styles not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_apply_saved_measurement_styles)
    # Add-on registration may occur while bpy.data is a restricted proxy.
    # Defer scene iteration until Blender's data API becomes available.
    _schedule_saved_measurement_style_sync()


def unregister_auto_regeneration_handlers():
    global _AUTOREGEN_TIMER_REGISTERED
    for handler_list, handler in (
        (bpy.app.handlers.depsgraph_update_post, _auto_regeneration_depsgraph_update),
        (bpy.app.handlers.load_post, _apply_saved_measurement_styles),
    ):
        if handler in handler_list:
            handler_list.remove(handler)
    for timer in (_auto_regeneration_timer, _apply_saved_measurement_styles_timer):
        try:
            if bpy.app.timers.is_registered(timer):
                bpy.app.timers.unregister(timer)
        except (AttributeError, RuntimeError, ValueError):
            pass
    _AUTOREGEN_TIMER_REGISTERED = False
    _AUTOREGEN_PENDING.clear()
    _AUTOREGEN_GENERATING.clear()


def _field_cache_key(namespace, input_grid, parameters):
    """Hash complete upstream data and operation settings before reusing a field."""
    payload = {
        "namespace": str(namespace),
        "input": grid_digest(input_grid),
        "parameters": parameters,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _stable_json_default(value):
    """Represent NumPy values deterministically without expanding full arrays."""
    module = type(value).__module__.split(".", 1)[0]
    if module == "numpy" and hasattr(value, "dtype") and hasattr(value, "shape"):
        payload_digest = hashlib.sha256()
        if getattr(value.dtype, "hasobject", False):
            # Material-name grids use NumPy object dtype. Hash the values as
            # length-prefixed canonical JSON, never the process-local pointer
            # bytes stored in an object array.
            for item in value.flat:
                if type(item).__module__.split(".", 1)[0] == "numpy" and callable(getattr(item, "item", None)):
                    item = item.item()
                encoded = json.dumps(
                    item, sort_keys=True, separators=(",", ":"),
                    ensure_ascii=True, allow_nan=False,
                ).encode("utf-8")
                payload_digest.update(len(encoded).to_bytes(8, "big"))
                payload_digest.update(encoded)
        else:
            contiguous = value if value.flags.c_contiguous else value.copy(order="C")
            byte_view = memoryview(contiguous).cast("B")
            block_size = 1024 * 1024
            for offset in range(0, len(byte_view), block_size):
                payload_digest.update(byte_view[offset:offset + block_size])
        return {
            "__ndarray__": True,
            "dtype": value.dtype.str,
            "shape": [int(dimension) for dimension in value.shape],
            "sha256": payload_digest.hexdigest(),
        }
    if module == "numpy" and callable(getattr(value, "item", None)):
        return value.item()
    raise TypeError("Object of type %s is not JSON serializable" % type(value).__name__)


def _stable_json_digest(value):
    """Hash structured authoring data incrementally without building one large JSON string."""
    digest = hashlib.sha256()
    encoder = json.JSONEncoder(
        sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        allow_nan=False, default=_stable_json_default,
    )
    for part in encoder.iterencode(value):
        digest.update(part.encode("utf-8"))
    return digest.hexdigest()



def _world_base_elevation_signature(source):
    """Hash the actual stored pre-sculpt elevation samples for resume safety."""
    if source is None or source.type != "MESH":
        return None
    attribute = source.data.attributes.get("RBLX_WorldBaseElevation")
    if (
        attribute is None or attribute.domain != "POINT"
        or attribute.data_type != "FLOAT"
        or len(attribute.data) != len(source.data.vertices)
    ):
        return None
    values = array("f", [0.0]) * len(attribute.data)
    attribute.data.foreach_get("value", values)
    return hashlib.sha256(values.tobytes()).hexdigest()



def _reference_field_cache_signature(settings):
    image = settings.reference_image
    if image is None or settings.reference_blend_strength <= 0.0:
        return None
    values, masks = _reference_image_fields(image)
    return {
        "image": image.name,
        "width": int(image.size[0]),
        "height": int(image.size[1]),
        "values": grid_digest(values),
        "masks": grid_digest(masks),
        "blend": float(settings.reference_blend_strength),
        "scale": float(settings.reference_height_scale),
        "offset": float(settings.reference_elevation_offset_studs),
    }



def _paint_material_enum_items(settings, context):
    global _PAINT_ITEM_CACHE
    try:
        palette_path = bpy.path.abspath(settings.palette_file) if settings.palette_file else None
        palette = load_palette(palette_path)
        ordered = sorted(
            [entry for entry in palette["materials"] if entry["name"] != "Air"],
            key=lambda entry: (entry["name"] != "Grass", entry["name"])
        )
        _PAINT_ITEM_CACHE = [
            (entry["name"], entry["name"], "Paint with Roblox terrain material: " + entry["name"])
            for entry in ordered
        ]
    except (OSError, ValueError, AttributeError):
        _PAINT_ITEM_CACHE = [
            ("Grass", "Grass", "Paint with Roblox Grass"),
            ("Rock", "Rock", "Paint with Roblox Rock"),
            ("Sand", "Sand", "Paint with Roblox Sand"),
            ("Snow", "Snow", "Paint with Roblox Snow"),
            ("Water", "Water", "Paint with Roblox Water")
        ]
    return _PAINT_ITEM_CACHE



def _update_export_preview_tile(self, context):
    if context is None:
        return
    obj = bpy.data.objects.get("RBLX_ExportPreview_" + str(self.tile_name))
    if obj is not None:
        obj.hide_set(False)
        obj.color = (0.15, 0.65, 0.95, 1.0) if self.include else (0.32, 0.32, 0.32, 1.0)


class RBLX_PG_ExportTile(bpy.types.PropertyGroup):
    tile_name: StringProperty(name="Tile")
    row: IntProperty(name="Row", default=0)
    column: IntProperty(name="Column", default=0)
    width_studs: IntProperty(name="Width (studs)", default=0)
    depth_studs: IntProperty(name="Depth (studs)", default=0)
    origin_x_studs: FloatProperty(name="Origin X", default=0.0, unit="LENGTH")
    origin_z_studs: FloatProperty(name="Origin Z", default=0.0, unit="LENGTH")
    include: BoolProperty(
        name="Include",
        description="Include this tile in the next Roblox export",
        default=True,
        update=_update_export_preview_tile,
    )

class RBLXTerrainSettings(bpy.types.PropertyGroup):
    layers: CollectionProperty(
        name="Procedural Layers",
        type=RBLX_PG_TerrainLayer,
        description="Ordered, non-destructive terrain generation layers",
    )
    layer_active_index: IntProperty(name="Active Terrain Layer", default=0, min=0)
    layer_version_name: StringProperty(
        name="Layer Version Name",
        description="Unique name used when saving or restoring a procedural layer version",
        default="baseline",
    )
    width: FloatProperty(name="World Width", default=2048, min=64, max=65536, unit="LENGTH")
    depth: FloatProperty(name="World Depth", default=2048, min=64, max=65536, unit="LENGTH")
    world_span: FloatProperty(name="World Envelope", default=2048, min=64, max=262144, unit="LENGTH")
    origin_x: FloatProperty(name="Tile Origin X", default=0, min=-131072, max=131072, unit="LENGTH")
    origin_y: FloatProperty(name="Tile Origin Y", default=0, min=-131072, max=131072, unit="LENGTH")
    height: FloatProperty(name="Vertical Range", default=512, min=1, max=16384, unit="LENGTH")
    ocean_depth: FloatProperty(name="Ocean Depth (fraction of range)", default=0.15, min=0.0, max=1.0)
    sea_level_y: FloatProperty(name="Sea Level", default=0, min=-16384, max=16384, unit="LENGTH")
    measurement_style: EnumProperty(
        name="Measurement Style",
        description="Display length properties in studs, metric units or imperial units; stored terrain values remain Roblox studs",
        items=MEASUREMENT_STYLE_ITEMS,
        default="STUDS",
        update=_update_measurement_style,
    )
    auto_regenerate: BoolProperty(
        name="Auto Regenerate Terrain",
        description="Debounce terrain-affecting settings and World Designer edits, then rebuild the existing terrain mesh. Disabled by default for performance.",
        default=False,
        update=_update_auto_regenerate,
    )
    auto_regenerate_delay: FloatProperty(
        name="Auto Regenerate Delay",
        description="Wait this long after the last edit before starting a modal terrain rebuild",
        default=0.8, min=0.2, max=5.0, unit="TIME",
        update=_update_auto_regenerate_delay,
    )
    tile_size_studs: IntProperty(name="Maximum Export Tile (studs)", default=8192, min=8, max=16384)
    palette_file: StringProperty(name="Material Palette JSON", subtype="FILE_PATH", default="")
    package_directory: StringProperty(name="Roblox Package Directory", subtype="DIR_PATH", default="//RBLX_Terrain_Package")
    reference_image: PointerProperty(
        name="Reference Elevation",
        description="Packed grayscale elevation/mask image imported from an SRTM HGT or ESRI ASCII Grid DEM",
        type=bpy.types.Image,
    )
    reference_blend_strength: FloatProperty(
        name="Reference Blend", description="How strongly the DEM replaces procedural base elevation",
        default=0.85, min=0.0, max=1.0,
    )
    reference_height_scale: FloatProperty(
        name="Reference Relief Scale", description="Vertical relief multiplier applied around the DEM midpoint",
        default=1.0, min=0.1, max=4.0,
    )
    reference_elevation_offset_studs: FloatProperty(
        name="Reference Elevation Offset", description="Raise or lower the imported DEM relative to sea level",
        default=0.0, min=-16384.0, max=16384.0,
        unit="LENGTH",
    )
    cryosphere_enabled: BoolProperty(name="Simulate Snowpack & Glacier Ice", default=False)
    cryosphere_years: IntProperty(name="Simulation Years", default=12, min=1, max=100)
    cryosphere_annual_precipitation_m: FloatProperty(name="Annual Precipitation (m)", default=1.4, min=0.0, max=20.0)
    cryosphere_temperature_min_c: FloatProperty(name="Climate Minimum (°C)", default=-25.0, min=-80.0, max=10.0)
    cryosphere_temperature_max_c: FloatProperty(name="Climate Maximum (°C)", default=25.0, min=0.0, max=60.0)
    cryosphere_seasonal_amplitude_c: FloatProperty(name="Seasonal Temperature Swing (°C)", default=9.0, min=0.0, max=30.0)
    cryosphere_degree_day_factor_mm_c_day: FloatProperty(name="Snow Melt Factor (mm/°C/day)", default=3.0, min=0.0, max=20.0)
    cryosphere_firn_storage_mwe: FloatProperty(name="Firn Compaction Threshold (m SWE)", default=2.5, min=0.1, max=20.0)
    cryosphere_ice_flow_scale: FloatProperty(name="Glacier Flow Scale", default=1.0, min=0.0, max=10.0)
    scree_fan_min_source_slope_degrees: FloatProperty(name="Fan Source Slope (degrees)", default=42.0, min=10.0, max=88.0)
    scree_fan_max_count: IntProperty(name="Maximum Debris Fans", default=96, min=1, max=512)
    scree_fan_length_studs: FloatProperty(name="Fan Length", default=256.0, min=16.0, max=4096.0, unit="LENGTH")
    scree_fan_width_studs: FloatProperty(name="Fan Width", default=192.0, min=8.0, max=4096.0, unit="LENGTH")
    scree_fan_deposit_depth_studs: FloatProperty(name="Maximum Deposit Depth", default=3.0, min=0.1, max=64.0, unit="LENGTH")
    scree_fan_coarse_grain_mm: FloatProperty(name="Apex Grain Size (mm)", default=128.0, min=1.0, max=2048.0)
    scree_fan_fine_grain_mm: FloatProperty(name="Toe Grain Size (mm)", default=0.25, min=0.01, max=128.0)
    export_tiles: CollectionProperty(name="Export Tile Selection", type=RBLX_PG_ExportTile)
    export_preview_ready: BoolProperty(name="Export Preview Ready", default=False)
    export_preview_signature: StringProperty(name="Export Preview Signature", default="")
    export_include_caves: BoolProperty(
        name="Include Caves & Overhangs", default=True,
        description="Include generated cave networks, chambers and cliff shelves in terrain tile geology sidecars",
    )
    export_include_water: BoolProperty(
        name="Include Water & Waterfalls", default=True,
        description="Bundle generated rivers, lakes, waterfalls, runoff surfaces and lake islands in this export",
    )
    pad_width_studs: FloatProperty(name="Building Pad Width", default=128, min=8, max=4096, unit="LENGTH")
    pad_depth_studs: FloatProperty(name="Building Pad Depth", default=128, min=8, max=4096, unit="LENGTH")
    pad_falloff_studs: FloatProperty(name="Pad Transition", default=24, min=0, max=1024, unit="LENGTH")
    curve_kind: EnumProperty(name="Curve Type", items=[
        ("ROAD","Road","Road guide"),
        ("RIVER","River","River / water guide")], default="ROAD")
    curve_width_studs: FloatProperty(name="Curve Width", default=18, min=1, max=256, unit="LENGTH")
    curve_surface_offset_studs: FloatProperty(name="Curve Surface Offset", default=0.25, min=-32, max=32, unit="LENGTH")
    river_depth_studs: FloatProperty(name="River Channel Depth", default=6, min=0.25, max=128, unit="LENGTH")
    road_shoulder_studs: FloatProperty(name="Road Shoulder", default=12, min=0, max=512, unit="LENGTH")
    road_crown_studs: FloatProperty(name="Road Crown", default=0.5, min=-8, max=8, unit="LENGTH")
    road_max_grade_percent: FloatProperty(name="Maximum Road Grade (%)", default=12.0, min=0.5, max=35.0)
    road_vertical_curve_length_studs: FloatProperty(name="Vertical Curve Length", default=64.0, min=0.0, max=2048.0, unit="LENGTH")
    river_bank_studs: FloatProperty(name="River Bank Width", default=12, min=0, max=512, unit="LENGTH")
    river_discharge_m3_s: FloatProperty(name="River Discharge (m³/s)", default=1.5, min=0.01, max=1000.0)
    river_manning_roughness: FloatProperty(name="Manning Roughness", default=0.035, min=0.005, max=0.2)
    river_time_step_seconds: FloatProperty(name="River Time Step (s)", default=1.0, min=0.01, max=60.0)
    river_simulation_steps: IntProperty(name="River Simulation Steps", default=128, min=1, max=4096)
    river_sediment_capacity: FloatProperty(name="Sediment Capacity", default=0.15, min=0.0, max=2.0)
    river_erosion_rate_m_per_hour: FloatProperty(name="Bed Erosion (m/hour)", default=2.0, min=0.0, max=100.0)
    river_deposition_rate_m_per_hour: FloatProperty(name="Sediment Deposition (m/hour)", default=2.0, min=0.0, max=100.0)
    surface_rainfall_mm_per_hour: FloatProperty(name="Surface Rainfall (mm/hour)", default=25.0, min=0.0, max=500.0)
    surface_infiltration_mm_per_hour: FloatProperty(name="Soil Infiltration (mm/hour)", default=2.0, min=0.0, max=500.0)
    surface_hydrology_duration_seconds: FloatProperty(name="Hydrology Duration (seconds)", default=300.0, min=1.0, max=86400.0)
    surface_hydrology_time_step_seconds: FloatProperty(name="Hydrology Time Step (seconds)", default=15.0, min=0.1, max=600.0)
    surface_hydrology_roughness: FloatProperty(name="Surface Manning Roughness", default=0.035, min=0.005, max=0.2)
    surface_hydrology_sediment_capacity: FloatProperty(name="Surface Sediment Capacity", default=0.15, min=0.0, max=2.0)
    surface_hydrology_erosion_mm_per_hour: FloatProperty(name="Surface Erosion (mm/hour)", default=2.0, min=0.0, max=100.0)
    surface_hydrology_deposition_mm_per_hour: FloatProperty(name="Surface Deposition (mm/hour)", default=2.0, min=0.0, max=100.0)
    surface_hydrology_open_boundary: BoolProperty(name="Drain at World Boundary", default=True)

    # Connected watershed and automatic river authoring.
    hydrology_channel_threshold_cells: FloatProperty(
        name="Channel Accumulation Threshold",
        description="Minimum D8 contributing area in samples before a stream is extracted",
        default=48.0, min=2.0, max=1000000.0,
    )
    hydrology_minimum_stream_order: IntProperty(
        name="Minimum Stream Order", default=1, min=1, max=32,
    )
    hydrology_channel_width_studs: FloatProperty(
        name="Main Channel Width", default=16.0, min=2.0, max=512.0,
        unit="LENGTH",
    )
    hydrology_channel_depth_studs: FloatProperty(
        name="Main Channel Depth", default=6.0, min=0.25, max=128.0,
        unit="LENGTH",
    )
    hydrology_valley_width_studs: FloatProperty(
        name="River Valley Width", default=128.0, min=8.0, max=4096.0,
        unit="LENGTH",
    )
    hydrology_valley_depth_studs: FloatProperty(
        name="River Valley Depth", default=12.0, min=0.0, max=256.0,
        unit="LENGTH",
    )
    hydrology_water_base_depth_studs: FloatProperty(
        name="Base River Water Depth", default=1.5, min=0.1, max=64.0,
        unit="LENGTH",
    )
    hydrology_water_depth_scale_studs: FloatProperty(
        name="Flow Depth Scale", default=2.5, min=0.0, max=64.0,
        unit="LENGTH",
    )
    hydrology_waterfall_drop_threshold_studs: FloatProperty(
        name="Waterfall Drop Threshold", default=8.0, min=0.5, max=512.0,
        unit="LENGTH",
    )
    hydrology_create_water_geometry: BoolProperty(
        name="Generate Water Geometry", default=True,
    )
    hydrology_overland_water_minimum_depth_m: FloatProperty(
        name="Minimum Runoff Water Depth (m)", default=0.002, min=0.0, max=1.0,
    )

    # Coastal profile controls.
    coastal_beach_width_studs: FloatProperty(
        name="Beach Width", default=48.0, min=0.0, max=2048.0,
        unit="LENGTH",
    )
    coastal_beach_height_studs: FloatProperty(
        name="Beach Rise", default=2.0, min=0.0, max=128.0,
        unit="LENGTH",
    )
    coastal_tidal_flat_width_studs: FloatProperty(
        name="Tidal Flat Width", default=36.0, min=0.0, max=2048.0,
        unit="LENGTH",
    )
    coastal_tidal_flat_depth_studs: FloatProperty(
        name="Tidal Flat Depth", default=1.25, min=0.0, max=64.0,
        unit="LENGTH",
    )
    coastal_cliff_band_width_studs: FloatProperty(
        name="Coastal Cliff Band", default=24.0, min=0.0, max=1024.0,
        unit="LENGTH",
    )
    coastal_cliff_lip_height_studs: FloatProperty(
        name="Coastal Cliff Lip", default=18.0, min=0.0, max=512.0,
        unit="LENGTH",
    )
    coastal_island_spacing_studs: FloatProperty(
        name="Offshore Island Spacing", default=900.0, min=64.0, max=8192.0,
        unit="LENGTH",
    )
    coastal_island_radius_studs: FloatProperty(
        name="Offshore Island Radius", default=72.0, min=8.0, max=1024.0,
        unit="LENGTH",
    )
    coastal_island_peak_height_studs: FloatProperty(
        name="Offshore Island Relief", default=28.0, min=0.0, max=512.0,
        unit="LENGTH",
    )
    coastal_generate_islands: BoolProperty(
        name="Generate Offshore Islands", default=True,
    )
    coastal_boundary_is_shore: BoolProperty(
        name="Treat Selected World Edge as Coast", default=False,
    )
    deform_mode: EnumProperty(name="Brush Mode", items=[
        ("RAISE", "Raise", "Raise terrain"),
        ("LOWER", "Lower", "Lower terrain"),
        ("SMOOTH", "Smooth", "Smooth local elevation variation"),
        ("FLATTEN", "Flatten", "Blend terrain toward the height under the cursor")], default="RAISE")
    deform_radius_studs: FloatProperty(name="Brush Radius", default=64, min=4, max=4096, unit="LENGTH")
    deform_strength_studs: FloatProperty(name="Brush Strength", default=12, min=0.01, max=512, unit="LENGTH")
    deform_falloff: FloatProperty(name="Brush Falloff", default=0.25, min=0, max=0.95)
    deform_smooth_factor: FloatProperty(name="Smooth Amount", default=0.35, min=0, max=1)
    resolution_mode: EnumProperty(
        name="Resolution Strategy",
        description="Automatic sample spacing for previews and editing, or use the manual grid value",
        items=[
            ("MANUAL", "Manual", "Use the Grid Resolution value"),
            ("PREVIEW", "Large World Preview", "Adapt to approximately 256-stud sample spacing"),
            ("AUTHORING", "World Authoring", "Adapt to approximately 64-stud sample spacing"),
            ("DETAIL", "High Detail", "Adapt to approximately 16-stud sample spacing"),
        ],
        default="MANUAL",
    )
    generation_memory_limit_mb: IntProperty(
        name="Generation RAM Limit (MiB)",
        description="Refuse generation when the calibrated peak estimate exceeds this limit",
        default=512, min=256, max=65536,
    )
    generation_use_process_worker: BoolProperty(
        name="Use Isolated Generation Worker",
        description="Run base heightfield, hydraulic erosion and thermal/scree calculations in an isolated background process; Blender data is only touched on the foreground thread",
        default=False,
    )
    generation_memory_calibration_ratio: FloatProperty(
        name="Measured RAM Calibration",
        description="Per-user multiplier learned from observed process RSS during completed generations",
        default=1.0, min=0.5, max=8.0, precision=2,
    )
    generation_last_estimated_peak_mb: FloatProperty(
        name="Last Estimated Peak (MiB)", default=0.0, min=0.0, precision=1,
    )
    generation_last_observed_growth_mb: FloatProperty(
        name="Last Observed RAM Growth (MiB)", default=0.0, min=0.0, precision=1,
    )
    generation_last_elapsed_seconds: FloatProperty(
        name="Last Generation Time (s)", default=0.0, min=0.0, precision=1,
    )
    generation_last_cache_summary: StringProperty(
        name="Last Field Cache Result", default="not measured",
    )
    resolution: IntProperty(name="Grid Resolution", default=129, min=17, max=1025)
    seed: IntProperty(name="Random Seed", default=_DEFAULT_RANDOM_SEED, min=0, max=2147483647)
    landmass: FloatProperty(name="Land Coverage", default=0.48, min=0.05, max=1.0)
    continent_scale: FloatProperty(name="Continent Scale", default=1.25, min=0.1, max=8)
    continent_power: FloatProperty(name="Continent Shape", default=1.7, min=0.2, max=4)
    warp_strength: FloatProperty(name="Domain Warp", default=0.18, min=0, max=1.5)
    macro_amplitude: FloatProperty(name="Macro Relief", default=0.42, min=0, max=1.5)
    hills_amplitude: FloatProperty(name="Hill Relief", default=0.11, min=0, max=0.8)
    detail_amplitude: FloatProperty(name="Surface Detail", default=0.018, min=0, max=0.2)
    mountain_amplitude: FloatProperty(name="Mountain Height", default=0.68, min=0, max=2)
    mountain_scale: FloatProperty(name="Ridge Scale", default=2.8, min=0.2, max=12)
    mountain_ridge_width: FloatProperty(name="Ridge Sharpness", default=0.58, min=0.25, max=1.5)
    range_angle: FloatProperty(name="Range Direction", default=28, min=-180, max=180)
    range_frequency: FloatProperty(name="Range Frequency", default=2.4, min=0.2, max=10)
    valley_strength: FloatProperty(name="Valley Definition", default=0.32, min=0, max=1)
    plateau_strength: FloatProperty(name="Plateau Blend", default=0, min=0, max=1)
    terrace_steps: IntProperty(name="Terrace Steps (0=off)", default=0, min=0, max=64)
    coastal_shelf: FloatProperty(name="Coastal Shelf", default=0.12, min=0.01, max=0.5)
    erosion_iterations: IntProperty(name="Hydraulic Droplets", default=0, min=0, max=200000)
    erosion_rain: FloatProperty(name="Erosion Rain", default=0.035, min=0.001, max=0.2)
    erosion_inertia: FloatProperty(name="Droplet Inertia", default=0.32, min=0.0, max=0.95)
    erosion_evaporation: FloatProperty(name="Water Evaporation", default=0.015, min=0.0, max=0.95)
    erosion_min_slope: FloatProperty(name="Minimum Droplet Slope", default=0.01, min=0.0001, max=0.25)
    erosion_capacity: FloatProperty(name="Sediment Capacity", default=3.0, min=0.1, max=10)
    erosion_deposition: FloatProperty(name="Deposition", default=0.3, min=0, max=1)
    biome_temperature_offset: FloatProperty(name="Temperature Bias", default=0.0, min=-0.5, max=0.5)
    biome_moisture_offset: FloatProperty(name="Moisture Bias", default=0.0, min=-0.5, max=0.5)
    topsoil_depth_studs: FloatProperty(name="Topsoil Depth", default=8.0, min=4.0, max=256.0, unit="LENGTH")
    subsoil_depth_studs: FloatProperty(name="Subsoil Depth", default=32.0, min=4.0, max=512.0, unit="LENGTH")
    surface_season: EnumProperty(
        name="Surface Season",
        description="Seasonal foliage and snowline treatment used by automatic surface classification",
        items=[
            ("SPRING", "Spring", "Regrowth, wet soils and transitional snow cover"),
            ("SUMMER", "Summer", "Full foliage and reduced seasonal snow cover"),
            ("AUTUMN", "Autumn", "Dormant foliage and cooler surface conditions"),
            ("WINTER", "Winter", "Reduced foliage and increased snow cover"),
        ],
        default="SUMMER",
    )
    surface_geology_profile: EnumProperty(
        name="Surface Geology",
        description="Choose an automatic or dominant geological composition for exposed surfaces",
        items=[
            ("AUTO", "Automatic", "Infer sedimentary, igneous and metamorphic exposure from terrain and biome"),
            ("SEDIMENTARY", "Sedimentary", "Favor sedimentary rock and weathered soil surfaces"),
            ("IGNEOUS", "Igneous", "Favor volcanic and crystalline rock surfaces"),
            ("METAMORPHIC", "Metamorphic", "Favor foliated and recrystallized rock exposure"),
        ],
        default="AUTO",
    )
    surface_variation_strength: FloatProperty(
        name="Surface Spatial Variation",
        description="Strength of deterministic world-space material mottling and local variation",
        default=0.12, min=0.0, max=0.5,
    )
    surface_blend_strength: FloatProperty(
        name="Surface Material Blending",
        description="Strength of continuous two-material transitions on mesh surfaces",
        default=1.0, min=0.0, max=1.0,
    )
    surface_water_proximity_studs: FloatProperty(
        name="Water Influence Distance",
        description="World-space falloff for lowland moisture and shoreline material transitions",
        default=160.0, min=8.0, max=4096.0,
        unit="LENGTH",
    )
    cave_count: IntProperty(name="Cave Networks", default=2, min=0, max=8)
    cave_radius_studs: FloatProperty(name="Cave Radius", default=12.0, min=4.0, max=64.0, unit="LENGTH")
    manual_cave_radius_studs: FloatProperty(name="Manual Cave Radius", default=10.0, min=2.0, max=64.0, unit="LENGTH")
    manual_cave_length_studs: FloatProperty(name="New Cave Segment Length", default=64.0, min=8.0, max=512.0, unit="LENGTH")
    overhang_density: FloatProperty(name="Overhang Density", default=0.22, min=0.0, max=1.0)
    overhang_length_studs: FloatProperty(name="Overhang Length", default=48.0, min=8.0, max=128.0, unit="LENGTH")
    environment_enabled: BoolProperty(name="Generate Environmental Instances", default=True)
    environment_asset_keys: StringProperty(
        name="Environmental Asset Keys",
        description="Comma-separated preset keys selected by an Environmental Asset Collection; leave empty for biome defaults",
        default="",
    )
    tree_density: FloatProperty(name="Tree Density", default=0.12, min=0.0, max=0.45)
    rock_density: FloatProperty(name="Rock Density", default=0.055, min=0.0, max=0.45)
    vegetation_density: FloatProperty(name="Ground Vegetation Density", default=0.012, min=0.0, max=0.25)
    environment_debris_density: FloatProperty(name="Natural Debris Density", default=0.022, min=0.0, max=0.20)
    environment_riverbank_density: FloatProperty(name="Riverbank Vegetation Density", default=0.032, min=0.0, max=0.30)
    environment_ice_density: FloatProperty(name="Snow & Ice Formation Density", default=0.012, min=0.0, max=0.20)
    tree_spacing_studs: FloatProperty(name="Tree Scatter Spacing", default=88.0, min=16.0, max=512.0, unit="LENGTH")
    rock_spacing_studs: FloatProperty(name="Rock Scatter Spacing", default=64.0, min=16.0, max=512.0, unit="LENGTH")
    vegetation_spacing_studs: FloatProperty(name="Vegetation Scatter Spacing", default=28.0, min=8.0, max=256.0, unit="LENGTH")
    environment_debris_spacing_studs: FloatProperty(name="Debris Scatter Spacing", default=52.0, min=8.0, max=256.0, unit="LENGTH")
    environment_riverbank_spacing_studs: FloatProperty(name="Riverbank Scatter Spacing", default=24.0, min=8.0, max=256.0, unit="LENGTH")
    environment_ice_spacing_studs: FloatProperty(name="Ice Formation Scatter Spacing", default=56.0, min=8.0, max=256.0, unit="LENGTH")
    environment_min_scale: FloatProperty(name="Minimum Instance Scale", default=0.78, min=0.25, max=2.5)
    environment_max_scale: FloatProperty(name="Maximum Instance Scale", default=1.28, min=0.25, max=2.5)
    environment_max_instances_per_tile: IntProperty(name="Maximum Instances per Tile", default=12000, min=1, max=50000)
    environment_collision_enabled: BoolProperty(name="Avoid Environment Collisions", default=True)
    environment_collision_use_3d_bounds: BoolProperty(
        name="Use Studio 3D Model-Bounds Collision",
        description="Defer collision selection to Roblox Studio using actual oriented LOD0 part bounds instead of estimated 2D asset footprints",
        default=True,
    )
    environment_collision_margin_studs: FloatProperty(name="Collision Clearance", default=1.0, min=0.0, max=8.0, unit="LENGTH")
    environment_ecology_enabled: BoolProperty(name="Simulate Ecological Growth", default=True)
    environment_runtime_ecology_enabled: BoolProperty(
        name="Enable Live Runtime Ecology",
        description="Generate an optional server-side ecology controller for runtime growth, drought stress, fire and bounded seed dispersal",
        default=False,
    )
    environment_ecology_years: IntProperty(name="Ecological Age (years)", default=30, min=0, max=300)
    environment_soil_fertility: FloatProperty(name="Soil Fertility", default=0.68, min=0.0, max=1.0)
    environment_seasonal_variability: FloatProperty(name="Seasonal Climate Variability", default=0.35, min=0.0, max=1.0)
    environment_fire_return_interval: FloatProperty(name="Fire Return Interval (years, 0 = disabled)", default=60.0, min=0.0, max=1000.0)
    environment_seed_dispersal_enabled: BoolProperty(name="Enable Seed Dispersal", default=True)
    environment_seed_dispersal_probability: FloatProperty(name="Seed Dispersal Probability", default=0.32, min=0.0, max=1.0)
    environment_seed_dispersal_distance: FloatProperty(name="Seed Dispersal Distance (studs)", default=48.0, min=8.0, max=64.0)
    environment_seed_dispersal_generations: IntProperty(name="Seed Dispersal Generations", default=3, min=1, max=4)
    environment_max_seedlings: IntProperty(name="Maximum New Seedlings per Tile", default=5000, min=0, max=10000)
    environment_lod_enabled: BoolProperty(name="Use Environment LOD", default=False)
    environment_lod_medium_distance: FloatProperty(name="Environment LOD Medium Distance", default=320.0, min=50.0, max=5000.0)
    environment_lod_low_distance: FloatProperty(name="Environment LOD Low Distance", default=900.0, min=100.0, max=10000.0)
    environment_lod_hysteresis: FloatProperty(name="Environment LOD Hysteresis", default=40.0, min=5.0, max=500.0)
    mesh_lod_enabled: BoolProperty(name="Export three mesh LOD tiers", default=False)
    mesh_collision_enabled: BoolProperty(name="Export watertight volumetric collision", default=True)
    mesh_collision_stride: IntProperty(name="Collision Grid Stride", default=4, min=2, max=8, step=2)
    mesh_collision_voxel_size: IntProperty(name="Collision Volume Voxel Size", default=16, min=8, max=32, step=4)
    mesh_collision_bottom_depth: FloatProperty(name="Collision Volume Bottom Depth", default=256.0, min=32.0, max=2048.0)
    mesh_collision_precision: FloatProperty(
        name="Tunable Collision Precision", default=0.78, min=0.0, max=1.0,
        description="Collision precision/performance tradeoff used only when Collision Fidelity is Tunable",
    )
    mesh_lod_medium_distance: FloatProperty(name="LOD High → Medium Distance", default=600.0, min=100.0, max=5000.0)
    mesh_lod_low_distance: FloatProperty(name="LOD Medium → Low Distance", default=1600.0, min=200.0, max=10000.0)
    mesh_lod_hysteresis: FloatProperty(name="LOD Distance Hysteresis", default=100.0, min=10.0, max=500.0)
    mesh_collision_fidelity: EnumProperty(name="Collision Fidelity", items=[
        ("BOX", "Box", "Lowest-cost bounding box"),
        ("HULL", "Hull", "Convex hull collision"),
        ("DEFAULT", "Default", "Roblox default approximate collision"),
        ("PRECISE_CONVEX_DECOMPOSITION", "Precise Convex", "Highest-cost approximate collision"),
        ("TUNABLE", "Tunable", "Use Roblox tunable convex decomposition precision where available")
    ], default="DEFAULT")
    mesh_render_fidelity: EnumProperty(name="Render Fidelity", items=[
        ("PERFORMANCE", "Performance", "Prefer lower render cost for large terrain chunks"),
        ("AUTOMATIC", "Automatic", "Use Roblox distance-based mesh render fidelity")
    ], default="PERFORMANCE")
    mesh_cast_shadows: BoolProperty(name="Terrain Meshes Cast Shadows", default=True)
    mesh_albedo_image: PointerProperty(
        name="Authored Albedo Image", type=bpy.types.Image,
        description="Optional artist-authored base-color base layer sampled with the active chunk UV map",
    )
    mesh_albedo_layer2_image: PointerProperty(
        name="Albedo Overlay 2 Image", type=bpy.types.Image,
        description="Optional second albedo layer; blended over the base with its optional grayscale mask",
    )
    mesh_albedo_layer2_mask: PointerProperty(
        name="Albedo Overlay 2 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask; white shows Overlay 2 and black hides it",
    )
    mesh_albedo_layer2_opacity: FloatProperty(
        name="Albedo Overlay 2 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_albedo_layer3_image: PointerProperty(
        name="Albedo Overlay 3 Image", type=bpy.types.Image,
        description="Optional third albedo layer; blended over the previous layers with its optional grayscale mask",
    )
    mesh_albedo_layer3_mask: PointerProperty(
        name="Albedo Overlay 3 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask; white shows Overlay 3 and black hides it",
    )
    mesh_albedo_layer3_opacity: FloatProperty(
        name="Albedo Overlay 3 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_albedo_layer4_image: PointerProperty(
        name="Albedo Overlay 4 Image", type=bpy.types.Image,
        description="Optional additional albedo layer; blended over previous layers with a grayscale mask",
    )
    mesh_albedo_layer4_mask: PointerProperty(
        name="Albedo Overlay 4 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask; white shows this layer and black hides it",
    )
    mesh_albedo_layer4_opacity: FloatProperty(
        name="Albedo Overlay 4 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_albedo_layer5_image: PointerProperty(
        name="Albedo Overlay 5 Image", type=bpy.types.Image,
        description="Optional additional albedo layer; blended over previous layers with a grayscale mask",
    )
    mesh_albedo_layer5_mask: PointerProperty(
        name="Albedo Overlay 5 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask; white shows this layer and black hides it",
    )
    mesh_albedo_layer5_opacity: FloatProperty(
        name="Albedo Overlay 5 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_albedo_layer6_image: PointerProperty(
        name="Albedo Overlay 6 Image", type=bpy.types.Image,
        description="Optional additional albedo layer; blended over previous layers with a grayscale mask",
    )
    mesh_albedo_layer6_mask: PointerProperty(
        name="Albedo Overlay 6 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask; white shows this layer and black hides it",
    )
    mesh_albedo_layer6_opacity: FloatProperty(
        name="Albedo Overlay 6 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_albedo_layer7_image: PointerProperty(
        name="Albedo Overlay 7 Image", type=bpy.types.Image,
        description="Optional additional albedo layer; blended over previous layers with a grayscale mask",
    )
    mesh_albedo_layer7_mask: PointerProperty(
        name="Albedo Overlay 7 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask; white shows this layer and black hides it",
    )
    mesh_albedo_layer7_opacity: FloatProperty(
        name="Albedo Overlay 7 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_albedo_layer8_image: PointerProperty(
        name="Albedo Overlay 8 Image", type=bpy.types.Image,
        description="Optional additional albedo layer; blended over previous layers with a grayscale mask",
    )
    mesh_albedo_layer8_mask: PointerProperty(
        name="Albedo Overlay 8 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask; white shows this layer and black hides it",
    )
    mesh_albedo_layer8_opacity: FloatProperty(
        name="Albedo Overlay 8 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_normal_overlay_image: PointerProperty(
        name="Normal Overlay Image", type=bpy.types.Image,
        description="Optional additional normal map blended over the generated or authored base map",
    )
    mesh_normal_overlay_mask: PointerProperty(
        name="Normal Overlay Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for the normal overlay",
    )
    mesh_normal_overlay_opacity: FloatProperty(
        name="Normal Overlay Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_roughness_overlay_image: PointerProperty(
        name="Roughness Overlay Image", type=bpy.types.Image,
        description="Optional additional roughness map blended over the generated or authored base map",
    )
    mesh_roughness_overlay_mask: PointerProperty(
        name="Roughness Overlay Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for the roughness overlay",
    )
    mesh_roughness_overlay_opacity: FloatProperty(
        name="Roughness Overlay Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_metalness_overlay_image: PointerProperty(
        name="Metalness Overlay Image", type=bpy.types.Image,
        description="Optional additional metalness map blended over the generated or authored base map",
    )
    mesh_metalness_overlay_mask: PointerProperty(
        name="Metalness Overlay Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for the metalness overlay",
    )
    mesh_metalness_overlay_opacity: FloatProperty(
        name="Metalness Overlay Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_normal_overlay2_image: PointerProperty(
        name="Normal Overlay 2 Image", type=bpy.types.Image,
        description="Optional additional normal map layer 2",
    )
    mesh_normal_overlay2_mask: PointerProperty(
        name="Normal Overlay 2 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for normal overlay 2",
    )
    mesh_normal_overlay2_opacity: FloatProperty(
        name="Normal Overlay 2 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_normal_overlay3_image: PointerProperty(
        name="Normal Overlay 3 Image", type=bpy.types.Image,
        description="Optional additional normal map layer 3",
    )
    mesh_normal_overlay3_mask: PointerProperty(
        name="Normal Overlay 3 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for normal overlay 3",
    )
    mesh_normal_overlay3_opacity: FloatProperty(
        name="Normal Overlay 3 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_roughness_overlay2_image: PointerProperty(
        name="Roughness Overlay 2 Image", type=bpy.types.Image,
        description="Optional additional roughness map layer 2",
    )
    mesh_roughness_overlay2_mask: PointerProperty(
        name="Roughness Overlay 2 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for roughness overlay 2",
    )
    mesh_roughness_overlay2_opacity: FloatProperty(
        name="Roughness Overlay 2 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_roughness_overlay3_image: PointerProperty(
        name="Roughness Overlay 3 Image", type=bpy.types.Image,
        description="Optional additional roughness map layer 3",
    )
    mesh_roughness_overlay3_mask: PointerProperty(
        name="Roughness Overlay 3 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for roughness overlay 3",
    )
    mesh_roughness_overlay3_opacity: FloatProperty(
        name="Roughness Overlay 3 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_metalness_overlay2_image: PointerProperty(
        name="Metalness Overlay 2 Image", type=bpy.types.Image,
        description="Optional additional metalness map layer 2",
    )
    mesh_metalness_overlay2_mask: PointerProperty(
        name="Metalness Overlay 2 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for metalness overlay 2",
    )
    mesh_metalness_overlay2_opacity: FloatProperty(
        name="Metalness Overlay 2 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_metalness_overlay3_image: PointerProperty(
        name="Metalness Overlay 3 Image", type=bpy.types.Image,
        description="Optional additional metalness map layer 3",
    )
    mesh_metalness_overlay3_mask: PointerProperty(
        name="Metalness Overlay 3 Mask", type=bpy.types.Image,
        description="Optional Non-Color grayscale mask for metalness overlay 3",
    )
    mesh_metalness_overlay3_opacity: FloatProperty(
        name="Metalness Overlay 3 Opacity", default=1.0, min=0.0, max=1.0,
    )
    mesh_normal_image: PointerProperty(
        name="Authored Tangent Normal Image", type=bpy.types.Image,
        description="Optional tangent-space normal image in Roblox OpenGL convention; set its color space to Non-Color",
    )
    mesh_roughness_image: PointerProperty(
        name="Authored Roughness Image", type=bpy.types.Image,
        description="Optional non-color roughness image; its red channel is exported",
    )
    mesh_metalness_image: PointerProperty(
        name="Authored Metalness Image", type=bpy.types.Image,
        description="Optional non-color metalness image; its red channel is exported",
    )
    albedo_paint_color: FloatVectorProperty(
        name="Free Albedo Brush Color", subtype="COLOR", size=3,
        min=0.0, max=1.0, default=(0.58, 0.40, 0.23),
        description="sRGB brush color for painting any base color independently of the Roblox material palette",
    )
    thermal_iterations: IntProperty(name="Thermal Passes", default=0, min=0, max=100)
    thermal_talus: FloatProperty(name="Talus Threshold", default=0.035, min=0, max=0.5)
    thermal_strength: FloatProperty(name="Thermal Strength", default=0.18, min=0, max=1)
    scree_enabled: BoolProperty(
        name="Enable Talus & Scree", description="Redistribute material downslope where local slope exceeds the physical talus angle",
        default=False,
    )
    scree_iterations: IntProperty(name="Scree Passes", default=2, min=0, max=12)
    scree_talus_angle_degrees: FloatProperty(name="Talus Angle (degrees)", default=34.0, min=10.0, max=60.0)
    scree_strength: FloatProperty(name="Scree Transport Strength", default=0.12, min=0.0, max=0.5)
    river_strength: FloatProperty(name="River Carving", default=0.025, min=0, max=0.2)
    river_threshold: FloatProperty(name="Drainage Accumulation Threshold", default=0.002, min=0.0001, max=0.1)
    edge_falloff: FloatProperty(name="Edge Falloff", default=0.10, min=0.01, max=0.8)
    region_profile: EnumProperty(name="Region Profile", items=[
        ("CUSTOM","Custom","Use the climate and individual controls without a regional multiplier"),
        ("SNOWY_MOUNTAINS","Alpine Mountains","High alpine relief and connected mountain chains"),
        ("HIGHLANDS","Elevated Highlands","Rolling elevated terrain with broad shoulders"),
        ("RIVER_VALLEY","River Basin","Broad lowland basin with stronger drainage"),
        ("PLAINS","Grassland Plains","Low-relief grasslands and subdued mountain influence"),
        ("SWAMPLANDS","Wetlands","Very low relief with soft surface variation"),
        ("SOUTHERN_COAST","Coastal Lowlands","Coastal shelves, cliffs and rolling coastal uplands"),
        ("VOLCANIC_RANGES","Volcanic Terrain","Strong rugged relief and pronounced ridgelines")], default="CUSTOM")
    biome: EnumProperty(name="Climate Profile", items=[
        ("TEMPERATE","Temperate","Balanced hills, forests and mountains"),
        ("ALPINE","Alpine","Sharper high relief and broad mountain systems"),
        ("ARID","Arid","Broad dry basins and subdued surface detail"),
        ("TROPICAL","Tropical","Rolling humid lowlands and rugged uplands"),
        ("VOLCANIC","Volcanic","High-contrast ridges and volcanic massifs")], default="TEMPERATE")
    paint_material: EnumProperty(name="Paint Material", items=_paint_material_enum_items)
    paint_biome: EnumProperty(name="Paint Biome", items=[
        (name, name.replace("_", " ").title(), "Paint biome transition: " + name.replace("_", " ").title())
        for name in BIOME_IDS if name != "COASTAL"
    ], default="TEMPERATE_FOREST")
    biome_paint_radius_studs: FloatProperty(name="Biome Brush Radius", default=256.0, min=8.0, max=8192.0, unit="LENGTH")
    biome_paint_strength: FloatProperty(name="Biome Brush Strength", default=0.65, min=0.05, max=1.0)
    output_name: StringProperty(name="Object Name", default="RBLX_Terrain")
    smooth_shading: BoolProperty(name="Smooth Shading", default=True)

def _region_river_scale(s):
    return {"CUSTOM":1,"SNOWY_MOUNTAINS":0.8,"HIGHLANDS":0.9,"RIVER_VALLEY":1.8,
            "PLAINS":0.8,"SWAMPLANDS":1.4,"SOUTHERN_COAST":1.3,"VOLCANIC_RANGES":1.1}[s.region_profile]

def _resolved_generation_resolution(settings):
    return resolve_resolution(
        settings.width, settings.depth, settings.resolution,
        getattr(settings, "resolution_mode", "MANUAL"),
    )


def _config(s):
    climate = {"TEMPERATE":(1,1,1),"ALPINE":(1.22,1.15,1.0),"ARID":(0.62,0.8,0.65),
               "TROPICAL":(0.78,1.0,1.25),"VOLCANIC":(1.35,1.2,0.8)}[s.biome]
    region = {
        "CUSTOM":(1,1,1,1,1),
        "SNOWY_MOUNTAINS":(1.05,0.9,1.0,1.55,0.8),
        "HIGHLANDS":(0.9,1.35,0.95,0.9,0.9),
        "RIVER_VALLEY":(0.55,0.8,0.7,0.35,1.8),
        "PLAINS":(0.35,1.0,0.55,0.12,0.8),
        "SWAMPLANDS":(0.22,0.55,0.45,0.04,1.4),
        "SOUTHERN_COAST":(0.8,0.85,0.7,0.7,1.3),
        "VOLCANIC_RANGES":(1.15,0.8,0.9,1.7,1.1)
    }[s.region_profile]
    return TerrainConfig(width=s.width, depth=s.depth, world_span=s.world_span, origin_x=s.origin_x, origin_y=s.origin_y, height=s.height, resolution=_resolved_generation_resolution(s),
        seed=s.seed, landmass=s.landmass, continent_scale=s.continent_scale,
        continent_power=s.continent_power, warp_strength=s.warp_strength,
        macro_amplitude=s.macro_amplitude*climate[0]*region[0], hills_amplitude=s.hills_amplitude*climate[1]*region[1],
        detail_amplitude=s.detail_amplitude*climate[2]*region[2], mountain_amplitude=s.mountain_amplitude*climate[0]*region[3],
        mountain_scale=s.mountain_scale, mountain_ridge_width=s.mountain_ridge_width,
        range_angle=s.range_angle, range_frequency=s.range_frequency, valley_strength=s.valley_strength,
        plateau_strength=s.plateau_strength, terrace_steps=s.terrace_steps,
        coastal_shelf=s.coastal_shelf, ocean_depth=s.ocean_depth, erosion_iterations=s.erosion_iterations,
        erosion_rain=s.erosion_rain, erosion_capacity=s.erosion_capacity,
        erosion_deposition=s.erosion_deposition, thermal_iterations=s.thermal_iterations,
        thermal_talus=s.thermal_talus, thermal_strength=s.thermal_strength, edge_falloff=s.edge_falloff,
        river_strength=s.river_strength*_region_river_scale(s), river_threshold=s.river_threshold,
        biome=s.biome, biome_temperature_offset=s.biome_temperature_offset,
        biome_moisture_offset=s.biome_moisture_offset,
        erosion_inertia=s.erosion_inertia, erosion_evaporation=s.erosion_evaporation,
        erosion_min_slope=s.erosion_min_slope,
        scree_iterations=s.scree_iterations if s.scree_enabled else 0,
        scree_talus_angle_degrees=s.scree_talus_angle_degrees,
        scree_strength=s.scree_strength,
        reference_signature=(
            str(s.reference_image.get("rblxterrain_reference_sha256", ""))
            if s.reference_image is not None else ""
        ),
        reference_origin_x_studs=(
            float(s.reference_image.get("rblxterrain_reference_origin_x_studs", 0.0))
            if s.reference_image is not None else 0.0
        ),
        reference_origin_z_studs=(
            float(s.reference_image.get("rblxterrain_reference_origin_z_studs", 0.0))
            if s.reference_image is not None else 0.0
        ),
        reference_width_studs=(
            float(s.reference_image.get("rblxterrain_reference_width_studs", 0.0))
            if s.reference_image is not None else 0.0
        ),
        reference_depth_studs=(
            float(s.reference_image.get("rblxterrain_reference_depth_studs", 0.0))
            if s.reference_image is not None else 0.0
        ),
        reference_min_elevation_studs=(
            float(s.reference_image.get("rblxterrain_reference_min_elevation", 0.0))
            if s.reference_image is not None else 0.0
        ),
        reference_max_elevation_studs=(
            float(s.reference_image.get("rblxterrain_reference_max_elevation", 0.0))
            if s.reference_image is not None else 0.0
        ),
        reference_blend_strength=(
            s.reference_blend_strength if s.reference_image is not None else 0.0
        ),
        reference_height_scale=s.reference_height_scale,
        reference_elevation_offset_studs=s.reference_elevation_offset_studs,
        cryosphere_enabled=s.cryosphere_enabled,
        cryosphere_years=s.cryosphere_years,
        cryosphere_annual_precipitation_m=s.cryosphere_annual_precipitation_m,
        cryosphere_temperature_min_c=s.cryosphere_temperature_min_c,
        cryosphere_temperature_max_c=s.cryosphere_temperature_max_c,
        cryosphere_seasonal_amplitude_c=s.cryosphere_seasonal_amplitude_c,
        cryosphere_degree_day_factor_mm_c_day=s.cryosphere_degree_day_factor_mm_c_day,
        cryosphere_firn_storage_mwe=s.cryosphere_firn_storage_mwe,
        cryosphere_ice_flow_scale=s.cryosphere_ice_flow_scale
    )


def _palette_for_settings(settings):
    palette_path = bpy.path.abspath(settings.palette_file) if settings.palette_file else None
    return load_palette(palette_path)


def _reference_image_fields(image):
    """Read the imported Blender reference image as bottom-to-top value/mask grids."""
    width, height = int(image.size[0]), int(image.size[1])
    if width < 3 or height < 3:
        raise ValueError("Reference elevation image must be at least 3 x 3")
    pixels = array("f", [0.0]) * (width * height * 4)
    image.pixels.foreach_get(pixels)
    try:
        import numpy as np
        channels = np.asarray(pixels, dtype=np.float32).reshape((height, width, 4))
        return channels[:, :, 0], channels[:, :, 1]
    except ImportError:
        values = [[0.0] * width for _ in range(height)]
        masks = [[0.0] * width for _ in range(height)]
        for y in range(height):
            for x in range(width):
                offset = (y * width + x) * 4
                values[y][x] = float(pixels[offset])
                masks[y][x] = float(pixels[offset + 1])
        return values, masks


def _blend_imported_reference(base_grid, settings, cfg):
    """Fit the imported DEM to the current world envelope and blend its relief."""
    image = getattr(settings, "reference_image", None)
    strength = float(getattr(settings, "reference_blend_strength", 0.0))
    if image is None or strength <= 0.0:
        return base_grid
    try:
        source_origin_x = float(image["rblxterrain_reference_origin_x_studs"])
        source_origin_z = float(image["rblxterrain_reference_origin_z_studs"])
        source_width = float(image["rblxterrain_reference_width_studs"])
        source_depth = float(image["rblxterrain_reference_depth_studs"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Selected reference image has no valid RBLX Terrain DEM placement metadata: %s" % exc)
    values, mask = _reference_image_fields(image)
    rows = len(base_grid)
    columns = len(base_grid[0]) if rows else 0
    normalized_dem, coverage = sample_reference_to_target(
        values, mask,
        source_origin_x=source_origin_x,
        source_origin_z=source_origin_z,
        source_width_studs=source_width,
        source_depth_studs=source_depth,
        target_rows=rows,
        target_columns=columns,
        target_origin_x=cfg.origin_x,
        target_origin_z=cfg.origin_y,
        target_width_studs=cfg.width,
        target_depth_studs=cfg.depth,
    )
    minimum_elevation = float(cfg.reference_min_elevation_studs)
    maximum_elevation = float(cfg.reference_max_elevation_studs)
    height_scale = float(settings.reference_height_scale)
    elevation_offset = float(settings.reference_elevation_offset_studs)
    sea_level = float(settings.sea_level_y)
    vertical_range = float(cfg.height)
    source_range = maximum_elevation - minimum_elevation
    if not all(math.isfinite(value) for value in (
        minimum_elevation, maximum_elevation, height_scale,
        elevation_offset, sea_level, vertical_range, source_range,
    )):
        raise ValueError("Reference DEM elevation metadata contains non-finite values")
    if source_range < 0.0 or height_scale <= 0.0 or vertical_range <= 0.0:
        raise ValueError("Reference DEM elevation range, relief scale and world height must be valid")
    midpoint = (minimum_elevation + maximum_elevation) * 0.5
    try:
        import numpy as np
        normalized_dem = np.asarray(normalized_dem, dtype=np.float64)
        reference = (
            midpoint
            + (normalized_dem - 0.5) * source_range * height_scale
            + elevation_offset
            - sea_level
        ) / vertical_range
    except ImportError:
        reference = [
            [
                (
                    midpoint
                    + (float(value) - 0.5) * source_range * height_scale
                    + elevation_offset - sea_level
                ) / vertical_range
                for value in row
            ]
            for row in normalized_dem
        ]
    return blend_reference_heightfield(base_grid, reference, coverage, strength)


class RBLX_OT_import_reference_dem(bpy.types.Operator):
    bl_idname = "rblx_terrain.import_reference_dem"
    bl_label = "Import Reference DEM"
    bl_description = "Import georeferenced HGT, ASCII Grid, GeoTIFF or COG elevation data; optionally reproject and mosaic multiple sources"
    bl_options = {"REGISTER", "UNDO"}

    filepath: StringProperty(subtype="FILE_PATH")
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN"})
    files: CollectionProperty(name="Selected DEM Files", type=bpy.types.OperatorFileListElement, options={"HIDDEN"})
    source_crs: StringProperty(name="Source CRS", description="CRS to assign when a raster has no embedded CRS, e.g. EPSG:32615", default="")
    target_crs: StringProperty(name="Target CRS", description="Optional projected output CRS; leave blank to use the shared projected source CRS or choose local UTM automatically", default="")
    source_vertical_crs: StringProperty(name="Source Vertical CRS", description="Vertical datum to assign when the raster has no embedded vertical CRS, e.g. EPSG:5703", default="")
    target_vertical_crs: StringProperty(name="Target Vertical CRS", description="Vertical datum for imported elevations, e.g. EPSG:5703 or EPSG:5773; requires PROJ geoid grids when needed", default="")
    filter_glob: StringProperty(default="*.hgt;*.HGT;*.asc;*.ASC;*.tif;*.TIF;*.tiff;*.TIFF", options={"HIDDEN"})
    horizontal_units_to_studs: FloatProperty(
        name="Horizontal Units to Studs",
        description="Multiply source horizontal map units by this factor; use about 3.571 for metres",
        default=1.0 / 0.28, min=0.0001, max=10000.0,
    )
    vertical_units_to_studs: FloatProperty(
        name="Vertical Units to Studs",
        description="Multiply source elevation units by this factor before normalization",
        default=1.0 / 0.28, min=0.0001, max=10000.0,
    )
    srtm_cell_spacing_m: FloatProperty(
        name="Other HGT Cell Spacing (m)",
        description="Fallback spacing for non-standard HGT dimensions; standard 1201/3601 tiles are detected automatically",
        default=30.0, min=0.1, max=10000.0,
    )
    center_x: FloatProperty(name="World Center X", default=0.0, min=-131072.0, max=131072.0)
    center_z: FloatProperty(name="World Center Z", default=0.0, min=-131072.0, max=131072.0)

    def invoke(self, context, event):
        settings = context.scene.rblx_terrain
        self.center_x = float(settings.origin_x)
        self.center_z = float(settings.origin_y)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "horizontal_units_to_studs")
        layout.prop(self, "vertical_units_to_studs")
        layout.prop(self, "srtm_cell_spacing_m")
        layout.prop(self, "source_crs")
        layout.prop(self, "target_crs")
        layout.prop(self, "source_vertical_crs")
        layout.prop(self, "target_vertical_crs")
        layout.prop(self, "center_x")
        layout.prop(self, "center_z")

    def execute(self, context):
        path = bpy.path.abspath(self.filepath)
        extension = os.path.splitext(path)[1].casefold()
        try:
            selected_paths = [
                os.path.join(bpy.path.abspath(self.directory or os.path.dirname(path)), item.name)
                for item in self.files
            ]
            source_paths = selected_paths or [path]
            path = source_paths[0]
            extension = os.path.splitext(path.split("?", 1)[0])[1].casefold()
            use_geospatial_reader = (
                len(source_paths) > 1
                or bool(self.source_crs.strip())
                or bool(self.target_crs.strip())
                or bool(self.source_vertical_crs.strip())
                or bool(self.target_vertical_crs.strip())
                or any(
                    os.path.splitext(item.split("?", 1)[0])[1].casefold() in (".tif", ".tiff")
                    for item in source_paths
                )
            )
            if use_geospatial_reader:
                dem = read_geospatial_dem_sources(
                    source_paths,
                    source_crs=self.source_crs.strip() or None,
                    target_crs=self.target_crs.strip() or None,
                    source_vertical_crs=self.source_vertical_crs.strip() or None,
                    target_vertical_crs=self.target_vertical_crs.strip() or None,
                    horizontal_units_to_studs=self.horizontal_units_to_studs,
                    vertical_units_to_studs=self.vertical_units_to_studs,
                    max_dimension=2048,
                )
            elif extension == ".hgt":
                dem = read_srtm_hgt(
                    path,
                    vertical_units_to_studs=self.vertical_units_to_studs,
                    horizontal_units_to_studs=self.horizontal_units_to_studs,
                    default_cell_spacing_m=self.srtm_cell_spacing_m,
                    max_dimension=2048,
                )
            elif extension == ".asc":
                dem = read_esri_ascii_grid(
                    path,
                    horizontal_units_to_studs=self.horizontal_units_to_studs,
                    vertical_units_to_studs=self.vertical_units_to_studs,
                    max_dimension=2048,
                )
            else:
                raise ValueError("Choose HGT, ESRI ASCII Grid, GeoTIFF or Cloud Optimized GeoTIFF data")

            rows, columns = int(dem["rows"]), int(dem["columns"])
            minimum = float(dem["minimum_elevation"])
            maximum = float(dem["maximum_elevation"])
            elevation_range = max(1e-12, maximum - minimum)
            image = bpy.data.images.new(
                name="RBLX Reference DEM " + os.path.basename(path),
                width=columns, height=rows, alpha=True, float_buffer=True,
            )
            try:
                import numpy as np
                values = np.asarray(dem["values"], dtype=np.float32)[::-1, :]
                masks = np.asarray(dem["valid_mask"], dtype=np.float32)[::-1, :]
                normalized = np.clip((values - minimum) / elevation_range, 0.0, 1.0)
                rgba = np.ones((rows, columns, 4), dtype=np.float32)
                rgba[:, :, 0] = normalized
                rgba[:, :, 1] = masks
                rgba[:, :, 2] = 0.0
                image.pixels.foreach_set(rgba.reshape(-1))
            except ImportError:
                pixels = array("f", [0.0]) * (rows * columns * 4)
                for y in range(rows):
                    source_y = rows - 1 - y
                    for x in range(columns):
                        offset = (y * columns + x) * 4
                        pixels[offset] = max(0.0, min(
                            1.0, (float(dem["values"][source_y][x]) - minimum) / elevation_range
                        ))
                        pixels[offset + 1] = float(dem["valid_mask"][source_y][x])
                        pixels[offset + 3] = 1.0
                image.pixels.foreach_set(pixels)
            image.update()
            image.use_fake_user = True

            digest = hashlib.sha256()
            if use_geospatial_reader:
                digest.update(json.dumps(
                    dem.get("metadata", {}),
                    sort_keys=True, separators=(",", ":"), allow_nan=False,
                ).encode("utf-8"))
                for source_path in source_paths:
                    digest.update(str(source_path).encode("utf-8"))
            else:
                with open(path, "rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(block)
            image["rblxterrain_reference_sha256"] = digest.hexdigest()
            image["rblxterrain_reference_source"] = ", ".join(
                os.path.basename(item) for item in source_paths
            )
            image["rblxterrain_reference_source_count"] = len(source_paths)
            image["rblxterrain_reference_source_files"] = json.dumps(
                source_paths, sort_keys=True, allow_nan=False,
            )
            image["rblxterrain_reference_crs"] = str(
                dem.get("metadata", {}).get("target_crs", "")
            )
            image["rblxterrain_reference_format"] = dem["source_format"]
            image["rblxterrain_reference_origin_x_studs"] = float(self.center_x)
            image["rblxterrain_reference_origin_z_studs"] = float(self.center_z)
            image["rblxterrain_reference_cell_spacing_x_studs"] = float(
                dem.get("cell_spacing_x_studs", dem["cell_spacing_studs"])
            )
            image["rblxterrain_reference_cell_spacing_y_studs"] = float(
                dem.get("cell_spacing_y_studs", dem["cell_spacing_studs"])
            )
            image["rblxterrain_reference_width_studs"] = (
                int(dem["original_columns"]) - 1
            ) * image["rblxterrain_reference_cell_spacing_x_studs"]
            image["rblxterrain_reference_depth_studs"] = (
                int(dem["original_rows"]) - 1
            ) * image["rblxterrain_reference_cell_spacing_y_studs"]
            image["rblxterrain_reference_min_elevation"] = minimum
            image["rblxterrain_reference_max_elevation"] = maximum
            image["rblxterrain_reference_rows"] = rows
            image["rblxterrain_reference_columns"] = columns
            image["rblxterrain_reference_metadata"] = json.dumps(
                dem.get("metadata", {}), sort_keys=True, allow_nan=False
            )
            try:
                image.pack()
            except RuntimeError:
                # Generated images are already saved into the blend file.
                pass
            settings = context.scene.rblx_terrain
            settings.reference_image = image
            settings.reference_blend_strength = 0.85
            self.report(
                {"INFO"},
                "Imported %s from %d source(s) (%d x %d samples); DEM spans %.0f x %.0f studs"
                % (
                    dem["source_format"], len(source_paths), columns, rows,
                    image["rblxterrain_reference_width_studs"],
                    image["rblxterrain_reference_depth_studs"],
                ),
            )
            return {"FINISHED"}
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}



class RBLX_OT_generate_scree_fans(bpy.types.Operator):
    """Create separate editable fan objects and their sorted sediment fields."""

    bl_idname = "rblx_terrain.generate_scree_fans"
    bl_label = "Generate Editable Scree Fans"
    bl_description = "Generate independent talus-fan meshes with coarse-to-fine grain-size sorting"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == "MESH"

    def execute(self, context):
        terrain = context.object
        settings = context.scene.rblx_terrain
        mesh = terrain.data
        nx = int(terrain.get("rblxterrain_resolution", 0))
        nz = int(terrain.get("rblxterrain_resolution_z", nx))
        if nx < 5 or nz < 5 or len(mesh.vertices) != nx * nz:
            self.report({"ERROR"}, "Select an unchunked generated terrain mesh with a valid rectangular sample grid.")
            return {"CANCELLED"}
        width = float(terrain.get("rblxterrain_width_studs", settings.width))
        depth = float(terrain.get("rblxterrain_depth_studs", settings.depth))
        elevations = [
            [float(mesh.vertices[y * nx + x].co.z) for x in range(nx)]
            for y in range(nz)
        ]

        def read_attribute(name):
            attribute = mesh.attributes.get(name)
            if (
                attribute is None or attribute.domain != "POINT"
                or attribute.data_type != "FLOAT" or len(attribute.data) != nx * nz
            ):
                return None
            values = array("f", [0.0]) * (nx * nz)
            attribute.data.foreach_get("value", values)
            return [
                [float(values[y * nx + x]) for x in range(nx)]
                for y in range(nz)
            ]

        slope = read_attribute("RBLX_SlopeDegrees")
        aspect = read_attribute("RBLX_AspectDegrees")
        if slope is None or aspect is None:
            morphology = compute_surface_morphology(
                elevations, width / (nx - 1), depth / (nz - 1)
            )
            slope = morphology["slope_degrees"]
            aspect = morphology["aspect_degrees"]
        try:
            features = build_scree_fan_features(
                elevations, slope, aspect, width_studs=width, depth_studs=depth,
                minimum_source_slope_degrees=settings.scree_fan_min_source_slope_degrees,
                maximum_fans=settings.scree_fan_max_count,
                fan_length_studs=settings.scree_fan_length_studs,
                fan_width_studs=settings.scree_fan_width_studs,
                deposit_depth_studs=settings.scree_fan_deposit_depth_studs,
                coarse_grain_mm=settings.scree_fan_coarse_grain_mm,
                fine_grain_mm=settings.scree_fan_fine_grain_mm,
            )
        except (ValueError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

        collection_name = terrain.name + "_ScreeFans"
        previous = bpy.data.collections.get(collection_name)
        if previous is not None:
            for old_object in list(previous.objects):
                bpy.data.objects.remove(old_object, do_unlink=True)
            bpy.data.collections.remove(previous, do_unlink=True)
        collection = bpy.data.collections.new(collection_name)
        parent = terrain.users_collection[0] if terrain.users_collection else context.scene.collection
        parent.children.link(collection)

        for feature in features:
            fan_mesh = bpy.data.meshes.new("ScreeFan_%03d_Mesh" % feature["index"])
            fan_mesh.from_pydata(feature["vertices"], [], feature["faces"])
            fan_mesh.update()
            for polygon in fan_mesh.polygons:
                polygon.use_smooth = True
            grain_size = [float(value) for value in feature["grain_size_mm"]]
            deposit = [float(value) for value in feature["deposit_thickness_studs"]]
            distance = [float(value) for value in feature["fan_distance_ratio"]]
            grain_class = [
                3 if value >= 64.0 else 2 if value >= 16.0
                else 1 if value >= 2.0 else 0
                for value in grain_size
            ]
            for name, values in (
                ("RBLX_GrainSizeMm", grain_size),
                ("RBLX_DepositThicknessStuds", deposit),
                ("RBLX_FanDistanceRatio", distance),
            ):
                attribute = fan_mesh.attributes.new(name=name, type="FLOAT", domain="POINT")
                attribute.data.foreach_set("value", values)
            class_attribute = fan_mesh.attributes.new(
                name="RBLX_GrainClass", type="INT", domain="POINT"
            )
            class_attribute.data.foreach_set("value", grain_class)
            fan_object = bpy.data.objects.new(
                "Scree Fan %03d" % feature["index"], fan_mesh
            )
            collection.objects.link(fan_object)
            fan_object.matrix_world = terrain.matrix_world.copy()
            fan_object["rblxterrain_generated_scree_fan"] = True
            fan_object["rblxterrain_source_sample_x"] = int(feature["source_sample"][0])
            fan_object["rblxterrain_source_sample_z"] = int(feature["source_sample"][1])
            fan_object["rblxterrain_source_slope_degrees"] = float(feature["source_slope_degrees"])
            fan_object["rblxterrain_downhill_aspect_degrees"] = float(feature["downhill_aspect_degrees"])
            fan_object["rblxterrain_grain_sorting"] = feature["grain_sorting"]
            fan_object["rblxterrain_coarse_grain_mm"] = float(settings.scree_fan_coarse_grain_mm)
            fan_object["rblxterrain_fine_grain_mm"] = float(settings.scree_fan_fine_grain_mm)

        terrain["rblxterrain_scree_fan_collection"] = collection.name
        terrain["rblxterrain_scree_fan_count"] = len(features)
        self.report(
            {"INFO"},
            "Created %d independently editable scree fan mesh(es) in %s"
            % (len(features), collection.name),
        )
        return {"FINISHED"}


def _capture_vertex_paint_grid(source, samples_x, samples_z, attribute_name="RBLX_MaterialPaint"):
    """Read a master terrain or its chunk meshes into a complete RGBA paint grid."""
    if source is None or source.type != "MESH" or samples_x < 2 or samples_z < 2:
        return None
    collection = bpy.data.collections.get(source.name + "_RobloxChunks")
    candidates = list(collection.objects) if collection else [source]
    try:
        import numpy as np
        values = np.zeros((samples_z, samples_x, 4), dtype=np.float64)
        counts = np.zeros((samples_z, samples_x), dtype=np.uint16)
        for obj in candidates:
            if obj.type != "MESH":
                continue
            attr = obj.data.attributes.get(attribute_name)
            if attr is None or attr.domain != "POINT" or attr.data_type != "FLOAT_COLOR":
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                    x_start + nx > samples_x or z_start + nz > samples_z or
                    len(obj.data.vertices) != nx * nz or len(attr.data) != nx * nz):
                continue
            flat = np.empty(nx * nz * 4, dtype=np.float64)
            attr.data.foreach_get("color", flat)
            block = flat.reshape((nz, nx, 4))
            if not np.isfinite(block[:, :, :3]).all():
                raise ValueError("%s contains non-finite color components" % attribute_name)
            values[z_start:z_start+nz, x_start:x_start+nx, :] += block
            counts[z_start:z_start+nz, x_start:x_start+nx] += 1
        if not counts.any():
            return None
        if np.any(counts == 0):
            raise ValueError("%s coverage is incomplete across the master terrain/chunks" % attribute_name)
        result = values / counts[:, :, None]
        if not np.isfinite(result[:, :, :3]).all():
            raise ValueError("%s contains non-finite color components" % attribute_name)
        return result
    except ImportError:
        values = [[[0.0, 0.0, 0.0, 0.0] for _ in range(samples_x)] for _ in range(samples_z)]
        counts = [[0 for _ in range(samples_x)] for _ in range(samples_z)]
        for obj in candidates:
            if obj.type != "MESH":
                continue
            attr = obj.data.attributes.get(attribute_name)
            if attr is None or attr.domain != "POINT" or attr.data_type != "FLOAT_COLOR":
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                    x_start + nx > samples_x or z_start + nz > samples_z or
                    len(obj.data.vertices) != nx * nz or len(attr.data) != nx * nz):
                continue
            for z in range(nz):
                for x in range(nx):
                    color = attr.data[z * nx + x].color
                    if any(not math.isfinite(float(channel)) for channel in color[:3]):
                        raise ValueError("%s contains non-finite color components" % attribute_name)
                    slot = values[z_start + z][x_start + x]
                    for channel in range(4):
                        slot[channel] += float(color[channel])
                    counts[z_start + z][x_start + x] += 1
        if not any(count for row in counts for count in row):
            return None
        if any(count == 0 for row in counts for count in row):
            raise ValueError("%s coverage is incomplete across the master terrain/chunks" % attribute_name)
        result = [
            [
                tuple(channel / counts[z][x] for channel in range(4))
                for x in range(samples_x)
            ]
            for z in range(samples_z)
        ]
        return result





def _capture_manual_paint_mask_grid(
    source, samples_x, samples_z,
    paint_attribute_name="RBLX_MaterialPaint",
    automatic_attribute_name="RBLX_AutomaticMaterialPaint",
):
    """Mark samples changed by the artist instead of carrying automatic paint forward."""
    if source is None or source.type != "MESH" or samples_x < 2 or samples_z < 2:
        return None
    collection = bpy.data.collections.get(source.name + "_RobloxChunks")
    candidates = list(collection.objects) if collection else [source]
    try:
        import numpy as np
        mask_sum = np.zeros((samples_z, samples_x), dtype=np.float32)
        counts = np.zeros((samples_z, samples_x), dtype=np.uint16)
        for obj in candidates:
            if obj.type != "MESH":
                continue
            paint = obj.data.attributes.get(paint_attribute_name)
            if paint is None or paint.domain != "POINT" or paint.data_type != "FLOAT_COLOR":
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0
                    or x_start + nx > samples_x or z_start + nz > samples_z
                    or len(obj.data.vertices) != nx * nz or len(paint.data) != nx * nz):
                continue
            current = np.empty(nx * nz * 4, dtype=np.float32)
            paint.data.foreach_get("color", current)
            automatic = obj.data.attributes.get(automatic_attribute_name)
            if (automatic is None or automatic.domain != "POINT"
                    or automatic.data_type != "FLOAT_COLOR"
                    or len(automatic.data) != nx * nz):
                block = np.ones((nz, nx), dtype=np.float32)
            else:
                previous = np.empty(nx * nz * 4, dtype=np.float32)
                automatic.data.foreach_get("color", previous)
                block = (
                    np.max(np.abs(current.reshape((nz, nx, 4)) - previous.reshape((nz, nx, 4))), axis=2)
                    > 1e-4
                ).astype(np.float32)
            mask_sum[z_start:z_start+nz, x_start:x_start+nx] += block
            counts[z_start:z_start+nz, x_start:x_start+nx] += 1
        if not counts.any():
            return None
        if np.any(counts == 0):
            raise ValueError("%s mask coverage is incomplete across the terrain/chunks" % paint_attribute_name)
        return (mask_sum / counts) >= 0.5
    except ImportError:
        mask_sum = [[0.0] * samples_x for _ in range(samples_z)]
        counts = [[0] * samples_x for _ in range(samples_z)]
        for obj in candidates:
            if obj.type != "MESH":
                continue
            paint = obj.data.attributes.get(paint_attribute_name)
            if paint is None or paint.domain != "POINT" or paint.data_type != "FLOAT_COLOR":
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            automatic = obj.data.attributes.get(automatic_attribute_name)
            for z in range(nz):
                for x in range(nx):
                    if x_start + x >= samples_x or z_start + z >= samples_z:
                        continue
                    current = paint.data[z * nx + x].color
                    changed = True
                    if automatic is not None and len(automatic.data) == nx * nz:
                        old = automatic.data[z * nx + x].color
                        changed = max(abs(float(current[c]) - float(old[c])) for c in range(4)) > 1e-4
                    mask_sum[z_start + z][x_start + x] += 1.0 if changed else 0.0
                    counts[z_start + z][x_start + x] += 1
        if not any(any(row) for row in counts):
            return None
        if any(value == 0 for row in counts for value in row):
            raise ValueError("%s mask coverage is incomplete across the terrain/chunks" % paint_attribute_name)
        return [
            [mask_sum[z][x] / counts[z][x] >= 0.5 for x in range(samples_x)]
            for z in range(samples_z)
        ]


def _capture_biome_override_grid(source, samples_x, samples_z, manual=False):
    """Capture combined region overrides or artist-painted overrides from terrain/chunks."""
    id_name = "RBLX_ManualBiomeOverride" if manual else "RBLX_BiomeOverride"
    strength_name = "RBLX_ManualBiomeOverrideStrength" if manual else "RBLX_BiomeOverrideStrength"
    if source is None or source.type != "MESH":
        return None, None
    collection = bpy.data.collections.get(source.name + "_RobloxChunks")
    candidates = list(collection.objects) if collection else [source]
    ids = [[0 for _ in range(samples_x)] for _ in range(samples_z)]
    strengths = [[0.0 for _ in range(samples_x)] for _ in range(samples_z)]
    counts = [[0 for _ in range(samples_x)] for _ in range(samples_z)]
    for obj in candidates:
        if obj.type != "MESH":
            continue
        id_attr = obj.data.attributes.get(id_name)
        strength_attr = obj.data.attributes.get(strength_name)
        if manual and (id_attr is None or strength_attr is None):
            id_attr = obj.data.attributes.get("RBLX_BiomeOverride")
            strength_attr = obj.data.attributes.get("RBLX_BiomeOverrideStrength")
        if (id_attr is None or id_attr.domain != "POINT" or id_attr.data_type != "INT" or
                strength_attr is None or strength_attr.domain != "POINT" or strength_attr.data_type != "FLOAT"):
            continue
        if obj is source:
            nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
        else:
            nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
            nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
            x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
            z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
        if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                x_start + nx > samples_x or z_start + nz > samples_z or
                len(obj.data.vertices) != nx * nz or
                len(id_attr.data) != nx * nz or len(strength_attr.data) != nx * nz):
            continue
        for local_z in range(nz):
            for local_x in range(nx):
                index = local_z * nx + local_x
                gx, gz = x_start + local_x, z_start + local_z
                identifier = int(id_attr.data[index].value)
                strength = float(strength_attr.data[index].value)
                if identifier < 0 or identifier > max(BIOME_IDS.values()):
                    raise ValueError("Biome override ID is outside the supported range")
                if not math.isfinite(strength) or not 0.0 <= strength <= 1.0:
                    raise ValueError("Biome override strength must be between zero and one")
                if strength >= strengths[gz][gx]:
                    ids[gz][gx], strengths[gz][gx] = identifier, strength
                counts[gz][gx] += 1
    if not any(value > 0.0 for row in strengths for value in row):
        return None, None
    if any(value == 0 for row in counts for value in row):
        raise ValueError("Biome override coverage is incomplete across master terrain/chunks")
    return ids, strengths


def _resample_biome_grid_nearest(grid, width, height):
    if grid is None:
        return None
    source_h = len(grid)
    source_w = len(grid[0]) if source_h else 0
    if source_w < 2 or source_h < 2 or any(len(row) != source_w for row in grid):
        raise ValueError("Biome override fields must be rectangular grids of at least 2x2")
    return [
        [
            grid[int(round(z * (source_h - 1) / float(height - 1)))][
                int(round(x * (source_w - 1) / float(width - 1))
            )]
            for x in range(width)
        ]
        for z in range(height)
    ]


def _capture_sculpt_delta_grid(source, samples_x, samples_z):
    """Capture edited local-Z offsets from the master mesh or its Roblox chunks.

    The result is a row-major field in world studs relative to
    RBLX_WorldBaseElevation when present, including all region and sculpt deltas.
    Older projects fall back to RBLX_BaseElevation. Shared chunk-border samples are averaged.
    """
    if source is None or source.type != "MESH" or samples_x < 2 or samples_z < 2:
        return None
    collection = bpy.data.collections.get(source.name + "_RobloxChunks")
    candidates = list(collection.objects) if collection else [source]
    try:
        import numpy as np
        values = np.zeros((samples_z, samples_x), dtype=np.float64)
        counts = np.zeros((samples_z, samples_x), dtype=np.uint16)
        for obj in candidates:
            if obj.type != "MESH":
                continue
            base_attr = obj.data.attributes.get("RBLX_WorldBaseElevation")
            if base_attr is None:
                base_attr = obj.data.attributes.get("RBLX_BaseElevation")
            if (base_attr is None or base_attr.domain != "POINT" or
                    base_attr.data_type != "FLOAT"):
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                    x_start + nx > samples_x or z_start + nz > samples_z or
                    len(obj.data.vertices) != nx * nz or len(base_attr.data) != nx * nz):
                continue
            coordinates = np.empty(nx * nz * 3, dtype=np.float64)
            baseline = np.empty(nx * nz, dtype=np.float64)
            obj.data.vertices.foreach_get("co", coordinates)
            base_attr.data.foreach_get("value", baseline)
            delta = coordinates.reshape((nz, nx, 3))[:, :, 2] - baseline.reshape((nz, nx))
            if not np.isfinite(delta).all():
                raise ValueError("Sculpt edits contain non-finite vertex elevations")
            values[z_start:z_start+nz, x_start:x_start+nx] += delta
            counts[z_start:z_start+nz, x_start:x_start+nx] += 1
        if not counts.any():
            return None
        if np.any(counts == 0):
            raise ValueError("Sculpt data is incomplete: some terrain vertices have no RBLX_BaseElevation")
        result = values / counts
        if not np.isfinite(result).all():
            raise ValueError("Sculpt edits contain non-finite vertex elevations")
        return result
    except ImportError:
        values = [[0.0 for _ in range(samples_x)] for _ in range(samples_z)]
        counts = [[0 for _ in range(samples_x)] for _ in range(samples_z)]
        for obj in candidates:
            if obj.type != "MESH":
                continue
            base_attr = obj.data.attributes.get("RBLX_BaseElevation")
            if (base_attr is None or base_attr.domain != "POINT" or
                    base_attr.data_type != "FLOAT"):
                continue
            if obj is source:
                nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
            else:
                nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
                nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
                x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
                z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
            if (nx < 2 or nz < 2 or x_start < 0 or z_start < 0 or
                    x_start + nx > samples_x or z_start + nz > samples_z or
                    len(obj.data.vertices) != nx * nz or len(base_attr.data) != nx * nz):
                continue
            for z in range(nz):
                for x in range(nx):
                    global_x, global_z = x_start + x, z_start + z
                    index = z * nx + x
                    delta = float(obj.data.vertices[index].co.z) - float(base_attr.data[index].value)
                    if not math.isfinite(delta):
                        raise ValueError("Sculpt edits contain non-finite vertex elevations")
                    values[global_z][global_x] += delta
                    counts[global_z][global_x] += 1
        if not any(count for row in counts for count in row):
            return None
        if any(count == 0 for row in counts for count in row):
            raise ValueError("Sculpt data is incomplete: some terrain vertices have no RBLX_BaseElevation")
        result = [
            [values[z][x] / counts[z][x] for x in range(samples_x)]
            for z in range(samples_z)
        ]
        if any(not math.isfinite(value) for row in result for value in row):
            raise ValueError("Sculpt edits contain non-finite vertex elevations")
        return result


def _capture_landform_delta_layers(source, samples_x, samples_z):
    """Capture guide-owned elevation layers before replacing a generated mesh."""
    layers = {}
    if source is None or source.type != "MESH":
        return layers
    for attribute in source.data.attributes:
        if not attribute.name.startswith("RBLX_LF_"):
            continue
        if (attribute.domain != "POINT" or attribute.data_type != "FLOAT" or
                len(attribute.data) != samples_x * samples_z):
            raise ValueError(
                "Cannot regenerate while %s has a malformed editable landform layer"
                % source.name
            )
        values = [0.0] * (samples_x * samples_z)
        attribute.data.foreach_get("value", values)
        if any(not math.isfinite(value) for value in values):
            raise ValueError("Landform guide layers contain non-finite elevation deltas")
        layers[attribute.name] = [
            values[z * samples_x:(z + 1) * samples_x]
            for z in range(samples_z)
        ]
    return layers


def _automatic_paint_colors(height_grid, slope_grid, palette):
    materials = {entry["name"]: palette_color_linear(entry) for entry in palette["materials"]}
    fallback = materials.get("Grass") or materials.get("Ground") or next(iter(materials.values()))
    try:
        import numpy as np
        heights = np.asarray(height_grid, dtype=np.float32)
        slopes = np.asarray(slope_grid, dtype=np.float32)
        rgba = np.empty((heights.shape[0], heights.shape[1], 4), dtype=np.float32)
        rgba[:] = (fallback[0], fallback[1], fallback[2], 1.0)
        rules = palette["rules"]
        def assign(mask, name):
            color = materials.get(name, fallback)
            rgba[mask] = (color[0], color[1], color[2], 1.0)
        assign(heights <= float(rules.get("sand_below", 0.10)), "Sand")
        assign(heights >= float(rules.get("rock_height_above", 0.70)), "Basalt")
        assign(slopes >= float(rules.get("rock_slope_above", 0.56)), "Rock")
        assign(heights >= float(rules.get("snow_above", 0.84)), "Snow")
        assign(heights <= float(rules.get("water_below", -1.0)), "Water")
        return rgba
    except ImportError:
        result = []
        for y, row in enumerate(height_grid):
            out_row = []
            for x, height in enumerate(row):
                name = classify_material_name(float(height), float(slope_grid[y][x]), palette["rules"])
                rgb = materials.get(name, fallback)
                out_row.append((rgb[0], rgb[1], rgb[2], 1.0))
            result.append(out_row)
        return result


def _flat_rgba(color_grid):
    try:
        import numpy as np
        return np.ascontiguousarray(np.asarray(color_grid, dtype=np.float32).reshape((-1, 4)))
    except ImportError:
        return [channel for row in color_grid for color in row for channel in color]


def _flat_numeric(grid):
    try:
        import numpy as np
        return np.ascontiguousarray(np.asarray(grid, dtype=np.float32).reshape(-1))
    except ImportError:
        return [float(value) for row in grid for value in row]

def _layer_scene_mask(layer, scene_settings, region_specs):
    """Build/cache the region selection mask shared by height and metadata blending."""
    return build_region_mask_grid(
        scene_settings.resolution + (1 if scene_settings.resolution % 2 == 0 else 0),
        scene_settings.resolution + (1 if scene_settings.resolution % 2 == 0 else 0),
        region_specs,
        width=scene_settings.width,
        depth=scene_settings.depth,
        origin_x=scene_settings.origin_x,
        origin_y=scene_settings.origin_y,
        mask_mode=layer.get("mask_mode", "NONE"),
        mask_regions=layer.get("mask_regions", ""),
    )


def _merge_layer_region_fields(target, source, layer, mask):
    """Blend region climate and categorical biome outputs using a layer mask."""
    opacity = float(layer.get("opacity", 1.0))
    rows = len(target["biome_ids"])
    columns = len(target["biome_ids"][0]) if rows else 0
    try:
        import numpy as np
        weight = np.full((rows, columns), opacity, dtype=np.float32)
        if mask is not None:
            mask_values = np.asarray(mask, dtype=np.float32)
            if mask_values.shape != (rows, columns) or not np.isfinite(mask_values).all():
                raise ValueError("Region layer mask must be finite and match the terrain grid")
            weight *= mask_values
        old_temperature = np.asarray(target["temperature_bias"], dtype=np.float32)
        old_moisture = np.asarray(target["moisture_bias"], dtype=np.float32)
        old_snow = np.asarray(target["snow_coverage_bias"], dtype=np.float32)
        source_temperature = np.asarray(source["temperature_bias"], dtype=np.float32)
        source_moisture = np.asarray(source["moisture_bias"], dtype=np.float32)
        source_snow = np.asarray(source["snow_coverage_bias"], dtype=np.float32)
        target["temperature_bias"] = (
            old_temperature * (1.0 - weight) + source_temperature * weight
        )
        target["moisture_bias"] = (
            old_moisture * (1.0 - weight) + source_moisture * weight
        )
        target["snow_coverage_bias"] = old_snow * (1.0 - weight) + source_snow * weight
        old_ids = np.asarray(target["biome_ids"], dtype=np.uint8)
        old_strengths = np.asarray(target["biome_strengths"], dtype=np.float32)
        source_ids = np.asarray(source["biome_ids"], dtype=np.uint8)
        source_strengths = np.asarray(source["biome_strengths"], dtype=np.float32) * weight
        wins = source_strengths > old_strengths
        target["biome_ids"] = np.where(wins, source_ids, old_ids).astype(np.uint8, copy=False)
        target["biome_strengths"] = np.where(
            wins, source_strengths, old_strengths
        ).astype(np.float32, copy=False)
    except ImportError:
        for z in range(rows):
            for x in range(columns):
                weight = opacity * (1.0 if mask is None else float(mask[z][x]))
                if weight <= 0.0:
                    continue
                target["temperature_bias"][z][x] = (
                    target["temperature_bias"][z][x] * (1.0 - weight)
                    + float(source["temperature_bias"][z][x]) * weight
                )
                target["moisture_bias"][z][x] = (
                    target["moisture_bias"][z][x] * (1.0 - weight)
                    + float(source["moisture_bias"][z][x]) * weight
                )
                target["snow_coverage_bias"][z][x] = (
                    target["snow_coverage_bias"][z][x] * (1.0 - weight)
                    + float(source["snow_coverage_bias"][z][x]) * weight
                )
                source_strength = float(source["biome_strengths"][z][x]) * weight
                if source_strength > float(target["biome_strengths"][z][x]):
                    target["biome_ids"][z][x] = int(source["biome_ids"][z][x])
                    target["biome_strengths"][z][x] = source_strength


def _evaluate_procedural_layer_stack(settings, cfg, region_specs):
    """Evaluate the ordered procedural stack; sculpt offsets are applied later."""
    ensure_default_layer_stack(settings)
    specifications = serialize_layer_stack(settings)
    rows = int(cfg.resolution)
    neutral_region_fields = {
        "biome_ids": [[0 for _ in range(rows)] for _ in range(rows)],
        "biome_strengths": [[0.0 for _ in range(rows)] for _ in range(rows)],
        "temperature_bias": [[0.0 for _ in range(rows)] for _ in range(rows)],
        "moisture_bias": [[0.0 for _ in range(rows)] for _ in range(rows)],
        "snow_coverage_bias": [[0.0 for _ in range(rows)] for _ in range(rows)],
    }
    region_fields = neutral_region_fields
    world_base_grid = [None]
    mask_cache = {}

    def layer_mask(layer):
        identity = str(layer.get("layer_id", ""))
        if identity not in mask_cache:
            mask_cache[identity] = build_region_mask_grid(
                rows, rows, region_specs,
                width=settings.width, depth=settings.depth,
                origin_x=settings.origin_x, origin_y=settings.origin_y,
                mask_mode=layer.get("mask_mode", "NONE"),
                mask_regions=layer.get("mask_regions", ""),
            )
        return mask_cache[identity]

    def selected_regions(layer, feature):
        selected_names = {
            name.strip().casefold()
            for name in str(layer.get("mask_regions", "")).split(",")
            if name.strip()
        }
        mode = str(layer.get("mask_mode", "NONE")).upper()
        available_names = {
            str(region.get("name", "")).casefold() for region in region_specs
        }
        if mode in {"INCLUDE", "EXCLUDE"}:
            missing = selected_names - available_names
            if missing:
                raise ValueError(
                    "Layer mask references missing World Designer region(s): %s"
                    % ", ".join(sorted(missing))
                )
        result = []
        for region in region_specs:
            is_feature = str(region.get("feature_type", "GENERAL")).upper() == feature
            if feature == "NOT_LAKE":
                is_feature = str(region.get("feature_type", "GENERAL")).upper() != "LAKE"
            if not is_feature:
                continue
            name = str(region.get("name", "")).casefold()
            if mode == "INCLUDE" and name not in selected_names:
                continue
            if mode == "EXCLUDE" and name in selected_names:
                continue
            result.append(region)
        return result

    def apply_regions(current, layer, feature):
        nonlocal region_fields
        if world_base_grid[0] is None:
            world_base_grid[0] = clone_grid(current)
        selected = selected_regions(layer, feature)
        if not selected:
            return clone_grid(current)
        fields = apply_region_layers(
            current, selected,
            width=settings.width, depth=settings.depth,
            origin_x=settings.origin_x, origin_y=settings.origin_y,
            world_span=settings.world_span, vertical_range=settings.height,
            seed=settings.seed, global_climate=settings.biome,
        )
        mask = layer_mask(layer)
        _merge_layer_region_fields(region_fields, fields, layer, mask)
        return fields["height_grid"]

    def base_landmass(_current, layer):
        base_config = replace(
            cfg, mountain_amplitude=0.0, river_strength=0.0,
            erosion_iterations=0, thermal_iterations=0,
        )
        if not layer.get("use_scene_settings", True):
            base_config = replace(
                base_config,
                landmass=float(layer.get("landmass", base_config.landmass)),
                continent_scale=float(layer.get("continent_scale", base_config.continent_scale)),
                continent_power=float(layer.get("continent_power", base_config.continent_power)),
                macro_amplitude=float(layer.get("macro_amplitude", base_config.macro_amplitude)),
                hills_amplitude=float(layer.get("hills_amplitude", base_config.hills_amplitude)),
                detail_amplitude=float(layer.get("detail_amplitude", base_config.detail_amplitude)),
            )
        def base_steps():
            base_key = _field_cache_key(
                "base-landmass-v2",
                [[float(base_config.seed), float(base_config.width), float(base_config.depth)]],
                {
                    "config": _terrain_config_signature(base_config, settings.sea_level_y),
                    "reference": _reference_field_cache_signature(settings),
                },
            )
            cached = get_cached_key("terrain-base", base_key)
            if cached is not None:
                yield {
                    "stage": "layer", "progress": 1.0,
                    "message": "Reused cached base landmass field",
                }
                return cached
            if settings.generation_use_process_worker:
                from .rblxterrain.workers import generate_heightfield_process_steps
                generated = yield from generate_heightfield_process_steps(base_config)
            else:
                generated = yield from generate_heightfield_steps(base_config)
            if settings.reference_image is not None and settings.reference_blend_strength > 0.0:
                generated = _blend_imported_reference(generated, settings, base_config)
                yield {
                    "stage": "layer", "progress": 1.0,
                    "message": "Blended reference elevation into the base landmass",
                }
            store_cached_key("terrain-base", base_key, generated)
            return generated
        return base_steps()

    def continental_mountains(current, layer):
        candidate = clone_grid(current)
        use_scene = bool(layer.get("use_scene_settings", True))
        parameters = {
            "strength": 1.0 if use_scene else float(layer.get("strength", 1.0)),
            "frequency": 1.0 if use_scene else float(layer.get("frequency", 1.0)),
            "seed_offset": 0 if use_scene else int(layer.get("seed_offset", 0)),
            "seed": int(cfg.seed),
            "config": _terrain_config_signature(cfg, settings.sea_level_y),
            "width": float(cfg.width), "depth": float(cfg.depth),
            "origin_x": float(cfg.origin_x), "origin_z": float(cfg.origin_y),
            "mountain_amplitude": float(cfg.mountain_amplitude),
            "mountain_scale": float(cfg.mountain_scale),
            "mountain_ridge_width": float(cfg.mountain_ridge_width),
            "range_angle": float(cfg.range_angle),
            "range_frequency": float(cfg.range_frequency),
            "valley_strength": float(cfg.valley_strength),
        }
        key = _field_cache_key("continental-mountains-v1", current, parameters)
        cached = get_cached_key("terrain-layer", key)
        if cached is not None:
            return cached
        result = apply_continental_mountains(candidate, cfg, **{
            "strength": parameters["strength"],
            "frequency": parameters["frequency"],
            "seed_offset": parameters["seed_offset"],
        })
        store_cached_key("terrain-layer", key, result)
        return result

    def hydraulic_erosion(current, layer):
        candidate = clone_grid(current)
        use_scene = bool(layer.get("use_scene_settings", True))
        iterations = settings.erosion_iterations if use_scene else int(layer.get("iterations", 2500))
        if iterations:
            parameters = {
                "iterations": int(iterations),
                "rain": float(settings.erosion_rain if use_scene else layer.get("rain", 0.035)),
                "capacity": float(settings.erosion_capacity if use_scene else layer.get("sediment_capacity", 3.0)),
                "deposition": float(settings.erosion_deposition if use_scene else layer.get("deposition", 0.3)),
                "seed": int(settings.seed + (0 if use_scene else int(layer.get("seed_offset", 0)))),
                "inertia": float(settings.erosion_inertia if use_scene else layer.get("inertia", 0.32)),
                "evaporation": float(settings.erosion_evaporation if use_scene else layer.get("evaporation", 0.015)),
                "minimum_slope": float(settings.erosion_min_slope if use_scene else layer.get("minimum_slope", 0.01)),
            }
            key = _field_cache_key("hydraulic-erosion-v1", current, parameters)
            def erosion_steps():
                cached = get_cached_key("terrain-layer", key)
                if cached is not None:
                    candidate[:] = cached
                    yield {"stage": "erosion", "progress": 1.0, "message": "Reused cached hydraulic erosion field"}
                    return candidate
                if settings.generation_use_process_worker:
                    from .rblxterrain.workers import generate_grid_process_steps
                    result = yield from generate_grid_process_steps(
                        "hydraulic_erosion", candidate, parameters
                    )
                    store_cached_key("terrain-layer", key, result)
                    return result
                yield from iter_hydraulic_erosion(
                    candidate, parameters["iterations"], parameters["rain"],
                    parameters["capacity"], parameters["deposition"], parameters["seed"],
                    parameters["inertia"], parameters["evaporation"], parameters["minimum_slope"],
                )
                store_cached_key("terrain-layer", key, candidate)
                return candidate
            return erosion_steps()
        return candidate

    def river_valleys(current, layer):
        candidate = clone_grid(current)
        use_scene = bool(layer.get("use_scene_settings", True))
        strength = cfg.river_strength if use_scene else float(layer.get("river_strength", 0.025))
        threshold = settings.river_threshold if use_scene else float(layer.get("threshold", 0.002))
        if strength:
            parameters = {"strength": float(strength), "threshold": float(threshold)}
            key = _field_cache_key("river-valleys-v1", current, parameters)
            def river_steps():
                cached = get_cached_key("terrain-layer", key)
                if cached is not None:
                    candidate[:] = cached
                    yield {"stage": "layer", "progress": 1.0, "message": "Reused cached river-valley field"}
                    return candidate
                yield from iter_river_carving(candidate, strength, threshold)
                store_cached_key("terrain-layer", key, candidate)
                return candidate
            return river_steps()
        return candidate

    def lake_basin(current, layer):
        return apply_regions(current, layer, "LAKE")

    def regional_elevation(current, layer):
        return apply_regions(current, layer, "NOT_LAKE")

    def thermal_erosion(current, layer):
        candidate = clone_grid(current)
        use_scene = bool(layer.get("use_scene_settings", True))
        iterations = settings.thermal_iterations if use_scene else int(layer.get("thermal_iterations", 2))
        scree_iterations = cfg.scree_iterations if use_scene else 0
        if iterations or scree_iterations:
            parameters = {
                "iterations": int(iterations), "scree_iterations": int(scree_iterations),
                "talus": float(settings.thermal_talus if use_scene else layer.get("talus", 0.035)),
                "strength": float(settings.thermal_strength if use_scene else layer.get("thermal_strength", 0.18)),
                "scree_angle": float(cfg.scree_talus_angle_degrees),
                "scree_strength": float(cfg.scree_strength), "height_scale": float(cfg.height),
            }
            key = _field_cache_key("thermal-scree-v1", current, parameters)
            def thermal_steps():
                cached = get_cached_key("terrain-layer", key)
                if cached is not None:
                    candidate[:] = cached
                    yield {"stage": "thermal", "progress": 1.0, "message": "Reused cached thermal/scree field"}
                    return candidate
                if settings.generation_use_process_worker:
                    from .rblxterrain.workers import generate_grid_process_steps
                    candidate_result = yield from generate_grid_process_steps(
                        "thermal_scree",
                        candidate,
                        {
                            **parameters,
                            "spacing_x": float(cfg.width) / max(1, len(candidate[0]) - 1),
                            "spacing_y": float(cfg.depth) / max(1, len(candidate) - 1),
                        },
                    )
                    store_cached_key("terrain-layer", key, candidate_result)
                    return candidate_result
                if iterations:
                    yield from iter_thermal_erosion(
                        candidate, iterations, parameters["talus"], parameters["strength"],
                    )
                if scree_iterations:
                    candidate_result = yield from iter_scree_transport(
                        candidate,
                        float(cfg.width) / max(1, len(candidate[0]) - 1),
                        float(cfg.depth) / max(1, len(candidate) - 1),
                        talus_angle_degrees=parameters["scree_angle"],
                        strength=parameters["scree_strength"],
                        iterations=scree_iterations,
                        height_scale=parameters["height_scale"],
                    )
                    store_cached_key("terrain-layer", key, candidate_result)
                    return candidate_result
                store_cached_key("terrain-layer", key, candidate)
                return candidate
            return thermal_steps()
        return candidate

    def biome_distribution(current, _layer):
        return clone_grid(current)

    handlers = {
        "BASE_LANDMASS": base_landmass,
        "CONTINENTAL_MOUNTAINS": continental_mountains,
        "HYDRAULIC_EROSION": hydraulic_erosion,
        "RIVER_VALLEYS": river_valleys,
        "LAKE_BASIN": lake_basin,
        "REGIONAL_ELEVATION": regional_elevation,
        "THERMAL_EROSION": thermal_erosion,
        "BIOME_DISTRIBUTION": biome_distribution,
    }
    grid, applied_layer_ids = yield from evaluate_layer_stack_steps(
        specifications, handlers, mask_builder=layer_mask
    )
    if world_base_grid[0] is None:
        world_base_grid[0] = clone_grid(grid)
    return grid, world_base_grid[0], region_fields, applied_layer_ids


class RBLX_OT_generate(bpy.types.Operator):
    bl_idname = "rblx_terrain.generate"
    bl_label = "Generate Terrain"
    bl_description = "Generate a deterministic terrain mesh from the current settings"
    bl_options = {"REGISTER", "UNDO"}
    def invoke(self, context, event):
        self._generation_scene_pointer = context.scene.as_pointer()
        _AUTOREGEN_GENERATING.add(self._generation_scene_pointer)
        self._pending_generation_object = None
        self._pending_generation_mesh = None
        self._generation_steps = self._generate_steps(context)
        self._generation_timer = context.window_manager.event_timer_add(0.02, window=context.window)
        self._generation_progress_started = True
        context.window_manager.progress_begin(0.0, 1000.0)
        context.window_manager.progress_update(0.0)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _finish_memory_measurement(self, context):
        sampler = getattr(self, "_memory_sampler", None)
        if sampler is None or getattr(self, "_memory_measurement_finished", False):
            return
        self._memory_measurement_finished = True
        metrics = sampler.finish()
        settings = context.scene.rblx_terrain
        estimated_bytes = int(getattr(self, "_generation_estimated_bytes", 0))
        observed_growth = metrics.get("observed_growth_bytes")
        settings.generation_last_elapsed_seconds = float(metrics["elapsed_seconds"])
        settings.generation_last_estimated_peak_mb = (
            estimated_bytes / (1024.0 * 1024.0)
        )
        if observed_growth is not None:
            settings.generation_last_observed_growth_mb = (
                float(observed_growth) / (1024.0 * 1024.0)
            )
            settings.generation_memory_calibration_ratio = calibrate_memory_ratio(
                settings.generation_memory_calibration_ratio,
                estimated_bytes,
                observed_growth,
            )
        cache_metrics = field_cache_info()
        settings.generation_last_cache_summary = (
            "hits %d / misses %d / %.1f MiB"
            % (
                cache_metrics["hits"], cache_metrics["misses"],
                cache_metrics["bytes"] / (1024.0 * 1024.0),
            )
        )
        print("RBLX Terrain generation measurements:", metrics)
        print("RBLX Terrain generation cache:", cache_metrics)

    def _discard_pending_generation(self):
        obj = getattr(self, "_pending_generation_object", None)
        if obj is not None:
            mesh = obj.data if obj.type == "MESH" else None
            bpy.data.objects.remove(obj, do_unlink=True)
            if mesh is not None and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
            self._pending_generation_object = None
        pending_mesh = getattr(self, "_pending_generation_mesh", None)
        if pending_mesh is not None and pending_mesh.users == 0:
            bpy.data.meshes.remove(pending_mesh)
        self._pending_generation_mesh = None

    def _finish_modal(self, context):
        timer = getattr(self, "_generation_timer", None)
        if timer is not None:
            context.window_manager.event_timer_remove(timer)
            self._generation_timer = None
        if getattr(self, "_generation_progress_started", False):
            context.window_manager.progress_end()
            self._generation_progress_started = False
        if context.workspace is not None:
            context.workspace.status_text_set(None)
        pointer = getattr(self, "_generation_scene_pointer", None)
        if pointer is not None:
            _AUTOREGEN_GENERATING.discard(pointer)

    def modal(self, context, event):
        if event.type == "ESC":
            steps = getattr(self, "_generation_steps", None)
            if steps is not None:
                steps.close()
            pointer = getattr(self, "_generation_scene_pointer", None)
            if pointer is not None:
                _AUTOREGEN_PENDING.pop(pointer, None)
            self._discard_pending_generation()
            self._finish_memory_measurement(context)
            self._finish_modal(context)
            self.report({"INFO"}, "Terrain generation cancelled; the previous terrain was left unchanged")
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        try:
            update = next(self._generation_steps)
            sampler = getattr(self, "_memory_sampler", None)
            if sampler is not None:
                sampler.sample()
        except StopIteration as completed:
            self._finish_memory_measurement(context)
            self._finish_modal(context)
            return completed.value if isinstance(completed.value, set) else {"FINISHED"}
        except Exception as exc:
            pointer = getattr(self, "_generation_scene_pointer", None)
            if pointer is not None:
                _AUTOREGEN_PENDING.pop(pointer, None)
            self._discard_pending_generation()
            self._finish_memory_measurement(context)
            self._finish_modal(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if isinstance(update, dict):
            stage = update.get("stage", "generation")
            fraction = max(0.0, min(1.0, float(update.get("progress", 0.0))))
            if stage == "heightfield":
                overall = 0.03 + 0.40 * fraction
            elif stage in {"layer", "erosion", "thermal"}:
                overall = 0.43 + 0.20 * fraction
            elif stage == "mesh":
                overall = 0.63 + 0.13 * fraction
            elif stage == "attributes":
                overall = 0.76 + 0.20 * fraction
            else:
                overall = fraction
            context.window_manager.progress_update(overall * 1000.0)
            if context.workspace is not None:
                context.workspace.status_text_set(str(update.get("message", "Generating terrain")))
        return {"RUNNING_MODAL"}

    def execute(self, context):
        # Preserve deterministic synchronous execution for scripts, background Blender and tests.
        pointer = context.scene.as_pointer()
        _AUTOREGEN_GENERATING.add(pointer)
        steps = self._generate_steps(context)
        try:
            while True:
                try:
                    next(steps)
                    sampler = getattr(self, "_memory_sampler", None)
                    if sampler is not None:
                        sampler.sample()
                except StopIteration as completed:
                    self._finish_memory_measurement(context)
                    return completed.value if isinstance(completed.value, set) else {"FINISHED"}
        except Exception:
            self._finish_memory_measurement(context)
            raise
        finally:
            _AUTOREGEN_GENERATING.discard(pointer)

    def _generate_steps(self, context):
        s = context.scene.rblx_terrain
        self._memory_sampler = ProcessMemorySampler()
        self._memory_measurement_finished = False
        n = _resolved_generation_resolution(s)
        try:
            import numpy  # noqa: F401
            numpy_available = True
        except ImportError:
            numpy_available = False
        estimate = estimate_generation_memory(
            n, n, numpy_available=numpy_available,
            calibration_ratio=s.generation_memory_calibration_ratio,
        )
        self._generation_estimated_bytes = int(estimate["estimated_peak_bytes"])
        calibrated_peak_mb = float(estimate["calibrated_peak_mb"])
        if estimate["vertices"] > 1100000:
            self.report({"ERROR"}, "Resolution exceeds the safe 1.1-million-vertex mesh budget")
            return {"CANCELLED"}
        if calibrated_peak_mb > float(s.generation_memory_limit_mb):
            self.report(
                {"ERROR"},
                "Calibrated peak estimate is %.0f MiB (measured factor %.2f), above the %.0f MiB generation limit. Reduce resolution or choose a coarser adaptive strategy."
                % (calibrated_peak_mb, s.generation_memory_calibration_ratio, s.generation_memory_limit_mb),
            )
            return {"CANCELLED"}
        yield {
            "stage": "prepare", "progress": 0.01,
            "message": "Preparing terrain generation (calibrated peak estimate %.0f MiB)" % calibrated_peak_mb,
        }
        # A generated mesh stores its unsculpted base elevations. The difference
        # between current vertex Z and that attribute is the user's persistent edit.
        existing = bpy.data.objects.get(s.output_name)
        sculpt_delta = None
        previous_paint_grid = None
        previous_manual_paint_mask = None
        previous_pbr_paint_grid = None
        previous_manual_pbr_paint_mask = None
        previous_uv_face_data = None
        previous_uv_layer_name = None
        previous_biome_override_grid = None
        previous_biome_override_strength_grid = None
        previous_landform_layers = {}
        if existing and existing.type == "MESH":
            old_nx = int(existing.get("rblxterrain_resolution", 0))
            old_nz = int(existing.get("rblxterrain_resolution_z", old_nx))
            compatible_region = (
                abs(float(existing.get("rblxterrain_width_studs", -1)) - s.width) < 1e-4 and
                abs(float(existing.get("rblxterrain_depth_studs", -1)) - s.depth) < 1e-4 and
                abs(float(existing.get("rblxterrain_origin_x_studs", 1e30)) - s.origin_x) < 1e-4 and
                abs(float(existing.get("rblxterrain_origin_y_studs", 1e30)) - s.origin_y) < 1e-4
            )
            has_landform_layers = any(
                attribute.name.startswith("RBLX_LF_")
                for attribute in existing.data.attributes
            )
            if has_landform_layers and not compatible_region:
                self.report(
                    {"ERROR"},
                    "Remove applied landform guides before changing this tile's width, depth or origin; their editable layers cannot be moved to a different tile footprint.",
                )
                return {"CANCELLED"}
            if compatible_region and old_nx > 1 and old_nz > 1:
                previous_landform_layers = _capture_landform_delta_layers(
                    existing, old_nx, old_nz
                )
                previous_paint_grid = _capture_vertex_paint_grid(existing, old_nx, old_nz)
                previous_manual_paint_mask = _capture_manual_paint_mask_grid(existing, old_nx, old_nz)
                previous_pbr_paint_grid = _capture_vertex_paint_grid(
                    existing, old_nx, old_nz, "RBLX_PBRPaint"
                )
                previous_manual_pbr_paint_mask = _capture_manual_paint_mask_grid(
                    existing, old_nx, old_nz,
                    "RBLX_PBRPaint", "RBLX_AutomaticPBRPaint",
                )
                previous_uv_face_data, previous_uv_layer_name = _capture_grid_uv_face_data(
                    existing, old_nx, old_nz
                )
                previous_biome_override_grid, previous_biome_override_strength_grid = (
                    _capture_biome_override_grid(existing, old_nx, old_nz, manual=True)
                )
                # Prefer edited chunk meshes when the user sculpted after splitting.
                chunk_collection = bpy.data.collections.get(existing.name + "_RobloxChunks")
                if chunk_collection:
                    delta_sum = [[0.0] * old_nx for _ in range(old_nz)]
                    delta_count = [[0] * old_nx for _ in range(old_nz)]
                    chunks_to_read = []
                    total_chunk_rows = 0
                    for chunk in chunk_collection.objects:
                        if chunk.type != "MESH":
                            continue
                        base_attr = chunk.data.attributes.get("RBLX_BaseElevation")
                        x_start = int(chunk.get("rblxterrain_chunk_x_vertex_start", -1))
                        z_start = int(chunk.get("rblxterrain_chunk_z_vertex_start", -1))
                        chunk_nx = int(chunk.get("rblxterrain_chunk_samples_x", 0))
                        chunk_nz = int(chunk.get("rblxterrain_chunk_samples_z", 0))
                        if (base_attr is None or base_attr.domain != "POINT" or
                                base_attr.data_type != "FLOAT" or x_start < 0 or z_start < 0 or
                                len(chunk.data.vertices) != chunk_nx * chunk_nz or
                                len(base_attr.data) != len(chunk.data.vertices)):
                            continue
                        chunks_to_read.append((chunk, base_attr, x_start, z_start, chunk_nx, chunk_nz))
                        total_chunk_rows += chunk_nz
                    processed_chunk_rows = 0
                    for chunk, base_attr, x_start, z_start, chunk_nx, chunk_nz in chunks_to_read:
                        for local_z in range(chunk_nz):
                            global_z = z_start + local_z
                            if global_z < old_nz:
                                for local_x in range(chunk_nx):
                                    global_x = x_start + local_x
                                    if global_x >= old_nx:
                                        continue
                                    local_index = local_z * chunk_nx + local_x
                                    delta_sum[global_z][global_x] += (
                                        chunk.data.vertices[local_index].co.z - base_attr.data[local_index].value
                                    )
                                    delta_count[global_z][global_x] += 1
                            processed_chunk_rows += 1
                            if processed_chunk_rows % 16 == 0 or processed_chunk_rows == total_chunk_rows:
                                yield {
                                    "stage": "prepare",
                                    "progress": 0.01 + 0.02 * processed_chunk_rows / float(max(1, total_chunk_rows)),
                                    "message": "Preserving sculpt edits from chunks (%d/%d rows)" % (processed_chunk_rows, total_chunk_rows),
                                }
                    if any(value for row in delta_count for value in row):
                        sculpt_delta = []
                        for z in range(old_nz):
                            row = []
                            for x in range(old_nx):
                                count = delta_count[z][x]
                                row.append(delta_sum[z][x] / count if count else 0.0)
                            sculpt_delta.append(row)
                if sculpt_delta is None:
                    base_attr = existing.data.attributes.get("RBLX_BaseElevation")
                    if (base_attr and base_attr.domain == "POINT" and
                            base_attr.data_type == "FLOAT" and
                            len(existing.data.vertices) == old_nx * old_nz and
                            len(base_attr.data) == len(existing.data.vertices)):
                        sculpt_delta = []
                        for z in range(old_nz):
                            row = []
                            for x in range(old_nx):
                                index = z * old_nx + x
                                row.append(existing.data.vertices[index].co.z - base_attr.data[index].value)
                            sculpt_delta.append(row)
                            if (z + 1) % 16 == 0 or z == old_nz - 1:
                                yield {
                                    "stage": "prepare",
                                    "progress": 0.01 + 0.02 * (z + 1) / float(old_nz),
                                    "message": "Preserving sculpt edits (%d/%d rows)" % (z + 1, old_nz),
                                }

        cfg = _config(s)
        ensure_default_layer_stack(s)
        region_specs = collect_world_region_specs(context.scene)
        grid, world_base_grid, region_fields, applied_layer_ids = yield from _evaluate_procedural_layer_stack(
            s, cfg, region_specs
        )
        yield {"stage": "mesh", "progress": 0.05, "message": "Building terrain mesh vertices"}
        world_base_elevations = []
        base_elevations = []
        for row_index, row in enumerate(world_base_grid):
            world_base_elevations.extend(
                s.sea_level_y + float(value) * s.height for value in row
            )
            base_elevations.extend(
                s.sea_level_y + float(value) * s.height for value in grid[row_index]
            )
            if (row_index + 1) % 32 == 0 or row_index == len(world_base_grid) - 1:
                yield {
                    "stage": "attributes",
                    "progress": 0.02 * (row_index + 1) / float(len(world_base_grid)),
                    "message": "Preparing base elevation attributes (%d/%d rows)" % (row_index + 1, len(world_base_grid)),
                }
        if sculpt_delta is not None:
            apply_sculpt_delta(grid, sculpt_delta, s.height)

        n = len(grid)
        verts = []
        faces = []
        for y,row in enumerate(grid):
            py = (y/(n-1)-0.5)*s.depth
            for x,value in enumerate(row):
                px = (x/(n-1)-0.5)*s.width
                verts.append((px, py, s.sea_level_y + float(value)*s.height))
            if (y + 1) % 16 == 0 or y == n - 1:
                yield {
                    "stage": "mesh", "progress": 0.50 * (y + 1) / float(n),
                    "message": "Building terrain vertices (%d/%d rows)" % (y + 1, n),
                }
        for y in range(n-1):
            base = y*n
            for x in range(n-1):
                a=base+x
                faces.append((a,a+1,a+n+1,a+n))
            if (y + 1) % 16 == 0 or y == n - 2:
                yield {
                    "stage": "mesh", "progress": 0.50 + 0.50 * (y + 1) / float(n - 1),
                    "message": "Building terrain faces (%d/%d rows)" % (y + 1, n - 1),
                }
        mesh = bpy.data.meshes.new(s.output_name+"_Mesh")
        self._pending_generation_mesh = mesh
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        if previous_uv_face_data is not None:
            _apply_grid_uv_face_data(
                mesh,
                _resample_grid_uv_face_data(previous_uv_face_data, n, n),
                previous_uv_layer_name,
            )

        # Keep the previous terrain and its chunk collection intact until the
        # generated mesh, fields and custom attributes have all been completed.
        obj = bpy.data.objects.new(s.output_name + "_GenerationPending", mesh)
        self._pending_generation_object = obj
        self._pending_generation_mesh = None
        yield {"stage": "attributes", "progress": 0.02, "message": "Created staged terrain mesh; calculating surface attributes"}
        obj.location = (s.origin_x, s.origin_y, 0.0)
        obj.rotation_mode = "XYZ"
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        if s.smooth_shading:
            for poly in mesh.polygons:
                poly.use_smooth = True
        obj["rblxterrain_version"] = "0.8.0"
        obj["rblxterrain_config_signature"] = _terrain_config_signature(cfg, s.sea_level_y)
        layer_stack_json = json.dumps(
            serialize_layer_stack(s),
            sort_keys=True, separators=(",", ":"), allow_nan=False,
        )
        layer_stack_sha256 = hashlib.sha256(
            layer_stack_json.encode("utf-8")
        ).hexdigest()
        obj["rblxterrain_layer_stack_version"] = 1
        obj["rblxterrain_layer_stack_json"] = layer_stack_json
        obj["rblxterrain_layer_stack_sha256"] = layer_stack_sha256
        region_state_json = json.dumps(
            region_specs,
            sort_keys=True, separators=(",", ":"), allow_nan=False,
        )
        region_state_sha256 = hashlib.sha256(
            region_state_json.encode("utf-8")
        ).hexdigest()
        obj["rblxterrain_region_state_sha256"] = region_state_sha256
        # Persist the same composite signature used by connected editing so
        # changes to automatic surface composition invalidate stale mesh data.
        obj["rblxterrain_field_signature"] = _terrain_generation_field_signature(
            s, context.scene
        )
        obj["rblxterrain_seed"] = s.seed
        obj["rblxterrain_region_profile"] = s.region_profile
        obj["rblxterrain_climate_profile"] = s.biome
        obj["rblxterrain_biome_model"] = "temperature-moisture-elevation-slope-v1"
        obj["rblxterrain_width_studs"] = s.width
        obj["rblxterrain_depth_studs"] = s.depth
        obj["rblxterrain_world_span_studs"] = s.world_span
        obj["rblxterrain_origin_x_studs"] = s.origin_x
        obj["rblxterrain_origin_y_studs"] = s.origin_y
        obj["rblxterrain_height_studs"] = s.height
        obj["rblxterrain_ocean_depth_fraction"] = s.ocean_depth
        obj["rblxterrain_sea_level_y_studs"] = s.sea_level_y
        obj["rblxterrain_resolution"] = n
        obj["rblxterrain_resolution_z"] = n

        elevations = [s.sea_level_y + float(value) * s.height for row in grid for value in row]
        dx = max(1e-9, s.width / (n - 1))
        dy = max(1e-9, s.depth / (n - 1))
        morphology = compute_surface_morphology(grid, dx, dy, height_scale=s.height)
        slope_degrees_grid = morphology["slope_degrees"]
        aspect_degrees_grid = morphology["aspect_degrees"]
        curvature_index_grid = morphology["curvature_index"]
        try:
            import numpy as np
            slope_grid = np.asarray(slope_degrees_grid, dtype=np.float32) / 90.0
        except ImportError:
            slope_grid = [
                [float(value) / 90.0 for value in row]
                for row in slope_degrees_grid
            ]
        slopes = _flat_numeric(slope_grid)
        yield {
            "stage": "attributes", "progress": 0.20,
            "message": "Calculated slope, aspect and surface curvature",
        }
        palette = _palette_for_settings(s)
        manual_ids = _resample_biome_grid_nearest(previous_biome_override_grid, n, n)
        manual_strengths = _resample_biome_grid_nearest(previous_biome_override_strength_grid, n, n)
        if manual_ids is None:
            manual_ids = [[0 for _ in range(n)] for _ in range(n)]
            manual_strengths = [[0.0 for _ in range(n)] for _ in range(n)]
        layer_specs = serialize_layer_stack(s)
        biome_layer = next(
            (item for item in layer_specs if item["kind"] == "BIOME_DISTRIBUTION"),
            None,
        )
        biome_enabled = bool(
            biome_layer and biome_layer["enabled"]
            and biome_layer["layer_id"] in applied_layer_ids
        )
        biome_opacity = float(biome_layer["opacity"]) if biome_enabled else 0.0
        biome_mask = None
        if biome_layer is not None and biome_layer["mask_mode"] != "NONE":
            biome_mask = build_region_mask_grid(
                n, n, region_specs,
                width=s.width, depth=s.depth,
                origin_x=s.origin_x, origin_y=s.origin_y,
                mask_mode=biome_layer["mask_mode"],
                mask_regions=biome_layer["mask_regions"],
            )
        # Opacity blends automatic biome classification against a grassland
        # baseline. Region-authored biome assignments and manual paint remain
        # explicit overlays and are applied after this baseline.
        biome_region_fields = {
            "biome_ids": [],
            "biome_strengths": [],
            "temperature_bias": [],
            "moisture_bias": [],
            "snow_coverage_bias": [],
        }
        for z in range(n):
            biome_id_row = [BIOME_IDS["GRASSLAND"]] * n
            biome_strength_row = [1.0 - biome_opacity] * n
            temperature_row = []
            moisture_row = []
            snow_row = []
            for x in range(n):
                temperature_row.append(
                    float(region_fields["temperature_bias"][z][x]) * biome_opacity
                )
                moisture_row.append(
                    float(region_fields["moisture_bias"][z][x]) * biome_opacity
                )
                snow_row.append(float(region_fields["snow_coverage_bias"][z][x]) * biome_opacity)
                if biome_mask is not None and biome_mask[z][x] < 0.5:
                    biome_strength_row[x] = 1.0
                if region_fields["biome_strengths"][z][x] > 0.0:
                    biome_id_row[x] = region_fields["biome_ids"][z][x]
                    biome_strength_row[x] = region_fields["biome_strengths"][z][x]
            biome_region_fields["biome_ids"].append(biome_id_row)
            biome_region_fields["biome_strengths"].append(biome_strength_row)
            biome_region_fields["temperature_bias"].append(temperature_row)
            biome_region_fields["moisture_bias"].append(moisture_row)
            biome_region_fields["snow_coverage_bias"].append(snow_row)
            if (z + 1) % 16 == 0 or z == n - 1:
                yield {
                    "stage": "attributes",
                    "progress": 0.20 + 0.16 * (z + 1) / float(n),
                    "message": "Applying regional biome fields (%d/%d rows)" % (z + 1, n),
                }
        combined_ids, combined_strengths = combine_biome_overrides(
            biome_region_fields, manual_ids, manual_strengths
        )
        biome_temperature_offset = (
            s.biome_temperature_offset if biome_layer is None or biome_layer["use_scene_settings"]
            else float(biome_layer["temperature_offset"])
        ) * biome_opacity
        biome_moisture_offset = (
            s.biome_moisture_offset if biome_layer is None or biome_layer["use_scene_settings"]
            else float(biome_layer["moisture_offset"])
        ) * biome_opacity
        biome_parameters = {
            "seed": int(s.seed), "world_span": float(s.world_span),
            "origin_x": float(s.origin_x), "origin_z": float(s.origin_y),
            "width": float(s.width), "depth": float(s.depth),
            "climate": str(s.biome), "temperature_offset": float(biome_temperature_offset),
            "moisture_offset": float(biome_moisture_offset),
            "season": str(s.surface_season), "geology": str(s.surface_geology_profile),
            "variation": float(s.surface_variation_strength),
            "blend": float(s.surface_blend_strength),
            "water_proximity": float(s.surface_water_proximity_studs),
            "topsoil": float(s.topsoil_depth_studs), "height_range": float(s.height),
            "palette": _stable_json_digest(palette),
            "overrides": grid_digest(combined_ids) + grid_digest(combined_strengths),
            "region_fields": grid_digest(biome_region_fields["temperature_bias"]) + grid_digest(biome_region_fields["moisture_bias"]) + grid_digest(biome_region_fields["snow_coverage_bias"]),
            "morphology": grid_digest(slope_degrees_grid) + grid_digest(aspect_degrees_grid) + grid_digest(curvature_index_grid),
        }
        biome_key = _field_cache_key("biome-surface-fields-v1", grid, biome_parameters)
        biome_fields = get_cached_key("terrain-biome", biome_key)
        if biome_fields is None:
            biome_fields = build_biome_fields(
                grid, slope_grid, seed=s.seed, world_span=s.world_span,
                origin_x=s.origin_x, origin_z=s.origin_y,
                width_studs=s.width, depth_studs=s.depth,
                climate_profile=s.biome,
                temperature_offset=biome_temperature_offset,
                moisture_offset=biome_moisture_offset,
                palette=palette,
                biome_override_grid=combined_ids,
                biome_override_strength_grid=combined_strengths,
                temperature_bias_grid=biome_region_fields["temperature_bias"],
                moisture_bias_grid=biome_region_fields["moisture_bias"],
                snow_coverage_bias_grid=biome_region_fields["snow_coverage_bias"],
                slope_degrees_grid=slope_degrees_grid,
                aspect_degrees_grid=aspect_degrees_grid,
                curvature_index_grid=curvature_index_grid,
                season=s.surface_season,
                geology_profile=s.surface_geology_profile,
                surface_variation_strength=s.surface_variation_strength,
                surface_blend_strength=s.surface_blend_strength,
                surface_water_proximity_studs=s.surface_water_proximity_studs,
                surface_topsoil_depth_studs=s.topsoil_depth_studs,
                height_range_studs=s.height,
            )
            store_cached_key("terrain-biome", biome_key, biome_fields)
        else:
            yield {"stage": "attributes", "progress": 0.58, "message": "Reused cached biome and surface material fields"}
        yield {"stage": "attributes", "progress": 0.58, "message": "Calculated biome and material fields"}

        snow_cover_suitability_grid = biome_fields["snow_cover"]
        glacier_ice_suitability_grid = biome_fields["glacier_ice"]
        snow_depth_grid = [[0.0 for _ in range(n)] for _ in range(n)]
        snow_water_equivalent_grid = [[0.0 for _ in range(n)] for _ in range(n)]
        glacier_ice_thickness_grid = [[0.0 for _ in range(n)] for _ in range(n)]
        cryosphere_stats = None
        if cfg.cryosphere_enabled:
            yield {"stage": "attributes", "progress": 0.60, "message": "Running seasonal snowpack and glacier mass-balance simulation"}
            cryosphere_stats = simulate_snow_glacier(
                [
                    [float(value) * s.height for value in row]
                    for row in grid
                ],
                biome_fields["temperature"],
                biome_fields["moisture"],
                dx,
                dy,
                years=cfg.cryosphere_years,
                annual_precipitation_m=cfg.cryosphere_annual_precipitation_m,
                temperature_min_c=cfg.cryosphere_temperature_min_c,
                temperature_max_c=cfg.cryosphere_temperature_max_c,
                seasonal_temperature_amplitude_c=cfg.cryosphere_seasonal_amplitude_c,
                degree_day_factor_mm_c_day=cfg.cryosphere_degree_day_factor_mm_c_day,
                firn_storage_mwe=cfg.cryosphere_firn_storage_mwe,
                ice_flow_scale=cfg.cryosphere_ice_flow_scale,
                active_mask=[
                    [
                        0.0 if int(value) == BIOME_IDS["COASTAL"] else 1.0
                        for value in row
                    ]
                    for row in biome_fields["biome_ids"]
                ],
            )
            snow_depth_grid = cryosphere_stats["snow_depth_m"]
            snow_water_equivalent_grid = cryosphere_stats["snow_water_equivalent_m"]
            glacier_ice_thickness_grid = cryosphere_stats["glacier_ice_thickness_m"]
            try:
                import numpy as np
                snow_depth_values = np.asarray(snow_depth_grid, dtype=np.float64)
                ice_thickness_values = np.asarray(glacier_ice_thickness_grid, dtype=np.float64)
                biome_fields["snow_cover"] = np.clip(
                    snow_depth_values / 0.25, 0.0, 1.0
                ).astype(np.float32)
                biome_fields["glacier_ice"] = np.clip(
                    ice_thickness_values / 5.0, 0.0, 1.0
                ).astype(np.float32)
                material_grid = np.asarray(biome_fields["materials"], dtype=object).copy()
                biome_ids = np.asarray(biome_fields["biome_ids"])
                visible_snow = (
                    ((snow_depth_values >= 0.04) | (ice_thickness_values >= 0.05))
                    & (biome_ids != BIOME_IDS["COASTAL"])
                    & (biome_ids != BIOME_IDS["VOLCANIC"])
                    & (material_grid != "Water")
                )
                if "Snow" in {item["name"] for item in palette.get("materials", [])}:
                    material_grid[visible_snow] = "Snow"
                biome_fields["materials"] = material_grid
                snow_offset_studs = (
                    (snow_depth_values + ice_thickness_values).reshape(-1) / 0.28
                )
                coordinates = array("f", [0.0]) * (len(mesh.vertices) * 3)
                mesh.vertices.foreach_get("co", coordinates)
                coordinate_array = np.frombuffer(
                    coordinates, dtype=np.float32
                ).reshape((-1, 3))
                coordinate_array[:, 2] += snow_offset_studs.astype(np.float32)
                mesh.vertices.foreach_set("co", coordinates)
                elevations = (
                    np.asarray(elevations, dtype=np.float64) + snow_offset_studs
                ).astype(np.float32).tolist()
                base_elevations = (
                    np.asarray(base_elevations, dtype=np.float64) + snow_offset_studs
                ).astype(np.float32).tolist()
                final_surface = [
                    [
                        float(grid[y][x])
                        + (float(snow_depth_values[y, x]) + float(ice_thickness_values[y, x]))
                        / (0.28 * s.height)
                        for x in range(n)
                    ]
                    for y in range(n)
                ]
            except ImportError:
                snow_offset_studs = [
                    (float(snow_depth_grid[y][x]) + float(glacier_ice_thickness_grid[y][x])) / 0.28
                    for y in range(n) for x in range(n)
                ]
                for index, offset in enumerate(snow_offset_studs):
                    mesh.vertices[index].co.z += offset
                    elevations[index] += offset
                    base_elevations[index] += offset
                snow_cover_grid = []
                glacier_ice_grid = []
                final_surface = []
                material_grid = biome_fields["materials"]
                snow_material_available = "Snow" in {
                    item["name"] for item in palette.get("materials", [])
                }
                for y in range(n):
                    snow_cover_row = []
                    glacier_ice_row = []
                    surface_row = []
                    for x in range(n):
                        snow_depth = float(snow_depth_grid[y][x])
                        ice_depth = float(glacier_ice_thickness_grid[y][x])
                        snow_cover_row.append(max(0.0, min(1.0, snow_depth / 0.25)))
                        glacier_ice_row.append(max(0.0, min(1.0, ice_depth / 5.0)))
                        surface_row.append(
                            float(grid[y][x]) + (snow_depth + ice_depth) / (0.28 * s.height)
                        )
                        if (
                            snow_material_available
                            and (snow_depth >= 0.04 or ice_depth >= 0.05)
                            and biome_fields["biome_ids"][y][x] not in (
                                BIOME_IDS["COASTAL"], BIOME_IDS["VOLCANIC"]
                            )
                            and material_grid[y][x] != "Water"
                        ):
                            material_grid[y][x] = "Snow"
                    snow_cover_grid.append(snow_cover_row)
                    glacier_ice_grid.append(glacier_ice_row)
                biome_fields["snow_cover"] = snow_cover_grid
                biome_fields["glacier_ice"] = glacier_ice_grid
            mesh.update()
            morphology = compute_surface_morphology(
                final_surface, dx, dy, height_scale=s.height
            )
            slope_degrees_grid = morphology["slope_degrees"]
            aspect_degrees_grid = morphology["aspect_degrees"]
            curvature_index_grid = morphology["curvature_index"]
            try:
                import numpy as np
                slope_grid = np.asarray(
                    slope_degrees_grid, dtype=np.float32
                ) / 90.0
            except ImportError:
                slope_grid = [
                    [float(value) / 90.0 for value in row]
                    for row in slope_degrees_grid
                ]
            slopes = _flat_numeric(slope_grid)
            obj["rblxterrain_cryosphere_enabled"] = True
            obj["rblxterrain_cryosphere_years"] = int(cfg.cryosphere_years)
            obj["rblxterrain_cryosphere_snowfall_m3"] = float(
                cryosphere_stats["snowfall_water_equivalent_m3"]
            )
            obj["rblxterrain_cryosphere_meltwater_m3"] = float(
                cryosphere_stats["meltwater_m3"]
            )
            obj["rblxterrain_cryosphere_stored_water_m3"] = float(
                cryosphere_stats["stored_water_equivalent_m3"]
            )
            obj["rblxterrain_cryosphere_mass_balance_error_m3"] = float(
                cryosphere_stats["mass_balance_error_m3"]
            )
        else:
            obj["rblxterrain_cryosphere_enabled"] = False
        if cfg.cryosphere_enabled:
            biome_fields.update(build_surface_material_fields(
                final_surface, slope_grid, biome_fields["temperature"],
                biome_fields["moisture"], biome_fields["biome_ids"],
                biome_fields["snow_cover"], biome_fields["glacier_ice"], palette,
                seed=s.seed, world_span=s.world_span,
                origin_x=s.origin_x, origin_z=s.origin_y,
                width_studs=s.width, depth_studs=s.depth,
                height_range_studs=s.height,
                water_proximity_studs=s.surface_water_proximity_studs,
                topsoil_depth_studs=s.topsoil_depth_studs,
                slope_degrees_grid=slope_degrees_grid,
                aspect_degrees_grid=aspect_degrees_grid,
                curvature_index_grid=curvature_index_grid,
                season=s.surface_season,
                geology_profile=s.surface_geology_profile,
                variation_strength=s.surface_variation_strength,
                blend_strength=s.surface_blend_strength,
            ))
        automatic_paint = paint_colors_from_surface_fields(biome_fields, palette)
        automatic_pbr_paint = build_pbr_paint_grid(
            biome_fields["surface_primary_material_ids"],
            biome_fields["surface_secondary_material_ids"],
            biome_fields["surface_blend"],
            palette,
        )
        pbr_paint_colors = automatic_pbr_paint
        if previous_pbr_paint_grid is not None:
            prior_pbr_paint = resample_color_grid(previous_pbr_paint_grid, n, n)
            prior_pbr_mask = (
                resample_delta_grid(previous_manual_pbr_paint_mask, n, n)
                if previous_manual_pbr_paint_mask is not None
                else [[1.0] * n for _ in range(n)]
            )
            try:
                import numpy as np
                pbr_values = np.asarray(automatic_pbr_paint, dtype=np.float32).copy()
                prior_values = np.asarray(prior_pbr_paint, dtype=np.float32)
                pbr_manual_mask = np.asarray(prior_pbr_mask, dtype=np.float32) >= 0.5
                pbr_values[pbr_manual_mask] = prior_values[pbr_manual_mask]
                pbr_paint_colors = pbr_values
            except ImportError:
                pbr_paint_colors = [
                    [
                        prior_pbr_paint[y][x]
                        if float(prior_pbr_mask[y][x]) >= 0.5
                        else automatic_pbr_paint[y][x]
                        for x in range(n)
                    ]
                    for y in range(n)
                ]

        if previous_paint_grid is not None:
            prior_paint = resample_color_grid(previous_paint_grid, n, n)
            prior_mask = (
                resample_delta_grid(previous_manual_paint_mask, n, n)
                if previous_manual_paint_mask is not None else [[1.0] * n for _ in range(n)]
            )
            try:
                import numpy as np
                paint_values = np.asarray(automatic_paint, dtype=np.float32).copy()
                prior_values = np.asarray(prior_paint, dtype=np.float32)
                manual_mask = np.asarray(prior_mask, dtype=np.float32) >= 0.5
                paint_values[manual_mask] = prior_values[manual_mask]
                paint_colors = paint_values
            except ImportError:
                paint_colors = [
                    [
                        prior_paint[y][x] if float(prior_mask[y][x]) >= 0.5 else automatic_paint[y][x]
                        for x in range(n)
                    ]
                    for y in range(n)
                ]
        else:
            paint_colors = automatic_paint
        create_point_float_attribute(mesh, "RBLX_Elevation", elevations)
        create_point_float_attribute(mesh, "RBLX_BaseElevation", base_elevations)
        create_point_float_attribute(mesh, "RBLX_WorldBaseElevation", world_base_elevations)
        create_point_float_attribute(mesh, "RBLX_Slope", slopes)
        create_point_float_attribute(mesh, "RBLX_SlopeDegrees", _flat_numeric(slope_degrees_grid))
        create_point_float_attribute(mesh, "RBLX_AspectDegrees", _flat_numeric(aspect_degrees_grid))
        create_point_float_attribute(mesh, "RBLX_CurvatureIndex", _flat_numeric(curvature_index_grid))
        create_point_float_attribute(mesh, "RBLX_SnowCover", _flat_numeric(biome_fields["snow_cover"]))
        create_point_float_attribute(mesh, "RBLX_GlacierIce", _flat_numeric(biome_fields["glacier_ice"]))
        create_point_float_attribute(mesh, "RBLX_SnowCoverSuitability", _flat_numeric(snow_cover_suitability_grid))
        create_point_float_attribute(mesh, "RBLX_GlacierIceSuitability", _flat_numeric(glacier_ice_suitability_grid))
        create_point_float_attribute(mesh, "RBLX_SnowDepthMeters", _flat_numeric(snow_depth_grid))
        create_point_float_attribute(mesh, "RBLX_SnowWaterEquivalentMeters", _flat_numeric(snow_water_equivalent_grid))
        create_point_float_attribute(mesh, "RBLX_GlacierThicknessMeters", _flat_numeric(glacier_ice_thickness_grid))
        create_point_float_attribute(mesh, "RBLX_BiomeId", _flat_numeric(biome_fields["biome_ids"]))
        create_point_float_attribute(mesh, "RBLX_Temperature", _flat_numeric(biome_fields["temperature"]))
        create_point_float_attribute(mesh, "RBLX_Moisture", _flat_numeric(biome_fields["moisture"]))
        create_point_float_attribute(mesh, "RBLX_SurfacePrimaryMaterialId", _flat_numeric(biome_fields["surface_primary_material_ids"]))
        create_point_float_attribute(mesh, "RBLX_SurfaceSecondaryMaterialId", _flat_numeric(biome_fields["surface_secondary_material_ids"]))
        create_point_float_attribute(mesh, "RBLX_SurfaceBlend", _flat_numeric(biome_fields["surface_blend"]))
        create_point_float_attribute(mesh, "RBLX_VegetationCoverage", _flat_numeric(biome_fields["vegetation_coverage"]))
        create_point_float_attribute(mesh, "RBLX_SoilDepthStuds", _flat_numeric(biome_fields["soil_depth_studs"]))
        create_point_float_attribute(mesh, "RBLX_ErosionExposure", _flat_numeric(biome_fields["erosion_exposure"]))
        create_point_float_attribute(mesh, "RBLX_WaterProximity", _flat_numeric(biome_fields["water_proximity"]))
        create_point_float_attribute(mesh, "RBLX_GeologyId", _flat_numeric(biome_fields["geology_id"]))
        manual_id_attribute = mesh.attributes.new("RBLX_ManualBiomeOverride", type="INT", domain="POINT")
        manual_id_attribute.data.foreach_set("value", [int(value) for row in manual_ids for value in row])
        manual_strength_attribute = mesh.attributes.new("RBLX_ManualBiomeOverrideStrength", type="FLOAT", domain="POINT")
        manual_strength_attribute.data.foreach_set("value", [float(value) for row in manual_strengths for value in row])
        id_attribute = mesh.attributes.new("RBLX_BiomeOverride", type="INT", domain="POINT")
        id_attribute.data.foreach_set("value", [int(value) for row in combined_ids for value in row])
        strength_attribute = mesh.attributes.new("RBLX_BiomeOverrideStrength", type="FLOAT", domain="POINT")
        strength_attribute.data.foreach_set("value", [float(value) for row in combined_strengths for value in row])
        create_point_color_attribute(mesh, "RBLX_AutomaticMaterialPaint", _flat_rgba(automatic_paint))
        create_point_color_attribute(mesh, "RBLX_MaterialPaint", _flat_rgba(paint_colors))
        create_point_color_attribute(mesh, "RBLX_AutomaticPBRPaint", _flat_rgba(automatic_pbr_paint))
        create_point_color_attribute(mesh, "RBLX_PBRPaint", _flat_rgba(pbr_paint_colors))
        mesh.color_attributes.active_color = mesh.color_attributes.get("RBLX_MaterialPaint")
        for attribute_name, previous_grid in previous_landform_layers.items():
            restored_grid = resample_delta_grid(previous_grid, n, n)
            create_point_float_attribute(
                mesh, attribute_name, _flat_numeric(restored_grid)
            )
        yield {"stage": "attributes", "progress": 0.94, "message": "Writing terrain attributes and edit-preservation data"}
        obj["rblxterrain_world_region_count"] = len(region_specs)

        if existing and existing.type == "MESH":
            chunk_collection = bpy.data.collections.get(existing.name + "_RobloxChunks")
            if chunk_collection:
                for chunk in list(chunk_collection.objects):
                    bpy.data.objects.remove(chunk, do_unlink=True)
                bpy.data.collections.remove(chunk_collection)
            old_mesh = existing.data
            existing.data = mesh
            for key in obj.keys():
                existing[key] = obj[key]
            bpy.data.objects.remove(obj, do_unlink=True)
            obj = existing
            if old_mesh.users == 0:
                bpy.data.meshes.remove(old_mesh)
        else:
            obj.name = s.output_name
            context.collection.objects.link(obj)
        obj.hide_set(False)
        stamp_region_bounds(context.scene)
        self._pending_generation_object = None
        self._pending_generation_mesh = None
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        context.view_layer.objects.active = obj
        if sculpt_delta is not None:
            self.report({"INFO"}, "Regenerated %s x %s terrain and preserved sculpt edits" % (n,n))
        else:
            self.report({"INFO"}, "Generated %s x %s terrain grid" % (n,n))
        return {"FINISHED"}

class RBLX_OT_randomize_seed(bpy.types.Operator):
    """Replace the active scene's seed with a fresh random 31-bit value."""

    bl_idname = "rblx_terrain.randomize_seed"
    bl_label = "Randomize Seed"
    bl_description = "Generate a new random seed for this scene"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        previous_seed = int(settings.seed)
        new_seed = secrets.randbelow(2_147_483_648)
        if new_seed == previous_seed:
            new_seed = (new_seed + 1) % 2_147_483_648
        settings.seed = new_seed
        self.report({"INFO"}, "Random seed set to %d" % new_seed)
        return {"FINISHED"}


class RBLX_OT_estimate_generation(bpy.types.Operator):
    bl_idname = "rblx_terrain.estimate_generation"
    bl_label = "Estimate Generation Memory"
    bl_description = "Estimate peak RAM and effective terrain resolution before generation"

    def execute(self, context):
        settings = context.scene.rblx_terrain
        resolution = _resolved_generation_resolution(settings)
        try:
            import numpy  # noqa: F401
            numpy_available = True
        except ImportError:
            numpy_available = False
        estimate = estimate_generation_memory(
            resolution, resolution, numpy_available=numpy_available,
            calibration_ratio=settings.generation_memory_calibration_ratio,
        )
        self.report(
            {"INFO"},
            "%d × %d (%s) | estimated %.0f MiB | calibrated %.0f MiB (factor %.2f) | limit %d MiB"
            % (
                resolution, resolution, settings.resolution_mode,
                estimate["estimated_peak_mb"], estimate["calibrated_peak_mb"],
                settings.generation_memory_calibration_ratio, settings.generation_memory_limit_mb,
            ),
        )
        print("RBLX Terrain generation memory estimate:", estimate)
        return {"FINISHED"}


class RBLX_OT_export_heightmap(bpy.types.Operator):
    bl_idname = "rblx_terrain.export_heightmap"
    bl_label = "Export 16-bit Heightmap"
    bl_description = "Export a 16-bit grayscale PNG heightmap"
    bl_options = {"REGISTER"}
    filepath: StringProperty(subtype="FILE_PATH")
    def invoke(self, context, event):
        self.filepath = bpy.path.abspath("//terrain_heightmap.png")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self, context):
        s = context.scene.rblx_terrain
        cfg = _config(s)
        grid = generate_heightfield(cfg)
        if s.erosion_iterations:
            apply_hydraulic_erosion(
                grid, s.erosion_iterations, s.erosion_rain,
                s.erosion_capacity, s.erosion_deposition, s.seed,
                s.erosion_inertia, s.erosion_evaporation, s.erosion_min_slope,
            )
        if s.river_strength:
            apply_river_carving(grid,s.river_strength*_region_river_scale(s),s.river_threshold)
        if s.thermal_iterations:
            apply_thermal_erosion(grid,s.thermal_iterations,s.thermal_talus,s.thermal_strength)
        try:
            write_heightmap_png(self.filepath,grid,minimum=s.sea_level_y-s.ocean_depth*s.height,maximum=s.sea_level_y+s.height,value_scale=s.height,value_offset=s.sea_level_y)
            write_heightmap_metadata(self.filepath,grid,s.width,s.depth,s.height,s.seed,s.world_span,s.origin_x,s.origin_y,s.sea_level_y,s.sea_level_y-s.ocean_depth*s.height,s.sea_level_y+s.height,value_scale=s.height,value_offset=s.sea_level_y,studs_per_pixel=None,sample_spacing_x_studs=s.width/max(1,len(grid[0])-1),sample_spacing_z_studs=s.depth/max(1,len(grid)-1))
        except (OSError,ValueError) as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}
        self.report({"INFO"},"16-bit heightmap exported")
        return {"FINISHED"}



def _collect_manual_cave_descriptors(scene):
    """Read tagged Blender curves and chamber markers as Roblox-space descriptors."""
    from mathutils import Vector
    segments, chambers = [], []
    for obj in scene.objects:
        if obj.get("rblxterrain_manual_cave_graph", False):
            if obj.type != "CURVE":
                raise ValueError("%s is marked as a cave graph but is not a curve" % obj.name)
            if any(abs(float(value) - 1.0) > 1e-4 for value in obj.scale):
                raise ValueError("%s must have unit scale; edit control points instead" % obj.name)
            radius = float(obj.get("rblxterrain_manual_cave_radius_studs", 0.0))
            if not math.isfinite(radius) or radius <= 0:
                raise ValueError("%s has an invalid cave radius" % obj.name)
            for spline_index, spline in enumerate(obj.data.splines):
                if spline.type != "POLY":
                    raise ValueError("%s requires Poly splines for manual cave export" % obj.name)
                points = [
                    obj.matrix_world @ Vector((p.co[0], p.co[1], p.co[2]))
                    for p in spline.points
                ]
                for start, end in zip(points, points[1:]):
                    segments.append({
                        "start": [float(start.x), float(start.z), float(start.y)],
                        "end": [float(end.x), float(end.z), float(end.y)],
                        "radius": radius,
                        "network": "manual:%s:%d" % (obj.name, spline_index),
                    })
        if obj.get("rblxterrain_manual_cave_chamber", False):
            center = obj.matrix_world.translation
            radius = float(obj.get("rblxterrain_manual_cave_chamber_radius_studs", 0.0))
            if not math.isfinite(radius) or radius <= 0:
                raise ValueError("%s has an invalid cave chamber radius" % obj.name)
            chambers.append({
                "center": [float(center.x), float(center.z), float(center.y)],
                "radius": radius,
            })
    if len(segments) > 4096 or len(chambers) > 512:
        raise ValueError("Manual cave authoring exceeds 4,096 segments or 512 chambers")
    return segments, chambers


class RBLX_OT_add_manual_cave_graph(bpy.types.Operator):
    bl_idname = "rblx_terrain.add_manual_cave_graph"
    bl_label = "Add Editable Cave Graph"
    bl_description = "Create an editable Poly cave tunnel centered below the 3D cursor"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        cursor = context.scene.cursor.location.copy()
        half = float(settings.manual_cave_length_studs) * 0.5
        depth = max(8.0, float(settings.manual_cave_radius_studs) * 2.0)
        curve = bpy.data.curves.new("ManualCaveGraph", type="CURVE")
        curve.dimensions = "3D"
        curve.resolution_u = 1
        curve.bevel_depth = float(settings.manual_cave_radius_studs)
        curve.bevel_resolution = 2
        spline = curve.splines.new("POLY")
        spline.points.add(2)
        offsets = (
            (-half, -half * 0.15, -depth),
            (0.0, 0.0, -depth * 1.15),
            (half, half * 0.2, -depth),
        )
        for point, offset in zip(spline.points, offsets):
            point.co = (
                cursor.x + offset[0], cursor.y + offset[1],
                cursor.z + offset[2], 1.0
            )
        obj = bpy.data.objects.new("ManualCaveGraph", curve)
        context.collection.objects.link(obj)
        obj["rblxterrain_manual_cave_graph"] = True
        obj["rblxterrain_manual_cave_radius_studs"] = float(settings.manual_cave_radius_studs)
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        context.view_layer.objects.active = obj
        self.report({"INFO"}, "Edit the Poly control points to shape the cave path.")
        return {"FINISHED"}


class RBLX_OT_add_manual_cave_chamber(bpy.types.Operator):
    bl_idname = "rblx_terrain.add_manual_cave_chamber"
    bl_label = "Add Cave Chamber"
    bl_description = "Place a spherical cave chamber marker at the 3D cursor"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        radius = float(context.scene.rblx_terrain.manual_cave_radius_studs) * 1.8
        obj = bpy.data.objects.new("ManualCaveChamber", None)
        context.collection.objects.link(obj)
        obj.empty_display_type = "SPHERE"
        obj.empty_display_size = radius
        obj.location = context.scene.cursor.location.copy()
        obj["rblxterrain_manual_cave_chamber"] = True
        obj["rblxterrain_manual_cave_chamber_radius_studs"] = radius
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        context.view_layer.objects.active = obj
        self.report({"INFO"}, "Cave chamber marker created at the 3D cursor.")
        return {"FINISHED"}




def _roblox_export_preview_signature(settings):
    payload = {
        "width": float(settings.width),
        "depth": float(settings.depth),
        "origin_x": float(settings.origin_x),
        "origin_z": float(settings.origin_y),
        "tile_size_studs": int(settings.tile_size_studs),
        "environment_enabled": bool(settings.environment_enabled),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _clear_roblox_export_preview(scene):
    collection = bpy.data.collections.get("RBLX Roblox Export Preview")
    if collection is None:
        return
    for obj in list(collection.objects):
        mesh = obj.data if obj.type == "MESH" else None
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    bpy.data.collections.remove(collection, do_unlink=True)


class RBLX_OT_preview_roblox_export(bpy.types.Operator):
    bl_idname = "rblx_terrain.preview_roblox_export"
    bl_label = "Preview Roblox World Export"
    bl_description = "Build a complete tile-grid preview, selectable tile list and export size/memory estimates"
    bl_options = {"REGISTER"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        try:
            cfg = _config(settings)
            plan = plan_export_tiles(
                cfg.width, cfg.depth, cfg.origin_x, cfg.origin_y,
                settings.tile_size_studs, settings.environment_enabled,
            )
            previous = {
                item.tile_name: bool(item.include) for item in settings.export_tiles
            } if settings.export_preview_ready else {}
            while len(settings.export_tiles):
                settings.export_tiles.remove(len(settings.export_tiles) - 1)

            _clear_roblox_export_preview(context.scene)
            collection = bpy.data.collections.new("RBLX Roblox Export Preview")
            context.scene.collection.children.link(collection)
            preview_z = float(settings.sea_level_y + settings.height + 4.0)
            for tile in plan["tiles"]:
                item = settings.export_tiles.add()
                item.tile_name = tile["name"]
                item.row = tile["row"]
                item.column = tile["column"]
                item.width_studs = int(tile["width_studs"])
                item.depth_studs = int(tile["depth_studs"])
                item.origin_x_studs = float(tile["origin_x_studs"])
                item.origin_z_studs = float(tile["origin_z_studs"])
                item.include = previous.get(tile["name"], True)

                x0 = float(tile["min_x_studs"])
                z0 = float(tile["min_z_studs"])
                x1 = x0 + float(tile["width_studs"])
                z1 = z0 + float(tile["depth_studs"])
                mesh = bpy.data.meshes.new("RBLXExportPreview_%s" % tile["name"])
                mesh.from_pydata(
                    [
                        (x0, z0, preview_z), (x1, z0, preview_z),
                        (x1, z1, preview_z), (x0, z1, preview_z),
                    ],
                    [(0, 1), (1, 2), (2, 3), (3, 0)],
                    [],
                )
                mesh.update()
                obj = bpy.data.objects.new("RBLX_ExportPreview_" + tile["name"], mesh)
                collection.objects.link(obj)
                obj.display_type = "WIRE"
                obj.show_in_front = True
                obj.hide_render = True
                obj["rblxterrain_export_preview_tile"] = tile["name"]
                obj.color = (0.15, 0.65, 0.95, 1.0) if item.include else (0.32, 0.32, 0.32, 1.0)
                obj.hide_set(False)

            settings.export_preview_ready = True
            settings.export_preview_signature = _roblox_export_preview_signature(settings)
            try:
                import numpy  # noqa: F401
                numpy_available = True
            except ImportError:
                numpy_available = False
            estimate = estimate_export_size(
                plan, numpy_available=numpy_available,
                include_environment=settings.environment_enabled,
                include_caves=settings.export_include_caves,
                include_water=settings.export_include_water,
            )
            self.report(
                {"INFO"},
                "Previewed %d tiles (%d × %d grid); raster/sidecar estimate %.1f MiB, peak active-tile memory %.1f MiB"
                % (
                    plan["expected_tile_count"], plan["columns"], plan["rows"],
                    estimate["estimated_package_mib"], estimate["estimated_peak_working_mib"],
                ),
            )
            return {"FINISHED"}
        except (OSError, ValueError, MemoryError, RuntimeError) as exc:
            self.report({"ERROR"}, "Roblox export preview failed: %s" % exc)
            return {"CANCELLED"}


class RBLX_OT_set_export_tile_selection(bpy.types.Operator):
    bl_idname = "rblx_terrain.set_export_tile_selection"
    bl_label = "Change Export Tile Selection"
    bl_description = "Select, deselect or invert the tile checkboxes in the Roblox export preview"
    bl_options = {"INTERNAL"}

    action: EnumProperty(
        name="Selection",
        items=[
            ("ALL", "All", "Include every preview tile"),
            ("NONE", "None", "Exclude every preview tile"),
            ("INVERT", "Invert", "Invert every tile checkbox"),
        ],
        default="ALL",
    )

    def execute(self, context):
        settings = context.scene.rblx_terrain
        if not settings.export_preview_ready or not len(settings.export_tiles):
            self.report({"WARNING"}, "Create a Roblox export preview first")
            return {"CANCELLED"}
        for item in settings.export_tiles:
            if self.action == "ALL":
                item.include = True
            elif self.action == "NONE":
                item.include = False
            else:
                item.include = not item.include
        selected = sum(1 for item in settings.export_tiles if item.include)
        self.report({"INFO"}, "Selected %d of %d export tiles" % (selected, len(settings.export_tiles)))
        return {"FINISHED"}


class RBLX_OT_validate_export_package(bpy.types.Operator):
    bl_idname = "rblx_terrain.validate_export_package"
    bl_label = "Validate Existing Export Package"
    bl_description = "Find missing or mismatched terrain files and invalid water mesh binaries in the configured package"
    bl_options = {"REGISTER"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        directory = bpy.path.abspath(settings.package_directory)
        try:
            package_path = os.path.join(directory, "package.json")
            with open(package_path, "r", encoding="utf-8") as stream:
                manifest = json.load(stream)
            audit = audit_export_package(directory, manifest)
            estimate = manifest.get("export_estimate") or {
                "estimated_package_mib": 0.0,
                "estimated_peak_working_mib": 0.0,
            }
            region_settings = manifest.get("region_export_settings", [])
            artifacts = write_export_artifacts(
                directory, manifest, audit, estimate,
                region_specs=region_settings,
                water_manifest_path=manifest.get("hydrology_package"),
            )
            manifest.update(artifacts)
            with open(package_path, "w", encoding="utf-8") as stream:
                json.dump(manifest, stream, indent=2, allow_nan=False)
                stream.write("\n")
            print("RBLX Terrain package validation:", json.dumps(audit, indent=2))
            if not audit["valid"]:
                self.report(
                    {"ERROR"},
                    "Package validation found %d error(s); see ExportReport.json and the console"
                    % len(audit["errors"]),
                )
                return {"CANCELLED"}
            if audit["warnings"]:
                self.report(
                    {"WARNING"},
                    "Package is %s with %d warning(s); see ExportReport.json"
                    % (audit["status"], len(audit["warnings"])),
                )
            else:
                self.report(
                    {"INFO"},
                    "Package passed: %d terrain tile(s), %d file(s) checked"
                    % (audit["exported_tile_count"], audit["checked_file_count"]),
                )
            return {"FINISHED"}
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            self.report({"ERROR"}, "Roblox package validation failed: %s" % exc)
            return {"CANCELLED"}


class RBLX_OT_export_roblox_package(bpy.types.Operator):
    bl_idname = "rblx_terrain.export_roblox_package"
    bl_label = "Export Roblox Terrain Package"
    bl_description = "Generate 4-stud-per-pixel heightmap and exact-key colormap tiles for Roblox Studio"
    bl_options = {"REGISTER"}
    directory: StringProperty(name="Output Directory", subtype="DIR_PATH")
    def invoke(self, context, event):
        s = context.scene.rblx_terrain
        self.directory = bpy.path.abspath(s.package_directory or "//RBLX_Terrain_Package")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self, context):
        # Background Blender has no event loop to advance a modal operator.
        # Do not infer background mode from context.window: background builds
        # can still expose a window object.
        if bpy.app.background or context.window is None:
            steps = self._export_steps(context)
            while True:
                try:
                    next(steps)
                except StopIteration as completed:
                    return completed.value if isinstance(completed.value, set) else {"FINISHED"}
        self._export_steps_iterator = self._export_steps(context)
        self._export_timer = context.window_manager.event_timer_add(0.02, window=context.window)
        self._export_progress_open = False
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _finish_export_modal(self, context):
        timer = getattr(self, "_export_timer", None)
        if timer is not None:
            context.window_manager.event_timer_remove(timer)
            self._export_timer = None
        if getattr(self, "_export_progress_open", False):
            context.window_manager.progress_end()
            self._export_progress_open = False
        if context.workspace is not None:
            context.workspace.status_text_set(None)

    def modal(self, context, event):
        if event.type == "ESC":
            steps = getattr(self, "_export_steps_iterator", None)
            if steps is not None:
                steps.close()
            self._finish_export_modal(context)
            self.report({"INFO"}, "Export cancelled between tiles. Completed tiles were checkpointed; run Export Complete Roblox World Package again to resume.")
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        try:
            update = next(self._export_steps_iterator)
        except StopIteration as completed:
            self._finish_export_modal(context)
            return completed.value if isinstance(completed.value, set) else {"FINISHED"}
        except Exception as exc:
            steps = getattr(self, "_export_steps_iterator", None)
            if steps is not None:
                try:
                    steps.close()
                except Exception:
                    pass
            self._finish_export_modal(context)
            self.report({"ERROR"}, "Roblox export failed: %s" % exc)
            return {"CANCELLED"}
        if isinstance(update, dict):
            fraction = max(0.0, min(1.0, float(update.get("progress", 0.0))))
            if self._export_progress_open:
                context.window_manager.progress_update(fraction)
            if context.workspace is not None:
                context.workspace.status_text_set(str(update.get("message", "Exporting Roblox world")))
        return {"RUNNING_MODAL"}

    def _export_steps(self, context):
        s = context.scene.rblx_terrain
        wm = context.window_manager
        try:
            cfg = _config(s)
            if s.mesh_lod_enabled and s.mesh_lod_low_distance <= s.mesh_lod_medium_distance:
                raise ValueError("LOD Medium → Low Distance must be greater than High → Medium Distance")
            palette = _palette_for_settings(s)
            source = bpy.data.objects.get(s.output_name)
            painted_material_grid = None
            painted_material_mask_grid = None
            sculpt_delta_grid = None
            biome_override_grid = None
            biome_override_strength_grid = None
            if source is not None:
                if source.type != "MESH":
                    raise ValueError("The configured RBLX terrain object is not a mesh")
                samples_x = int(source.get("rblxterrain_resolution", 0))
                samples_z = int(source.get("rblxterrain_resolution_z", samples_x))
                if samples_x < 2 or samples_z < 2 or len(source.data.vertices) != samples_x * samples_z:
                    raise ValueError("The configured source is not a regular generated RBLX terrain mesh")
                expected = (
                    ("width", "rblxterrain_width_studs", cfg.width),
                    ("depth", "rblxterrain_depth_studs", cfg.depth),
                    ("world span", "rblxterrain_world_span_studs", cfg.world_span),
                    ("origin X", "rblxterrain_origin_x_studs", cfg.origin_x),
                    ("origin Y", "rblxterrain_origin_y_studs", cfg.origin_y),
                    ("vertical range", "rblxterrain_height_studs", cfg.height),
                )
                for label, key, value in expected:
                    if abs(float(source.get(key, float("inf"))) - float(value)) > 1e-4:
                        raise ValueError(
                            "Generated terrain %s no longer matches the current settings; regenerate before exporting" % label
                        )
                if int(source.get("rblxterrain_seed", -1)) != int(cfg.seed):
                    raise ValueError("Generated terrain seed differs from current settings; regenerate before exporting")
                if abs(float(source.get("rblxterrain_sea_level_y_studs", float("inf"))) - s.sea_level_y) > 1e-4:
                    raise ValueError("Generated terrain sea level differs from current settings; regenerate before exporting")
                if source.get("rblxterrain_config_signature", "") != _terrain_config_signature(cfg, s.sea_level_y):
                    raise ValueError("Terrain generation settings have changed since the source mesh was generated; regenerate before exporting")
                if (source.get("rblxterrain_region_profile", "") != s.region_profile or
                        source.get("rblxterrain_climate_profile", "") != s.biome):
                    raise ValueError("Generated terrain profile differs from current settings; regenerate before exporting")
                if (abs(float(source.location.x) - cfg.origin_x) > 1e-4 or
                        abs(float(source.location.y) - cfg.origin_y) > 1e-4 or
                        abs(float(source.location.z)) > 1e-4 or
                        any(abs(float(value)) > 1e-5 for value in source.rotation_euler) or
                        any(abs(float(source.scale[i]) - 1.0) > 1e-5 for i in range(3))):
                    raise ValueError("Apply no object transforms to the generated terrain before Roblox export")
                chunk_collection = bpy.data.collections.get(source.name + "_RobloxChunks")
                if chunk_collection:
                    for chunk in chunk_collection.objects:
                        if (chunk.type == "MESH" and
                                (abs(float(chunk.location.x) - cfg.origin_x) > 1e-4 or
                                 abs(float(chunk.location.y) - cfg.origin_y) > 1e-4 or
                                 abs(float(chunk.location.z)) > 1e-4 or
                                 any(abs(float(value)) > 1e-5 for value in chunk.rotation_euler) or
                                 any(abs(float(chunk.scale[i]) - 1.0) > 1e-5 for i in range(3)))):
                            raise ValueError("A Roblox terrain chunk has unapplied object transforms; restore its generated transform before exporting")
                sculpt_delta_grid = _capture_sculpt_delta_grid(source, samples_x, samples_z)
                if sculpt_delta_grid is None:
                    raise ValueError("Generated terrain is missing valid RBLX_BaseElevation data; regenerate before exporting")
                paint_attribute = source.data.attributes.get("RBLX_MaterialPaint")
                if (paint_attribute is None or paint_attribute.domain != "POINT" or
                        paint_attribute.data_type != "FLOAT_COLOR"):
                    raise ValueError("Generated terrain is missing the RBLX_MaterialPaint layer; regenerate before exporting")
                paint_grid = _capture_vertex_paint_grid(source, samples_x, samples_z)
                if paint_grid is None:
                    raise ValueError("No valid material-paint samples were found; regenerate or repair the terrain/chunks")
                painted_material_grid = paint_color_grid_to_material_names(paint_grid, palette)
                painted_material_mask_grid = _capture_manual_paint_mask_grid(source, samples_x, samples_z)
                biome_override_grid, biome_override_strength_grid = _capture_biome_override_grid(
                    source, samples_x, samples_z
                )

            material_compatibility = validate_roblox_material_compatibility(palette)
            if not material_compatibility["valid"]:
                raise ValueError(
                    "Roblox material compatibility failed: "
                    + "; ".join(material_compatibility["errors"])
                )
            for warning in material_compatibility["warnings"]:
                self.report({"WARNING"}, warning)

            region_specs = collect_world_export_specs(context.scene)
            selected_tile_names = None
            if s.export_preview_ready and len(s.export_tiles):
                current_signature = _roblox_export_preview_signature(s)
                if current_signature != s.export_preview_signature:
                    raise ValueError(
                        "World dimensions, tile size or environment setting changed after preview; rebuild the Roblox export preview."
                    )
                selected_tile_names = [
                    item.tile_name for item in s.export_tiles if item.include
                ]
                if not selected_tile_names:
                    raise ValueError("Select at least one tile in the Roblox export preview")

            wm.progress_begin(0.0, 1.0)
            self._export_progress_open = True
            try:
                def update_progress(value, message):
                    wm.progress_update(float(value))
                output_directory = bpy.path.abspath(self.directory)
                os.makedirs(output_directory, exist_ok=True)
                manual_cave_segments, manual_cave_chambers = _collect_manual_cave_descriptors(context.scene)
                export_plan = plan_export_tiles(
                    cfg.width, cfg.depth, cfg.origin_x, cfg.origin_y,
                    s.tile_size_studs, s.environment_enabled, selected_tile_names,
                )
                scalar_settings = {}
                for property_definition in s.bl_rna.properties:
                    if property_definition.type in {"BOOLEAN", "INT", "FLOAT", "ENUM", "STRING"}:
                        identifier = property_definition.identifier
                        if identifier == "rna_type":
                            continue
                        value = getattr(s, identifier)
                        if isinstance(value, (bool, int, float, str)):
                            scalar_settings[identifier] = value
                signature_payload = {
                    "config": _terrain_config_signature(cfg, s.sea_level_y),
                    "settings": scalar_settings,
                    "tile_names": export_plan["selected_tile_names"],
                    "regions": region_specs,
                    "manual_caves": [manual_cave_segments, manual_cave_chambers],
                    "palette": hashlib.sha256(json.dumps(palette, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(),
                    "sculpt": grid_digest(sculpt_delta_grid) if sculpt_delta_grid is not None else None,
                    "world_base_elevation": _world_base_elevation_signature(source),
                    "biome_overrides": grid_digest(biome_override_grid) if biome_override_grid is not None else None,
                    "biome_strengths": grid_digest(biome_override_strength_grid) if biome_override_strength_grid is not None else None,
                    "paint": _stable_json_digest(painted_material_grid) if painted_material_grid is not None else None,
                    "paint_mask": grid_digest(painted_material_mask_grid) if painted_material_mask_grid is not None else None,
                    "reference": _reference_field_cache_signature(s),
                }
                resume_signature = hashlib.sha256(
                    json.dumps(signature_payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
                ).hexdigest()
                checkpoint_path = os.path.join(output_directory, "ExportCheckpoint.json")
                resume_tiles = []
                completed_names = set()
                if os.path.isfile(checkpoint_path):
                    with open(checkpoint_path, "r", encoding="utf-8") as stream:
                        checkpoint = json.load(stream)
                    if (
                        checkpoint.get("format") != "RBLX Terrain Export Checkpoint"
                        or checkpoint.get("format_version") != 1
                        or checkpoint.get("signature") != resume_signature
                        or checkpoint.get("expected_tile_names") != export_plan["selected_tile_names"]
                    ):
                        raise ValueError(
                            "ExportCheckpoint.json does not match the current terrain, region, material or export settings. "
                            "Choose a new output folder or remove the stale checkpoint to start a fresh export."
                        )
                    for tile in checkpoint.get("tiles", []):
                        required = (
                            "heightmap", "heightmap_8bit_fallback", "colormap",
                            "height_raw16", "colormap_raw24", "biome_raw8",
                            "geology_json", "studio_instructions", "metadata",
                        )
                        if all(os.path.isfile(os.path.join(output_directory, tile.get(key, ""))) for key in required):
                            resume_tiles.append(tile)
                            completed_names.add(tile["name"])
                    if completed_names:
                        self.report({"INFO"}, "Resuming Roblox export: %d/%d tiles already complete" % (
                            len(completed_names), len(export_plan["selected_tile_names"])
                        ))
                remaining_tile_names = [
                    name for name in export_plan["selected_tile_names"] if name not in completed_names
                ]
                manifest = yield from export_roblox_tiles_steps(
                    cfg, bpy.path.abspath(self.directory), s.tile_size_studs,
                    s.sea_level_y, (bpy.path.abspath(s.palette_file) if s.palette_file else None),
                    update_progress, True, painted_material_grid,
                    painted_material_mask_grid=painted_material_mask_grid,
                    sculpt_delta_grid=sculpt_delta_grid,
                    biome_override_grid=biome_override_grid,
                    biome_override_strength_grid=biome_override_strength_grid,
                    biome_temperature_offset=s.biome_temperature_offset,
                    biome_moisture_offset=s.biome_moisture_offset,
                    cave_count=s.cave_count,
                    cave_radius_studs=s.cave_radius_studs,
                    manual_cave_segments=manual_cave_segments,
                    manual_cave_chambers=manual_cave_chambers,
                    include_caves=s.export_include_caves,
                    selected_tile_names=selected_tile_names,
                    region_specs=region_specs,
                    overhang_density=s.overhang_density,
                    overhang_length_studs=s.overhang_length_studs,
                    topsoil_depth_studs=s.topsoil_depth_studs,
                    subsoil_depth_studs=s.subsoil_depth_studs,
                    surface_season=s.surface_season,
                    surface_geology_profile=s.surface_geology_profile,
                    surface_variation_strength=s.surface_variation_strength,
                    surface_blend_strength=s.surface_blend_strength,
                    surface_water_proximity_studs=s.surface_water_proximity_studs,
                    environment_enabled=s.environment_enabled,
                    tree_density=s.tree_density,
                    rock_density=s.rock_density,
                    vegetation_density=s.vegetation_density,
                    environment_debris_density=s.environment_debris_density,
                    environment_riverbank_density=s.environment_riverbank_density,
                    environment_ice_density=s.environment_ice_density,
                    tree_spacing_studs=s.tree_spacing_studs,
                    rock_spacing_studs=s.rock_spacing_studs,
                    vegetation_spacing_studs=s.vegetation_spacing_studs,
                    environment_debris_spacing_studs=s.environment_debris_spacing_studs,
                    environment_riverbank_spacing_studs=s.environment_riverbank_spacing_studs,
                    environment_ice_spacing_studs=s.environment_ice_spacing_studs,
                    environment_min_scale=s.environment_min_scale,
                    environment_max_scale=s.environment_max_scale,
                    environment_max_instances_per_tile=s.environment_max_instances_per_tile,
                    environment_collision_enabled=s.environment_collision_enabled,
                    environment_collision_use_3d_bounds=s.environment_collision_use_3d_bounds,
                    environment_collision_margin_studs=s.environment_collision_margin_studs,
                    environment_ecology_enabled=s.environment_ecology_enabled,
                    environment_runtime_ecology_enabled=s.environment_runtime_ecology_enabled,
                    environment_ecology_years=s.environment_ecology_years,
                    environment_soil_fertility=s.environment_soil_fertility,
                    environment_seasonal_variability=s.environment_seasonal_variability,
                    environment_fire_return_interval=s.environment_fire_return_interval,
                    environment_seed_dispersal_enabled=s.environment_seed_dispersal_enabled,
                    environment_seed_dispersal_probability=s.environment_seed_dispersal_probability,
                    environment_seed_dispersal_distance=s.environment_seed_dispersal_distance,
                    environment_seed_dispersal_generations=s.environment_seed_dispersal_generations,
                    environment_max_seedlings=s.environment_max_seedlings,
                    environment_lod_enabled=s.environment_lod_enabled,
                    environment_lod_medium_distance=s.environment_lod_medium_distance,
                    environment_lod_low_distance=s.environment_lod_low_distance,
                    environment_lod_hysteresis=s.environment_lod_hysteresis,
                    environment_asset_keys=(
                        [key.strip() for key in s.environment_asset_keys.split(",") if key.strip()]
                        if s.environment_asset_keys.strip() else None
                    ),
                    resume_tiles=resume_tiles,
                    tile_names_to_export=remaining_tile_names,
                    checkpoint_path=checkpoint_path,
                    checkpoint_signature=resume_signature,
                )

                water_result = None
                if s.export_include_water:
                    from .hydrology_ops import export_hydrology_package
                    water_result = export_hydrology_package(
                        context.scene,
                        os.path.join(bpy.path.abspath(self.directory), "Hydrology"),
                        region_specs=region_specs,
                        fail_if_empty=False,
                    )
                output_directory = bpy.path.abspath(self.directory)
                yield {"stage": "export_post", "progress": 0.90, "message": "Exporting water and waterfalls"}
                water_manifest_path = None
                if water_result is not None:
                    water_manifest_path = os.path.relpath(
                        water_result["manifest_path"], output_directory
                    ).replace("\\", "/")
                    manifest["hydrology_package"] = water_manifest_path
                    manifest["water_chunk_count"] = water_result["chunk_count"]
                    manifest["water_feature_kinds"] = water_result["feature_kinds"]
                    estimate = manifest.get("export_estimate", {})
                    estimate["water_mesh_bytes"] = water_result["mesh_payload_bytes"]
                    estimate["estimated_package_bytes"] = (
                        int(estimate.get("estimated_package_bytes", 0))
                        + int(water_result["mesh_payload_bytes"])
                    )
                    estimate["estimated_package_mib"] = (
                        estimate["estimated_package_bytes"] / (1024.0 * 1024.0)
                    )
                    estimate["water_geometry"] = "%d mesh chunks; %d binary bytes" % (
                        water_result["chunk_count"], water_result["mesh_payload_bytes"]
                    )
                    manifest["export_estimate"] = estimate

                yield {"stage": "export_post", "progress": 0.96, "message": "Auditing tile seams, streaming thickness and package integrity"}
                audit = audit_export_package(output_directory, manifest)
                artifact_paths = write_export_artifacts(
                    output_directory, manifest, audit,
                    manifest.get("export_estimate", {}),
                    region_specs=region_specs,
                    water_manifest_path=water_manifest_path,
                )
                manifest.update(artifact_paths)
                package_manifest_path = os.path.join(output_directory, "package.json")
                with open(package_manifest_path, "w", encoding="utf-8") as stream:
                    json.dump(manifest, stream, indent=2, allow_nan=False)
                    stream.write("\n")
                readme_path = os.path.join(output_directory, "IMPORT_README.txt")
                with open(readme_path, "a", encoding="utf-8") as stream:
                    stream.write(
                        "\nStudio handoff: StudioHandoff.json\n"
                        "Integrity and size report: ExportReport.json (also ExportReport.txt)\n"
                        + (
                            "Water, waterfalls, lake islands and runoff: "
                            "Hydrology/MeshPackage.json plus its referenced Water_*.meshbin files.\n"
                            if water_manifest_path else ""
                        )
                        + (
                            "A separate MeshChunks/MeshPackage.json is also listed in StudioHandoff.json when present.\n"
                            if os.path.isfile(os.path.join(output_directory, "MeshChunks", "MeshPackage.json")) else ""
                        )
                        + (
                            "This is a partial tile export. Missing tile names are recorded in StudioHandoff.json.\n"
                            if manifest.get("partial_export") else ""
                        )
                    )
                s.package_directory = self.directory
                if not audit["valid"]:
                    raise ValueError(
                        "Export was written but validation found %d error(s); inspect ExportReport.json"
                        % len(audit["errors"])
                    )
                if os.path.isfile(checkpoint_path):
                    os.remove(checkpoint_path)
                if manifest.get("partial_export"):
                    self.report(
                        {"WARNING"},
                        "Exported %d/%d world tiles; package is intentionally partial. See StudioHandoff.json."
                        % (manifest["tile_count"], manifest["expected_tile_count"]),
                    )
                else:
                    self.report(
                        {"INFO"},
                        "Exported %d terrain tiles and %d water chunk(s); validation %s. See StudioHandoff.json."
                        % (
                            manifest["tile_count"],
                            manifest.get("water_chunk_count", 0),
                            audit["status"],
                        ),
                    )
                return {"FINISHED"}
            finally:
                if getattr(self, "_export_progress_open", False):
                    wm.progress_end()
                    self._export_progress_open = False
        except (OSError, ValueError, MemoryError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}



class RBLX_OT_set_paint_brush(bpy.types.Operator):
    bl_idname = "rblx_terrain.set_paint_brush"
    bl_label = "Use Selected Terrain Material"
    bl_description = "Set the Vertex Paint brush to an exact palette material and activate the terrain paint layer"
    bl_options = {"REGISTER", "UNDO"}
    def execute(self, context):
        s = context.scene.rblx_terrain
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            obj = bpy.data.objects.get(s.output_name)
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before painting")
            return {"CANCELLED"}
        attribute = obj.data.attributes.get("RBLX_MaterialPaint")
        if attribute is None or attribute.domain != "POINT" or attribute.data_type != "FLOAT_COLOR":
            self.report({"ERROR"}, "Selected mesh has no RBLX material paint layer")
            return {"CANCELLED"}
        try:
            palette = _palette_for_settings(s)
            entry = next((item for item in palette["materials"] if item["name"] == s.paint_material), None)
            if entry is None:
                raise ValueError("Selected material is not present in the active palette")
            if context.view_layer.objects.active is not obj:
                bpy.ops.object.select_all(action="DESELECT")
                obj.select_set(True)
                context.view_layer.objects.active = obj
            if obj.mode != "VERTEX_PAINT":
                bpy.ops.object.mode_set(mode="VERTEX_PAINT")
            # Paint.brush is read-only in Blender's RNA API; select the active
            # vertex draw brush through the operator after entering paint mode.
            vertex_paint = context.tool_settings.vertex_paint
            brush = vertex_paint.brush
            if brush is None:
                bpy.ops.paint.brush_select(vertex_tool="DRAW", create_missing=True)
                brush = vertex_paint.brush
            if brush is None:
                raise ValueError("Blender could not activate a Vertex Paint brush")
            brush.color = palette_color_linear(entry)
            brush.blend = "MIX"
            obj.data.color_attributes.active_color = obj.data.color_attributes.get("RBLX_MaterialPaint")
            self.report({"INFO"}, "Vertex Paint uses %s; the paint layer is preserved when regenerating" % entry["name"])
            return {"FINISHED"}
        except (ValueError, RuntimeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

class RBLX_OT_set_pbr_paint_brush(bpy.types.Operator):
    bl_idname = "rblx_terrain.set_pbr_paint_brush"
    bl_label = "Use PBR Paint Layer"
    bl_description = "Activate independent roughness, metalness and surface-relief vertex painting"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            obj = bpy.data.objects.get(settings.output_name)
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before painting PBR properties")
            return {"CANCELLED"}
        attribute = obj.data.color_attributes.get("RBLX_PBRPaint")
        if attribute is None or attribute.domain != "POINT" or attribute.data_type != "FLOAT_COLOR":
            self.report({"ERROR"}, "Selected mesh has no RBLX_PBRPaint layer; regenerate terrain with the current extension")
            return {"CANCELLED"}
        try:
            if context.view_layer.objects.active is not obj:
                bpy.ops.object.select_all(action="DESELECT")
                obj.select_set(True)
                context.view_layer.objects.active = obj
            if obj.mode != "VERTEX_PAINT":
                bpy.ops.object.mode_set(mode="VERTEX_PAINT")
            vertex_paint = context.tool_settings.vertex_paint
            brush = vertex_paint.brush
            if brush is None:
                bpy.ops.paint.brush_select(vertex_tool="DRAW", create_missing=True)
                brush = vertex_paint.brush
            if brush is None:
                raise ValueError("Blender could not activate a Vertex Paint brush")
            brush.color = tuple(
                srgb_channel_to_linear(value) for value in (0.84, 0.0, 0.28)
            )
            brush.blend = "MIX"
            obj.data.color_attributes.active_color = attribute
            self.report(
                {"INFO"},
                "Paint R=roughness, G=metalness and B=normal strength; the layer is preserved on regeneration",
            )
            return {"FINISHED"}
        except (ValueError, RuntimeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_set_albedo_paint_brush(bpy.types.Operator):
    bl_idname = "rblx_terrain.set_albedo_paint_brush"
    bl_label = "Use Free Albedo Brush"
    bl_description = "Paint arbitrary RGB base color independently of the Roblox material palette"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            obj = bpy.data.objects.get(settings.output_name)
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before painting albedo")
            return {"CANCELLED"}
        attribute = obj.data.color_attributes.get("RBLX_MaterialPaint")
        if attribute is None or attribute.domain != "POINT" or attribute.data_type != "FLOAT_COLOR":
            self.report({"ERROR"}, "Selected mesh has no RBLX_MaterialPaint layer")
            return {"CANCELLED"}
        try:
            if context.view_layer.objects.active is not obj:
                bpy.ops.object.select_all(action="DESELECT")
                obj.select_set(True)
                context.view_layer.objects.active = obj
            if obj.mode != "VERTEX_PAINT":
                bpy.ops.object.mode_set(mode="VERTEX_PAINT")
            vertex_paint = context.tool_settings.vertex_paint
            brush = vertex_paint.brush
            if brush is None:
                bpy.ops.paint.brush_select(vertex_tool="DRAW", create_missing=True)
                brush = vertex_paint.brush
            if brush is None:
                raise ValueError("Blender could not activate a Vertex Paint brush")
            brush.color = tuple(
                srgb_channel_to_linear(value)
                for value in settings.albedo_paint_color
            )
            brush.blend = "MIX"
            obj.data.color_attributes.active_color = attribute
            self.report(
                {"INFO"},
                "Painting arbitrary albedo RGB; exported colors are not quantized to palette keys",
            )
            return {"FINISHED"}
        except (ValueError, RuntimeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


def _ensure_regular_grid_uv_map(mesh, samples_x, samples_z):
    """Return the active UV layer, creating the default world-grid map once."""
    active = mesh.uv_layers.active
    if active is not None:
        return active
    layer = mesh.uv_layers.new(name="RBLXTerrainUV")
    for loop in mesh.loops:
        vertex_index = int(loop.vertex_index)
        z, x = divmod(vertex_index, int(samples_x))
        if z >= samples_z:
            raise ValueError("Generated mesh UV mapping found a vertex outside the regular grid")
        layer.data[loop.index].uv = (
            x / float(samples_x - 1),
            1.0 - z / float(samples_z - 1),
        )
    return layer


def _capture_grid_uv_face_data(source, samples_x, samples_z):
    """Capture active face-corner UVs from a master mesh or its mesh chunks."""
    if source is None or source.type != "MESH" or samples_x < 2 or samples_z < 2:
        return None, None
    collection = bpy.data.collections.get(source.name + "_RobloxChunks")
    chunk_candidates = list(collection.objects) if collection else []
    # Prefer chunk UVs when the user edited chunks after splitting. Fall back to
    # the unchunked source only when no chunk has an active UV layer.
    if any(
        obj.type == "MESH" and obj.data.uv_layers.active is not None
        for obj in chunk_candidates
    ):
        candidates = chunk_candidates
    else:
        candidates = [source]
    face_count = (samples_x - 1) * (samples_z - 1)
    face_data = [None] * face_count
    face_counts = [0] * face_count
    layer_name = None

    for obj in candidates:
        if obj.type != "MESH":
            continue
        uv_layer = obj.data.uv_layers.active
        if uv_layer is None:
            continue
        if layer_name is None:
            layer_name = str(uv_layer.name or "RBLXTerrainUV")
        elif str(uv_layer.name or "RBLXTerrainUV") != layer_name:
            raise ValueError(
                "Chunk UV layer names differ. Give every chunk the same active UV map before regeneration."
            )
        if obj is source:
            nx, nz, x_start, z_start = samples_x, samples_z, 0, 0
        else:
            nx = int(obj.get("rblxterrain_chunk_samples_x", 0))
            nz = int(obj.get("rblxterrain_chunk_samples_z", 0))
            x_start = int(obj.get("rblxterrain_chunk_x_vertex_start", -1))
            z_start = int(obj.get("rblxterrain_chunk_z_vertex_start", -1))
        if (
            nx < 2 or nz < 2 or x_start < 0 or z_start < 0
            or x_start + nx > samples_x or z_start + nz > samples_z
            or len(obj.data.vertices) != nx * nz
            or len(obj.data.polygons) != (nx - 1) * (nz - 1)
            or len(uv_layer.data) != len(obj.data.loops)
        ):
            continue

        for local_z in range(nz - 1):
            for local_x in range(nx - 1):
                polygon_index = local_z * (nx - 1) + local_x
                polygon = obj.data.polygons[polygon_index]
                expected = (
                    local_z * nx + local_x,
                    local_z * nx + local_x + 1,
                    (local_z + 1) * nx + local_x + 1,
                    (local_z + 1) * nx + local_x,
                )
                uv_by_vertex = {}
                for loop_index in polygon.loop_indices:
                    loop = obj.data.loops[loop_index]
                    uv = tuple(float(value) for value in uv_layer.data[loop_index].uv)
                    if (
                        len(uv) != 2 or not all(math.isfinite(value) for value in uv)
                        or any(value < -10000.0 or value > 10000.0 for value in uv)
                    ):
                        raise ValueError(
                            "%s contains UV values outside the normalized 0..1 image region"
                            % obj.name
                        )
                    uv_by_vertex[int(loop.vertex_index)] = uv
                if any(index not in uv_by_vertex for index in expected):
                    raise ValueError(
                        "%s has a UV map that no longer matches its regular-grid quad topology"
                        % obj.name
                    )
                corners = tuple(uv_by_vertex[index] for index in expected)
                global_x = x_start + local_x
                global_z = z_start + local_z
                global_index = global_z * (samples_x - 1) + global_x
                existing = face_data[global_index]
                if existing is not None and existing != corners:
                    raise ValueError(
                        "Overlapping chunks disagree on UVs for the same terrain face"
                    )
                face_data[global_index] = corners
                face_counts[global_index] += 1

    if layer_name is None:
        return None, None
    missing = [index for index, count in enumerate(face_counts) if count == 0]
    if missing:
        raise ValueError(
            "Active UV map coverage is incomplete across the source terrain/chunks "
            "(%d faces missing)" % len(missing)
        )
    return {"samples_x": samples_x, "samples_z": samples_z, "faces": face_data}, layer_name


def _resample_grid_uv_face_data(captured, samples_x, samples_z):
    """Resample face-corner UVs to a new regular terrain grid while retaining seams."""
    if captured is None:
        return None
    old_x = int(captured["samples_x"])
    old_z = int(captured["samples_z"])
    old_faces = captured["faces"]
    if len(old_faces) != (old_x - 1) * (old_z - 1):
        raise ValueError("Captured UV face grid has an invalid sample count")

    def face_at(x, z):
        return old_faces[z * (old_x - 1) + x]

    def sample(face, fx, fz):
        a, b, c, d = face
        weights = (
            (1.0 - fx) * (1.0 - fz),
            fx * (1.0 - fz),
            fx * fz,
            (1.0 - fx) * fz,
        )
        return tuple(
            sum(face_corner[channel] * weight
                for face_corner, weight in zip((a, b, c, d), weights))
            for channel in range(2)
        )

    result = []
    for z in range(samples_z - 1):
        source_z0 = z * (old_z - 1) / float(samples_z - 1)
        source_z1 = (z + 1) * (old_z - 1) / float(samples_z - 1)
        z_top = max(0, min(old_z - 2, int(math.floor(source_z0))))
        z_bottom = max(0, min(old_z - 2, int(math.ceil(source_z1) - 1)))
        for x in range(samples_x - 1):
            source_x0 = x * (old_x - 1) / float(samples_x - 1)
            source_x1 = (x + 1) * (old_x - 1) / float(samples_x - 1)
            x_left = max(0, min(old_x - 2, int(math.floor(source_x0))))
            x_right = max(0, min(old_x - 2, int(math.ceil(source_x1) - 1)))
            corners = (
                sample(
                    face_at(x_left, z_top),
                    source_x0 - x_left, source_z0 - z_top,
                ),
                sample(
                    face_at(x_right, z_top),
                    source_x1 - x_right, source_z0 - z_top,
                ),
                sample(
                    face_at(x_right, z_bottom),
                    source_x1 - x_right, source_z1 - z_bottom,
                ),
                sample(
                    face_at(x_left, z_bottom),
                    source_x0 - x_left, source_z1 - z_bottom,
                ),
            )
            result.append(corners)
    return result


def _apply_grid_uv_face_data(mesh, face_data, layer_name):
    """Restore a captured/resampled UV field on a regenerated regular mesh."""
    if face_data is None:
        return None
    if len(face_data) != len(mesh.polygons):
        raise ValueError("Resampled UV face count does not match the regenerated terrain mesh")
    layer = mesh.uv_layers.new(name=str(layer_name or "RBLXTerrainUV"))
    for polygon, corners in zip(mesh.polygons, face_data):
        if len(polygon.loop_indices) != 4 or len(corners) != 4:
            raise ValueError("Regenerated terrain UV restoration requires regular quad faces")
        for loop_index, uv in zip(polygon.loop_indices, corners):
            layer.data[loop_index].uv = uv
    return layer


def _chunk_copy_active_uv_layer(source_mesh, target_mesh, samples_x,
                                chunk_x_start, chunk_z_start,
                                chunk_samples_x, chunk_samples_z):
    """Copy the source active UV loop data into a newly generated chunk."""
    source_layer = source_mesh.uv_layers.active
    if source_layer is None:
        return None
    target_layer = target_mesh.uv_layers.new(name=source_layer.name)
    for local_z in range(chunk_samples_z - 1):
        for local_x in range(chunk_samples_x - 1):
            source_polygon_index = (
                (chunk_z_start + local_z) * (samples_x - 1)
                + chunk_x_start + local_x
            )
            target_polygon_index = (
                local_z * (chunk_samples_x - 1) + local_x
            )
            if (
                source_polygon_index >= len(source_mesh.polygons)
                or target_polygon_index >= len(target_mesh.polygons)
            ):
                raise ValueError("UV transfer found incomplete regular-grid face coverage")
            source_polygon = source_mesh.polygons[source_polygon_index]
            target_polygon = target_mesh.polygons[target_polygon_index]
            if len(source_polygon.loop_indices) != len(target_polygon.loop_indices):
                raise ValueError("UV transfer requires matching source and chunk face loops")
            for source_loop, target_loop in zip(
                source_polygon.loop_indices, target_polygon.loop_indices
            ):
                target_layer.data[target_loop].uv = source_layer.data[source_loop].uv
    return target_layer


def _read_blender_image_pixels(
    image, label, *, color_space="DATA", channel_mode="RGBA",
):
    """Return a live pixel accessor or a packed, bounded UDIM atlas.

    Blender's Python Image.pixels accessor does not reliably address non-1001
    UDIM buffers. Tiled sources are therefore read one file at a time through a
    temporary ordinary image datablock, resampled into a 256px-bounded atlas,
    and removed immediately. Regular images retain the no-copy accessor path.
    """
    if image is None:
        return None
    if getattr(image, "source", "FILE") == "TILED":
        tile_numbers = sorted({int(tile.number) for tile in image.tiles})
        if not tile_numbers:
            raise ValueError("%s has no UDIM tiles" % label)
        if any(number < 1001 for number in tile_numbers):
            raise ValueError("%s contains a UDIM tile number below 1001" % label)
        columns = max((number - 1001) % 10 for number in tile_numbers) + 1
        rows = max((number - 1001) // 10 for number in tile_numbers) + 1
        cell_size = 256 // max(columns, rows)
        if cell_size < 1:
            raise ValueError("%s UDIM layout is too large for a 256px Roblox atlas" % label)
        pattern = bpy.path.abspath(image.filepath)
        if "<UDIM>" not in pattern:
            raise ValueError(
                "%s is a tiled image without a file-backed <UDIM> path. Save its tiles as external image files before export."
                % label
            )
        tile_payloads = {}
        for tile_number in tile_numbers:
            tile_path = pattern.replace("<UDIM>", str(tile_number))
            if not os.path.isfile(tile_path):
                raise ValueError(
                    "%s is missing file-backed UDIM tile %d at %s. Pack or save every tile externally before export."
                    % (label, tile_number, tile_path)
                )
            temporary = None
            try:
                temporary = bpy.data.images.load(tile_path, check_existing=False)
                # Preserve the source tile's OCIO interpretation. In particular,
                # Non-Color PBR/mask tiles must not be decoded as sRGB albedo.
                try:
                    temporary.colorspace_settings.name = image.colorspace_settings.name
                except (AttributeError, TypeError, ValueError) as exc:
                    raise ValueError(
                        "%s could not apply the source color space to UDIM tile %d: %s"
                        % (label, tile_number, exc)
                    )
                width, height = int(temporary.size[0]), int(temporary.size[1])
                if width < 1 or height < 1 or len(temporary.pixels) != width * height * 4:
                    raise ValueError("%s UDIM tile %d has an incomplete pixel buffer" % (label, tile_number))
                payload, _, _ = encode_image_pixels_rgba(
                    temporary.pixels, width, height,
                    output_size=(cell_size, cell_size),
                    color_space=color_space, channel_mode=channel_mode,
                )
                tile_payloads[tile_number] = payload
            finally:
                if temporary is not None:
                    bpy.data.images.remove(temporary)
        payload, atlas_width, atlas_height = pack_udim_tiles_rgba8(
            tile_payloads, columns, rows, cell_size
        )
        return {
            "udim": True,
            "payload": payload,
            "width": atlas_width,
            "height": atlas_height,
            "layout": {
                "columns": columns,
                "rows": rows,
                "tiles": tile_numbers,
                "cell_size": cell_size,
            },
        }

    width, height = (int(image.size[0]), int(image.size[1]))
    if width < 1 or height < 1:
        raise ValueError("%s has no loaded pixels" % label)
    pixels = image.pixels
    if len(pixels) != width * height * 4:
        raise ValueError("%s has an incomplete RGBA pixel buffer" % label)
    return pixels, width, height


def _encode_blender_image_source(image_source, output_size, color_space, channel_mode):
    if image_source is None:
        return None
    if isinstance(image_source, dict) and image_source.get("udim") is True:
        return resize_rgba8_image(
            image_source["payload"],
            image_source["width"], image_source["height"],
            output_size,
        )
    pixels, width, height = image_source
    payload, _, _ = encode_image_pixels_rgba(
        pixels, width, height,
        output_size=output_size,
        color_space=color_space,
        channel_mode=channel_mode,
    )
    return payload


def _shared_udim_layout(image_sources):
    layouts = [
        source["layout"]
        for source in image_sources
        if isinstance(source, dict) and source.get("udim") is True
    ]
    if not layouts:
        return None
    signature = (
        layouts[0]["columns"], layouts[0]["rows"], tuple(layouts[0]["tiles"])
    )
    for layout in layouts[1:]:
        other = (layout["columns"], layout["rows"], tuple(layout["tiles"]))
        if other != signature:
            raise ValueError("All UDIM material maps must use the same tile numbers and atlas layout")
    return layouts[0]


def _mesh_lod_vertices_with_custom_uv(mesh, lod, local_positions, vertex_colors,
                                      samples_x, samples_z, uv_transform=None):
    """Build per-corner UV mesh data, splitting vertices at artist UV seams.

    A reduced LOD cell samples its corner UV from the source quad immediately
    inside that coarse cell. This preserves authored seams at coarse-cell
    boundaries without creating degenerate topology or changing the terrain
    heightfield coordinates.
    """
    uv_layer = mesh.uv_layers.active
    if uv_layer is None:
        indices = lod["source_indices"]
        return (
            [local_positions[index] for index in indices],
            [vertex_colors[index] for index in indices],
            [
                (x / float(samples_x - 1), 1.0 - z / float(samples_z - 1))
                for z in lod["z_samples"] for x in lod["x_samples"]
            ],
            list(lod["triangles"]),
        )

    polygon_lookup = {
        tuple(sorted(int(index) for index in polygon.vertices)): polygon
        for polygon in mesh.polygons
    }

    def uv_at_corner(quad_x, quad_z, vertex_index):
        a = quad_z * samples_x + quad_x
        face_key = tuple(sorted((a, a + 1, a + samples_x + 1, a + samples_x)))
        polygon = polygon_lookup.get(face_key)
        if polygon is None:
            raise ValueError("Active UV map requires the original regular-grid quad topology")
        face_corner_uvs = {}
        for loop_index in polygon.loop_indices:
            loop = mesh.loops[loop_index]
            uv_value = tuple(float(value) for value in uv_layer.data[loop_index].uv)
            if (
                len(uv_value) != 2
                or not all(math.isfinite(value) for value in uv_value)
                or any(value < -10000.0 or value > 10000.0 for value in uv_value)
            ):
                raise ValueError(
                    "Active UV map contains non-finite or unreasonable coordinates."
                )
            face_corner_uvs[int(loop.vertex_index)] = uv_value
        if len(face_corner_uvs) != 4:
            raise ValueError("Active UV map is missing a source face corner")
        face_uvs = tuple(face_corner_uvs.values())
        face_center = (
            sum(value[0] for value in face_uvs) / len(face_uvs),
            sum(value[1] for value in face_uvs) / len(face_uvs),
        )
        uv = face_corner_uvs.get(int(vertex_index))
        if uv is None:
            raise ValueError("Active UV map is missing a source face corner")
        if uv_transform is not None:
            uv = tuple(uv_transform(uv, face_center, face_uvs))
            if any(value < 0.0 or value > 1.0 for value in uv):
                raise ValueError("Packed UV coordinates must remain within 0..1")
        elif any(value < 0.0 or value > 1.0 for value in uv):
            raise ValueError(
                "Active UV map contains coordinates outside 0..1. Assign a tiled UDIM image or pack the UVs."
            )
        return uv
        raise ValueError("Active UV map is missing a source face corner")

    x_samples, z_samples = lod["x_samples"], lod["z_samples"]
    out_positions, out_colors, out_uvs, out_triangles = [], [], [], []
    vertex_lookup = {}

    def output_index(source_index, uv):
        key = (int(source_index), round(uv[0], 7), round(uv[1], 7))
        index = vertex_lookup.get(key)
        if index is None:
            index = len(out_positions)
            vertex_lookup[key] = index
            out_positions.append(local_positions[source_index])
            out_colors.append(vertex_colors[source_index])
            out_uvs.append(uv)
        return index

    for row in range(len(z_samples) - 1):
        z0, z1 = z_samples[row], z_samples[row + 1]
        for column in range(len(x_samples) - 1):
            x0, x1 = x_samples[column], x_samples[column + 1]
            a = z0 * samples_x + x0
            b = z0 * samples_x + x1
            c = z1 * samples_x + x1
            d = z1 * samples_x + x0
            corner_uvs = (
                uv_at_corner(x0, z0, a),
                uv_at_corner(x1 - 1, z0, b),
                uv_at_corner(x1 - 1, z1 - 1, c),
                uv_at_corner(x0, z1 - 1, d),
            )
            corner_indices = (
                output_index(a, corner_uvs[0]),
                output_index(b, corner_uvs[1]),
                output_index(c, corner_uvs[2]),
                output_index(d, corner_uvs[3]),
            )
            out_triangles.append((
                corner_indices[0], corner_indices[2], corner_indices[1]
            ))
            out_triangles.append((
                corner_indices[0], corner_indices[3], corner_indices[2]
            ))
    return out_positions, out_colors, out_uvs, out_triangles


class RBLX_OT_chunk_mesh(bpy.types.Operator):
    bl_idname = "rblx_terrain.chunk_mesh"
    bl_label = "Create Roblox Mesh Chunks"
    bl_description = "Split the active generated heightfield into crack-free chunks under Roblox triangle and size limits"
    bl_options = {"REGISTER", "UNDO"}
    def execute(self, context):
        source = context.active_object
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Select a generated RBLX terrain mesh")
            return {"CANCELLED"}
        try:
            if len(source.data.materials) > 1:
                raise ValueError("Reduce the source mesh to one material slot before chunking; retain biome detail in RBLX_MaterialPaint")
            nx = int(source.get("rblxterrain_resolution", 0))
            nz = int(source.get("rblxterrain_resolution_z", nx))
            width = float(source.get("rblxterrain_width_studs", 0))
            depth = float(source.get("rblxterrain_depth_studs", 0))
            if nx < 2 or nz < 2 or len(source.data.vertices) != nx * nz:
                raise ValueError("Active mesh is not a supported generated regular heightfield")
            _ensure_regular_grid_uv_map(source.data, nx, nz)
            chunks = plan_grid_chunks(nx, nz, width, depth, max_chunks=MAX_MESH_CHUNKS)
            collection_name = source.name + "_RobloxChunks"
            collection = bpy.data.collections.get(collection_name)
            if collection is None:
                collection = bpy.data.collections.new(collection_name)
                context.scene.collection.children.link(collection)
            else:
                for obj in list(collection.objects):
                    bpy.data.objects.remove(obj, do_unlink=True)
            created = []
            for index, spec in enumerate(chunks):
                x0, x1 = spec["x_vertex_start"], spec["x_vertex_end"]
                z0, z1 = spec["z_vertex_start"], spec["z_vertex_end"]
                local_verts = []
                for z in range(z0, z1 + 1):
                    for x in range(x0, x1 + 1):
                        local_verts.append(tuple(source.data.vertices[z * nx + x].co))
                row_width = x1 - x0 + 1
                faces = []
                for z in range(z1 - z0):
                    base = z * row_width
                    for x in range(x1 - x0):
                        a = base + x
                        faces.append((a, a + 1, a + row_width + 1, a + row_width))
                mesh = bpy.data.meshes.new("%s_Chunk_%04d_Mesh" % (source.name, index))
                mesh.from_pydata(local_verts, [], faces)
                mesh.update()
                _chunk_copy_active_uv_layer(
                    source.data, mesh, nx, x0, z0,
                    x1 - x0 + 1, z1 - z0 + 1,
                )
                for material in source.data.materials:
                    mesh.materials.append(material)
                attribute_names = (
                    "RBLX_Elevation", "RBLX_BaseElevation", "RBLX_WorldBaseElevation",
                    "RBLX_Slope", "RBLX_SlopeDegrees", "RBLX_AspectDegrees",
                    "RBLX_CurvatureIndex", "RBLX_BiomeId", "RBLX_Temperature",
                    "RBLX_Moisture", "RBLX_SurfacePrimaryMaterialId",
                    "RBLX_SurfaceSecondaryMaterialId", "RBLX_SurfaceBlend",
                    "RBLX_VegetationCoverage", "RBLX_SoilDepthStuds",
                    "RBLX_ErosionExposure", "RBLX_WaterProximity", "RBLX_GeologyId",
                    "RBLX_BiomeOverride", "RBLX_BiomeOverrideStrength",
                    "RBLX_ManualBiomeOverride", "RBLX_ManualBiomeOverrideStrength",
                    "RBLX_AutomaticMaterialPaint", "RBLX_MaterialPaint",
                    "RBLX_AutomaticPBRPaint", "RBLX_PBRPaint",
                    "RBLX_FlowAccumulation", "RBLX_MFDFlowAccumulation",
                    "RBLX_StreamOrder", "RBLX_WatershedId",
                ) + tuple(sorted(
                    attribute.name for attribute in source.data.attributes
                    if attribute.name.startswith("RBLX_LF_")
                ))
                for attr_name in attribute_names:
                    indices = [z * nx + x for z in range(z0, z1 + 1) for x in range(x0, x1 + 1)]
                    copy_point_attribute(source.data, mesh, attr_name, indices)
                paint_attr = mesh.color_attributes.get("RBLX_MaterialPaint")
                if paint_attr is not None:
                    mesh.color_attributes.active_color = paint_attr
                obj = bpy.data.objects.new("%s_Chunk_%04d" % (source.name, index), mesh)
                collection.objects.link(obj)
                obj.location = source.location.copy()
                obj.rotation_mode = source.rotation_mode
                obj.rotation_euler = source.rotation_euler.copy()
                obj.rotation_quaternion = source.rotation_quaternion.copy()
                obj.scale = source.scale.copy()
                for key in source.keys():
                    if key != "_RNA_UI":
                        try:
                            obj[key] = source[key]
                        except (TypeError, ValueError):
                            pass
                obj["rblxterrain_chunk_index"] = index
                obj["rblxterrain_chunk_x_vertex_start"] = x0
                obj["rblxterrain_chunk_z_vertex_start"] = z0
                obj["rblxterrain_chunk_samples_x"] = x1 - x0 + 1
                obj["rblxterrain_chunk_samples_z"] = z1 - z0 + 1
                obj["rblxterrain_chunk_triangles"] = spec["triangles"]
                obj["rblxterrain_chunk_width_studs"] = spec["width_studs"]
                obj["rblxterrain_chunk_depth_studs"] = spec["depth_studs"]
                created.append(obj)
            source.hide_set(True)
            self.report({"INFO"}, "Created %d Roblox-safe mesh chunks" % len(created))
            return {"FINISHED"}
        except (ValueError, KeyError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

class RBLX_OT_export_mesh_package(bpy.types.Operator):
    bl_idname = "rblx_terrain.export_mesh_package"
    bl_label = "Export Roblox Mesh Package"
    bl_description = "Export actual chunk geometry, optional three-tier LOD and simplified collision meshes for Studio placement"
    bl_options = {"REGISTER"}
    directory: StringProperty(name="Mesh Package Directory", subtype="DIR_PATH")

    def invoke(self, context, event):
        s = context.scene.rblx_terrain
        base = bpy.path.abspath(s.package_directory or "//RBLX_Terrain_Package")
        self.directory = os.path.join(base, "MeshChunks")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        s = context.scene.rblx_terrain
        source = bpy.data.objects.get(s.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate the terrain mesh before exporting Roblox mesh chunks")
            return {"CANCELLED"}
        collection = bpy.data.collections.get(source.name + "_RobloxChunks")
        if collection is None:
            self.report({"ERROR"}, "Create Roblox Mesh Chunks before exporting the mesh package")
            return {"CANCELLED"}
        chunks = sorted(
            [obj for obj in collection.objects if obj.type == "MESH"],
            key=lambda obj: int(obj.get("rblxterrain_chunk_index", -1))
        )
        if not chunks:
            self.report({"ERROR"}, "The Roblox chunk collection contains no mesh objects")
            return {"CANCELLED"}
        if len(chunks) > MAX_MESH_CHUNKS:
            self.report({"ERROR"}, "Mesh package exceeds the %d-chunk import limit" % MAX_MESH_CHUNKS)
            return {"CANCELLED"}

        try:
            import json
            import os
            import math
            from .rblxterrain.materials import nearest_palette_material_name

            palette = _palette_for_settings(s)
            palette_rgb = {entry["name"]: tuple(int(channel) for channel in entry["rgb"])
                           for entry in palette["materials"]}
            fallback_entry = next(
                (entry for entry in palette["materials"] if entry["name"] == "Grass"),
                next((entry for entry in palette["materials"] if entry["name"] not in ("Air", "Water")), None)
            )
            if fallback_entry is None:
                raise ValueError("The palette does not contain a solid surface color")
            fallback_rgb = tuple(int(channel) for channel in fallback_entry["rgb"])
            safe_prefix = "".join(
                character if character.isascii() and (character.isalnum() or character in "_-") else "_"
                for character in source.name
            ).strip("_") or "Terrain"
            os.makedirs(self.directory, exist_ok=True)

            package_chunks = []
            total_mesh_payload_bytes = 0
            total_texture_payload_bytes = 0
            manual_cave_segments, manual_cave_chambers = _collect_manual_cave_descriptors(context.scene)
            authored_image_pixels = {
                "albedo": _read_blender_image_pixels(
                    s.mesh_albedo_image, "Authored albedo image",
                    color_space="LINEAR", channel_mode="RGBA",
                ),
                "normal": _read_blender_image_pixels(
                    s.mesh_normal_image, "Authored normal image",
                    color_space="DATA", channel_mode="RGB",
                ),
                "roughness": _read_blender_image_pixels(
                    s.mesh_roughness_image, "Authored roughness image",
                    color_space="DATA", channel_mode="GRAY",
                ),
                "metalness": _read_blender_image_pixels(
                    s.mesh_metalness_image, "Authored metalness image",
                    color_space="DATA", channel_mode="GRAY",
                ),
            }
            for layer_index in range(2, 9):
                image = getattr(s, "mesh_albedo_layer%d_image" % layer_index)
                mask = getattr(s, "mesh_albedo_layer%d_mask" % layer_index)
                authored_image_pixels["albedo_layer%d" % layer_index] = _read_blender_image_pixels(
                    image, "Albedo overlay %d image" % layer_index,
                    color_space="LINEAR", channel_mode="RGBA",
                )
                authored_image_pixels["albedo_layer%d_mask" % layer_index] = _read_blender_image_pixels(
                    mask, "Albedo overlay %d mask" % layer_index,
                    color_space="DATA", channel_mode="GRAY",
                )
            for map_name in ("normal", "roughness", "metalness"):
                channel_mode = "RGB" if map_name == "normal" else "GRAY"
                for overlay_index in range(1, 4):
                    suffix = "" if overlay_index == 1 else str(overlay_index)
                    overlay = getattr(s, "mesh_%s_overlay%s_image" % (map_name, suffix))
                    mask = getattr(s, "mesh_%s_overlay%s_mask" % (map_name, suffix))
                    key = map_name + "_overlay" + suffix
                    authored_image_pixels[key] = _read_blender_image_pixels(
                        overlay, "Authored %s overlay %d" % (map_name, overlay_index),
                        color_space="DATA", channel_mode=channel_mode,
                    )
                    authored_image_pixels[key + "_mask"] = _read_blender_image_pixels(
                        mask, "Authored %s overlay %d mask" % (map_name, overlay_index),
                        color_space="DATA", channel_mode="GRAY",
                    )
            udim_layout = _shared_udim_layout(authored_image_pixels.values())
            if udim_layout is not None:
                mismatched_images = [
                    name for name, image_source in authored_image_pixels.items()
                    if image_source is not None
                    and not (isinstance(image_source, dict) and image_source.get("udim") is True)
                ]
                if mismatched_images:
                    raise ValueError(
                        "When any authored map uses UDIM, every assigned albedo, mask and PBR image must use the same UDIM tiles. "
                        "These assigned images are not tiled: %s"
                        % ", ".join(sorted(mismatched_images))
                    )
            expected_index = 0
            for chunk in chunks:
                index = int(chunk.get("rblxterrain_chunk_index", -1))
                if index != expected_index:
                    raise ValueError("Chunk indices must be contiguous and start at zero; recreate the chunk collection")
                expected_index += 1

                nx = int(chunk.get("rblxterrain_chunk_samples_x", 0))
                nz = int(chunk.get("rblxterrain_chunk_samples_z", 0))
                width = float(chunk.get("rblxterrain_chunk_width_studs", 0.0))
                depth = float(chunk.get("rblxterrain_chunk_depth_studs", 0.0))
                if nx < 2 or nz < 2 or len(chunk.data.vertices) != nx * nz:
                    raise ValueError("%s is not a regular-grid Roblox terrain chunk" % chunk.name)
                if len(chunk.data.polygons) != (nx - 1) * (nz - 1):
                    raise ValueError("%s has been topologically edited; recreate chunks before exporting" % chunk.name)
                if any(len(poly.vertices) != 4 for poly in chunk.data.polygons):
                    raise ValueError("%s must contain only regular grid quads" % chunk.name)
                if width <= 0 or depth <= 0 or width > MAX_MESH_SIDE_STUDS + 1e-4 or depth > MAX_MESH_SIDE_STUDS + 1e-4:
                    raise ValueError("%s exceeds the %.0f-stud mesh chunk side limit" % (chunk.name, MAX_MESH_SIDE_STUDS))
                if any(abs(float(chunk.scale[axis]) - 1.0) > 1e-5 for axis in range(3)) or any(
                    abs(float(value)) > 1e-5 for value in chunk.rotation_euler
                ):
                    raise ValueError("%s has unapplied scale or rotation" % chunk.name)

                expected_faces = set()
                for z in range(nz - 1):
                    for x in range(nx - 1):
                        a = z * nx + x
                        expected_faces.add(tuple(sorted((a, a + 1, a + nx + 1, a + nx))))
                actual_faces = {tuple(sorted(poly.vertices)) for poly in chunk.data.polygons}
                if actual_faces != expected_faces:
                    raise ValueError("%s no longer has its original regular grid connectivity" % chunk.name)

                world_positions = []
                for vertex in chunk.data.vertices:
                    world = chunk.matrix_world @ vertex.co
                    world_positions.append((float(world.x), float(world.z), float(world.y)))
                if not all(math.isfinite(value) for position in world_positions for value in position):
                    raise ValueError("%s contains non-finite world-space vertices" % chunk.name)
                minima = tuple(min(position[axis] for position in world_positions) for axis in range(3))
                maxima = tuple(max(position[axis] for position in world_positions) for axis in range(3))
                origin = tuple((minima[axis] + maxima[axis]) * 0.5 for axis in range(3))
                local_positions = [
                    tuple(position[axis] - origin[axis] for axis in range(3))
                    for position in world_positions
                ]

                paint = chunk.data.color_attributes.get("RBLX_MaterialPaint")
                if paint is not None and (paint.domain != "POINT" or paint.data_type != "FLOAT_COLOR" or len(paint.data) != len(world_positions)):
                    raise ValueError("%s has an invalid RBLX_MaterialPaint attribute" % chunk.name)
                pbr_paint = chunk.data.color_attributes.get("RBLX_PBRPaint")
                if pbr_paint is not None and (
                    pbr_paint.domain != "POINT" or pbr_paint.data_type != "FLOAT_COLOR"
                    or len(pbr_paint.data) != len(world_positions)
                ):
                    raise ValueError("%s has an invalid RBLX_PBRPaint attribute" % chunk.name)
                pbr_paint_values = (
                    [tuple(float(channel) for channel in pbr_paint.data[i].color[:3])
                     for i in range(len(world_positions))]
                    if pbr_paint is not None else None
                )
                colors = []
                material_names = []
                for vertex_index in range(len(world_positions)):
                    if paint is None:
                        material_name = fallback_entry["name"]
                    else:
                        color = paint.data[vertex_index].color
                        material_name = nearest_palette_material_name(color, palette)
                    material_names.append(material_name)
                    if paint is None:
                        colors.append(palette_rgb[material_name])
                    else:
                        colors.append(tuple(
                            max(0, min(255, int(round(linear_channel_to_srgb(channel) * 255.0))))
                            for channel in paint.data[vertex_index].color[:3]
                        ))

                chunk_record = {
                    "id": index,
                    "name": chunk.name,
                    "origin": list(origin),
                    "bounds": list(minima + maxima),
                    "samples_x": nx,
                    "samples_z": nz,
                    "lods": {},
                }
                # All maps are encoded into one bounded atlas. When any source is
                # UDIM, all maps share the same packed tile layout and UV remap.
                texture_filename = "%s_Chunk_%04d_Texture.rgba" % (safe_prefix, index)
                texture_path = os.path.join(self.directory, texture_filename)
                if udim_layout is not None:
                    cell_size = min(
                        udim_layout["cell_size"],
                        max(1, 256 // max(udim_layout["columns"], udim_layout["rows"])),
                    )
                    target_texture_width = udim_layout["columns"] * cell_size
                    target_texture_height = udim_layout["rows"] * cell_size
                else:
                    cell_size = None
                    target_texture_width = min(nx, 256)
                    target_texture_height = min(nz, 256)

                authored_albedo = authored_image_pixels["albedo"]
                if authored_albedo is not None:
                    texture_payload = _encode_blender_image_source(
                        authored_albedo,
                        (target_texture_width, target_texture_height),
                        "LINEAR", "RGBA",
                    )
                    texture_width, texture_height = target_texture_width, target_texture_height
                else:
                    generated_payload, generated_width, generated_height = encode_texture_rgba(
                        colors, nx, nz
                    )
                    if udim_layout is None:
                        texture_payload = resize_rgba8_image(
                            generated_payload, generated_width, generated_height,
                            (target_texture_width, target_texture_height),
                        )
                    else:
                        cell_payload = resize_rgba8_image(
                            generated_payload, generated_width, generated_height,
                            (cell_size, cell_size),
                        )
                        texture_payload, _, _ = pack_udim_tiles_rgba8(
                            {tile: cell_payload for tile in udim_layout["tiles"]},
                            udim_layout["columns"], udim_layout["rows"], cell_size,
                        )
                    texture_width, texture_height = target_texture_width, target_texture_height

                for layer_index in range(2, 9):
                    layer_image = authored_image_pixels["albedo_layer%d" % layer_index]
                    mask_image = authored_image_pixels["albedo_layer%d_mask" % layer_index]
                    opacity = float(getattr(s, "mesh_albedo_layer%d_opacity" % layer_index))
                    layer_label = "Albedo overlay %d" % layer_index
                    if mask_image is not None and layer_image is None:
                        raise ValueError("%s has a mask but no overlay image" % layer_label)
                    if layer_image is None:
                        continue
                    overlay_payload = _encode_blender_image_source(
                        layer_image, (texture_width, texture_height),
                        "LINEAR", "RGBA",
                    )
                    mask_payload = (
                        _encode_blender_image_source(
                            mask_image, (texture_width, texture_height),
                            "DATA", "GRAY",
                        )
                        if mask_image is not None else None
                    )
                    texture_payload = blend_albedo_rgba8_layers(
                        texture_payload, overlay_payload,
                        texture_width, texture_height,
                        mask_rgba=mask_payload, opacity=opacity,
                    )
                with open(texture_path, "wb") as texture_stream:
                    texture_stream.write(texture_payload)
                texture_stats = {
                    "bytes": len(texture_payload),
                    "width": texture_width,
                    "height": texture_height,
                }
                total_texture_payload_bytes += int(texture_stats["bytes"])
                validate_mesh_package_budgets(
                    total_mesh_payload_bytes, total_texture_payload_bytes
                )
                chunk_record["texture"] = {
                    "file": texture_filename,
                    "width": texture_stats["width"],
                    "height": texture_stats["height"],
                    "bytes": texture_stats["bytes"],
                    "format": "RGBA8",
                    "origin": "top-left",
                }
                pbr_primary_names = list(material_names)
                pbr_secondary_names = list(material_names)
                pbr_blend_weights = [0.0] * len(material_names)
                primary_ids = chunk.data.attributes.get("RBLX_SurfacePrimaryMaterialId")
                secondary_ids = chunk.data.attributes.get("RBLX_SurfaceSecondaryMaterialId")
                surface_blend = chunk.data.attributes.get("RBLX_SurfaceBlend")
                automatic_paint = chunk.data.attributes.get("RBLX_AutomaticMaterialPaint")
                if (
                    primary_ids is not None and secondary_ids is not None
                    and surface_blend is not None and automatic_paint is not None
                    and primary_ids.domain == "POINT" and secondary_ids.domain == "POINT"
                    and surface_blend.domain == "POINT" and automatic_paint.domain == "POINT"
                    and len(primary_ids.data) == len(material_names)
                    and len(secondary_ids.data) == len(material_names)
                    and len(surface_blend.data) == len(material_names)
                    and len(automatic_paint.data) == len(material_names)
                    and paint is not None
                ):
                    for vertex_index in range(len(material_names)):
                        current_color = paint.data[vertex_index].color
                        auto_color = automatic_paint.data[vertex_index].color
                        if max(abs(float(current_color[channel]) - float(auto_color[channel])) for channel in range(4)) <= 1e-4:
                            primary_id = int(round(primary_ids.data[vertex_index].value))
                            secondary_id = int(round(secondary_ids.data[vertex_index].value))
                            if (
                                0 <= primary_id < len(palette["materials"])
                                and 0 <= secondary_id < len(palette["materials"])
                            ):
                                pbr_primary_names[vertex_index] = palette["materials"][primary_id]["name"]
                                pbr_secondary_names[vertex_index] = palette["materials"][secondary_id]["name"]
                                pbr_blend_weights[vertex_index] = max(
                                    0.0, min(0.5, float(surface_blend.data[vertex_index].value))
                                )
                pbr_maps = bake_pbr_texture_maps(
                    pbr_primary_names, nx, nz, world_positions,
                    material_overrides={
                        entry["name"]: entry.get("pbr", {})
                        for entry in palette["materials"]
                    },
                    secondary_material_names=pbr_secondary_names,
                    blend_weights=pbr_blend_weights,
                    pbr_paint_colors=pbr_paint_values,
                )
                pbr_modes = {
                    "normal": ("RGB", "NORMAL"),
                    "roughness": ("GRAY", "GRAY"),
                    "metalness": ("GRAY", "GRAY"),
                }
                pbr_records = {}
                for map_name, (map_payload, map_width, map_height) in pbr_maps.items():
                    channel_mode, blend_mode = pbr_modes[map_name]
                    authored_image = authored_image_pixels[map_name]
                    if authored_image is not None:
                        composed_map = _encode_blender_image_source(
                            authored_image, (texture_width, texture_height),
                            "DATA", channel_mode,
                        )
                    elif udim_layout is None:
                        composed_map = resize_rgba8_image(
                            map_payload, map_width, map_height,
                            (texture_width, texture_height),
                        )
                    else:
                        cell_map = resize_rgba8_image(
                            map_payload, map_width, map_height,
                            (cell_size, cell_size),
                        )
                        composed_map, _, _ = pack_udim_tiles_rgba8(
                            {tile: cell_map for tile in udim_layout["tiles"]},
                            udim_layout["columns"], udim_layout["rows"], cell_size,
                        )

                    for overlay_index in range(1, 4):
                        suffix = "" if overlay_index == 1 else str(overlay_index)
                        overlay_key = map_name + "_overlay" + suffix
                        overlay_image = authored_image_pixels[overlay_key]
                        overlay_mask = authored_image_pixels[overlay_key + "_mask"]
                        overlay_opacity = float(
                            getattr(s, "mesh_%s_overlay%s_opacity" % (map_name, suffix))
                        )
                        if overlay_mask is not None and overlay_image is None:
                            raise ValueError(
                                "Authored %s overlay %d mask is set but no overlay image is assigned"
                                % (map_name, overlay_index)
                            )
                        if overlay_image is not None:
                            overlay_payload = _encode_blender_image_source(
                                overlay_image, (texture_width, texture_height),
                                "DATA", channel_mode,
                            )
                            mask_payload = (
                                _encode_blender_image_source(
                                    overlay_mask, (texture_width, texture_height),
                                    "DATA", "GRAY",
                                )
                                if overlay_mask is not None else None
                            )
                            composed_map = blend_pbr_rgba8_layers(
                                composed_map, overlay_payload,
                                texture_width, texture_height,
                                mode=blend_mode, mask_rgba=mask_payload,
                                opacity=overlay_opacity,
                            )

                    map_filename = "%s_Chunk_%04d_%s.rgba" % (
                        safe_prefix, index, map_name.title()
                    )
                    map_path = os.path.join(self.directory, map_filename)
                    with open(map_path, "wb") as map_stream:
                        map_stream.write(composed_map)
                    map_size = len(composed_map)
                    total_texture_payload_bytes += map_size
                    validate_mesh_package_budgets(
                        total_mesh_payload_bytes, total_texture_payload_bytes
                    )
                    pbr_records[map_name] = {
                        "file": map_filename,
                        "width": texture_width,
                        "height": texture_height,
                        "bytes": map_size,
                        "format": "RGBA8",
                        "origin": "top-left",
                    }
                chunk_record["pbr"] = {
                    "normal_encoding": "Roblox tangent-space RGB; neutral=(127,127,255)",
                    "maps": pbr_records,
                }
                render_vertex_colors = [(255, 255, 255)] * len(colors)
                lod_specs = ((0, 1, "High"), (1, 2, "Medium"), (2, 4, "Low"))
                selected_tiers = lod_specs if s.mesh_lod_enabled else lod_specs[:1]
                for tier, stride, label in selected_tiers:
                    lod = grid_lod_indices(nx, nz, stride)
                    (
                        selected_positions, selected_colors, selected_uvs,
                        selected_triangles,
                    ) = _mesh_lod_vertices_with_custom_uv(
                        chunk.data, lod, local_positions, render_vertex_colors,
                        nx, nz,
                        uv_transform=(
                            (
                                lambda uv, face_center, face_uvs: map_udim_uv_to_atlas(
                                    uv, udim_layout,
                                    face_center=face_center, face_uvs=face_uvs,
                                )
                            )
                            if udim_layout is not None else None
                        ),
                    )
                    if len(selected_triangles) > MAX_MESH_TRIANGLES:
                        raise ValueError("%s LOD%d exceeds the %d-triangle limit" % (
                            chunk.name, tier, MAX_MESH_TRIANGLES
                        ))
                    filename = "%s_Chunk_%04d_LOD%d.meshbin" % (safe_prefix, index, tier)
                    stats = write_mesh_binary(
                        os.path.join(self.directory, filename),
                        selected_positions, selected_triangles, selected_colors, uvs=selected_uvs
                    )
                    total_mesh_payload_bytes += int(stats["bytes"])
                    validate_mesh_package_budgets(
                        total_mesh_payload_bytes, total_texture_payload_bytes
                    )
                    chunk_record["lods"][str(tier)] = {
                        "file": filename,
                        "label": label,
                        "stride": stride,
                        "vertex_count": stats["vertex_count"],
                        "triangle_count": stats["triangle_count"],
                        "bytes": stats["bytes"],
                    }

                if s.mesh_collision_enabled:
                    top_grid, collision_width, collision_depth, collision_center_x, collision_center_z = (
                        rasterize_displaced_heightfield(world_positions, nx, nz)
                    )
                    collision_origin = (collision_center_x, origin[1], collision_center_z)
                    normalized_grid = [
                        [(value - float(s.sea_level_y)) / max(1e-6, float(s.height)) for value in row]
                        for row in top_grid
                    ]
                    sample_x = collision_width / (nx - 1)
                    sample_z = collision_depth / (nz - 1)
                    collision_voxel_size = min(
                        128.0,
                        max(float(s.mesh_collision_voxel_size), sample_x, sample_z),
                    )
                    slope_grid = []
                    for z in range(nz):
                        row = []
                        for x in range(nx):
                            left = top_grid[z][max(0, x - 1)]
                            right = top_grid[z][min(nx - 1, x + 1)]
                            down = top_grid[max(0, z - 1)][x]
                            up = top_grid[min(nz - 1, z + 1)][x]
                            gx = (right - left) / (sample_x * (2 if 0 < x < nx - 1 else 1))
                            gz = (up - down) / (sample_z * (2 if 0 < z < nz - 1 else 1))
                            row.append(min(1.0, math.atan(math.sqrt(gx * gx + gz * gz)) / (math.pi * 0.5)))
                        slope_grid.append(row)
                    geology = build_geology_features(
                        normalized_grid, slope_grid, collision_width, collision_depth,
                        collision_origin[0], collision_origin[2],
                        float(s.height), sea_level_y=float(s.sea_level_y), seed=int(s.seed),
                        cave_count=int(s.cave_count), cave_radius_studs=float(s.cave_radius_studs),
                        overhang_density=float(s.overhang_density), overhang_length_studs=float(s.overhang_length_studs), pixel_centers=False,
                    )
                    cave_segments = list(geology.get("cave_segments", []))
                    manual_segments, manual_chambers = clip_manual_cave_features(
                        manual_cave_segments, manual_cave_chambers,
                        collision_origin[0] - collision_width * 0.5,
                        collision_origin[0] + collision_width * 0.5,
                        collision_origin[2] - collision_depth * 0.5,
                        collision_origin[2] + collision_depth * 0.5,
                    )
                    cave_segments.extend(manual_segments)
                    cave_chambers = list(geology.get("cave_chambers", [])) + manual_chambers
                    if len(manual_segments) > 512 or len(manual_chambers) > 128:
                        raise ValueError(
                            "%s has too many authored cave features for one mesh chunk; "
                            "limit each chunk to 512 segments and 128 chambers." % chunk.name
                        )
                    # Open one vertical entrance from the surface to the first node of each
                    # network. The same signed-volume extraction carves the entrance and tunnels.
                    first_nodes = {}
                    for segment in cave_segments:
                        network = segment.get("network")
                        if network not in first_nodes:
                            first_nodes[network] = segment["start"]
                    minimum_x = collision_origin[0] - collision_width * 0.5
                    minimum_z = collision_origin[2] - collision_depth * 0.5
                    for network, start in first_nodes.items():
                        gx = max(0.0, min(nx - 1.0, (float(start[0]) - minimum_x) / sample_x))
                        gz = max(0.0, min(nz - 1.0, (float(start[2]) - minimum_z) / sample_z))
                        x0, z0 = int(math.floor(gx)), int(math.floor(gz))
                        x1, z1 = min(nx - 1, x0 + 1), min(nz - 1, z0 + 1)
                        tx, tz = gx - x0, gz - z0
                        top = top_grid[z0][x0] * (1.0 - tx) + top_grid[z0][x1] * tx
                        bottom = top_grid[z1][x0] * (1.0 - tx) + top_grid[z1][x1] * tx
                        surface_y = top * (1.0 - tz) + bottom * tz
                        if surface_y > float(start[1]) + 2.0:
                            cave_segments.append({
                                "start": [float(start[0]), surface_y + collision_voxel_size * 0.5, float(start[2])],
                                "end": list(start),
                                "radius": max(4.0, float(s.cave_radius_studs)),
                                "network": network,
                            })
                    volume_pieces = build_collision_volume(
                        top_grid, collision_width, collision_depth, collision_origin,
                        bottom_depth_studs=float(s.mesh_collision_bottom_depth),
                        voxel_size_studs=collision_voxel_size,
                        cave_segments=cave_segments,
                        cave_chambers=cave_chambers,
                        overhangs=geology.get("overhangs", []),
                    )
                    collision_records = []
                    for piece_index, piece in enumerate(volume_pieces):
                        filename = "%s_Chunk_%04d_Collision_%03d.meshbin" % (safe_prefix, index, piece_index)
                        stats = write_mesh_binary(
                            os.path.join(self.directory, filename),
                            piece["vertices"], piece["triangles"], piece["colors"]
                        )
                        total_mesh_payload_bytes += int(stats["bytes"])
                        validate_mesh_package_budgets(
                            total_mesh_payload_bytes, total_texture_payload_bytes
                        )
                        collision_records.append({
                            "file": filename,
                            "piece_index": piece_index,
                            "vertex_count": stats["vertex_count"],
                            "triangle_count": stats["triangle_count"],
                            "bytes": stats["bytes"],
                        })

                    # Additional closed artist-authored collision volumes can be
                    # tagged with the Boolean custom property
                    # rblxterrain_collision_source. They remain independent from
                    # the heightfield SDF and support freeform underground geometry.
                    chunk_min_x = collision_origin[0] - collision_width * 0.5
                    chunk_max_x = collision_origin[0] + collision_width * 0.5
                    chunk_min_z = collision_origin[2] - collision_depth * 0.5
                    chunk_max_z = collision_origin[2] + collision_depth * 0.5
                    authored_objects = sorted(
                        (
                            obj for obj in context.scene.objects
                            if obj.type == "MESH"
                            and bool(obj.get("rblxterrain_collision_source", False))
                        ),
                        key=lambda obj: obj.name,
                    )
                    for collision_object in authored_objects:
                        collision_mesh = collision_object.data
                        if not collision_mesh.polygons:
                            raise ValueError(
                                "Authored collision source %s has no faces"
                                % collision_object.name
                            )
                        collision_mesh.calc_loop_triangles()
                        authored_world = []
                        for vertex in collision_mesh.vertices:
                            world = collision_object.matrix_world @ vertex.co
                            authored_world.append((
                                float(world.x), float(world.z), float(world.y)
                            ))
                        authored_min_x = min(point[0] for point in authored_world)
                        authored_max_x = max(point[0] for point in authored_world)
                        authored_min_z = min(point[1] for point in authored_world)
                        authored_max_z = max(point[1] for point in authored_world)
                        if (
                            authored_max_x < chunk_min_x - 1e-4
                            or authored_min_x > chunk_max_x + 1e-4
                            or authored_max_z < chunk_min_z - 1e-4
                            or authored_min_z > chunk_max_z + 1e-4
                        ):
                            continue
                        wholly_inside = (
                            authored_min_x >= chunk_min_x - 1e-4
                            and authored_max_x <= chunk_max_x + 1e-4
                            and authored_min_z >= chunk_min_z - 1e-4
                            and authored_max_z <= chunk_max_z + 1e-4
                        )
                        if not wholly_inside:
                            raise ValueError(
                                "Authored collision source %s crosses a terrain chunk boundary. "
                                "Split it into separate closed watertight objects, one per chunk."
                                % collision_object.name
                            )
                        local_authored = [
                            (
                                point[0] - collision_origin[0],
                                point[1] - collision_origin[2],
                                point[2] - collision_origin[1],
                            )
                            for point in authored_world
                        ]
                        authored_triangles = [
                            (
                                int(triangle.vertices[0]),
                                int(triangle.vertices[2]),
                                int(triangle.vertices[1]),
                            )
                            for triangle in collision_mesh.loop_triangles
                        ]
                        validate_closed_triangle_mesh(
                            local_authored, authored_triangles
                        )
                        if len(local_authored) > 30000 or len(authored_triangles) > 19998:
                            raise ValueError(
                                "Authored collision source %s exceeds the per-MeshPart "
                                "limits (30000 vertices / 19998 triangles). Reduce or split "
                                "the closed mesh without opening its boundary."
                                % collision_object.name
                            )
                        piece_index = len(collision_records)
                        if piece_index >= 128:
                            raise ValueError(
                                "Chunk %d exceeds the 128 collision-piece limit after adding authored geometry"
                                % index
                            )
                        filename = (
                            "%s_Chunk_%04d_Collision_%03d_Authored.meshbin"
                            % (safe_prefix, index, piece_index)
                        )
                        stats = write_mesh_binary(
                            os.path.join(self.directory, filename),
                            local_authored,
                            authored_triangles,
                            [fallback_rgb] * len(local_authored),
                        )
                        total_mesh_payload_bytes += int(stats["bytes"])
                        validate_mesh_package_budgets(
                            total_mesh_payload_bytes, total_texture_payload_bytes
                        )
                        collision_records.append({
                            "file": filename,
                            "piece_index": piece_index,
                            "vertex_count": stats["vertex_count"],
                            "triangle_count": stats["triangle_count"],
                            "bytes": stats["bytes"],
                            "source_object": collision_object.name,
                            "representation": "authored_closed_mesh",
                        })
                    chunk_record["collision"] = {
                        "width_studs": collision_width,
                        "depth_studs": collision_depth,
                        "origin": list(collision_origin),
                        "stride": int(s.mesh_collision_stride),
                        "voxel_size_studs": collision_voxel_size,
                        "bottom_depth_studs": float(s.mesh_collision_bottom_depth),
                        "caves_enabled": bool(s.cave_count > 0 or manual_segments or manual_chambers),
                        "representation": "watertight signed-distance terrain volume with carved cave capsules/chambers and unioned cliff shelves",
                        "piece_count": len(collision_records),
                        "pieces": collision_records,
                    }
                package_chunks.append(chunk_record)

            package = {
                "format": "RBLX Terrain Studio Mesh Chunk Package",
                "format_version": 3,
                "source_name": source.name,
                "coordinate_system": "Roblox XYZ studs; Blender X/Z/Y mapped to Roblox X/Y/Z",
                "binary_format": {
                    "magic": "RBLXMESH",
                    "version": 2,
                    "header_bytes": 20,
                    "render_vertex_record_bytes": 23,
                    "collision_vertex_record_bytes": 15,
                    "triangle_record_bytes": 12,
                    "render_uv_encoding": "two little-endian float32 values per vertex, normalized 0..1",
                    "texture_encoding": "RGBA8 top-down; aligned color, normal, roughness and metalness maps, maximum 256 pixels per side",
                    "position_encoding": "little-endian float32 local XYZ",
                    "color_encoding": "sRGB uint8 RGB per vertex",
                    "triangle_encoding": "little-endian uint32 zero-based indices; front faces point toward positive Roblox Y",
                },
                "limits": {
                    "maximum_triangles_per_mesh": MAX_MESH_TRIANGLES,
                    "maximum_horizontal_side_studs": MAX_MESH_SIDE_STUDS,
                    "maximum_chunks": MAX_MESH_CHUNKS,
                    "maximum_collision_pieces_per_chunk": 128,
                    "maximum_package_bytes": MAX_MESH_PACKAGE_BYTES,
                    "maximum_texture_bytes": MAX_MESH_PACKAGE_TEXTURE_BYTES,
                },
                "lod": {
                    "enabled": bool(s.mesh_lod_enabled),
                    "distance_tiers": [
                        {"id": 0, "name": "High", "stride": 1},
                        {"id": 1, "name": "Medium", "stride": 2},
                        {"id": 2, "name": "Low", "stride": 4},
                    ] if s.mesh_lod_enabled else [{"id": 0, "name": "High", "stride": 1}],
                    "selection": "Client-side camera-distance switching with per-chunk bounding-sphere distance and hysteresis.",
                    "distance_switching": {
                        "medium_distance_studs": float(s.mesh_lod_medium_distance),
                        "low_distance_studs": float(s.mesh_lod_low_distance),
                        "hysteresis_studs": float(s.mesh_lod_hysteresis),
                        "update_interval_seconds": 0.20,
                    },
                },
                "collision": {
                    "enabled": bool(s.mesh_collision_enabled),
                    "stride": int(s.mesh_collision_stride),
                    "fidelity": s.mesh_collision_fidelity,
                    "precision": float(s.mesh_collision_precision),
                    "representation": "watertight signed-distance terrain volume with carved cave capsules/chambers and unioned cliff shelves" if s.mesh_collision_enabled else "disabled",
                    "requested_voxel_size_studs": int(s.mesh_collision_voxel_size),
                    "adaptive_source_spacing": True,
                    "bottom_depth_studs": float(s.mesh_collision_bottom_depth),
                },
                "render": {
                    "fidelity": s.mesh_render_fidelity,
                    "cast_shadows": bool(s.mesh_cast_shadows),
                    "streaming_model_lod": "Legacy version-1 imports only; version-2 uses custom client camera-distance LOD",
                },
                "material_pipeline": {
                    "model": "palette-driven procedural PBR",
                    "maps": ["color", "normal", "roughness", "metalness"],
                    "normal_space": "Roblox tangent-space, U=+world X and V=-world Z",
                    "custom_palette_overrides": ["roughness", "metalness", "normal_strength"],
                },
                "chunk_count": len(package_chunks),
                "chunks": package_chunks,
            }
            manifest_payload = json.dumps(package, indent=2, allow_nan=False)
            validate_mesh_package_budgets(
                total_mesh_payload_bytes,
                total_texture_payload_bytes,
                len(manifest_payload.encode("utf-8")) + 1,
            )
            with open(os.path.join(self.directory, "MeshPackage.json"), "w", encoding="utf-8") as stream:
                stream.write(manifest_payload)
                stream.write("\n")
            self.report({"INFO"}, "Exported %d mesh chunks with %s LOD and %s collision to %s" % (
                len(package_chunks),
                "three-tier" if s.mesh_lod_enabled else "single-tier",
                "volumetric" if s.mesh_collision_enabled else "disabled",
                self.directory
            ))
            return {"FINISHED"}
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            self.report({"ERROR"}, "Roblox mesh export failed: %s" % exc)
            return {"CANCELLED"}




class RBLX_OT_paint_biome_transition(bpy.types.Operator):
    bl_idname = "rblx_terrain.paint_biome_transition"
    bl_label = "Paint Biome Transition"
    bl_description = "Paint a soft-edged biome override centered at the 3D cursor"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        source = bpy.data.objects.get(settings.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before painting biome transitions")
            return {"CANCELLED"}
        collection = bpy.data.collections.get(source.name + "_RobloxChunks")
        objects = [
            obj for obj in (collection.objects if collection else [source])
            if obj.type == "MESH"
        ]
        target_id = BIOME_IDS[settings.paint_biome]
        cursor = context.scene.cursor.location
        radius, strength = float(settings.biome_paint_radius_studs), float(settings.biome_paint_strength)
        changed = 0
        for obj in objects:
            mesh = obj.data
            combined_id_attr = mesh.attributes.get("RBLX_BiomeOverride")
            if combined_id_attr is None:
                combined_id_attr = mesh.attributes.new("RBLX_BiomeOverride", type="INT", domain="POINT")
            combined_strength_attr = mesh.attributes.get("RBLX_BiomeOverrideStrength")
            if combined_strength_attr is None:
                combined_strength_attr = mesh.attributes.new("RBLX_BiomeOverrideStrength", type="FLOAT", domain="POINT")
            manual_id_attr = mesh.attributes.get("RBLX_ManualBiomeOverride")
            manual_strength_attr = mesh.attributes.get("RBLX_ManualBiomeOverrideStrength")
            if manual_id_attr is None:
                manual_id_attr = mesh.attributes.new("RBLX_ManualBiomeOverride", type="INT", domain="POINT")
                for index in range(min(len(manual_id_attr.data), len(combined_id_attr.data))):
                    manual_id_attr.data[index].value = combined_id_attr.data[index].value
            if manual_strength_attr is None:
                manual_strength_attr = mesh.attributes.new("RBLX_ManualBiomeOverrideStrength", type="FLOAT", domain="POINT")
                for index in range(min(len(manual_strength_attr.data), len(combined_strength_attr.data))):
                    manual_strength_attr.data[index].value = combined_strength_attr.data[index].value
            if (manual_id_attr.domain != "POINT" or manual_id_attr.data_type != "INT" or
                    manual_strength_attr.domain != "POINT" or manual_strength_attr.data_type != "FLOAT" or
                    combined_id_attr.domain != "POINT" or combined_id_attr.data_type != "INT" or
                    combined_strength_attr.domain != "POINT" or combined_strength_attr.data_type != "FLOAT" or
                    len(manual_id_attr.data) != len(mesh.vertices) or
                    len(manual_strength_attr.data) != len(mesh.vertices) or
                    len(combined_id_attr.data) != len(mesh.vertices) or
                    len(combined_strength_attr.data) != len(mesh.vertices)):
                self.report({"ERROR"}, "%s has incompatible biome override attributes" % obj.name)
                return {"CANCELLED"}
            for index, vertex in enumerate(mesh.vertices):
                world = obj.matrix_world @ vertex.co
                distance = math.hypot(float(world.x) - float(cursor.x), float(world.y) - float(cursor.y))
                if distance > radius:
                    continue
                t = max(0.0, 1.0 - distance / radius)
                stroke = min(1.0, strength * t * t * (3.0 - 2.0 * t))
                if stroke <= 0.0:
                    continue
                old = max(0.0, min(1.0, float(manual_strength_attr.data[index].value)))
                if stroke >= old:
                    manual_id_attr.data[index].value = target_id
                new_strength = old + (1.0 - old) * stroke
                manual_strength_attr.data[index].value = new_strength
                # Any positive artist-painted sample takes precedence over a
                # generated region mask, regardless of its regional blend weight.
                if new_strength > 0.0:
                    combined_id_attr.data[index].value = int(manual_id_attr.data[index].value)
                    combined_strength_attr.data[index].value = new_strength
                changed += 1
        if changed == 0:
            self.report({"WARNING"}, "Move the 3D cursor over the terrain and retry")
            return {"CANCELLED"}
        self.report({"INFO"}, "Painted %d samples with a deterministic noisy transition edge." % changed)
        return {"FINISHED"}


class RBLX_OT_preflight(bpy.types.Operator):
    bl_idname = "rblx_terrain.preflight"
    bl_label = "Validate Roblox Export"
    bl_description = "Check selected meshes against Roblox triangle, size, transform and material limits"
    bl_options = {"REGISTER"}
    def execute(self, context):
        objects = [obj for obj in context.selected_objects if obj.type == "MESH"]
        if not objects and context.active_object and context.active_object.type == "MESH":
            objects = [context.active_object]
        if not objects:
            self.report({"ERROR"}, "Select at least one mesh to validate")
            return {"CANCELLED"}
        errors, warnings = [], []
        try:
            palette = _palette_for_settings(context.scene.rblx_terrain)
            material_compatibility = validate_roblox_material_compatibility(palette)
            errors.extend(material_compatibility["errors"])
            warnings.extend(material_compatibility["warnings"])
            known_names = {entry["name"] for entry in palette["materials"]}
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, "Invalid Roblox material palette: %s" % exc)
            return {"CANCELLED"}
        for obj in objects:
            metrics = preflight_mesh_metrics(
                obj.name, obj.dimensions, triangle_count(obj.data),
                len(obj.data.materials), obj.scale, obj.matrix_basis.to_quaternion().to_euler()
            )
            errors.extend("%s: %s" % (obj.name, item) for item in metrics["errors"])
            warnings.extend("%s: %s" % (obj.name, item) for item in metrics["warnings"])
            unknown_slots = [material.name for material in obj.data.materials if material.name not in known_names]
            if unknown_slots:
                errors.append("%s: unknown Roblox material palette names: %s" % (obj.name, ", ".join(unknown_slots)))
            if context.scene.rblx_terrain.mesh_collision_enabled:
                samples_x = int(obj.get("rblxterrain_chunk_samples_x", 0))
                samples_z = int(obj.get("rblxterrain_chunk_samples_z", 0))
                if samples_x >= 2 and samples_z >= 2:
                    width_studs = float(obj.get("rblxterrain_chunk_width_studs", obj.dimensions.x))
                    depth_studs = float(obj.get("rblxterrain_chunk_depth_studs", obj.dimensions.y))
                    sample_x = width_studs / float(samples_x - 1)
                    sample_z = depth_studs / float(samples_z - 1)
                    voxel_size = min(
                        128.0,
                        max(float(context.scene.rblx_terrain.mesh_collision_voxel_size), sample_x, sample_z),
                    )
                    bottom_depth = float(context.scene.rblx_terrain.mesh_collision_bottom_depth)
                    vertical_span = max(1.0, float(obj.dimensions.z)) + bottom_depth
                    grid_x = max(3, int(math.ceil(width_studs / voxel_size)) + 3)
                    grid_z = max(3, int(math.ceil(depth_studs / voxel_size)) + 3)
                    grid_y = max(3, int(math.ceil(vertical_span / voxel_size)) + 3)
                    volume_points = grid_x * grid_z * grid_y
                    if volume_points > MAX_VOLUME_GRID_POINTS:
                        errors.append(
                            "%s: estimated collision field has %d points; the per-chunk limit is %d. Increase collision voxel size or reduce bottom depth."
                            % (obj.name, volume_points, MAX_VOLUME_GRID_POINTS)
                        )
                    elif volume_points > MAX_VOLUME_GRID_POINTS * 0.8:
                        warnings.append(
                            "%s: estimated collision field uses %d/%d permitted points; consider a coarser collision voxel size."
                            % (obj.name, volume_points, MAX_VOLUME_GRID_POINTS)
                        )
                else:
                    warnings.append(
                        "%s: no regular chunk sample metadata; collision volume is validated during mesh-package export."
                        % obj.name
                    )
            if not obj.data.materials:
                warnings.append("%s: no Blender material slots; RBLX_MaterialPaint is used for colormap export" % obj.name)
            if abs(float(obj.dimensions.x) / 4.0 - round(float(obj.dimensions.x) / 4.0)) > 1e-4 or abs(float(obj.dimensions.y) / 4.0 - round(float(obj.dimensions.y) / 4.0)) > 1e-4:
                warnings.append("%s: horizontal dimensions are not multiples of the 4-stud Terrain voxel size" % obj.name)
            paint_attr = obj.data.attributes.get("RBLX_MaterialPaint")
            if paint_attr is not None and (paint_attr.domain != "POINT" or paint_attr.data_type != "FLOAT_COLOR"):
                errors.append("%s: RBLX_MaterialPaint has an unsupported attribute type" % obj.name)
            elif paint_attr is not None:
                palette_colors = [
                    palette_color_linear(entry)
                    for entry in palette["materials"]
                    if entry["name"] != "Air"
                ]
                step = max(1, len(paint_attr.data) // 50000)
                distant_colors = 0
                sampled = 0
                for index in range(0, len(paint_attr.data), step):
                    color = paint_attr.data[index].color
                    nearest = min(
                        sum((float(color[channel]) - candidate[channel]) ** 2 for channel in range(3))
                        for candidate in palette_colors
                    )
                    sampled += 1
                    if nearest > 0.12 * 0.12:
                        distant_colors += 1
                if distant_colors:
                    warnings.append(
                        "%s: %d/%d sampled paint vertices are not close to a palette color; export will quantize them to the nearest key"
                        % (obj.name, distant_colors, sampled)
                    )
        if errors:
            self.report({"ERROR"}, "Roblox preflight failed: %d error(s), %d warning(s)" % (len(errors), len(warnings)))
            print("RBLX Terrain Studio preflight errors:", *errors, sep="\\n- ")
            return {"CANCELLED"}
        if warnings:
            self.report({"WARNING"}, "Preflight passed with %d warning(s); see console" % len(warnings))
            print("RBLX Terrain Studio preflight warnings:", *warnings, sep="\\n- ")
        else:
            self.report({"INFO"}, "Roblox mesh preflight passed for %d mesh(es)" % len(objects))
        return {"FINISHED"}

from .preview_ops import CLASSES as PREVIEW_CLASSES
from .shaping_ops import CLASSES as SHAPING_CLASSES

CLASSES = (RBLX_PG_ExportTile, RBLXTerrainSettings, RBLX_OT_import_reference_dem, RBLX_OT_generate_scree_fans, RBLX_OT_generate, RBLX_OT_randomize_seed, RBLX_OT_estimate_generation, RBLX_OT_export_heightmap, RBLX_OT_preview_roblox_export, RBLX_OT_set_export_tile_selection, RBLX_OT_validate_export_package, RBLX_OT_export_roblox_package, RBLX_OT_export_mesh_package, RBLX_OT_set_paint_brush, RBLX_OT_set_pbr_paint_brush, RBLX_OT_set_albedo_paint_brush, RBLX_OT_chunk_mesh, RBLX_OT_preflight, RBLX_OT_add_manual_cave_graph, RBLX_OT_add_manual_cave_chamber, RBLX_OT_paint_biome_transition) + PREVIEW_CLASSES + SHAPING_CLASSES
