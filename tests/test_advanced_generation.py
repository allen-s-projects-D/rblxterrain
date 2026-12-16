# SPDX-License-Identifier: MIT
import copy
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from rblxterrain.biomes import (
    BIOME_IDS, BIOME_PAINT_COLORS, build_biome_fields,
    biome_paint_grid_to_ids, apply_biome_id_overrides,
)
from rblxterrain.caves import (
    build_geology_features, add_tile_boundary_cave_connections,
    clip_cave_segments_to_rect,
)
from rblxterrain.strata import build_strata_profiles, material_for_depth, strata_layer_for_depth


PALETTE = {
    "rules": {"water_below": 0.015, "rock_slope_above": 0.56},
    "materials": [
        {"name": name, "rgb": [index, index, index]}
        for index, name in enumerate(
            ["Air", "Water", "Grass", "Ground", "Rock", "Snow", "Sand",
             "Mud", "LeafyGrass", "Basalt", "Sandstone", "Limestone", "CrackedLava"]
        )
    ],
}


class BiomeGenerationTests(unittest.TestCase):
    def test_biome_fields_have_matching_shapes_and_valid_palette_keys(self):
        heights = [[0.22 + x * 0.012 + y * 0.003 for x in range(17)] for y in range(13)]
        slopes = [[0.15 + (x % 4) * 0.08 for x in range(17)] for _ in range(13)]
        fields = build_biome_fields(
            heights, slopes, seed=42, world_span=256, origin_x=0, origin_z=0,
            width_studs=128, depth_studs=96, climate_profile="TEMPERATE",
            palette=PALETTE,
        )
        self.assertEqual(len(fields["biome_ids"]), 13)
        self.assertEqual(len(fields["materials"]), 13)
        valid_ids = set(BIOME_IDS.values())
        for row in fields["biome_ids"]:
            for value in row:
                self.assertIn(int(value), valid_ids)
        for row in fields["materials"]:
            for value in row:
                self.assertIn(value, {entry["name"] for entry in PALETTE["materials"]})

    def test_world_coordinate_climate_is_seam_consistent(self):
        rows, cols = 9, 9
        left_h = [[0.3 + x * 0.01 for x in range(cols)] for _ in range(rows)]
        right_h = [[0.3 + x * 0.01 for x in range(cols)] for _ in range(rows)]
        slopes = [[0.2 for _ in range(cols)] for _ in range(rows)]
        left = build_biome_fields(
            left_h, slopes, seed=17, world_span=256, origin_x=0, origin_z=0,
            width_studs=128, depth_studs=128, palette=PALETTE,
        )
        right = build_biome_fields(
            right_h, slopes, seed=17, world_span=256, origin_x=128, origin_z=0,
            width_studs=128, depth_studs=128, palette=PALETTE,
        )
        self.assertAlmostEqual(float(left["temperature"][4][-1]), float(right["temperature"][4][0]), places=6)
        self.assertAlmostEqual(float(left["moisture"][4][-1]), float(right["moisture"][4][0]), places=6)
        self.assertEqual(int(left["biome_ids"][4][-1]), int(right["biome_ids"][4][0]))

    def test_painted_biome_colors_decode_to_discrete_ids_and_auto(self):
        colors = [[BIOME_PAINT_COLORS[0], BIOME_PAINT_COLORS[1], BIOME_PAINT_COLORS[6]] for _ in range(3)]
        decoded = biome_paint_grid_to_ids(colors)
        self.assertEqual(decoded[1], [0, 1, 6])

    def test_manual_biome_overrides_update_ids_and_palette_materials(self):
        heights = [[0.4 for _ in range(3)] for _ in range(3)]
        slopes = [[0.1 for _ in range(3)] for _ in range(3)]
        fields = build_biome_fields(heights, slopes, world_span=128, width_studs=128,
                                    depth_studs=128, palette=PALETTE)
        overrides = [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
        apply_biome_id_overrides(fields, overrides, heights, slopes, PALETTE)
        self.assertEqual([[int(value) for value in row] for row in fields["biome_ids"]], overrides)
        self.assertEqual(fields["materials"][0][0], "Grass")
        self.assertEqual(fields["materials"][0][1], "LeafyGrass")
        self.assertEqual(fields["materials"][0][2], "Mud")
        self.assertEqual(fields["materials"][1][0], "Sand")
        self.assertEqual(fields["materials"][2][1], "Basalt")

    def test_biome_paint_rejects_non_finite_colors(self):
        with self.assertRaisesRegex(ValueError, "non-finite"):
            biome_paint_grid_to_ids([[(float("nan"), 0, 0, 1)] * 2 for _ in range(2)])

    def test_climate_offsets_are_bounded_and_affect_temperature(self):
        heights = [[0.25 for _ in range(5)] for _ in range(5)]
        slopes = [[0.1 for _ in range(5)] for _ in range(5)]
        base = build_biome_fields(heights, slopes, world_span=128, width_studs=128, depth_studs=128, palette=PALETTE)
        hot = build_biome_fields(heights, slopes, world_span=128, width_studs=128, depth_studs=128, temperature_offset=0.2, palette=PALETTE)
        self.assertGreater(float(hot["temperature"][2][2]), float(base["temperature"][2][2]))


class StrataTests(unittest.TestCase):
    def test_profiles_are_palette_valid_and_depth_ordered(self):
        profiles = build_strata_profiles(PALETTE, topsoil_depth_studs=12, subsoil_depth_studs=24)
        for profile in profiles.values():
            limits = [layer["max_depth_studs"] for layer in profile]
            self.assertEqual(limits, sorted(limits))
            for layer in profile:
                material = layer["material"]
                self.assertTrue(material is None or material in {entry["name"] for entry in PALETTE["materials"]})
        grass = profiles["GRASSLAND"]
        self.assertEqual(material_for_depth(grass, 2, "Grass"), "Grass")
        self.assertEqual(material_for_depth(grass, 8, "Grass"), "Ground")
        self.assertEqual(material_for_depth(grass, 20, "Grass"), "Sandstone")
        self.assertEqual(strata_layer_for_depth(grass, 20), "subsoil")
        self.assertEqual(material_for_depth(grass, 1000, "Grass"), "Rock")

    def test_invalid_strata_depths_are_rejected(self):
        with self.assertRaises(ValueError):
            build_strata_profiles(PALETTE, topsoil_depth_studs=2)
        with self.assertRaises(ValueError):
            build_strata_profiles(PALETTE, subsoil_depth_studs=900)


def _sample_bilinear(grid, u, v):
    rows, columns = len(grid), len(grid[0])
    fx = max(0.0, min(1.0, u)) * (columns - 1)
    fy = max(0.0, min(1.0, v)) * (rows - 1)
    x0, y0 = int(fx), int(fy)
    x1, y1 = min(columns - 1, x0 + 1), min(rows - 1, y0 + 1)
    tx, ty = fx - x0, fy - y0
    top = grid[y0][x0] * (1 - tx) + grid[y0][x1] * tx
    bottom = grid[y1][x0] * (1 - tx) + grid[y1][x1] * tx
    return top * (1 - ty) + bottom * ty


class CaveAndOverhangTests(unittest.TestCase):

    def test_manual_cave_segments_clip_to_tile_bounds_with_interpolated_elevation(self):
        segments = [
            {"start": [-5.0, 10.0, 5.0], "end": [15.0, 30.0, 5.0], "radius": 4.0, "network": "manual"},
            {"start": [-10.0, 0.0, -10.0], "end": [-2.0, 0.0, -2.0], "radius": 4.0},
        ]
        clipped = clip_cave_segments_to_rect(segments, 0.0, 0.0, 10.0, 10.0)
        self.assertEqual(len(clipped), 1)
        self.assertAlmostEqual(clipped[0]["start"][0], 0.0)
        self.assertAlmostEqual(clipped[0]["start"][1], 15.0)
        self.assertAlmostEqual(clipped[0]["end"][0], 10.0)
        self.assertAlmostEqual(clipped[0]["end"][1], 25.0)
        self.assertEqual(clipped[0]["network"], "manual")

    def test_manual_cave_clip_rejects_invalid_segments(self):
        with self.assertRaisesRegex(ValueError, "non-finite"):
            clip_cave_segments_to_rect(
                [{"start": [0, float("nan"), 0], "end": [5, 0, 5], "radius": 4}],
                0, 0, 10, 10,
            )

    def test_small_two_by_two_tile_generates_supported_features(self):
        heights = [[0.48, 0.62], [0.56, 0.70]]
        slopes = [[0.9, 0.9], [0.9, 0.9]]
        features = build_geology_features(
            heights, slopes, 8, 8, 0, 0, 256,
            seed=7, cave_count=1, cave_radius_studs=12, overhang_density=1.0,
        )
        self.assertEqual(features["format_version"], 1)
        self.assertGreater(len(features["cave_segments"]), 0)
        self.assertGreater(len(features["overhangs"]), 0)
        self.assertLessEqual(len(features["cave_chambers"]), 64)
        self.assertEqual(features["limits"]["minimum_feature_tile_size_studs"], 0)

    def test_adjacent_tiles_receive_identical_cave_portals(self):
        size = 34
        heights = [[0.62 for _ in range(size)] for _ in range(size)]
        base = build_geology_features(
            [[0.62 for _ in range(32)] for _ in range(32)],
            [[0.1 for _ in range(32)] for _ in range(32)],
            128, 128, 64, 64, 256, seed=51, cave_count=0, overhang_density=0,
        )
        left = add_tile_boundary_cave_connections(
            copy.deepcopy(base), heights, 0, 0, 128, 128, 256,
            seed=51, connect_east=True,
            grid_first_center_x=-2, grid_first_center_z=-2,
        )
        right = add_tile_boundary_cave_connections(
            copy.deepcopy(base), heights, 128, 0, 128, 128, 256,
            seed=51, connect_west=True,
            grid_first_center_x=126, grid_first_center_z=-2,
        )
        self.assertEqual(len(left["boundary_connections"]), 1)
        self.assertEqual(len(right["boundary_connections"]), 1)
        left_portal, right_portal = left["boundary_connections"][0], right["boundary_connections"][0]
        self.assertEqual(left_portal["portal"], right_portal["portal"])
        self.assertEqual(left_portal["network"], right_portal["network"])
        self.assertEqual(left_portal["portal"][0], 128.0)

    def test_numpy_halo_arrays_produce_matching_nonflat_portals(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy is optional")

        size = 34
        z_values = -2.0 + np.arange(size, dtype=np.float64) * 4.0

        def make_halo(first_x):
            x_values = float(first_x) + np.arange(size, dtype=np.float64) * 4.0
            return 0.62 + x_values[None, :] * 0.0002 + z_values[:, None] * 0.0001

        base = {
            "cave_segments": [],
            "cave_chambers": [],
            "boundary_connections": [],
        }
        left = add_tile_boundary_cave_connections(
            copy.deepcopy(base), make_halo(-2), 0, 0, 128, 128, 256,
            seed=83, connect_east=True,
            grid_first_center_x=-2, grid_first_center_z=-2,
        )
        right = add_tile_boundary_cave_connections(
            copy.deepcopy(base), make_halo(126), 128, 0, 128, 128, 256,
            seed=83, connect_west=True,
            grid_first_center_x=126, grid_first_center_z=-2,
        )
        left_portal, right_portal = left["boundary_connections"][0], right["boundary_connections"][0]
        for left_value, right_value in zip(left_portal["portal"], right_portal["portal"]):
            self.assertAlmostEqual(left_value, right_value, places=9)
        self.assertEqual(left_portal["network"], right_portal["network"])
        self.assertGreater(left_portal["portal"][1], 0.0)

    def test_cave_chamber_roofs_remain_buried(self):
        size = 65
        heights = [[0.30 + 0.01 * math.sin(x / 5) * math.cos(y / 7) for x in range(size)] for y in range(size)]
        slopes = [[0.2 for _ in range(size)] for _ in range(size)]
        features = build_geology_features(
            heights, slopes, 1024, 1024, 0, 0, 180,
            seed=23, cave_count=4, cave_radius_studs=12,
            overhang_density=0,
        )
        for chamber in features["cave_chambers"]:
            x, center_y, z = chamber["center"]
            u = (((x + 512.0) * size / 1024.0) - 0.5) / (size - 1)
            v = (((z + 512.0) * size / 1024.0) - 0.5) / (size - 1)
            surface = 180.0 * _sample_bilinear(heights, u, v)
            self.assertLess(center_y + chamber["radius"], surface)

    def test_cave_graph_is_seeded_connected_and_bounded(self):
        size = 65
        heights = [[0.48 + 0.04 * math.sin(x / 8) * math.cos(y / 9) for x in range(size)] for y in range(size)]
        slopes = [[0.2 for _ in range(size)] for _ in range(size)]
        args = (heights, slopes, 1024, 1024, 0, 0, 900)
        a = build_geology_features(*args, seed=42, cave_count=3, cave_radius_studs=10, overhang_density=0)
        b = build_geology_features(*args, seed=42, cave_count=3, cave_radius_studs=10, overhang_density=0)
        self.assertEqual(a, b)
        self.assertGreaterEqual(len(a["cave_segments"]), 3)
        for segment in a["cave_segments"]:
            self.assertGreater(segment["radius"], 0)
            self.assertEqual(len(segment["start"]), 3)
            self.assertEqual(len(segment["end"]), 3)
        networks = {segment["network"] for segment in a["cave_segments"]}
        for network in networks:
            segments = [segment for segment in a["cave_segments"] if segment["network"] == network]
            adjacency = {}
            for segment in segments:
                start = tuple(segment["start"])
                end = tuple(segment["end"])
                adjacency.setdefault(start, set()).add(end)
                adjacency.setdefault(end, set()).add(start)
            visited = set()
            stack = [next(iter(adjacency))]
            while stack:
                node = stack.pop()
                if node in visited:
                    continue
                visited.add(node)
                stack.extend(adjacency[node] - visited)
            self.assertEqual(visited, set(adjacency), "Every cave branch must connect to its trunk graph")

    def test_overhangs_are_oriented_and_limited(self):
        size = 65
        heights = [[0.8 - x * 0.008 for x in range(size)] for _ in range(size)]
        slopes = [[0.9 for _ in range(size)] for _ in range(size)]
        features = build_geology_features(
            heights, slopes, 1024, 1024, 0, 0, 900,
            seed=8, cave_count=0, overhang_density=1.0,
        )
        self.assertGreater(len(features["overhangs"]), 0)
        self.assertLessEqual(len(features["overhangs"]), 48)
        for shelf in features["overhangs"]:
            dx, dz = shelf["direction"]
            self.assertAlmostEqual(math.sqrt(dx * dx + dz * dz), 1.0, places=5)
            self.assertGreater(shelf["length"], 0)
            self.assertGreater(shelf["thickness"], 0)


if __name__ == "__main__":
    unittest.main()
