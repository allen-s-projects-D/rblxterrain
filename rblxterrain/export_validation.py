# SPDX-License-Identifier: MIT
"""Roblox export planning, integrity validation, estimates and Studio handoff metadata.

This module deliberately has no Blender dependency so export plans and package
validation can be tested in ordinary Python environments.
"""
import hashlib
import json
import math
import os
import struct
from datetime import datetime, timezone

STUDS_PER_PIXEL = 4
MAX_IMAGE_PIXELS = 4096
MAX_TILE_STUDS = STUDS_PER_PIXEL * MAX_IMAGE_PIXELS
MAX_EXPORT_TILES = 1000
_RAW_BYTES_PER_SAMPLE = 6  # Height.raw16 + Colormap.raw24 + Biome.raw8


def plan_export_tiles(width_studs, depth_studs, origin_x_studs=0.0,
                      origin_z_studs=0.0, tile_size_studs=8192,
                      environment_enabled=True, selected_tile_names=None):
    """Plan the exact balanced 4-stud tile lattice used by the terrain exporter."""
    values = {
        "width": float(width_studs), "depth": float(depth_studs),
        "origin X": float(origin_x_studs), "origin Z": float(origin_z_studs),
        "tile size": float(tile_size_studs),
    }
    if not all(math.isfinite(value) for value in values.values()):
        raise ValueError("Export dimensions and origins must be finite")
    for label in ("width", "depth", "tile size"):
        value = values[label]
        if value <= 0 or abs(value - round(value)) > 1e-8 or int(round(value)) % STUDS_PER_PIXEL:
            raise ValueError("%s must be a positive whole number divisible by 4 studs" % label)
    width, depth = int(round(values["width"])), int(round(values["depth"]))
    requested_tile_size = int(round(values["tile size"]))
    for axis, origin, extent in (
        ("X", values["origin X"], width), ("Z", values["origin Z"], depth)
    ):
        minimum = origin - extent * 0.5
        if abs(minimum / STUDS_PER_PIXEL - round(minimum / STUDS_PER_PIXEL)) > 1e-6:
            raise ValueError("World minimum %s bound must align to the 4-stud Terrain voxel grid" % axis)

    tile_size = min(requested_tile_size, MAX_TILE_STUDS)
    if tile_size < STUDS_PER_PIXEL * 2:
        raise ValueError("Tile size must be at least 8 studs")
    halo_pixels = 20 if environment_enabled else 1
    maximum_core_pixels = MAX_IMAGE_PIXELS - 2 * halo_pixels
    maximum_tile_pixels = min(tile_size // STUDS_PER_PIXEL, maximum_core_pixels)
    total_pixels_x = width // STUDS_PER_PIXEL
    total_pixels_z = depth // STUDS_PER_PIXEL
    columns = int(math.ceil(total_pixels_x / float(maximum_tile_pixels)))
    rows = int(math.ceil(total_pixels_z / float(maximum_tile_pixels)))
    expected_count = rows * columns
    if expected_count > MAX_EXPORT_TILES:
        raise ValueError(
            "World export requires %d tiles; the Studio handoff supports at most %d. "
            "Increase the tile size or export a smaller world." % (expected_count, MAX_EXPORT_TILES)
        )

    base_width, extra_width = divmod(total_pixels_x, columns)
    base_depth, extra_depth = divmod(total_pixels_z, rows)
    tile_widths = [
        (base_width + (1 if column < extra_width else 0)) * STUDS_PER_PIXEL
        for column in range(columns)
    ]
    tile_depths = [
        (base_depth + (1 if row < extra_depth else 0)) * STUDS_PER_PIXEL
        for row in range(rows)
    ]

    world_min_x = values["origin X"] - width * 0.5
    world_min_z = values["origin Z"] - depth * 0.5
    x_offsets, cursor = [], world_min_x
    for tile_width in tile_widths:
        x_offsets.append(cursor)
        cursor += tile_width
    z_offsets, cursor = [], world_min_z
    for tile_depth in tile_depths:
        z_offsets.append(cursor)
        cursor += tile_depth

    tiles = []
    for row in range(rows):
        for column in range(columns):
            tile_width = tile_widths[column]
            tile_depth = tile_depths[row]
            min_x, min_z = x_offsets[column], z_offsets[row]
            tiles.append({
                "name": "Tile_R%03d_C%03d" % (row, column),
                "row": row,
                "column": column,
                "width_studs": tile_width,
                "depth_studs": tile_depth,
                "origin_x_studs": min_x + tile_width * 0.5,
                "origin_z_studs": min_z + tile_depth * 0.5,
                "min_x_studs": min_x,
                "min_z_studs": min_z,
                "width_pixels": tile_width // STUDS_PER_PIXEL,
                "height_pixels": tile_depth // STUDS_PER_PIXEL,
                "halo_pixels": halo_pixels,
            })

    all_names = {tile["name"] for tile in tiles}
    if selected_tile_names is None:
        selected = set(all_names)
    else:
        selected = {str(name).strip() for name in selected_tile_names if str(name).strip()}
        unknown = sorted(selected - all_names)
        if unknown:
            raise ValueError("Export tile selection contains unknown tile(s): %s" % ", ".join(unknown))
        if not selected:
            raise ValueError("Select at least one tile in the Roblox export preview")
    selected_tiles = [tile for tile in tiles if tile["name"] in selected]
    return {
        "rows": rows,
        "columns": columns,
        "expected_tile_count": expected_count,
        "selected_tile_count": len(selected_tiles),
        "maximum_core_pixels": maximum_core_pixels,
        "maximum_tile_studs": maximum_tile_pixels * STUDS_PER_PIXEL,
        "halo_pixels": halo_pixels,
        "tiles": tiles,
        "selected_tiles": selected_tiles,
        "selected_tile_names": [tile["name"] for tile in selected_tiles],
        "missing_tile_names": [tile["name"] for tile in tiles if tile["name"] not in selected],
        "partial_selection": len(selected_tiles) != expected_count,
    }


def estimate_export_size(plan, numpy_available=True, include_environment=True,
                         include_caves=True, include_water=True):
    """Return conservative raster, sidecar and peak tile-working-memory estimates."""
    tiles = list(plan.get("selected_tiles", plan.get("tiles", [])))
    sample_count = sum(int(tile["width_pixels"]) * int(tile["height_pixels"]) for tile in tiles)
    row_count = sum(int(tile["height_pixels"]) for tile in tiles)
    raw_stream_bytes = sample_count * _RAW_BYTES_PER_SAMPLE
    png_uncompressed_bytes = sample_count * 6 + row_count * 3
    per_tile_metadata_bytes = 32768
    if include_environment:
        per_tile_metadata_bytes += 16384
    if include_caves:
        per_tile_metadata_bytes += 16384
    sidecar_allowance = len(tiles) * per_tile_metadata_bytes + 65536
    halo = int(plan.get("halo_pixels", 1))
    max_working_samples = max(
        (
            (int(tile["width_pixels"]) + halo * 2)
            * (int(tile["height_pixels"]) + halo * 2)
            for tile in tiles
        ),
        default=0,
    )
    # Includes height, slope, climate/biome, paint and intermediate numeric fields.
    bytes_per_working_sample = 176 if numpy_available else 384
    estimated_working_bytes = max_working_samples * bytes_per_working_sample
    result = {
        "is_estimate": True,
        "estimate_method": "Uncompressed raster payload plus bounded per-tile sidecar allowance; PNG compression and authored water geometry vary.",
        "tile_count": len(tiles),
        "terrain_samples": sample_count,
        "raw_stream_bytes": raw_stream_bytes,
        "png_uncompressed_bytes": png_uncompressed_bytes,
        "sidecar_allowance_bytes": sidecar_allowance,
        "estimated_package_bytes": raw_stream_bytes + png_uncompressed_bytes + sidecar_allowance,
        "estimated_package_mib": (raw_stream_bytes + png_uncompressed_bytes + sidecar_allowance) / (1024.0 * 1024.0),
        "maximum_active_tile_samples_with_halo": max_working_samples,
        "estimated_peak_working_bytes": estimated_working_bytes,
        "estimated_peak_working_mib": estimated_working_bytes / (1024.0 * 1024.0),
        "numpy_available": bool(numpy_available),
        "includes_environment_sidecars": bool(include_environment),
        "includes_geology_sidecars": bool(include_caves),
        "water_geometry": "variable; estimated after mesh export" if include_water else "disabled",
    }
    return result


def regions_for_tile(tile, region_specs):
    """Resolve tile-level export overrides from intersecting region bounds.

    Region overlap is intentionally conservative: a polygon's bounding box is
    used so a tile touching the boundary cannot silently omit a required asset.
    The highest-priority overlapping region supplies the tile-level policy.
    """
    min_x = float(tile["min_x_studs"])
    min_z = float(tile["min_z_studs"])
    max_x = min_x + float(tile["width_studs"])
    max_z = min_z + float(tile["depth_studs"])
    matched = []
    for region in region_specs or []:
        polygon = region.get("polygon") or []
        if len(polygon) < 3:
            continue
        region_min_x = min(float(point[0]) for point in polygon)
        region_max_x = max(float(point[0]) for point in polygon)
        region_min_z = min(float(point[1]) for point in polygon)
        region_max_z = max(float(point[1]) for point in polygon)
        if (
            region_max_x >= min_x and region_min_x <= max_x
            and region_max_z >= min_z and region_min_z <= max_z
        ):
            matched.append(region)
    matched.sort(
        key=lambda item: (int(item.get("priority", 0)), str(item.get("name", "")).casefold()),
        reverse=True,
    )
    if not matched:
        return {
            "names": [],
            "policy_region": None,
            "include_caves": True,
            "include_environment": True,
            "include_water": True,
        }
    policy = matched[0]
    return {
        "names": [str(item.get("name", "")) for item in matched],
        "policy_region": str(policy.get("name", "")),
        "include_caves": bool(policy.get("export_caves", True)),
        "include_environment": bool(policy.get("export_environment", True)),
        "include_water": bool(policy.get("export_water", True)),
    }



def validate_roblox_material_compatibility(palette):
    """Check stock Terrain RGB keys and Expanded Terrain custom-slot requirements."""
    from .materials import load_palette

    canonical = {
        entry["name"]: tuple(entry["rgb"])
        for entry in load_palette()["materials"]
        if entry["name"] not in ("Air", "Water")
    }
    actual = {entry["name"]: tuple(entry["rgb"]) for entry in palette.get("materials", [])}
    errors, warnings = [], []
    for name, rgb in canonical.items():
        if name in actual and actual[name] != rgb:
            errors.append(
                "Built-in Roblox Terrain material %s has RGB %s; expected %s"
                % (name, actual[name], rgb)
            )
    custom = list(palette.get("custom_materials", []))
    for entry in custom:
        index = int(entry.get("slot_index", 0))
        if index < 23 or index > 63:
            errors.append(
                "Custom material %s uses slot %d; Expanded Terrain custom slots are 23–63"
                % (entry.get("name", "<unnamed>"), index)
            )
    if custom:
        warnings.append(
            "This palette defines custom Terrain materials; enable Expanded Terrain in the target Studio place before importing."
        )
    missing_builtin = sorted(name for name in canonical if name not in actual)
    if missing_builtin:
        warnings.append(
            "The palette omits %d stock Terrain material(s); only exported material keys can be imported."
            % len(missing_builtin)
        )
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "stock_material_count": len(set(actual).intersection(canonical)),
        "missing_stock_materials": missing_builtin,
        "custom_material_count": len(custom),
        "custom_slot_indices": sorted(int(item["slot_index"]) for item in custom),
        "expanded_terrain_required": bool(custom),
        "palette_material_count": len(actual),
    }


