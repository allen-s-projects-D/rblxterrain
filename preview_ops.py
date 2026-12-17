# SPDX-License-Identifier: MIT
"""Roblox voxel preview and scale-analysis tools for Blender."""
import math
from dataclasses import replace

import bpy
from mathutils import Vector

from .blender_compat import create_point_color_attribute
from .rblxterrain.engine import generate_heightfield
from .rblxterrain.materials import classify_material_name, palette_color_linear
from .rblxterrain import roblox_package as _roblox_package
from .operators import _config, _palette_for_settings


compute_slope_field = _roblox_package.compute_slope_field


def _apply_export_erosion(grid, cfg):
    """Apply the shared export erosion delta used by current and transitional installs.

    Older 0.13.0 installations may contain the refactored delta builders but
    not the compatibility wrapper. Resolve the API at runtime so importing
    this module never fails solely because that wrapper is absent.
    """
    apply_erosion = getattr(_roblox_package, "_apply_export_erosion", None)
    if callable(apply_erosion):
        return apply_erosion(grid, cfg)

    build_delta = getattr(_roblox_package, "_build_export_erosion_delta", None)
    apply_delta = getattr(_roblox_package, "_apply_world_delta", None)
    if not callable(build_delta) or not callable(apply_delta):
        raise RuntimeError(
            "This RBLX Terrain Studio install is too old for the preview erosion API. "
            "Rebuild and install version 0.13.1 or newer."
        )

    delta = build_delta(cfg)
    if delta is None:
        return grid
    return apply_delta(
        grid, delta, cfg,
        cfg.origin_x - float(cfg.width) * 0.5,
        cfg.origin_y - float(cfg.depth) * 0.5,
        -1.0,
    )


def _vertex_color_material(name, layer_name):
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    shader = tree.nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Roughness"].default_value = 0.88
    color = tree.nodes.new("ShaderNodeVertexColor")
    color.layer_name = layer_name
    tree.links.new(color.outputs["Color"], shader.inputs["Base Color"])
    tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return material


def _append_quad(vertices, faces, colors, points, rgba):
    base = len(vertices)
    vertices.extend(points)
    faces.append((base, base + 1, base + 2, base + 3))
    colors.extend([rgba, rgba, rgba, rgba])


