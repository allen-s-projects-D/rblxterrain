# SPDX-License-Identifier: MIT
"""Editable Blender guides for large procedural landform features."""
import json
import math
import uuid

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
)

from .rblxterrain.landforms import AREA_KINDS, build_landform_delta


_KIND_ITEMS = (
    ("RIDGE", "Ridge", "A continuous mountain ridge with optional branching spurs"),
    ("MASSIF", "Mountain Massif", "A connected mountain group with several peaks and saddles"),
    ("VALLEY", "Valley", "A broad U-shaped or river valley along a guide"),
    ("PLATEAU", "Plateau", "An elevated, feathered upland with a configurable edge"),
    ("CLIFF", "Cliff / Escarpment", "A steep one-sided terrain drop along a guide"),
    ("GLACIER", "Glacier", "An ice-field accumulation zone, glacial trough, cirque and moraine shaping"),
    ("VOLCANO", "Volcano", "A volcanic cone with crater rim and radial lava channels"),
    ("BARRIER", "Barrier / Wall", "A raised mountain or wall barrier with optional passes"),
)


class RBLX_PG_LandformGuide(bpy.types.PropertyGroup):
    is_guide: BoolProperty(default=False)
    kind: EnumProperty(name="Landform Type", items=_KIND_ITEMS, default="RIDGE")
    width_studs: FloatProperty(name="Feature Width", default=320.0, min=8.0, max=8192.0, unit="LENGTH")
    height_studs: FloatProperty(name="Feature Height", default=96.0, min=-2048.0, max=4096.0, unit="LENGTH")
    depth_studs: FloatProperty(name="Cut / Depression Depth", default=48.0, min=0.0, max=2048.0, unit="LENGTH")
    valley_bank_lift_studs: FloatProperty(name="Valley Bank Lift", default=12.0, min=0.0, max=512.0, unit="LENGTH")
    shoulder_studs: FloatProperty(name="Shoulder Width", default=96.0, min=0.0, max=4096.0, unit="LENGTH")
    transition_studs: FloatProperty(name="Edge Transition", default=48.0, min=0.0, max=2048.0, unit="LENGTH")
    peak_count: IntProperty(name="Peak Count", default=5, min=1, max=24)
    branch_spurs: IntProperty(name="Branching Spurs", default=4, min=0, max=32)
    branch_length_studs: FloatProperty(name="Spur Length", default=120.0, min=8.0, max=4096.0, unit="LENGTH")
    cliff_side: EnumProperty(
        name="Lower Side",
        items=(("LEFT", "Left", "Lower the left side of the guide"), ("RIGHT", "Right", "Lower the right side of the guide")),
        default="RIGHT",
    )
    cliff_face_width_studs: FloatProperty(name="Cliff Face Width", default=8.0, min=0.5, max=256.0, unit="LENGTH")
    crater_radius: FloatProperty(name="Crater Radius (ratio)", default=0.24, min=0.05, max=0.65)
    crater_depth_studs: FloatProperty(name="Crater Depth", default=42.0, min=0.0, max=1024.0, unit="LENGTH")
    moraine_height_studs: FloatProperty(name="Moraine Height", default=18.0, min=0.0, max=512.0, unit="LENGTH")
    ice_field_height_studs: FloatProperty(name="Ice-field Height", default=72.0, min=0.0, max=1024.0, unit="LENGTH")
    barrier_gap_spacing_studs: FloatProperty(name="Pass Spacing (0 = continuous)", default=0.0, min=0.0, max=8192.0, unit="LENGTH")
    barrier_gap_width_studs: FloatProperty(name="Pass Width", default=24.0, min=0.0, max=1024.0, unit="LENGTH")
    lava_channels: IntProperty(name="Lava Channels", default=5, min=0, max=16)
    lava_field_relief_studs: FloatProperty(name="Lava Field Relief", default=12.0, min=0.0, max=256.0, unit="LENGTH")
    seed_offset: IntProperty(name="Seed Offset", default=0, min=-2147483647, max=2147483647)


def _guide_collection(scene):
    collection = bpy.data.collections.get("RBLX Landform Guides")
    if collection is None:
        collection = bpy.data.collections.new("RBLX Landform Guides")
        scene.collection.children.link(collection)
    return collection


def _initial_guide_points(kind, length, width):
    if kind in AREA_KINDS:
        # An irregular closed outline gives area generators a useful footprint
        # immediately, while every vertex remains directly editable in Blender.
        points = []
        count = 16
        for index in range(count):
            angle = 2.0 * 3.141592653589793 * index / count
            radius = 0.82 + 0.12 * ((index * 7) % 5) / 4.0
            points.append((
                math_cos(angle) * width * 0.5 * radius,
                math_sin(angle) * width * 0.42 * radius,
                0.0,
            ))
        return points, True
    half = length * 0.5
    return [
        (-half, 0.0, 0.0),
        (-half * 0.52, width * 0.08, 0.0),
        (0.0, -width * 0.04, 0.0),
        (half * 0.48, width * 0.06, 0.0),
        (half, 0.0, 0.0),
    ], False