def _safe_package_path(root, relative_path):
    value = str(relative_path or "")
    if not value:
        raise ValueError("Package manifest contains an empty file path")
    root_abs = os.path.realpath(root)
    candidate = os.path.realpath(os.path.join(root_abs, value))
    if os.path.commonpath((root_abs, candidate)) != root_abs:
        raise ValueError("Package manifest path escapes the export directory: " + value)
    return candidate


def _check_png(path, expected_width, expected_height, bit_depth, color_type, label):
    with open(path, "rb") as stream:
        header = stream.read(26)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("%s is not a valid PNG header" % label)
    width, height, actual_depth, actual_type = struct.unpack(">IIBB", header[16:26])
    if (width, height, actual_depth, actual_type) != (
        int(expected_width), int(expected_height), int(bit_depth), int(color_type)
    ):
        raise ValueError(
            "%s PNG dimensions/encoding mismatch: expected %dx%d depth %d type %d, got %dx%d depth %d type %d"
            % (
                label, expected_width, expected_height, bit_depth, color_type,
                width, height, actual_depth, actual_type,
            )
        )



def audit_mesh_chunk_package(package_directory):
    """Validate mesh LOD, RGBA texture and watertight collision payload references."""
    package_path = os.path.join(package_directory, "MeshPackage.json")
    if not os.path.isfile(package_path):
        return None
    errors, warnings, checked_files = [], [], []
    try:
        with open(package_path, "r", encoding="utf-8") as stream:
            package = json.load(stream)
    except (OSError, ValueError) as exc:
        return {"valid": False, "errors": ["MeshPackage.json cannot be read: %s" % exc],
                "warnings": [], "checked_file_count": 0, "chunk_count": 0}

    limits = package.get("limits", {})
    maximum_chunks = int(limits.get("maximum_chunks", 1000))
    maximum_triangles = int(limits.get("maximum_triangles_per_mesh", 19998))
    maximum_collision_pieces = int(limits.get("maximum_collision_pieces_per_chunk", 128))
    maximum_package_bytes = int(limits.get("maximum_package_bytes", 128 * 1024 * 1024))
    maximum_texture_bytes = int(limits.get("maximum_texture_bytes", 64 * 1024 * 1024))
    chunks = package.get("chunks", [])
    if not isinstance(chunks, list):
        errors.append("MeshPackage.json chunks field is not a list")
        chunks = []
    if len(chunks) > maximum_chunks:
        errors.append("Mesh package exceeds its declared chunk limit")
    seen_ids, seen_files = set(), set()
    mesh_bytes = 0
    texture_bytes = 0

    def check_binary(relative, record_size, expected_vertices, expected_triangles, label):
        nonlocal mesh_bytes
        try:
            path = _safe_package_path(package_directory, relative)
            if not os.path.isfile(path):
                raise ValueError("referenced binary is missing: " + str(relative))
            with open(path, "rb") as stream:
                header = stream.read(20)
            if len(header) != 20:
                raise ValueError("binary header is truncated: " + str(relative))
            magic, version, vertices, triangles = struct.unpack("<8sIII", header)
            size = os.path.getsize(path)
            actual_record_size = 23 if record_size == 23 else 15
            expected_size = 20 + vertices * actual_record_size + triangles * 12
            if magic != b"RBLXMESH" or version not in (1, 2):
                raise ValueError("unsupported mesh binary magic/version: " + str(relative))
            if record_size == 23 and version != 2:
                raise ValueError("render LOD payload must use UV-capable mesh binary version 2: " + str(relative))
            if record_size == 15 and version != 1:
                raise ValueError("collision payload must use no-UV mesh binary version 1: " + str(relative))
            actual_record_size = 23 if version == 2 else 15
            if vertices != int(expected_vertices) or triangles != int(expected_triangles):
                raise ValueError("manifest vertex/triangle counts do not match binary header: " + str(relative))
            if size != expected_size:
                raise ValueError("binary byte length does not match its header: " + str(relative))
            from .mesh_export import decode_mesh_binary
            with open(path, "rb") as stream:
                decode_mesh_binary(stream.read())
            if vertices < 3 or vertices > 30000 or triangles < 1 or triangles > maximum_triangles:
                raise ValueError("mesh payload exceeds Studio vertex/triangle limits: " + str(relative))
            if relative in seen_files:
                raise ValueError("mesh package reuses a binary file reference: " + str(relative))
            seen_files.add(relative)
            mesh_bytes += size
            checked_files.append({
                "path": os.path.relpath(path, package_directory).replace("\\", "/"),
                "bytes": size,
                "kind": label,
            })
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors.append("%s: %s" % (label, exc))

    def check_texture(relative, width, height, declared_bytes, label):
        nonlocal texture_bytes
        try:
            path = _safe_package_path(package_directory, relative)
            if not os.path.isfile(path):
                raise ValueError("referenced texture is missing: " + str(relative))
            size = os.path.getsize(path)
            expected = int(width) * int(height) * 4
            if int(width) < 1 or int(height) < 1 or int(width) > 256 or int(height) > 256 or size != expected:
                raise ValueError("RGBA dimensions do not match texture byte length or exceed the 256-pixel texture limit: " + str(relative))
            if declared_bytes is not None and int(declared_bytes) != size:
                raise ValueError("texture byte count does not match manifest: " + str(relative))
            if relative in seen_files:
                raise ValueError("mesh package reuses a texture file reference: " + str(relative))
            seen_files.add(relative)
            texture_bytes += size
            checked_files.append({
                "path": os.path.relpath(path, package_directory).replace("\\", "/"),
                "bytes": size,
                "kind": label,
            })
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors.append("%s: %s" % (label, exc))

    package_version = int(package.get("format_version", 1))
    render_record_size = 23 if package_version >= 3 else 15
    for chunk in chunks:
        chunk_id = chunk.get("id")
        if chunk_id in seen_ids:
            errors.append("Duplicate mesh chunk ID: %s" % chunk_id)
        seen_ids.add(chunk_id)
        lods = chunk.get("lods", {})
        if not isinstance(lods, dict) or not lods:
            errors.append("Mesh chunk %s has no LOD payloads" % chunk_id)
        for lod_id, lod in (lods.items() if isinstance(lods, dict) else []):
            check_binary(
                lod.get("file"), render_record_size, lod.get("vertex_count", 0),
                lod.get("triangle_count", 0), "render LOD%s" % lod_id,
            )
        texture = chunk.get("texture")
        if texture:
            check_texture(
                texture.get("file"), texture.get("width", 0), texture.get("height", 0),
                texture.get("bytes"), "color texture",
            )
        for map_name, pbr_map in chunk.get("pbr", {}).get("maps", {}).items():
            check_texture(
                pbr_map.get("file"), pbr_map.get("width", 0), pbr_map.get("height", 0),
                pbr_map.get("bytes"), "PBR %s texture" % map_name,
            )
        collision = chunk.get("collision")
        if package.get("collision", {}).get("enabled"):
            if not isinstance(collision, dict):
                errors.append("Mesh chunk %s is missing collision metadata" % chunk_id)
                continue
            pieces = collision.get("pieces", [])
            if (
                not isinstance(pieces, list)
                or len(pieces) < 1
                or len(pieces) > maximum_collision_pieces
                or int(collision.get("piece_count", -1)) != len(pieces)
            ):
                errors.append("Mesh chunk %s has an invalid collision piece count" % chunk_id)
                continue
            for piece in pieces:
                check_binary(
                    piece.get("file"), 15, piece.get("vertex_count", 0),
                    piece.get("triangle_count", 0), "collision piece",
                )
    if mesh_bytes > maximum_package_bytes:
        errors.append("Mesh binaries exceed the declared total package byte budget")
    if texture_bytes > maximum_texture_bytes:
        errors.append("Mesh textures exceed the declared total texture byte budget")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "chunk_count": len(chunks),
        "collision_enabled": bool(package.get("collision", {}).get("enabled")),
        "mesh_payload_bytes": mesh_bytes,
        "texture_payload_bytes": texture_bytes,
        "total_payload_bytes": mesh_bytes + texture_bytes,
        "checked_file_count": len(checked_files),
        "checked_files": checked_files,
    }


