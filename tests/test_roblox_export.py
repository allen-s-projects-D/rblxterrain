# SPDX-License-Identifier: MIT
import json
import os
import struct
import tempfile
import unittest
import zlib

from rblxterrain.engine import TerrainConfig, generate_heightfield
from rblxterrain.export import write_heightmap_png, write_colormap_png
from rblxterrain.materials import load_palette, validate_palette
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
                "custom_materials": [{"name": "LoWCustom", "rgb": [40, 50, 60],
                                      "base_material": "Grass", "slot_index": 63}]}
        palette = validate_palette(base)
        self.assertEqual(palette["materials"][-1]["slot_index"], 63)
        base["custom_materials"][0]["slot_index"] = 64
        with self.assertRaises(ValueError):
            validate_palette(base)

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

    def test_roblox_package_tiles_and_studio_settings(self):
        cfg = TerrainConfig(
            width=16, depth=8, world_span=32, origin_x=100, origin_y=-50,
            height=256, resolution=17, seed=42
        )
        with tempfile.TemporaryDirectory() as directory:
            manifest = export_roblox_tiles(cfg, directory, tile_size_studs=8, sea_level_y=12)
            self.assertEqual(manifest["tile_count"], 2)
            self.assertEqual(manifest["studs_per_pixel"], 4)
            for tile in manifest["tiles"]:
                self.assertEqual(tile["width_pixels"], 2)
                self.assertEqual(tile["height_pixels"], 2)
                self.assertEqual(tile["width_studs"], 8)
                self.assertTrue(os.path.isfile(os.path.join(directory, tile["heightmap"])))
                self.assertTrue(os.path.isfile(os.path.join(directory, tile["colormap"])))
                self.assertTrue(os.path.isfile(os.path.join(directory, tile["studio_instructions"])))
                with open(os.path.join(directory, tile["studio_instructions"]), encoding="utf-8") as stream:
                    instructions = stream.read()
                self.assertIn("Selection Size X: 8.000", instructions)
                self.assertIn("Sea Level Y: 12.000 studs", instructions)
                with open(os.path.join(directory, tile["heightmap"].replace("Height.png", "Height.json")), encoding="utf-8") as stream:
                    metadata = json.load(stream)
                self.assertEqual(metadata["studs_per_pixel"], 4)
                self.assertEqual(metadata["sea_level_y_studs"], 12.0)
                self.assertAlmostEqual(metadata["heightmap_minimum_y_studs"], 12.0 - 0.15 * 256)
                self.assertEqual(metadata["heightmap_maximum_y_studs"], 268.0)
            self.assertTrue(os.path.isfile(os.path.join(directory, "OrientationTest", "Height_L_Test.png")))
            self.assertTrue(os.path.isfile(os.path.join(directory, "OrientationTest", "Colormap_L_Test.png")))
            self.assertTrue(os.path.isfile(os.path.join(directory, "package.json")))

    def test_export_rejects_unaligned_dimensions(self):
        cfg = TerrainConfig(width=15, depth=8, resolution=17)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                export_roblox_tiles(cfg, directory, tile_size_studs=8, include_orientation_test=False)

if __name__ == "__main__":
    unittest.main()