def _clear_collection(scene, name):
    collection = bpy.data.collections.get(name)
    if collection is not None:
        for obj in list(collection.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(collection)
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    return collection


def _create_box(vertices, faces, center, size):
    cx, cy, cz = center
    sx, sy, sz = (float(value) * 0.5 for value in size)
    base = len(vertices)
    vertices.extend([
        (cx-sx, cy-sy, cz-sz), (cx+sx, cy-sy, cz-sz),
        (cx+sx, cy+sy, cz-sz), (cx-sx, cy+sy, cz-sz),
        (cx-sx, cy-sy, cz+sz), (cx+sx, cy-sy, cz+sz),
        (cx+sx, cy+sy, cz+sz), (cx-sx, cy+sy, cz+sz)
    ])
    faces.extend([
        (base+0,base+3,base+2,base+1), (base+4,base+5,base+6,base+7),
        (base+0,base+1,base+5,base+4), (base+1,base+2,base+6,base+5),
        (base+2,base+3,base+7,base+6), (base+3,base+0,base+4,base+7)
    ])


class RBLX_OT_create_voxel_preview(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_voxel_preview"
    bl_label = "Create 4-Stud Terrain Preview"
    bl_description = "Create an exact 4-stud stepped surface preview for a manageable region"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        width = int(round(settings.width))
        depth = int(round(settings.depth))
        if width < 8 or depth < 8 or width % 4 or depth % 4:
            self.report({"ERROR"}, "Preview width and depth must be multiples of 4 studs and at least 8")
            return {"CANCELLED"}
        samples_x, samples_z = width // 4, depth // 4
        if samples_x * samples_z > 16384:
            self.report({"ERROR"}, "Preview limit is 16,384 surface cells. Reduce the region dimensions and move its origin.")
            return {"CANCELLED"}

        cfg = replace(
            _config(settings),
            width=float(width),
            depth=float(depth),
            resolution=(samples_x, samples_z),
            sample_spacing=4.0
        )
        try:
            grid = _apply_export_erosion(generate_heightfield(cfg), cfg)
            slopes = compute_slope_field(grid, settings.height, 4.0)
            palette = _palette_for_settings(settings)
        except (ValueError, OSError, MemoryError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

        palette_colors = {
            item["name"]: palette_color_linear(item)
            for item in palette["materials"]
        }
        fallback = palette_colors.get("Grass") or palette_colors.get("Ground") or next(iter(palette_colors.values()))
        rock = palette_colors.get("Rock", fallback)
        water = palette_colors.get("Water", fallback)
        cells = [[0.0] * samples_x for _ in range(samples_z)]
        floor_y = math.floor((settings.sea_level_y - settings.ocean_depth * settings.height) / 4.0) * 4.0
        for z in range(samples_z):
            for x in range(samples_x):
                world_height = settings.sea_level_y + float(grid[z][x]) * settings.height
                cells[z][x] = round(world_height / 4.0) * 4.0

        vertices, faces, colors = [], [], []
        water_vertices, water_faces, water_colors = [], [], []
        for z in range(samples_z):
            y0 = -depth * 0.5 + z * 4.0
            y1 = y0 + 4.0
            for x in range(samples_x):
                x0 = -width * 0.5 + x * 4.0
                x1 = x0 + 4.0
                top = cells[z][x]
                height_value = float(grid[z][x])
                material_name = classify_material_name(height_value, float(slopes[z][x]), palette["rules"])
                if material_name == "Water":
                    material_name = "Mud" if "Mud" in palette_colors else ("Sand" if "Sand" in palette_colors else "Ground")
                surface_color = palette_colors.get(material_name, fallback)
                _append_quad(vertices, faces, colors,
                             [(x0,y0,top),(x1,y0,top),(x1,y1,top),(x0,y1,top)],
                             (surface_color[0],surface_color[1],surface_color[2],1.0))

                neighbors = [
                    (x-1,z,"WEST"), (x+1,z,"EAST"),
                    (x,z-1,"SOUTH"), (x,z+1,"NORTH")
                ]
                for nx, nz, side in neighbors:
                    neighbor_height = cells[nz][nx] if 0 <= nx < samples_x and 0 <= nz < samples_z else floor_y
                    if top <= neighbor_height:
                        continue
                    bottom = neighbor_height
                    if side == "WEST":
                        points = [(x0,y0,top),(x0,y1,top),(x0,y1,bottom),(x0,y0,bottom)]
                    elif side == "EAST":
                        points = [(x1,y1,top),(x1,y0,top),(x1,y0,bottom),(x1,y1,bottom)]
                    elif side == "SOUTH":
                        points = [(x1,y0,top),(x0,y0,top),(x0,y0,bottom),(x1,y0,bottom)]
                    else:
                        points = [(x0,y1,top),(x1,y1,top),(x1,y1,bottom),(x0,y1,bottom)]
                    _append_quad(vertices, faces, colors, points, (rock[0],rock[1],rock[2],1.0))

                if top < settings.sea_level_y:
                    _append_quad(
                        water_vertices, water_faces, water_colors,
                        [(x0,y0,settings.sea_level_y),(x1,y0,settings.sea_level_y),
                         (x1,y1,settings.sea_level_y),(x0,y1,settings.sea_level_y)],
                        (water[0],water[1],water[2],0.72)
                    )

        collection = _clear_collection(context.scene, "RBLX_4StudPreview")
        mesh = bpy.data.meshes.new("RBLX_4StudPreview_Surface_Mesh")
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        create_point_color_attribute(mesh, "RBLX_PreviewColor", colors)
        mesh.materials.append(_vertex_color_material("RBLX_4StudPreview_Surface_Material", "RBLX_PreviewColor"))
        surface = bpy.data.objects.new("RBLX_4StudPreview_Surface", mesh)
        collection.objects.link(surface)
        surface.location = (settings.origin_x, settings.origin_y, 0.0)
        surface["sample_spacing_studs"] = 4
        surface["preview_kind"] = "stepped heightfield; not native Roblox voxel Terrain"

        if water_faces:
            water_mesh = bpy.data.meshes.new("RBLX_4StudPreview_Water_Mesh")
            water_mesh.from_pydata(water_vertices, [], water_faces)
            water_mesh.update()
            create_point_color_attribute(water_mesh, "RBLX_PreviewColor", water_colors)
            water_mesh.materials.append(_vertex_color_material("RBLX_4StudPreview_Water_Material", "RBLX_PreviewColor"))
            water_obj = bpy.data.objects.new("RBLX_4StudPreview_Water", water_mesh)
            collection.objects.link(water_obj)
            water_obj.location = surface.location

        self.report({"INFO"}, "Created %d × %d four-stud preview cells" % (samples_x, samples_z))
        return {"FINISHED"}


class RBLX_OT_create_lightweight_preview(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_lightweight_preview"
    bl_label = "Create Adaptive World Preview"
    bl_description = "Build a decimated preview from the generated terrain without recalculating noise or changing the source mesh"
    bl_options = {"REGISTER", "UNDO"}

    max_samples_per_axis = 256

    def execute(self, context):
        settings = context.scene.rblx_terrain
        source = bpy.data.objects.get(settings.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before creating an adaptive preview")
            return {"CANCELLED"}
        nx = int(source.get("rblxterrain_resolution", 0))
        nz = int(source.get("rblxterrain_resolution_z", nx))
        if nx < 2 or nz < 2 or len(source.data.vertices) != nx * nz:
            self.report({"ERROR"}, "Source terrain is not a supported regular grid")
            return {"CANCELLED"}

        target_x = min(self.max_samples_per_axis, nx)
        target_z = min(self.max_samples_per_axis, nz)
        x_indices = [
            int(round(index * (nx - 1) / float(max(1, target_x - 1))))
            for index in range(target_x)
        ]
        z_indices = [
            int(round(index * (nz - 1) / float(max(1, target_z - 1))))
            for index in range(target_z)
        ]
        vertices = []
        colors = []
        paint = source.data.attributes.get("RBLX_MaterialPaint")
        for z in z_indices:
            for x in x_indices:
                source_index = z * nx + x
                coordinate = source.data.vertices[source_index].co
                vertices.append((float(coordinate.x), float(coordinate.y), float(coordinate.z)))
                if paint is not None and paint.domain == "POINT" and paint.data_type == "FLOAT_COLOR":
                    colors.append(tuple(float(value) for value in paint.data[source_index].color))
                else:
                    colors.append((0.22, 0.42, 0.22, 1.0))
        preview_nx, preview_nz = len(x_indices), len(z_indices)
        faces = []
        for z in range(preview_nz - 1):
            for x in range(preview_nx - 1):
                base = z * preview_nx + x
                faces.append((base, base + 1, base + preview_nx + 1, base + preview_nx))

        collection = _clear_collection(context.scene, "RBLX_LargeWorldPreview")
        mesh = bpy.data.meshes.new("RBLX_LargeWorldPreview_Mesh")
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        create_point_color_attribute(mesh, "RBLX_PreviewColor", colors)
        mesh.materials.append(_vertex_color_material(
            "RBLX_LargeWorldPreview_Material", "RBLX_PreviewColor"
        ))
        preview = bpy.data.objects.new("RBLX_LargeWorldPreview", mesh)
        collection.objects.link(preview)
        preview.matrix_world = source.matrix_world.copy()
        preview["preview_kind"] = "decimated source terrain; visual inspection only"
        preview["source_object"] = source.name
        preview["source_samples_x"] = nx
        preview["source_samples_z"] = nz
        preview["preview_samples_x"] = preview_nx
        preview["preview_samples_z"] = preview_nz
        preview["source_sample_reduction"] = max(
            nx / float(preview_nx), nz / float(preview_nz)
        )
        self.report(
            {"INFO"},
            "Created adaptive preview with %d vertices from %d source vertices"
            % (len(vertices), len(source.data.vertices)),
        )
        return {"FINISHED"}


class RBLX_OT_toggle_slope_overlay(bpy.types.Operator):
    bl_idname = "rblx_terrain.toggle_slope_overlay"
    bl_label = "Toggle Steep-Slope Overlay"
    bl_description = "Show gentle, moderate and steep slopes as a colored analysis overlay"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        source = bpy.data.objects.get(settings.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before creating a slope overlay")
            return {"CANCELLED"}
        overlay_name = source.name + "_SlopeOverlay"
        existing = bpy.data.objects.get(overlay_name)
        if existing is not None:
            bpy.data.objects.remove(existing, do_unlink=True)
            self.report({"INFO"}, "Removed slope overlay")
            return {"FINISHED"}

        slope = source.data.attributes.get("RBLX_Slope")
        if slope is None or slope.domain != "POINT" or slope.data_type != "FLOAT":
            self.report({"ERROR"}, "Terrain has no compatible RBLX_Slope attribute")
            return {"CANCELLED"}
        green = tuple(_srgb_to_linear(value) for value in (45, 170, 80))
        yellow = tuple(_srgb_to_linear(value) for value in (245, 205, 55))
        red = tuple(_srgb_to_linear(value) for value in (210, 55, 45))
        paint = []
        for datum in slope.data:
            value = max(0.0, min(1.0, float(datum.value)))
            if value < 0.35:
                factor = value / 0.35
                rgb = tuple(green[i]*(1.0-factor)+yellow[i]*factor for i in range(3))
            else:
                factor = min(1.0, (value-0.35)/0.45)
                rgb = tuple(yellow[i]*(1.0-factor)+red[i]*factor for i in range(3))
            paint.append((rgb[0],rgb[1],rgb[2],1.0))

        mesh = source.data.copy()
        mesh.name = overlay_name + "_Mesh"
        create_point_color_attribute(mesh, "RBLX_SlopeOverlayColor", paint)
        mesh.materials.clear()
        mesh.materials.append(_vertex_color_material("RBLX_SlopeOverlayMaterial", "RBLX_SlopeOverlayColor"))
        overlay = bpy.data.objects.new(overlay_name, mesh)
        context.collection.objects.link(overlay)
        overlay.matrix_world = source.matrix_world.copy()
        overlay.location.z += 0.08
        overlay["rblxterrain_analysis"] = "slope"
        overlay["gentle_slope_threshold"] = 0.35
        overlay["steep_slope_threshold"] = 0.80
        self.report({"INFO"}, "Slope overlay created; use Material Preview or Rendered shading")
        return {"FINISHED"}


def _srgb_to_linear(channel):
    channel = float(channel) / 255.0
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


class RBLX_OT_create_scale_dummy(bpy.types.Operator):
    bl_idname = "rblx_terrain.create_scale_dummy"
    bl_label = "Create Character Scale Dummy"
    bl_description = "Place an approximately 5-stud-tall humanoid reference at the center of the generated terrain"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rblx_terrain
        source = bpy.data.objects.get(settings.output_name)
        if source is None or source.type != "MESH":
            self.report({"ERROR"}, "Generate terrain before placing the scale dummy")
            return {"CANCELLED"}
        nx = int(source.get("rblxterrain_resolution", 0))
        nz = int(source.get("rblxterrain_resolution_z", nx))
        if nx < 2 or nz < 2 or len(source.data.vertices) != nx * nz:
            self.report({"ERROR"}, "Terrain is not a supported regular grid")
            return {"CANCELLED"}

        old = bpy.data.objects.get("RBLX_CharacterScaleDummy")
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        center_index = (nz // 2) * nx + (nx // 2)
        base_point = source.matrix_world @ Vector((0.0, 0.0, source.data.vertices[center_index].co.z))
        vertices, faces = [], []
        _create_box(vertices, faces, (0.0,0.0,2.80), (1.50,0.85,1.98))
        _create_box(vertices, faces, (0.0,0.0,4.40), (0.84,0.84,0.84))
        _create_box(vertices, faces, (-0.98,0.0,2.85), (0.48,0.58,1.58))
        _create_box(vertices, faces, (0.98,0.0,2.85), (0.48,0.58,1.58))
        _create_box(vertices, faces, (-0.40,0.0,1.03), (0.56,0.62,2.06))
        _create_box(vertices, faces, (0.40,0.0,1.03), (0.56,0.62,2.06))
        mesh = bpy.data.meshes.new("RBLX_CharacterScaleDummy_Mesh")
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        dummy = bpy.data.objects.new("RBLX_CharacterScaleDummy", mesh)
        collection = bpy.data.collections.get("RBLX_Reference")
        if collection is None:
            collection = bpy.data.collections.new("RBLX_Reference")
            context.scene.collection.children.link(collection)
        collection.objects.link(dummy)
        dummy.location = base_point
        dummy["height_studs"] = 4.82
        dummy["purpose"] = "Terrain scale reference only; not a production character rig"
        material = bpy.data.materials.get("RBLX_Dummy_Material") or bpy.data.materials.new("RBLX_Dummy_Material")
        material.diffuse_color = (0.55,0.68,0.82,1.0)
        dummy.data.materials.append(material)
        bevel = dummy.modifiers.new("Soft Reference Edges", "BEVEL")
        bevel.width = 0.06
        bevel.segments = 2
        self.report({"INFO"}, "Created 4.82-stud character scale reference")
        return {"FINISHED"}


CLASSES = (
    RBLX_OT_create_voxel_preview,
    RBLX_OT_create_lightweight_preview,
    RBLX_OT_toggle_slope_overlay,
    RBLX_OT_create_scale_dummy
)