def audit_export_package(output_dir, manifest=None):
    """Inspect a completed export and identify missing, duplicate or mismatched tiles."""
    root = os.path.abspath(output_dir)
    errors, warnings, checked_files, tile_results = [], [], [], []
    package_path = os.path.join(root, "package.json")
    if manifest is None:
        if not os.path.isfile(package_path):
            return {
                "status": "ERROR", "valid": False,
                "errors": ["package.json is missing from the export directory"],
                "warnings": [], "checked_file_count": 0, "tiles": [],
            }
        try:
            with open(package_path, "r", encoding="utf-8") as stream:
                manifest = json.load(stream)
        except (OSError, ValueError) as exc:
            return {
                "status": "ERROR", "valid": False,
                "errors": ["package.json cannot be read: %s" % exc],
                "warnings": [], "checked_file_count": 0, "tiles": [],
            }

    tiles = manifest.get("tiles")
    if not isinstance(tiles, list):
        errors.append("package.json tiles field is not a list")
        tiles = []
    declared_count = manifest.get("tile_count")
    if declared_count != len(tiles):
        errors.append("package.json tile_count does not match its tile entries")

    expected_names = list(manifest.get("expected_tile_names") or [])
    expected_tiles = {
        str(tile.get("name", "")): tile
        for tile in (manifest.get("expected_tiles") or [])
    }
    selected_names = list(manifest.get("selected_tile_names") or [])
    exported_names = [str(tile.get("name", "")) for tile in tiles]
    duplicate_names = sorted({name for name in exported_names if exported_names.count(name) > 1})
    if duplicate_names:
        errors.append("Duplicate tile entries: " + ", ".join(duplicate_names))
    missing_entries = sorted(set(expected_names) - set(exported_names))
    unexpected_entries = sorted(set(exported_names) - set(expected_names)) if expected_names else []
    if unexpected_entries:
        errors.append("Unexpected tile entries: " + ", ".join(unexpected_entries))
    duplicate_selected = sorted({name for name in selected_names if selected_names.count(name) > 1})
    if duplicate_selected:
        errors.append("Duplicate selected tile names: " + ", ".join(duplicate_selected))
    unexpectedly_exported = sorted(set(exported_names) - set(selected_names)) if selected_names else []
    if unexpectedly_exported:
        errors.append("Tile(s) were exported despite not being selected: " + ", ".join(unexpectedly_exported))
    intentionally_unselected = sorted(set(expected_names) - set(selected_names)) if selected_names else []
    unexpected_missing = sorted(set(missing_entries) - set(intentionally_unselected))
    if unexpected_missing:
        errors.append("Selected tile(s) are missing from the package: " + ", ".join(unexpected_missing))
    if intentionally_unselected:
        warnings.append(
            "Partial export: %d expected tile(s) were intentionally not selected."
            % len(intentionally_unselected)
        )

    required_fields = (
        "heightmap", "heightmap_8bit_fallback", "colormap", "height_raw16",
        "colormap_raw24", "biome_raw8", "geology_json", "studio_instructions", "metadata",
    )
    seen_positions = set()
    for tile in tiles:
        name = str(tile.get("name", "<unnamed>"))
        tile_errors = []
        row, column = tile.get("row"), tile.get("column")
        position = (row, column)
        if position in seen_positions:
            tile_errors.append("duplicate row/column coordinate")
        seen_positions.add(position)
        expected = expected_tiles.get(name)
        if expected is not None:
            for key in ("row", "column", "width_studs", "depth_studs", "width_pixels", "height_pixels"):
                if key in expected and tile.get(key) != expected[key]:
                    tile_errors.append("tile %s does not match planned value %s" % (key, expected[key]))
            for key in ("origin_x_studs", "origin_z_studs"):
                if key in expected and key in tile:
                    if abs(float(tile[key]) - float(expected[key])) > 1e-4:
                        tile_errors.append("tile %s does not match planned world placement" % key)
        try:
            width = int(tile["width_pixels"])
            height = int(tile["height_pixels"])
            if width < 2 or height < 2 or width > MAX_IMAGE_PIXELS or height > MAX_IMAGE_PIXELS:
                tile_errors.append("sample dimensions are outside the Roblox image limit")
            samples = width * height
        except (KeyError, TypeError, ValueError):
            width, height, samples = 0, 0, 0
            tile_errors.append("missing or invalid sample dimensions")

        paths = {}
        for field in required_fields:
            try:
                paths[field] = _safe_package_path(root, tile.get(field))
            except ValueError as exc:
                tile_errors.append(str(exc))
        for field, path in paths.items():
            if not os.path.isfile(path):
                tile_errors.append("%s is missing: %s" % (field, tile.get(field)))
                continue
            expected_bytes = {
                "height_raw16": samples * 2,
                "colormap_raw24": samples * 3,
                "biome_raw8": samples,
            }.get(field)
            actual_bytes = os.path.getsize(path)
            if expected_bytes is not None and actual_bytes != expected_bytes:
                tile_errors.append(
                    "%s byte length mismatch (expected %d, found %d)"
                    % (field, expected_bytes, actual_bytes)
                )
            checked_files.append({
                "path": os.path.relpath(path, root).replace("\\", "/"),
                "bytes": actual_bytes,
            })

        for field, depth, color_type, label in (
            ("heightmap", 16, 0, "Height.png"),
            ("heightmap_8bit_fallback", 8, 0, "Height8.png"),
            ("colormap", 8, 2, "Colormap.png"),
        ):
            path = paths.get(field)
            if path and os.path.isfile(path) and width >= 2 and height >= 2:
                try:
                    _check_png(path, width, height, depth, color_type, label)
                except (OSError, ValueError) as exc:
                    tile_errors.append(str(exc))

        metadata_path = paths.get("metadata")
        if metadata_path and os.path.isfile(metadata_path):
            try:
                with open(metadata_path, "r", encoding="utf-8") as stream:
                    metadata = json.load(stream)
                if int(metadata.get("width_samples", -1)) != width or int(metadata.get("height_samples", -1)) != height:
                    tile_errors.append("Height.json sample dimensions do not match the tile")
                for tile_key, metadata_key in (
                    ("origin_x_studs", "tile_origin_x_studs"),
                    ("origin_z_studs", "tile_origin_z_studs"),
                    ("width_studs", "width_studs"),
                    ("depth_studs", "depth_studs"),
                ):
                    if tile_key in tile and metadata_key in metadata:
                        if abs(float(tile[tile_key]) - float(metadata[metadata_key])) > 1e-4:
                            tile_errors.append("Height.json %s does not match the tile manifest" % metadata_key)
            except (OSError, ValueError, TypeError) as exc:
                tile_errors.append("Height.json cannot be validated: %s" % exc)

        geology_path = paths.get("geology_json")
        if geology_path and os.path.isfile(geology_path):
            try:
                with open(geology_path, "r", encoding="utf-8") as stream:
                    geology = json.load(stream)
                for key in ("cave_segments", "cave_chambers", "overhangs", "strata_profiles"):
                    if key not in geology:
                        tile_errors.append("Geology.json is missing " + key)
            except (OSError, ValueError) as exc:
                tile_errors.append("Geology.json cannot be validated: %s" % exc)

        for optional_field in ("instances_manifest",):
            relative = tile.get(optional_field)
            if relative:
                try:
                    optional_path = _safe_package_path(root, relative)
                    if not os.path.isfile(optional_path):
                        tile_errors.append("%s is missing: %s" % (optional_field, relative))
                    else:
                        with open(optional_path, "r", encoding="utf-8") as stream:
                            instances = json.load(stream)
                        if instances.get("tile", {}).get("name") != name:
                            tile_errors.append("Instances.json tile identity does not match the terrain tile")
                        tile["environment_instance_count"] = len(instances.get("instances", []))
                        checked_files.append({
                            "path": os.path.relpath(optional_path, root).replace("\\", "/"),
                            "bytes": os.path.getsize(optional_path),
                        })
                except (OSError, ValueError, TypeError) as exc:
                    tile_errors.append("Instances.json cannot be validated: %s" % exc)

        tile_results.append({
            "name": name,
            "row": row,
            "column": column,
            "regions": list(tile.get("regions", [])),
            "region_export_policy": tile.get("region_export_policy"),
            "caves_enabled": bool(tile.get("caves_enabled", manifest.get("caves_enabled", True))),
            "environment_enabled": bool(tile.get("environment_enabled", False)),
            "environment_instance_count": int(tile.get("environment_instance_count", 0)),
            "valid": not tile_errors,
            "errors": tile_errors,
            "sample_count": samples,
        })
        errors.extend("%s: %s" % (name, item) for item in tile_errors)

    hydrology_relative = manifest.get("hydrology_package")
    hydrology_result = None
    if hydrology_relative:
        try:
            hydrology_path = _safe_package_path(root, hydrology_relative)
            if not os.path.isfile(hydrology_path):
                raise ValueError("hydrology package manifest is missing")
            with open(hydrology_path, "r", encoding="utf-8") as stream:
                hydrology = json.load(stream)
            mesh_files = []
            for chunk in hydrology.get("chunks", []):
                for lod in chunk.get("lods", {}).values():
                    relative = lod.get("file")
                    path = _safe_package_path(os.path.dirname(hydrology_path), relative)
                    if not os.path.isfile(path):
                        errors.append("Hydrology mesh file is missing: " + str(relative))
                        continue
                    size = os.path.getsize(path)
                    with open(path, "rb") as stream:
                        header = stream.read(20)
                    if len(header) != 20:
                        errors.append("Hydrology mesh file has a truncated header: " + str(relative))
                    else:
                        magic, version, vertex_count, triangle_count = struct.unpack("<8sIII", header)
                        record_size = 23 if version == 2 else 15 if version == 1 else 0
                        expected_size = 20 + vertex_count * record_size + triangle_count * 12
                        if magic != b"RBLXMESH" or not record_size or size != expected_size:
                            errors.append("Hydrology mesh binary has an invalid header or byte length: " + str(relative))
                    mesh_files.append(relative)
                    checked_files.append({
                        "path": os.path.relpath(path, root).replace("\\", "/"),
                        "bytes": size,
                    })
            hydrology_result = {
                "chunk_count": len(hydrology.get("chunks", [])),
                "feature_kinds": list(hydrology.get("feature_kinds", [])),
                "mesh_payload_bytes": int(hydrology.get("mesh_payload_bytes", 0)),
                "mesh_files": mesh_files,
                "valid": not any("Hydrology" in item for item in errors),
            }
        except (OSError, ValueError, TypeError) as exc:
            errors.append("Hydrology package cannot be validated: %s" % exc)

    mesh_package = None
    for relative_directory in ("MeshChunks", "."):
        candidate_directory = root if relative_directory == "." else os.path.join(root, relative_directory)
        if os.path.isfile(os.path.join(candidate_directory, "MeshPackage.json")):
            mesh_package = audit_mesh_chunk_package(candidate_directory)
            if mesh_package:
                errors.extend(
                    "MeshPackage: " + item for item in mesh_package.get("errors", [])
                )
                if mesh_package.get("warnings"):
                    warnings.extend(
                        "MeshPackage: " + item for item in mesh_package["warnings"]
                    )
            break

    if not tiles:
        errors.append("The package contains no exported terrain tiles")
    valid = not errors
    status = "ERROR" if errors else "PARTIAL" if warnings else "PASS"
    return {
        "status": status,
        "valid": valid,
        "errors": errors,
        "warnings": warnings,
        "expected_tile_count": len(expected_names) if expected_names else len(tiles),
        "exported_tile_count": len(tiles),
        "expected_tiles_with_metadata": len(expected_tiles),
        "missing_tile_names": missing_entries,
        "intentionally_unselected_tile_names": intentionally_unselected,
        "checked_file_count": len(checked_files),
        "checked_files": checked_files,
        "tiles": tile_results,
        "hydrology": hydrology_result,
        "mesh_package": mesh_package,
    }


