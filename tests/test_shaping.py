# SPDX-License-Identifier: MIT
import unittest

import rblxterrain.shaping as shaping

from rblxterrain.shaping import (
    build_heightfield_mosaic,
    apply_building_pad,
    apply_road_cut_fill,
    apply_river_channel,
    apply_terrain_brush,
    compute_slope_grid,
    apply_connected_erosion,
)


def flat_grid(width=5, height=5, value=10.0):
    return [[float(value) for _ in range(width)] for _ in range(height)]


class MultiTileShapingTests(unittest.TestCase):
    def tile(self, name, grid, origin_x, origin_y, width, depth):
        return {
            "name": name, "grid": grid, "origin_x": origin_x, "origin_y": origin_y,
            "width": width, "depth": depth,
        }

    def test_adjacent_tiles_form_one_grid_and_average_shared_edges(self):
        left = [[1.0, 1.0, 1.0] for _ in range(3)]
        right = [[3.0, 3.0, 3.0] for _ in range(3)]
        mosaic = build_heightfield_mosaic([
            self.tile("left", left, 1.0, 1.0, 2.0, 2.0),
            self.tile("right", right, 3.0, 1.0, 2.0, 2.0),
        ])
        self.assertEqual((mosaic["samples_x"], mosaic["samples_z"]), (5, 3))
        self.assertEqual(mosaic["grid"][1], [1.0, 1.0, 2.0, 3.0, 3.0])
        self.assertEqual(mosaic["tiles"][1]["x_start"], 2)

    def test_mosaic_rejects_gaps(self):
        with self.assertRaisesRegex(ValueError, "uncovered grid samples"):
            build_heightfield_mosaic([
                self.tile("left", flat_grid(3, 3), 1.0, 1.0, 2.0, 2.0),
                self.tile("right", flat_grid(3, 3), 5.0, 1.0, 2.0, 2.0),
            ])

    def test_mosaic_rejects_interior_tile_overlap(self):
        with self.assertRaisesRegex(ValueError, "overlap away from a shared border"):
            build_heightfield_mosaic([
                self.tile("first", flat_grid(3, 3), 1.0, 1.0, 2.0, 2.0),
                self.tile("second", flat_grid(3, 3), 1.0, 1.0, 2.0, 2.0),
            ])

    def test_four_tiles_share_one_corner_without_overlap_error(self):
        tiles = [
            self.tile("southwest", flat_grid(3, 3, 1.0), 1.0, 1.0, 2.0, 2.0),
            self.tile("southeast", flat_grid(3, 3, 2.0), 3.0, 1.0, 2.0, 2.0),
            self.tile("northwest", flat_grid(3, 3, 3.0), 1.0, 3.0, 2.0, 2.0),
            self.tile("northeast", flat_grid(3, 3, 4.0), 3.0, 3.0, 2.0, 2.0),
        ]
        mosaic = build_heightfield_mosaic(tiles)
        self.assertEqual((mosaic["samples_x"], mosaic["samples_z"]), (5, 5))
        self.assertEqual(mosaic["grid"][2][2], 2.5)

    def test_mosaic_enforces_sample_budget(self):
        previous_limit = shaping.MAX_MOSAIC_SAMPLES
        shaping.MAX_MOSAIC_SAMPLES = 8
        try:
            with self.assertRaisesRegex(ValueError, "shaping limit"):
                build_heightfield_mosaic([
                    self.tile("too-large", flat_grid(3, 3), 1.0, 1.0, 2.0, 2.0)
                ])
        finally:
            shaping.MAX_MOSAIC_SAMPLES = previous_limit

    def test_mosaic_rejects_different_sample_spacing(self):
        with self.assertRaisesRegex(ValueError, "identical X sample spacing"):
            build_heightfield_mosaic([
                self.tile("left", flat_grid(3, 3), 1.0, 1.0, 2.0, 2.0),
                self.tile("right", flat_grid(5, 3), 3.0, 1.0, 2.0, 2.0),
            ])

    def test_building_pad_flattens_rectangle_and_feathers_transition(self):
        grid = [[float(4 + x + z) for x in range(9)] for z in range(9)]
        changed = apply_building_pad(
            grid, 0.0, 0.0, 1.0, 1.0,
            center_x=4.0, center_y=4.0, width=2.0, depth=2.0, falloff=2.0,
        )
        self.assertGreater(changed, 0)
        self.assertEqual(grid[3][3], grid[3][4])
        self.assertEqual(grid[3][3], grid[4][4])
        self.assertNotEqual(grid[1][4], grid[3][4])

    def test_road_cut_fill_grades_corridor_across_shared_grid(self):
        grid = [[float(z * 2) for _ in range(9)] for z in range(9)]
        changed = apply_road_cut_fill(
            grid, 0.0, 0.0, 1.0, 1.0,
            points=[(0.0, 4.0), (8.0, 4.0)], width=4.0, shoulder=2.0,
        )
        self.assertGreater(changed, 0)
        self.assertAlmostEqual(grid[4][4], 8.0)
        self.assertAlmostEqual(grid[3][4], 8.0)
        self.assertEqual(grid[0][4], 0.0)

    def test_river_carving_only_lowers_terrain(self):
        grid = flat_grid(9, 9, 10.0)
        before = [row[:] for row in grid]
        changed = apply_river_channel(
            grid, 0.0, 0.0, 1.0, 1.0,
            points=[(0.0, 4.0), (8.0, 4.0)],
            width=4.0, depth=3.0, bank_width=2.0,
        )
        self.assertGreater(changed, 0)
        self.assertAlmostEqual(grid[4][4], 7.0)
        self.assertTrue(all(
            grid[z][x] <= before[z][x]
            for z in range(9) for x in range(9)
        ))
        self.assertEqual(grid[0][4], before[0][4])

    def test_deformation_brush_raise_lower_flatten_and_smooth(self):
        grid = flat_grid(9, 9, 10.0)
        self.assertGreater(apply_terrain_brush(
            grid, 0, 0, 1, 1, 4, 4, 3, 5, mode="RAISE"
        ), 0)
        self.assertAlmostEqual(grid[4][4], 15.0)
        apply_terrain_brush(grid, 0, 0, 1, 1, 4, 4, 3, 2, mode="LOWER")
        self.assertAlmostEqual(grid[4][4], 13.0)
        apply_terrain_brush(grid, 0, 0, 1, 1, 4, 4, 3, 1, mode="FLATTEN")
        self.assertAlmostEqual(grid[4][4], 13.0)
        ridge = flat_grid(9, 9, 10.0)
        ridge[4][4] = 30.0
        apply_terrain_brush(
            ridge, 0, 0, 1, 1, 4, 4, 3, 1, mode="SMOOTH", smooth_factor=1.0
        )
        self.assertLess(ridge[4][4], 30.0)

    def test_deformation_brush_rejects_non_finite_center(self):
        grid = flat_grid(5, 5)
        with self.assertRaisesRegex(ValueError, "Brush center X must be finite"):
            apply_terrain_brush(
                grid, 0, 0, 1, 1, float("nan"), 2, 2, 1,
                mode="RAISE",
            )

    def test_slope_grid_uses_world_sample_spacing(self):
        grid = [[float(z * 2) for _ in range(3)] for z in range(3)]
        slopes = compute_slope_grid(grid, spacing_x=1.0, spacing_y=2.0)
        self.assertAlmostEqual(slopes[1][1], 0.5)

    def test_connected_erosion_operates_on_one_mosaic(self):
        grid = [[float(20 - z * 2 + abs(x - 8) * 0.1) for x in range(17)] for z in range(9)]
        original = [row[:] for row in grid]
        result = apply_connected_erosion(
            grid, hydraulic_iterations=20, rain=0.035, capacity=3.0,
            deposition=0.3, seed=42, river_strength=0.04,
            river_threshold=0.001, thermal_iterations=1,
            height_scale=1000.0, height_offset=0.0,
        )
        self.assertIs(result, grid)
        self.assertEqual(len(grid), len(original))
        self.assertTrue(any(
            abs(grid[z][x] - original[z][x]) > 1.0e-8
            for z in range(9) for x in range(17)
        ))


if __name__ == "__main__":
    unittest.main()
