# SPDX-License-Identifier: MIT
"""Road/river curve guides and connected terrain-shaping registration."""
import bpy
import math
from mathutils import Vector

from .operators import _palette_for_settings
from .rblxterrain.materials import palette_color_linear


def _sample_height(source, nx, nz, width, depth, x, y):
    gx = (float(x) / width + 0.5) * (nx - 1)
    gy = (float(y) / depth + 0.5) * (nz - 1)
    if gx < 0 or gy < 0 or gx > nx-1 or gy > nz-1:
        raise ValueError("Curve point or pad center lies outside terrain")
    x0, y0 = int(math.floor(gx)), int(math.floor(gy))
    x1, y1 = min(nx-1,x0+1), min(nz-1,y0+1)
    tx, ty = gx-x0, gy-y0
    verts = source.data.vertices
    h00 = verts[y0*nx+x0].co.z
    h10 = verts[y0*nx+x1].co.z
    h01 = verts[y1*nx+x0].co.z
    h11 = verts[y1*nx+x1].co.z
    return (h00*(1-tx)+h10*tx)*(1-ty)+(h01*(1-tx)+h11*tx)*ty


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
        settings=context.scene.rblx_terrain
        curve=context.active_object
        source=bpy.data.objects.get(settings.output_name)
        if curve is None or curve.type!="CURVE":
            self.report({"ERROR"},"Select a Blender Curve object")
            return {"CANCELLED"}
        if source is None or source.type!="MESH":
            self.report({"ERROR"},"Generate terrain before conforming a curve")
            return {"CANCELLED"}
        nx=int(source.get("rblxterrain_resolution",0))
        nz=int(source.get("rblxterrain_resolution_z",nx))
        width=float(source.get("rblxterrain_width_studs",0))
        depth=float(source.get("rblxterrain_depth_studs",0))
        if nx<2 or nz<2 or len(source.data.vertices)!=nx*nz:
            self.report({"ERROR"},"Terrain is not a supported regular heightfield")
            return {"CANCELLED"}
        curve.data.dimensions="3D"
        source_inverse=source.matrix_world.inverted()
        curve_inverse=curve.matrix_world.inverted()
        kind=curve.get("rblxterrain_curve_kind",settings.curve_kind)
        offset=(-float(settings.river_depth_studs) if kind == "RIVER" else float(settings.curve_surface_offset_studs))
        moved=0
        try:
            for spline in curve.data.splines:
                if spline.type=="BEZIER":
                    for point in spline.bezier_points:
                        world=curve.matrix_world @ point.co
                        terrain_local=source_inverse @ world
                        height=_sample_height(source,nx,nz,width,depth,terrain_local.x,terrain_local.y)
                        target_world=source.matrix_world @ Vector((terrain_local.x,terrain_local.y,height+offset))
                        target_local=curve_inverse @ target_world
                        delta=target_local.z-point.co.z
                        point.co.z=target_local.z
                        point.handle_left.z+=delta
                        point.handle_right.z+=delta
                        moved+=1
                else:
                    for point in spline.points:
                        world=curve.matrix_world @ Vector((point.co.x,point.co.y,point.co.z,1.0))
                        terrain_local=source_inverse @ world
                        height=_sample_height(source,nx,nz,width,depth,terrain_local.x,terrain_local.y)
                        target_world=source.matrix_world @ Vector((terrain_local.x,terrain_local.y,height+offset))
                        target_local=curve_inverse @ target_world
                        point.co.z=target_local.z
                        moved+=1
        except ValueError as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}
        curve.data.update_tag()
        curve["rblxterrain_conformed_to"]=source.name
        curve["rblxterrain_curve_kind"]=kind
        curve["rblxterrain_surface_offset"]=offset
        self.report({"INFO"},"Conformed %d curve control points to terrain" % moved)
        return {"FINISHED"}


from .advanced_shaping_ops import CLASSES as ADVANCED_SHAPING_CLASSES

CLASSES = (
    RBLX_OT_style_terrain_curve,
    RBLX_OT_conform_curve_to_terrain,
) + ADVANCED_SHAPING_CLASSES
