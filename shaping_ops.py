# SPDX-License-Identifier: MIT
"""Road/river curve guides and connected terrain-shaping registration."""
import bpy
from mathutils import Vector

from .operators import _palette_for_settings
from .rblxterrain.materials import palette_color_linear


def _curve_material(curve, name, palette):
    entry = next((item for item in palette["materials"] if item["name"] == name), None)
    if entry is None:
        entry = next((item for item in palette["materials"] if item["name"] == "Ground"),palette["materials"][0])
    rgb = palette_color_linear(entry)
    material = bpy.data.materials.get("RBLX_Guide_"+entry["name"]) or bpy.data.materials.new("RBLX_Guide_"+entry["name"])
    material.diffuse_color = (rgb[0],rgb[1],rgb[2],1.0)
    material.use_nodes = True
    shader = material.node_tree.nodes.get("Principled BSDF")
    if shader:
        shader.inputs["Base Color"].default_value = (rgb[0],rgb[1],rgb[2],1.0)
        shader.inputs["Roughness"].default_value = 0.9
    curve.data.materials.clear()
    curve.data.materials.append(material)


class RBLX_OT_style_terrain_curve(bpy.types.Operator):
    bl_idname = "rblx_terrain.style_curve"
    bl_label = "Style Road / River Curve"
    bl_description = "Apply width and palette material to a selected hand-drawn Blender curve"
    bl_options = {"REGISTER","UNDO"}

    def execute(self, context):
        settings=context.scene.rblx_terrain
        curve=context.active_object
        if curve is None or curve.type!="CURVE":
            self.report({"ERROR"},"Select a hand-drawn Curve object")
            return {"CANCELLED"}
        palette=_palette_for_settings(settings)
        is_river=settings.curve_kind=="RIVER"
        material_name="Water" if is_river else ("Pavement" if any(x["name"]=="Pavement" for x in palette["materials"]) else "Ground")
        curve.data.dimensions="3D"
        curve.data.resolution_u=16
        curve.data.bevel_resolution=3
        curve.data.bevel_depth=max(0.5,float(settings.curve_width_studs)*0.5)
        curve.data.use_fill_caps=True
        _curve_material(curve,material_name,palette)
        curve["rblxterrain_curve_kind"]="RIVER" if is_river else "ROAD"
        curve["rblxterrain_curve_width_studs"]=float(settings.curve_width_studs)
        curve["rblxterrain_river_depth_studs"]=float(settings.river_depth_studs)
        self.report({"INFO"},"Styled %s curve; conform it to terrain next" % ("river" if is_river else "road"))
        return {"FINISHED"}


class RBLX_OT_conform_curve_to_terrain(bpy.types.Operator):
    bl_idname = "rblx_terrain.conform_curve"
    bl_label = "Conform Curve to Terrain"
    bl_description = "Snap hand-drawn road or river control points to the generated heightfield"
    bl_options = {"REGISTER","UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        curve = context.active_object
        if curve is None or curve.type != "CURVE":
            self.report({"ERROR"}, "Select a Blender Curve object")
            return {"CANCELLED"}
        if len(curve.data.splines) != 1:
            self.report({"ERROR"}, "Conform one road or river spline at a time")
            return {"CANCELLED"}

        from .advanced_shaping_ops import _collect_selected_tiles
        from .rblxterrain.shaping import sample_height
        try:
            _, mosaic = _collect_selected_tiles(context)
            curve.data.dimensions = "3D"
            curve_inverse = curve.matrix_world.inverted()
            kind = curve.get("rblxterrain_curve_kind", settings.curve_kind)
            offset = (
                -float(settings.river_depth_studs)
                if kind == "RIVER"
                else float(settings.curve_surface_offset_studs)
            )
            moved = 0
            for spline in curve.data.splines:
                if spline.type == "BEZIER":
                    for point in spline.bezier_points:
                        original_local = point.co.copy()
                        world = curve.matrix_world @ original_local
                        height = sample_height(
                            mosaic["grid"], mosaic["min_x"], mosaic["min_y"],
                            mosaic["spacing_x"], mosaic["spacing_y"],
                            world.x, world.y,
                        )
                        target_world = Vector((world.x, world.y, height + offset))
                        target_local = curve_inverse @ target_world
                        delta = target_local - original_local
                        point.co = target_local
                        point.handle_left = point.handle_left + delta
                        point.handle_right = point.handle_right + delta
                        moved += 1
                elif spline.type == "POLY":
                    for point in spline.points:
                        world = curve.matrix_world @ Vector(
                            (point.co.x, point.co.y, point.co.z, 1.0)
                        )
                        height = sample_height(
                            mosaic["grid"], mosaic["min_x"], mosaic["min_y"],
                            mosaic["spacing_x"], mosaic["spacing_y"],
                            world.x, world.y,
                        )
                        target_world = Vector((world.x, world.y, height + offset))
                        target_local = curve_inverse @ target_world
                        point.co.x = target_local.x
                        point.co.y = target_local.y
                        point.co.z = target_local.z
                        moved += 1
                else:
                    raise ValueError("Terrain conformation supports Bézier and Poly splines")
        except (ValueError, RuntimeError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        curve.data.update_tag()
        curve["rblxterrain_conformed_to"] = ",".join(
            mapping["name"] for mapping in mosaic["tiles"]
        )
        curve["rblxterrain_conformed_tile_count"] = len(mosaic["tiles"])
        curve["rblxterrain_curve_kind"] = kind
        curve["rblxterrain_surface_offset"] = offset
        self.report({"INFO"}, "Conformed %d curve control points across %d terrain tile(s)" % (
            moved, len(mosaic["tiles"])
        ))
        return {"FINISHED"}


from .advanced_shaping_ops import CLASSES as ADVANCED_SHAPING_CLASSES

CLASSES = (
    RBLX_OT_style_terrain_curve,
    RBLX_OT_conform_curve_to_terrain,
) + ADVANCED_SHAPING_CLASSES