def write_export_artifacts(output_dir, manifest, audit, estimate,
                           region_specs=None, water_manifest_path=None):
    """Write the machine-readable report and Studio handoff manifest."""
    root = os.path.abspath(output_dir)
    tiles = list(manifest.get("tiles", []))
    region_specs = list(region_specs or [])
    report = {
        "format": "RBLX Terrain Studio Export Report",
        "format_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "status": audit["status"],
        "valid": audit["valid"],
        "world": {
            "width_studs": manifest.get("world_width_studs"),
            "depth_studs": manifest.get("world_depth_studs"),
            "origin_x_studs": manifest.get("world_origin_x_studs"),
            "origin_z_studs": manifest.get("world_origin_z_studs"),
            "sea_level_y_studs": manifest.get("sea_level_y_studs"),
            "seed": manifest.get("seed"),
        },
        "coverage": {
            "expected_tiles": manifest.get("expected_tile_count", len(tiles)),
            "selected_tiles": len(manifest.get("selected_tile_names", [])),
            "exported_tiles": len(tiles),
            "partial_export": bool(manifest.get("partial_export", False)),
            "missing_tiles": audit.get("missing_tile_names", []),
        },
        "features": {
            "caves_and_overhangs": bool(manifest.get("caves_enabled", True)),
            "environment_instances": bool(manifest.get("environment_generation_enabled", False)),
            "water_geometry": bool(water_manifest_path),
            "region_count": len(region_specs),
            "region_settings": manifest.get("region_export_settings", []),
        },
        "material_compatibility": manifest.get("material_compatibility", {}),
        "mesh_package_payload": (
            {
                "mesh_bytes": audit["mesh_package"].get("mesh_payload_bytes", 0),
                "texture_bytes": audit["mesh_package"].get("texture_payload_bytes", 0),
                "total_bytes": audit["mesh_package"].get("total_payload_bytes", 0),
                "chunk_count": audit["mesh_package"].get("chunk_count", 0),
            }
            if audit.get("mesh_package") else None
        ),
        "estimate": estimate,
        "integrity": audit,
        "errors": audit.get("errors", []),
        "warnings": audit.get("warnings", []),
    }
    report_path = os.path.join(root, "ExportReport.json")
    with open(report_path, "w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")

    handoff_tiles = []
    for tile in tiles:
        files = [
            "Height.raw16", "Colormap.raw24", "Height.json",
            "palette.json", "Biome.raw8", "Geology.json",
        ]
        handoff_tiles.append({
            "name": tile["name"],
            "row": tile["row"],
            "column": tile["column"],
            "folder": tile["name"],
            "origin": {
                "x_studs": tile["origin_x_studs"],
                "z_studs": tile["origin_z_studs"],
            },
            "size": {
                "x_studs": tile["width_studs"],
                "z_studs": tile["depth_studs"],
            },
            "files": files,
            "studio_instructions": tile["studio_instructions"],
            "instances_manifest": tile.get("instances_manifest"),
            "environment_instance_count": tile.get("environment_instance_count", 0),
        })

    mesh_package_relative = None
    mesh_directory = os.path.join(root, "MeshChunks")
    if os.path.isfile(os.path.join(mesh_directory, "MeshPackage.json")):
        mesh_package_relative = "MeshChunks/MeshPackage.json"
    elif os.path.isfile(os.path.join(root, "MeshPackage.json")):
        mesh_package_relative = "MeshPackage.json"
    import_order = []
    orientation_files = [
        "OrientationTest/Height_L_Test.png",
        "OrientationTest/Colormap_L_Test.png",
    ]
    if all(os.path.isfile(os.path.join(root, value)) for value in orientation_files):
        import_order.append({
            "step": len(import_order) + 1,
            "action": "Validate orientation",
            "files": orientation_files,
            "note": "Import the L fixture once before production tiles and confirm its southwest orientation.",
        })
    import_order.append({
        "step": len(import_order) + 1,
        "action": "Write native voxel terrain",
        "tiles": handoff_tiles,
        "note": "Select the six matching files listed for each tile in the RBLX Terrain Studio companion.",
    })
    if any(tile.get("instances_manifest") for tile in handoff_tiles):
        import_order.append({
            "step": len(import_order) + 1,
            "action": "Place environment instances",
            "asset_catalog": manifest.get("environment_asset_catalog"),
            "asset_folder": manifest.get("environment_asset_folder"),
            "tiles": [
                {
                    "name": tile["name"],
                    "manifest": tile["instances_manifest"],
                    "instance_count": tile.get("environment_instance_count", 0),
                }
                for tile in handoff_tiles if tile.get("instances_manifest")
            ],
            "note": "Select each listed Instances.json and provide the referenced templates under ServerStorage/RBLXTerrainAssets.",
        })
    handoff = {
        "format": "RBLX Terrain Studio Handoff",
        "format_version": 1,
        "status": audit["status"],
        "terrain_package": "package.json",
        "export_report": "ExportReport.json",
        "partial_export": bool(manifest.get("partial_export", False)),
        "expected_tile_count": manifest.get("expected_tile_count", len(tiles)),
        "exported_tile_count": len(tiles),
        "missing_tile_names": audit.get("missing_tile_names", []),
        "import_order": import_order,
        "mesh_package": mesh_package_relative,
        "mesh_package_note": (
            "Select the mesh MeshPackage.json, every referenced .meshbin file and every referenced .rgba texture sidecar."
            if mesh_package_relative else "No separate custom MeshPart package was found."
        ),
        "hydrology_package": water_manifest_path,
        "hydrology_note": (
            "Select the hydrology MeshPackage.json and every referenced mesh binary in the companion; "
            "water surfaces are non-collidable and lake islands are collidable."
            if water_manifest_path else "No water geometry was included in this export."
        ),
        "tiles": handoff_tiles,
    }
    if water_manifest_path:
        handoff["import_order"].append({
            "step": len(handoff["import_order"]) + 1,
            "action": "Place water and waterfall mesh features",
            "manifest": water_manifest_path,
            "note": "Select the manifest and every referenced mesh binary in the RBLX Terrain Studio companion.",
        })
    if mesh_package_relative:
        handoff["import_order"].append({
            "step": len(handoff["import_order"]) + 1,
            "action": "Place custom terrain MeshPart chunks",
            "manifest": mesh_package_relative,
            "note": "Select the manifest, every referenced mesh binary and every RGBA texture sidecar.",
        })
    handoff_path = os.path.join(root, "StudioHandoff.json")
    with open(handoff_path, "w", encoding="utf-8") as stream:
        json.dump(handoff, stream, indent=2, allow_nan=False)
        stream.write("\n")

    text_path = os.path.join(root, "ExportReport.txt")
    with open(text_path, "w", encoding="utf-8") as stream:
        stream.write("RBLX TERRAIN STUDIO EXPORT REPORT\n")
        stream.write("Status: %s\n" % audit["status"])
        stream.write("Terrain tiles: %d / %d expected\n" % (
            len(tiles), manifest.get("expected_tile_count", len(tiles))
        ))
        stream.write("Checked files: %d\n" % audit.get("checked_file_count", 0))
        stream.write("Estimated package payload: %.2f MiB (uncompressed planning estimate)\n" % estimate["estimated_package_mib"])
        stream.write("Estimated peak active-tile working memory: %.2f MiB\n" % estimate["estimated_peak_working_mib"])
        if water_manifest_path:
            stream.write("Water package: %s\n" % water_manifest_path)
        if audit.get("errors"):
            stream.write("\nERRORS\n")
            for item in audit["errors"]:
                stream.write("- %s\n" % item)
        if audit.get("warnings"):
            stream.write("\nWARNINGS\n")
            for item in audit["warnings"]:
                stream.write("- %s\n" % item)
        stream.write("\nStudio handoff: StudioHandoff.json\n")
    return {
        "report": os.path.relpath(report_path, root).replace("\\", "/"),
        "report_text": os.path.relpath(text_path, root).replace("\\", "/"),
        "studio_handoff": os.path.relpath(handoff_path, root).replace("\\", "/"),
    }
