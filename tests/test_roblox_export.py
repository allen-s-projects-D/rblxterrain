# SPDX-License-Identifier: MIT
import json
import os
import struct
import tempfile
import unittest
import zlib

from rblxterrain.engine import TerrainConfig, generate_heightfield
from rblxterrain.export import (write_heightmap_png, write_heightmap_png_8bit, write_colormap_png,
                                write_heightmap_raw16, write_material_colormap_from_fields,
                                write_material_raw24_from_fields, write_biome_raw8)
from rblxterrain.materials import (load_palette, validate_palette, classify_material_grid,
                                    palette_color_linear, paint_color_grid_to_material_names)
from rblxterrain.roblox_package import export_roblox_tiles

def decode_png(path):
    with open(path, "rb") as stream:
        data = stream.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("Invalid PNG signature")
    offset = 8
    idat = bytearray()
    header = None
    while offset < len(data):
        size = struct.unpack(">I", data[offset:offset+4])[0]
        kind = data[offset+4:offset+8]
        payload = data[offset+8:offset+8+size]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", payload)
        elif kind == b"IDAT":
            idat.extend(payload)
        elif kind == b"IEND":
            break
        offset += 12 + size
    return header, zlib.decompress(bytes(idat))

class RobloxExportTests(unittest.TestCase):
    def test_heightmap_is_16_bit_fixed_range_and_north_up(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "Height.png")
            grid = [[0.0, 0.5], [0.75, 1.0]]
            write_heightmap_png(path, grid, minimum=0.0, maximum=1.0)
            header, pixels = decode_png(path)
            self.assertEqual(header[:4], (2, 2, 16, 0))
            self.assertEqual(pixels[0], 0)
            self.assertEqual(struct.unpack(">HH", pixels[1:5]), (49151, 65535))
            self.assertEqual(struct.unpack(">HH", pixels[6:10]), (0, 32768))

    def test_8bit_heightmap_fallback_uses_same_fixed_elevation_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "Height8.png")
            grid = [[-0.15, 0.0], [0.5, 1.0]]
            write_heightmap_png_8bit(
                path, grid, minimum=-15.0, maximum=100.0,
                value_scale=100.0, value_offset=0.0
            )
            header, pixels = decode_png(path)
            self.assertEqual(header[:4], (2, 2, 8, 0))
            self.assertEqual(pixels[0], 0)
            self.assertEqual(list(pixels[1:3]), [144, 255])
            self.assertEqual(list(pixels[4:6]), [0, 33])

    def test_colormap_uses_exact_rgb_bytes_and_no_color_profile_chunks(self):
        palette = load_palette()
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "Colormap.png")
            write_colormap_png(path, [["Grass", "Rock"], ["Sand", "Snow"]], palette)
            header, pixels = decode_png(path)
            self.assertEqual(header[:4], (2, 2, 8, 2))
            self.assertEqual(pixels[0], 0)
            self.assertEqual(list(pixels[1:7]), list(palette["materials"][17]["rgb"] + palette["materials"][20]["rgb"]))
            self.assertEqual(list(pixels[7:13]), list(palette["materials"][8]["rgb"] + palette["materials"][15]["rgb"]))

    def test_default_palette_has_unique_materials_and_rgb_keys(self):
        palette = load_palette()
        names = [entry["name"] for entry in palette["materials"]]
        colors = [entry["rgb"] for entry in palette["materials"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(colors), len(set(colors)))
        self.assertEqual(len(palette["materials"]), 23)

    def test_custom_palette_slots_respect_expanded_terrain_index_range(self):
        base = {"materials": [{"name": "Grass", "rgb": [10, 20, 30]}],
                "custom_materials": [{"name": "CustomTestMaterial", "rgb": [40, 50, 60],
                                      "base_material": "Grass", "slot_index": 63}]}
        palette = validate_palette(base)
        self.assertEqual(palette["materials"][-1]["slot_index"], 63)
        base["custom_materials"][0]["slot_index"] = 22
        with self.assertRaises(ValueError):
            validate_palette(base)
        base["custom_materials"][0]["slot_index"] = 64
        with self.assertRaises(ValueError):
            validate_palette(base)

    def test_stock_palette_contains_exact_roblox_rgb_keys(self):
        expected = {
            "Air": (255, 255, 255), "Asphalt": (115, 123, 107),
            "Basalt": (30, 30, 37), "Brick": (138, 86, 62),
            "Cobblestone": (132, 123, 90), "Concrete": (127, 102, 63),
            "CrackedLava": (232, 156, 74), "Glacier": (101, 176, 234),
            "Grass": (106, 127, 63), "Ground": (102, 92, 59),
            "Ice": (129, 194, 224), "LeafyGrass": (115, 132, 74),
            "Limestone": (206, 173, 148), "Mud": (58, 46, 36),
            "Pavement": (148, 148, 140), "Rock": (102, 108, 111),
            "Salt": (198, 189, 181), "Sand": (143, 126, 95),
            "Sandstone": (137, 90, 71), "Slate": (63, 127, 107),
            "Snow": (195, 199, 218), "WoodPlanks": (139, 109, 79),
            "Water": (12, 84, 92),
        }
        palette = load_palette()
        actual = {entry["name"]: tuple(entry["rgb"]) for entry in palette["materials"]}
        self.assertEqual(actual, expected)

    def test_linear_paint_quantization_matches_exact_srgb_palette_keys(self):
        palette = load_palette()
        colors = [[palette_color_linear(entry) + (1.0,)] for entry in palette["materials"]]
        result = paint_color_grid_to_material_names(colors, palette)
        actual = [str(result[index][0]) for index in range(len(colors))]
        expected = [entry["name"] for entry in palette["materials"]]
        self.assertEqual(actual, expected)

    def test_palette_rejects_non_integer_rgb_and_non_solid_custom_bases(self):
        with self.assertRaisesRegex(ValueError, "integer bytes"):
            validate_palette({"materials": [
                {"name": "Mud", "enum": "Mud", "rgb": [58.5, 46, 36]}
            ]})
        base = load_palette()
        base["custom_materials"] = [{
            "name": "AirBasedVariant", "rgb": [10, 11, 12],
            "slot_index": 23, "base_material": "Air"
        }]
        with self.assertRaisesRegex(ValueError, "solid stock terrain"):
            validate_palette(base)

    def test_auto_material_classification_falls_back_to_solid_custom_palette_entry(self):
        palette = validate_palette({"materials": [
            {"name": "Air", "enum": "Air", "rgb": [255, 255, 255]},
            {"name": "Mud", "enum": "Mud", "rgb": [58, 46, 36]},
        ]})
        result = classify_material_grid([[0.4, 0.7]], [[0.0, 0.8]], palette)
        self.assertEqual(result, [["Mud", "Mud"]])

    def test_paint_quantizer_rejects_non_finite_components(self):
        palette = load_palette()
        with self.assertRaisesRegex(ValueError, "non-finite"):
            paint_color_grid_to_material_names([[(float("nan"), 0.0, 0.0, 1.0)]], palette)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            paint_color_grid_to_material_names([[(0.0, float("inf"), 0.0, 1.0)]], palette)

    def test_palette_rejects_duplicate_rgb_keys(self):
        with self.assertRaises(ValueError):
            validate_palette({"materials": [
                {"name": "One", "rgb": [1, 2, 3]},
                {"name": "Two", "rgb": [1, 2, 3]}
            ]})

    def test_rectangular_numpy_or_python_generation_uses_pixel_centers(self):
        cfg = TerrainConfig(width=16, depth=8, world_span=64, resolution=(4, 2), sample_spacing=4)
        grid = generate_heightfield(cfg)
        self.assertEqual(len(grid), 2)
        self.assertEqual(len(grid[0]), 4)

    def test_biome_raw8_is_top_down_and_validates_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "Biome.raw8")
            write_biome_raw8(path, [[1, 2], [3, 4]])
            with open(path, "rb") as stream:
                self.assertEqual(stream.read(), bytes([3, 4, 1, 2]))
            with self.assertRaisesRegex(ValueError, "unsigned bytes"):
                write_biome_raw8(path, [[1, 2], [3, 256]])

    def test_roblox_package_tiles_and_studio_settings(self):
        cfg = TerrainConfig(
            width=16, depth=8, world_span=32, origin_x=100, origin_y=-52,
            height=256, resolution=17, seed=42
        )
        with tempfile.TemporaryDirectory() as directory:
            manifest = export_roblox_tiles(cfg, directory, tile_size_studs=8, sea_level_y=12)
            self.assertEqual(manifest["tile_count"], 2)
            self.assertEqual(manifest["studs_per_pixel"], 4)
            self.assertEqual(manifest["heightmap_primary_encoding"], "16-bit grayscale PNG")
            self.assertEqual(manifest["format_version"], 2)
            self.assertTrue(manifest["environment_generation_enabled"])
            self.assertEqual(manifest["environment_instances_file"], "per-tile Instances.json")
            self.assertEqual(manifest["environment_asset_catalog"], "EnvironmentAssets.json")
            self.assertTrue(os.path.isfile(os.path.join(directory, "EnvironmentAssets.json")))
            self.assertEqual(manifest["biome_model"], "world-coordinate temperature-moisture-elevation-slope-v1")
            self.assertEqual(
                manifest["heightmap_compatibility_fallback"],
                "8-bit grayscale PNG with identical world elevation bounds",
            )
            for tile in manifest["tiles"]:
                self.assertEqual(tile["width_pixels"], 2)
                self.assertEqual(tile["height_pixels"], 2)
                self.assertEqual(tile["width_studs"], 8)
                self.assertTrue(os.path.isfile(os.path.join(directory, tile["heightmap"])))
                self.assertTrue(os.path.isfile(os.path.join(directory, tile["heightmap_8bit_fallback"])))
                self.assertTrue(os.path.isfile(os.path.join(directory, tile["colormap"])))
                self.assertTrue(os.path.isfile(os.path.join(directory, tile["biome_raw8"])))
                self.assertTrue(os.path.isfile(os.path.join(directory, tile["geology_json"])))
                self.assertIn("instances_manifest", tile)
                instances_path = os.path.join(directory, tile["instances_manifest"])
                self.assertTrue(os.path.isfile(instances_path))
                with open(instances_path, encoding="utf-8") as stream:
                    instances = json.load(stream)
                self.assertEqual(instances["format_version"], 2)
                self.assertEqual(instances["tile"]["name"], tile["name"])
                self.assertEqual(instances["tile"]["origin_x_studs"], tile["origin_x_studs"])
                self.assertEqual(instances["tile"]["origin_z_studs"], tile["origin_z_studs"])
                self.assertEqual(instances["tile"]["width_studs"], tile["width_studs"])
                self.assertEqual(instances["tile"]["depth_studs"], tile["depth_studs"])
                self.assertEqual(len(instances["instances"]), tile["environment_instance_count"])
                self.assertEqual(instances["generation"]["counts"], tile["environment_counts"])
                self.assertTrue(instances["generation"]["collision"]["enabled"])
                self.assertTrue(instances["generation"]["ecology"]["enabled"])
                self.assertEqual(instances["generation"]["lod"]["model_level_of_detail"], "SLIM")
                with open(os.path.join(directory, tile["biome_raw8"]), "rb") as stream:
                    biome_bytes = stream.read()
                self.assertEqual(len(biome_bytes), tile["width_pixels"] * tile["height_pixels"])
                self.assertTrue(set(biome_bytes).issubset(set(range(1, 10))))
                with open(os.path.join(directory, tile["geology_json"]), encoding="utf-8") as stream:
                    geology = json.load(stream)
                self.assertEqual(geology["format_version"], 1)
                self.assertIn("GRASSLAND", geology["strata_profiles"])
                self.assertIn("cave_segments", geology)
                self.assertIn("overhangs", geology)
                instructions_path = os.path.join(directory, tile["studio_instructions"])
                self.assertTrue(os.path.isfile(instructions_path))
                with open(instructions_path, encoding="utf-8") as stream:
                    instructions = stream.read()
                self.assertIn("Height.raw16", instructions)
                self.assertIn("Biome.raw8", instructions)
                self.assertIn("Geology.json", instructions)
                self.assertIn("surface-only", instructions)
                with open(os.path.join(directory, tile["studio_instructions"]), encoding="utf-8") as stream:
                    instructions = stream.read()
                self.assertIn("Selection Size X: 8.000", instructions)
                self.assertIn("Selection Size Y: 294.400", instructions)
                self.assertIn("Selection Position Y: 120.800", instructions)
                self.assertIn("Black = -26.400 studs", instructions)
                self.assertIn("White = 268.000 studs", instructions)
                self.assertIn("Height8.png", instructions)
                self.assertIn("Sea Level Y: 12.000 studs", instructions)
                with open(os.path.join(directory, tile["heightmap"].replace("Height.png", "Height.json")), encoding="utf-8") as stream:
                    metadata = json.load(stream)
                self.assertEqual(metadata["studs_per_pixel"], 4)
                self.assertEqual(metadata["sea_level_y_studs"], 12.0)
                self.assertAlmostEqual(metadata["heightmap_minimum_y_studs"], 12.0 - 0.15 * 256)
                self.assertEqual(metadata["heightmap_maximum_y_studs"], 268.0)
            self.assertTrue(os.path.isfile(os.path.join(directory, "OrientationTest", "Height_L_Test.png")))
            self.assertTrue(os.path.isfile(os.path.join(directory, "OrientationTest", "Height_L_Test_8bit.png")))
            self.assertTrue(os.path.isfile(os.path.join(directory, "OrientationTest", "Colormap_L_Test.png")))
            with open(os.path.join(directory, "OrientationTest", "Studio_L_Test.txt"), encoding="utf-8") as stream:
                orientation_instructions = stream.read()
            self.assertIn("Selection Size Y: 64.000", orientation_instructions)
            self.assertIn("Selection Position Y: 32.000", orientation_instructions)
            self.assertTrue(os.path.isfile(os.path.join(directory, "package.json")))

    def test_raw_height_stream_matches_png_pixel_encoding(self):
        with tempfile.TemporaryDirectory() as directory:
            png_path = os.path.join(directory, "Height.png")
            raw_path = os.path.join(directory, "Height.raw16")
            grid = [[-0.15, 0.0, 0.25], [0.5, 0.75, 1.0]]
            write_heightmap_png(png_path, grid, minimum=-15.0, maximum=100.0, value_scale=100, value_offset=0)
            write_heightmap_raw16(raw_path, grid, minimum=-15.0, maximum=100.0, value_scale=100, value_offset=0)
            header, png_pixels = decode_png(png_path)
            stride = header[0] * 2
            png_samples = b"".join(
                png_pixels[row * (stride + 1) + 1:(row + 1) * (stride + 1)]
                for row in range(header[1])
            )
            self.assertEqual(open(raw_path, "rb").read(), png_samples)

    def test_export_works_with_palette_without_grass(self):
        palette = {"materials": [
            {"name": "Air", "enum": "Air", "rgb": [255, 255, 255]},
            {"name": "Mud", "enum": "Mud", "rgb": [58, 46, 36]}
        ]}
        with tempfile.TemporaryDirectory() as directory:
            png_path = os.path.join(directory, "Colormap.png")
            raw_path = os.path.join(directory, "Colormap.raw24")
            heights = [[0.2, 0.4], [0.6, 0.8]]
            slopes = [[0.0, 0.1], [0.2, 0.3]]
            write_material_colormap_from_fields(png_path, heights, slopes, validate_palette(palette))
            write_material_raw24_from_fields(raw_path, heights, slopes, validate_palette(palette))
            header, png_pixels = decode_png(png_path)
            stride = header[0] * 3
            png_samples = b"".join(
                png_pixels[row * (stride + 1) + 1:(row + 1) * (stride + 1)]
                for row in range(header[1])
            )
            self.assertEqual(open(raw_path, "rb").read(), png_samples)
            self.assertEqual(png_pixels[1:7], bytes([58, 46, 36, 58, 46, 36]))

    def test_export_tile_layout_is_invariant_for_heights_erosion_sculpt_and_materials(self):
        cfg = TerrainConfig(
            width=16, depth=16, world_span=32, origin_x=100, origin_y=-52,
            height=256, resolution=17, seed=42,
            erosion_iterations=24, river_strength=0.02, thermal_iterations=1,
        )
        sculpt = [[0.0 for _ in range(5)] for _ in range(5)]
        sculpt[2][2] = 24.0
        sculpt[4][0] = -8.0
        painted = [
            ["Grass", "Grass", "Rock", "Rock", "Snow"],
            ["Sand", "Grass", "Rock", "Snow", "Snow"],
            ["Sand", "Mud", "Mud", "Snow", "Snow"],
            ["Grass", "Sand", "Mud", "Rock", "Snow"],
            ["Snow", "Rock", "Grass", "Sand", "Mud"],
        ]

        def export(tile_size, name, painted_grid):
            root = os.path.join(directory, name)
            manifest = export_roblox_tiles(
                cfg, root, tile_size_studs=tile_size, sea_level_y=12,
                include_orientation_test=False,
                painted_material_grid=painted_grid,
                sculpt_delta_grid=sculpt,
            )
            return root, manifest

        def assemble_tiles(root, tiles, file_key, bytes_per_pixel):
            by_position = {(tile["row"], tile["column"]): tile for tile in tiles}
            rows = max(tile["row"] for tile in tiles) + 1
            cols = max(tile["column"] for tile in tiles) + 1
            output = bytearray()
            for tile_row in reversed(range(rows)):
                first = by_position[(tile_row, 0)]
                tile_height = first["height_pixels"]
                for image_row in range(tile_height):
                    for tile_col in range(cols):
                        tile = by_position[(tile_row, tile_col)]
                        payload = open(os.path.join(root, tile[file_key]), "rb").read()
                        row_bytes = tile["width_pixels"] * bytes_per_pixel
                        start = image_row * row_bytes
                        output.extend(payload[start:start + row_bytes])
            return bytes(output)

        with tempfile.TemporaryDirectory() as directory:
            split_root, split_manifest = export(8, "split", painted)
            full_root, full_manifest = export(16, "full", painted)
            self.assertEqual(split_manifest["tile_count"], 4)
            self.assertEqual(full_manifest["tile_count"], 1)
            full_tile = full_manifest["tiles"][0]
            full_height = open(os.path.join(full_root, full_tile["height_raw16"]), "rb").read()
            full_color = open(os.path.join(full_root, full_tile["colormap_raw24"]), "rb").read()
            self.assertEqual(assemble_tiles(split_root, split_manifest["tiles"], "height_raw16", 2), full_height)
            self.assertEqual(assemble_tiles(split_root, split_manifest["tiles"], "colormap_raw24", 3), full_color)
            self.assertTrue(full_manifest["sculpted_elevation_applied"])

            base_root = os.path.join(directory, "base")
            base_manifest = export_roblox_tiles(
                cfg, base_root, tile_size_studs=16, sea_level_y=12,
                include_orientation_test=False,
            )
            base_height = open(os.path.join(base_root, base_manifest["tiles"][0]["height_raw16"]), "rb").read()
            self.assertNotEqual(base_height, full_height, "Sculpt offsets must affect the exported height samples")

            # Automatic material classes must also be independent of tile borders.
            split_auto_root = os.path.join(directory, "split_auto")
            full_auto_root = os.path.join(directory, "full_auto")
            split_auto = export_roblox_tiles(
                cfg, split_auto_root, tile_size_studs=8, sea_level_y=12,
                include_orientation_test=False, sculpt_delta_grid=sculpt,
            )
            full_auto = export_roblox_tiles(
                cfg, full_auto_root, tile_size_studs=16, sea_level_y=12,
                include_orientation_test=False, sculpt_delta_grid=sculpt,
            )
            auto_full = open(os.path.join(full_auto_root, full_auto["tiles"][0]["colormap_raw24"]), "rb").read()
            auto_split = assemble_tiles(split_auto_root, split_auto["tiles"], "colormap_raw24", 3)
            self.assertEqual(auto_split, auto_full)
            biome_full = open(os.path.join(full_auto_root, full_auto["tiles"][0]["biome_raw8"]), "rb").read()
            biome_split = assemble_tiles(split_auto_root, split_auto["tiles"], "biome_raw8", 1)
            self.assertEqual(biome_split, biome_full)


    def test_environment_export_can_be_disabled_without_sidecars(self):
        cfg = TerrainConfig(width=8, depth=8, world_span=32, resolution=17, seed=42)
        with tempfile.TemporaryDirectory() as directory:
            manifest = export_roblox_tiles(
                cfg, directory, tile_size_studs=8,
                include_orientation_test=False, environment_enabled=False,
            )
            self.assertFalse(manifest["environment_generation_enabled"])
            self.assertIsNone(manifest["environment_asset_catalog"])
            self.assertNotIn("instances_manifest", manifest["tiles"][0])
            self.assertFalse(os.path.exists(os.path.join(directory, "EnvironmentAssets.json")))
            self.assertFalse(os.path.exists(os.path.join(directory, manifest["tiles"][0]["name"], "Instances.json")))

    def test_environment_manifests_are_invariant_to_export_tile_layout(self):
        cfg = TerrainConfig(
            width=64, depth=64, world_span=128, resolution=17, seed=83,
            origin_x=0, origin_y=0, height=300,
        )
        options = dict(
            tree_density=1.0, rock_density=0.55, vegetation_density=0.3,
            tree_spacing_studs=16.0, rock_spacing_studs=12.0,
            vegetation_spacing_studs=8.0, environment_max_instances_per_tile=0,
        )
        with tempfile.TemporaryDirectory() as directory:
            full_root = os.path.join(directory, "full")
            split_root = os.path.join(directory, "split")
            full = export_roblox_tiles(
                cfg, full_root, tile_size_studs=64,
                include_orientation_test=False, **options
            )
            split = export_roblox_tiles(
                cfg, split_root, tile_size_studs=32,
                include_orientation_test=False, **options
            )
            full_instances = json.load(open(
                os.path.join(full_root, full["tiles"][0]["instances_manifest"]),
                encoding="utf-8"
            ))["instances"]
            split_instances = []
            for tile in split["tiles"]:
                with open(os.path.join(split_root, tile["instances_manifest"]), encoding="utf-8") as stream:
                    split_instances.extend(json.load(stream)["instances"])
            full_by_id = {item["id"]: item for item in full_instances}
            split_by_id = {item["id"]: item for item in split_instances}
            self.assertGreater(len(full_instances), 0, "The fixture should produce environment placements")
            self.assertEqual(set(full_by_id), set(split_by_id))
            self.assertEqual(full_by_id, split_by_id)

    def test_export_rejects_unaligned_world_origin(self):
        cfg = TerrainConfig(width=16, depth=8, world_span=32, origin_x=0, origin_y=2)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "align to the 4-stud"):
                export_roblox_tiles(cfg, directory, tile_size_studs=8, include_orientation_test=False)

    def test_export_rejects_unaligned_dimensions(self):
        cfg = TerrainConfig(width=15, depth=8, resolution=17)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                export_roblox_tiles(cfg, directory, tile_size_studs=8, include_orientation_test=False)

    def test_painted_biomes_and_authored_cave_paths_survive_tiling(self):
        cfg = TerrainConfig(
            width=16, depth=8, world_span=32, origin_x=100, origin_y=-52,
            height=256, resolution=(17, 9), seed=42,
        )
        biome_paint = [
            [1 if column < 8 else 2 for column in range(17)]
            for _ in range(9)
        ]
        manual_caves = [{
            "start": [95.0, 24.0, -52.0],
            "end": [105.0, 24.0, -52.0],
            "radius": 4.0,
            "network": "hand-authored",
            "authored": True,
        }]
        material_paint = [["Snow" for _ in range(17)] for _ in range(9)]
        with tempfile.TemporaryDirectory() as directory:
            manifest = export_roblox_tiles(
                cfg, directory, tile_size_studs=8, sea_level_y=12,
                cave_count=0, overhang_density=0.0, environment_enabled=False,
                biome_paint_grid=biome_paint, manual_cave_segments=manual_caves,
                painted_material_grid=material_paint,
            )
            self.assertEqual(manifest["tile_count"], 2)
            for tile, expected_biome in zip(manifest["tiles"], (1, 2)):
                biome_path = os.path.join(directory, tile["biome_raw8"])
                with open(biome_path, "rb") as stream:
                    self.assertEqual(set(stream.read()), {expected_biome})
                palette = load_palette()
                material_name = "Grass" if expected_biome == 1 else "LeafyGrass"
                expected_rgb = tuple(next(item["rgb"] for item in palette["materials"] if item["name"] == material_name))
                color_bytes = open(os.path.join(directory, tile["colormap_raw24"]), "rb").read()
                actual_rgb = {tuple(color_bytes[index:index + 3]) for index in range(0, len(color_bytes), 3)}
                self.assertEqual(actual_rgb, {expected_rgb})
                geology_path = os.path.join(directory, tile["geology_json"])
                with open(geology_path, "r", encoding="utf-8") as stream:
                    geology = json.load(stream)
                manual = [segment for segment in geology["cave_segments"] if segment.get("authored")]
                self.assertEqual(len(manual), 1)
                self.assertEqual(geology["manual_cave_segment_count"], 1)
                self.assertEqual(manual[0]["network"], "hand-authored")
            with open(os.path.join(directory, manifest["tiles"][0]["geology_json"]), "r", encoding="utf-8") as stream:
                left = json.load(stream)
            with open(os.path.join(directory, manifest["tiles"][1]["geology_json"]), "r", encoding="utf-8") as stream:
                right = json.load(stream)
            left_manual = next(segment for segment in left["cave_segments"] if segment.get("authored"))
            right_manual = next(segment for segment in right["cave_segments"] if segment.get("authored"))
            self.assertAlmostEqual(left_manual["end"][0], 100.0)
            self.assertAlmostEqual(right_manual["start"][0], 100.0)


if __name__ == "__main__":
    unittest.main()
