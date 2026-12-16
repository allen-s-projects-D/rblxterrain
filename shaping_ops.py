# SPDX-License-Identifier: MIT
"""Road/river curve guides and non-destructive building pads."""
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


def _update_surface_attributes(mesh, nx, nz, width, depth):
    heights = [vertex.co.z for vertex in mesh.vertices]
    elevation = mesh.attributes.get("RBLX_Elevation")
    if elevation is not None and elevation.domain == "POINT" and elevation.data_type == "FLOAT":
        elevation.data.foreach_set("value", heights)
    slope = mesh.attributes.get("RBLX_Slope")
    if slope is None or slope.domain != "POINT" or slope.data_type != "FLOAT":
        return
    try:
        import numpy as np
        grid = np.asarray(heights,dtype=np.float32).reshape((nz,nx))
        dz, dx = np.gradient(grid, depth/max(1,nz-1), width/max(1,nx-1))
        values = np.arctan(np.sqrt(dx*dx+dz*dz))/(math.pi*0.5)
        slope.data.foreach_set("value", np.ascontiguousarray(values.reshape(-1)))
    except ImportError:
        values = []
        dx_step, dy_step = width/max(1,nx-1), depth/max(1,nz-1)
        for z in range(nz):
            for x in range(nx):
                left=heights[z*nx+max(0,x-1)]
                right=heights[z*nx+min(nx-1,x+1)]
                down=heights[max(0,z-1)*nx+x]
                up=heights[min(nz-1,z+1)*nx+x]
                gx=(right-left)/(dx_step*(2 if 0<x<nx-1 else 1))
                gy=(up-down)/(dy_step*(2 if 0<z<nz-1 else 1))
                values.append(math.atan(math.sqrt(gx*gx+gy*gy))/(math.pi*0.5))
        slope.data.foreach_set("value",values)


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


class RBLX_OT_flatten_building_pad(bpy.types.Operator):
    bl_idname = "rblx_terrain.flatten_building_pad"
    bl_label = "Flatten Building Pad"
    bl_description = "Flatten a rectangular building site around the 3D cursor with a smooth transition"
    bl_options = {"REGISTER","UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        source = bpy.data.objects.get(settings.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"},"Generate terrain before flattening a building pad")
            return {"CANCELLED"}
        if bpy.data.collections.get(source.name+"_RobloxChunks"):
            self.report({"ERROR"},"Regenerate the source terrain before flattening; chunk meshes must be combined")
            return {"CANCELLED"}
        nx = int(source.get("rblxterrain_resolution",0))
        nz = int(source.get("rblxterrain_resolution_z",nx))
        width = float(source.get("rblxterrain_width_studs",0))
        depth = float(source.get("rblxterrain_depth_studs",0))
        if nx < 2 or nz < 2 or len(source.data.vertices) != nx*nz:
            self.report({"ERROR"},"Terrain is not a supported regular grid")
            return {"CANCELLED"}
        center = source.matrix_world.inverted() @ context.scene.cursor.location
        try:
            target = _sample_height(source,nx,nz,width,depth,center.x,center.y)
        except ValueError as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}
        half_w=max(2.0,float(settings.pad_width_studs))*0.5
        half_d=max(2.0,float(settings.pad_depth_studs))*0.5
        falloff=max(0.0,float(settings.pad_falloff_studs))
        x_step,y_step=width/max(1,nx-1),depth/max(1,nz-1)
        min_x=max(0,int(math.floor((center.x-half_w-falloff+width*0.5)/x_step)))
        max_x=min(nx-1,int(math.ceil((center.x+half_w+falloff+width*0.5)/x_step)))
        min_z=max(0,int(math.floor((center.y-half_d-falloff+depth*0.5)/y_step)))
        max_z=min(nz-1,int(math.ceil((center.y+half_d+falloff+depth*0.5)/y_step)))
        changed=0
        for z in range(min_z,max_z+1):
            py=-depth*0.5+z*y_step
            for x in range(min_x,max_x+1):
                px=-width*0.5+x*x_step
                dx=max(0.0,abs(px-center.x)-half_w)
                dy=max(0.0,abs(py-center.y)-half_d)
                outside=math.sqrt(dx*dx+dy*dy)
                if outside <= 0.0:
                    influence=1.0
                elif falloff > 0.0 and outside < falloff:
                    t=outside/falloff
                    influence=1.0-t*t*(3.0-2.0*t)
                else:
                    continue
                vertex=source.data.vertices[z*nx+x]
                vertex.co.z=vertex.co.z*(1.0-influence)+target*influence
                changed+=1
        source.data.update()
        _update_surface_attributes(source.data,nx,nz,width,depth)
        source["rblxterrain_building_pad_count"]=int(source.get("rblxterrain_building_pad_count",0))+1
        source["rblxterrain_last_pad_center_x"]=center.x
        source["rblxterrain_last_pad_center_y"]=center.y
        source["rblxterrain_last_pad_elevation"]=target
        self.report({"INFO"},"Flattened %d vertices; this edit will survive regeneration" % changed)
        return {"FINISHED"}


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