class RBLX_OT_add_landform_guide(bpy.types.Operator):
    bl_idname = "rblx_terrain.add_landform_guide"
    bl_label = "Add Landform Guide"
    bl_description = "Create an editable guide for a large terrain landform"
    bl_options = {"REGISTER", "UNDO"}

    kind: EnumProperty(name="Landform Type", items=_KIND_ITEMS, default="RIDGE")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        self.layout.prop(self, "kind")

    def execute(self, context):
        cursor = context.scene.cursor.location
        length = 768.0
        width = 320.0
        points, closed = _initial_guide_points(self.kind, length, width)
        curve = bpy.data.curves.new("RBLX %s Guide" % self.kind.title(), "CURVE")
        curve.dimensions = "3D"
        curve.resolution_u = 16
        curve.bevel_depth = 1.25
        curve.bevel_resolution = 2
        curve.use_fill_caps = True
        spline = curve.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for point, coordinate in zip(spline.points, points):
            point.co = (coordinate[0], coordinate[1], coordinate[2], 1.0)
        spline.use_cyclic_u = closed
        obj = bpy.data.objects.new("RBLX %s Guide" % self.kind.title(), curve)
        _guide_collection(context.scene).objects.link(obj)
        obj.location = (cursor.x, cursor.y, cursor.z)
        obj.show_in_front = True
        obj.hide_render = True
        obj["rblxterrain_landform_guide"] = True
        obj["rblxterrain_landform_guide_id"] = uuid.uuid4().hex[:12]
        props = obj.rblx_landform
        props.is_guide = True
        props.kind = self.kind
        context.view_layer.objects.active = obj
        for selected in context.selected_objects:
            selected.select_set(False)
        obj.select_set(True)
        self.report({"INFO"}, "Created editable %s guide. Adjust its curve and dimensions, then select the terrain tiles and update it." % self.kind.title())
        return {"FINISHED"}


def _guide_parameters(props):
    return {
        "width_studs": props.width_studs,
        "height_studs": props.height_studs,
        "depth_studs": props.depth_studs,
        "valley_bank_lift_studs": props.valley_bank_lift_studs,
        "shoulder_studs": props.shoulder_studs,
        "transition_studs": props.transition_studs,
        "peak_count": props.peak_count,
        "branch_spurs": props.branch_spurs,
        "branch_length_studs": props.branch_length_studs,
        "cliff_side": props.cliff_side,
        "cliff_face_width_studs": props.cliff_face_width_studs,
        "crater_radius": props.crater_radius,
        "crater_depth_studs": props.crater_depth_studs,
        "moraine_height_studs": props.moraine_height_studs,
        "ice_field_height_studs": props.ice_field_height_studs,
        "barrier_gap_spacing_studs": props.barrier_gap_spacing_studs,
        "barrier_gap_width_studs": props.barrier_gap_width_studs,
        "lava_channels": props.lava_channels,
        "lava_field_relief_studs": props.lava_field_relief_studs,
        "seed_offset": props.seed_offset,
    }


def _landform_attribute_name(guide):
    identifier = str(guide.get("rblxterrain_landform_guide_id", ""))
    if len(identifier) != 12 or any(char not in "0123456789abcdef" for char in identifier.lower()):
        raise ValueError("The selected guide has no valid landform identity; create a new guide")
    return "RBLX_LF_" + identifier


def _read_delta_mosaic(mosaic, attribute_name):
    rows = mosaic["samples_z"]
    columns = mosaic["samples_x"]
    values = [[0.0] * columns for _ in range(rows)]
    counts = [[0] * columns for _ in range(rows)]
    for mapping in mosaic["tiles"]:
        obj = mapping["source"]
        attribute = obj.data.attributes.get(attribute_name)
        nx, nz = mapping["samples_x"], mapping["samples_z"]
        if attribute is None:
            continue
        if attribute.domain != "POINT" or attribute.data_type != "FLOAT" or len(attribute.data) != nx * nz:
            raise ValueError("%s has a malformed landform edit layer; remove or regenerate the guide" % obj.name)
        tile_values = [0.0] * (nx * nz)
        attribute.data.foreach_get("value", tile_values)
        for z in range(nz):
            target_z = mapping["z_start"] + z
            for x in range(nx):
                target_x = mapping["x_start"] + x
                values[target_z][target_x] += tile_values[z * nx + x]
                counts[target_z][target_x] += 1
    for z in range(rows):
        for x in range(columns):
            if counts[z][x]:
                values[z][x] /= counts[z][x]
    return values


def _write_delta_to_tiles(mosaic, attribute_name, delta):
    for mapping in mosaic["tiles"]:
        obj = mapping["source"]
        nx, nz = mapping["samples_x"], mapping["samples_z"]
        attribute = obj.data.attributes.get(attribute_name)
        if attribute is None:
            attribute = obj.data.attributes.new(attribute_name, "FLOAT", "POINT")
        elif attribute.domain != "POINT" or attribute.data_type != "FLOAT" or len(attribute.data) != nx * nz:
            raise ValueError("%s has a conflicting attribute named %s" % (obj.name, attribute_name))
        x_start, z_start = mapping["x_start"], mapping["z_start"]
        values = [
            float(delta[z_start + z][x_start + x])
            for z in range(nz) for x in range(nx)
        ]
        attribute.data.foreach_set("value", values)


