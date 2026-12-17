# SPDX-License-Identifier: MIT
import unittest

import rblxterrain.shaping as shaping

from rblxterrain.shaping import (
    build_heightfield_mosaic,
    apply_building_pad,
    apply_road_cut_fill,
    design_road_grade_profile,
    apply_river_channel,
    simulate_river_hydrology,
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
        self.assertFalse(mosaic["boundary_validation"]["valid"])
        self.assertEqual(mosaic["boundary_validation"]["mismatched_edge_count"], 1)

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

    def test_engineered_road_profile_limits_grade_and_keeps_tie_ins(self):
        stations = [float(index * 10) for index in range(11)]
        terrain = [0.0, 2.0, 7.0, 14.0, 16.0, 13.0, 8.0, 4.0, 5.0, 8.0, 6.0]
        profile = design_road_grade_profile(
            stations, terrain, max_grade_percent=8.0,
            vertical_curve_length=40.0,
        )
        self.assertAlmostEqual(profile[0], terrain[0])
        self.assertAlmostEqual(profile[-1], terrain[-1])
        grades = [
            abs(profile[index + 1] - profile[index]) /
            (stations[index + 1] - stations[index]) * 100.0
            for index in range(len(profile) - 1)
        ]
        self.assertLessEqual(max(grades), 8.0001)
        grade_changes = [
            abs(grades[index + 1] - grades[index])
            for index in range(len(grades) - 1)
        ]
        self.assertLessEqual(max(grade_changes), (2.0 * 0.08 / 40.0) * 10.0 * 100.0 + 1.0e-6)
        self.assertNotEqual(profile[4], terrain[4])

    def test_engineered_road_profile_rejects_impossible_endpoint_grade(self):
        with self.assertRaisesRegex(ValueError, "Road endpoints require"):
            design_road_grade_profile(
                [0.0, 10.0], [0.0, 10.0],
                max_grade_percent=5.0, vertical_curve_length=20.0,
            )

    def test_river_flow_routes_conserved_water_and_transports_sediment(self):
        grid = flat_grid(13, 9, 0.0)
        for x in range(13):
            grid[4][x] = 30.0 - min(x, 7) * 0.8
        before = [row[:] for row in grid]
        stats = simulate_river_hydrology(
            grid, 0.0, 0.0, 1.0, 1.0,
            points=[(0.0, 4.0), (12.0, 4.0)],
            width=8.0, discharge_m3_s=1.5, roughness=0.035,
            time_step_seconds=1.0, simulation_steps=128,
            sediment_capacity=0.3, erosion_rate_m_per_hour=12.0,
            deposition_rate_m_per_hour=12.0,
        )
        self.assertGreater(stats["water_out_m3"], 0.0)
        self.assertAlmostEqual(
            stats["water_in_m3"],
            stats["water_out_m3"] + stats["water_stored_m3"],
            places=6,
        )
        self.assertGreater(stats["sediment_eroded_m3"], 0.0)
        self.assertGreater(stats["sediment_deposited_m3"], 0.0)
        self.assertAlmostEqual(
            stats["sediment_eroded_m3"] - stats["sediment_deposited_m3"],
            stats["sediment_exported_m3"] + stats["sediment_stored_m3"],
            places=6,
        )
        self.assertNotEqual(grid[4], before[4])

    def test_river_simulation_rejects_invalid_hydraulic_parameters(self):
        grid = flat_grid(9, 9, 10.0)
        with self.assertRaisesRegex(ValueError, "Manning roughness"):
            simulate_river_hydrology(
                grid, 0.0, 0.0, 1.0, 1.0,
                [(0.0, 4.0), (8.0, 4.0)], 4.0,
                roughness=0.0,
            )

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
            inertia=0.42, evaporation=0.025, min_slope=0.02,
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