def _remove_delta_from_tiles(mosaic, attribute_name):
    for mapping in mosaic["tiles"]:
        attribute = mapping["source"].data.attributes.get(attribute_name)
        if attribute is not None:
            mapping["source"].data.attributes.remove(attribute)


def _apply_guide(context, guide, remove=False):
    from .advanced_shaping_ops import (
        _collect_selected_tiles,
        _curve_polyline_world,
        _write_mosaic,
    )

    if guide is None or guide.type != "CURVE" or not guide.get("rblxterrain_landform_guide", False):
        raise ValueError("Select an RBLX landform guide curve as the active object")
    props = guide.rblx_landform
    if not props.is_guide:
        raise ValueError("The selected curve is not a registered landform guide")
    attribute_name = _landform_attribute_name(guide)
    _, mosaic = _collect_selected_tiles(context)
    previous_tiles = set()
    try:
        previous_tiles = set(json.loads(str(guide.get("rblxterrain_landform_tiles", "[]"))))
    except (TypeError, ValueError):
        raise ValueError("The guide contains an invalid applied-tile record")
    selected_tiles = {mapping["name"] for mapping in mosaic["tiles"]}
    missing_tiles = previous_tiles - selected_tiles
    if missing_tiles:
        raise ValueError(
            "Select every terrain tile previously affected by this guide, including: %s"
            % ", ".join(sorted(missing_tiles))
        )

    old_delta = _read_delta_mosaic(mosaic, attribute_name)
    new_delta = [[0.0] * mosaic["samples_x"] for _ in range(mosaic["samples_z"])]
    if not remove:
        if len(guide.data.splines) != 1:
            raise ValueError("A landform guide must contain exactly one editable spline")
        # Keep the path topology consistent when changing a guide from a line
        # generator to an area generator (or back again).
        guide.data.splines[0].use_cyclic_u = props.kind in AREA_KINDS
        points = _curve_polyline_world(guide)
        # Plateau targets are absolute elevations. Evaluate them against the
        # terrain with this guide's previous contribution removed so updates
        # do not progressively flatten the surrounding transition.
        feature_base = [
            [mosaic["grid"][z][x] - old_delta[z][x]
             for x in range(mosaic["samples_x"])]
            for z in range(mosaic["samples_z"])
        ]
        new_delta = build_landform_delta(
            feature_base, mosaic["min_x"], mosaic["min_y"],
            mosaic["spacing_x"], mosaic["spacing_y"],
            points, props.kind, _guide_parameters(props),
            seed=int(mosaic["seed"]),
        )

    changed = 0
    for z in range(mosaic["samples_z"]):
        for x in range(mosaic["samples_x"]):
            difference = new_delta[z][x] - old_delta[z][x]
            if abs(difference) > 1.0e-9:
                mosaic["grid"][z][x] += difference
                changed += 1

    operation = "REMOVE_LANDFORM_" + props.kind if remove else "LANDFORM_" + props.kind
    _write_mosaic(mosaic, operation)
    if remove:
        _remove_delta_from_tiles(mosaic, attribute_name)
        guide["rblxterrain_landform_tiles"] = "[]"
        guide["rblxterrain_landform_applied"] = False
    else:
        _write_delta_to_tiles(mosaic, attribute_name, new_delta)
        guide["rblxterrain_landform_tiles"] = json.dumps(sorted(selected_tiles))
        guide["rblxterrain_landform_applied"] = True
        guide["rblxterrain_landform_last_changed_samples"] = changed
        guide["rblxterrain_landform_last_tile_count"] = len(selected_tiles)
    return changed, len(selected_tiles)


class RBLX_OT_update_landform_from_guide(bpy.types.Operator):
    bl_idname = "rblx_terrain.update_landform_from_guide"
    bl_label = "Update Terrain from Guide"
    bl_description = "Rebuild the selected landform using its current guide shape and settings"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            changed, tile_count = _apply_guide(context, context.active_object)
            self.report({"INFO"}, "Updated landform on %d samples across %d terrain tile(s)" % (changed, tile_count))
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RBLX_OT_remove_landform_guide(bpy.types.Operator):
    bl_idname = "rblx_terrain.remove_landform_guide"
    bl_label = "Remove Landform"
    bl_description = "Remove the guide and reverse only its stored terrain contribution"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        guide = context.active_object
        return bool(guide and guide.type == "CURVE" and guide.get("rblxterrain_landform_guide", False))

    def execute(self, context):
        guide = context.active_object
        try:
            _apply_guide(context, guide, remove=True)
            name = guide.name
            bpy.data.objects.remove(guide, do_unlink=True)
            self.report({"INFO"}, "Removed %s and reversed its terrain layer" % name)
            return {"FINISHED"}
        except (ValueError, RuntimeError, TypeError, AttributeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


CLASSES = (
    RBLX_PG_LandformGuide,
    RBLX_OT_add_landform_guide,
    RBLX_OT_update_landform_from_guide,
    RBLX_OT_remove_landform_guide,
)
