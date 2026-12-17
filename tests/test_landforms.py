# SPDX-License-Identifier: MIT
import copy
import unittest

from rblxterrain.landforms import (
    AREA_KINDS,
    DEFAULTS,
    LANDFORM_KINDS,
    apply_landform_delta,
    build_landform_delta,
)


def flat_grid(width=81, height=81, value=20.0):
    return [[float(value) for _ in range(width)] for _ in range(height)]


def evaluate(kind, points, parameters=None, grid=None, spacing=10.0, seed=42):
    grid = flat_grid() if grid is None else grid
    delta = build_landform_delta(
        grid, -400.0, -400.0, spacing, spacing,
        points, kind, parameters, seed,
    )
    return delta


class LandformGeneratorTests(unittest.TestCase):
    def test_all_requested_landform_generators_are_registered(self):
        self.assertEqual(
            set(LANDFORM_KINDS),
            {"RIDGE", "MASSIF", "VALLEY", "PLATEAU",
             "CLIFF", "GLACIER", "VOLCANO", "BARRIER"},
        )
        self.assertEqual(AREA_KINDS, {"MASSIF", "PLATEAU", "VOLCANO"})

    def test_ridge_generator_builds_a_continuous_crest_and_spurs(self):
        guide = [(-350.0, 0.0), (-150.0, 12.0), (50.0, -10.0), (350.0, 0.0)]
        delta = evaluate("RIDGE", guide, {
            "width_studs": 180.0,
            "height_studs": 90.0,
            "shoulder_studs": 70.0,
            "branch_spurs": 5,
            "branch_length_studs": 140.0,
        })
        self.assertGreater(delta[40][40], 60.0)
        self.assertTrue(any(value > 1.0 for value in delta[32]))
        self.assertLess(delta[0][40], 0.01)

    def test_massif_is_deterministic_and_confined_to_its_footprint(self):
        polygon = [(-220.0, -180.0), (180.0, -220.0),
                   (230.0, 120.0), (-160.0, 220.0)]
        params = {"height_studs": 140.0, "peak_count": 7, "transition_studs": 40.0}
        first = evaluate("MASSIF", polygon, params)
        second = evaluate("MASSIF", polygon, params)
        self.assertEqual(first, second)
        self.assertGreater(max(max(row) for row in first), 50.0)
        self.assertEqual(first[0][40], 0.0)

    def test_valley_carves_a_broad_floor_and_builds_shoulders(self):
        delta = evaluate("VALLEY", [(-350.0, 0.0), (350.0, 0.0)], {
            "width_studs": 220.0,
            "depth_studs": 55.0,
            "shoulder_studs": 100.0,
            "valley_bank_lift_studs": 16.0,
        })
        self.assertLess(delta[40][40], -50.0)
        self.assertGreater(delta[53][40], 10.0)
        self.assertEqual(delta[0][0], 0.0)

    def test_plateau_grades_to_absolute_top_and_feathers_edge(self):
        polygon = [(-200.0, -200.0), (200.0, -200.0),
                   (200.0, 200.0), (-200.0, 200.0)]
        grid = flat_grid(value=20.0)
        delta = evaluate("PLATEAU", polygon, {
            "height_studs": 80.0,
            "transition_studs": 80.0,
        }, grid=grid)
        self.assertAlmostEqual(delta[40][40], 60.0)
        self.assertGreater(delta[40][20], 0.0)
        self.assertLess(delta[40][20], 60.0)
        self.assertGreater(delta[40][15], 0.0)
        self.assertLess(delta[40][15], delta[40][20])
        self.assertGreater(delta[40][25], 0.0)

    def test_cliff_creates_a_one_sided_escarpment(self):
        delta = evaluate("CLIFF", [(-350.0, 0.0), (350.0, 0.0)], {
            "depth_studs": 75.0,
            "width_studs": 180.0,
            "shoulder_studs": 120.0,
            "cliff_side": "LEFT",
            "cliff_face_width_studs": 2.0,
        })
        self.assertLess(delta[52][40], -60.0)
        self.assertAlmostEqual(delta[28][40], 0.0, places=4)

    def test_glacier_creates_trough_cirque_and_moraine_ridge(self):
        delta = evaluate("GLACIER", [(-320.0, 0.0), (320.0, 0.0)], {
            "width_studs": 240.0,
            "depth_studs": 70.0,
            "shoulder_studs": 100.0,
            "moraine_height_studs": 35.0,
            "ice_field_height_studs": 120.0,
        })
        self.assertLess(delta[40][40], -60.0)
        self.assertGreater(delta[49][40], 0.0)
        self.assertGreater(delta[40][8], 0.0)

    def test_volcano_has_a_crater_rim_and_radial_lava_channels(self):
        polygon = [(-210.0, -210.0), (210.0, -210.0),
                   (210.0, 210.0), (-210.0, 210.0)]
        delta = evaluate("VOLCANO", polygon, {
            "height_studs": 140.0,
            "crater_radius": 0.22,
            "crater_depth_studs": 70.0,
            "lava_channels": 6,
            "depth_studs": 30.0,
        })
        center = delta[40][40]
        rim = delta[40][45]
        self.assertGreater(center, 0.0)
        self.assertGreater(rim, center)
        self.assertGreater(max(max(row) for row in delta), 90.0)
        no_lava_field = evaluate("VOLCANO", polygon, {
            "height_studs": 140.0,
            "crater_radius": 0.22,
            "crater_depth_studs": 70.0,
            "lava_channels": 0,
            "depth_studs": 30.0,
        })
        self.assertGreater(delta[43][55], no_lava_field[43][55])
        self.assertLess(delta[40][55], no_lava_field[40][55])
        self.assertEqual(delta[0][40], 0.0)

    def test_barrier_can_include_deterministic_passes(self):
        guide = [(-300.0, 0.0), (0.0, 0.0), (300.0, 0.0)]
        params = {
            "width_studs": 80.0,
            "height_studs": 70.0,
            "barrier_gap_spacing_studs": 300.0,
            "barrier_gap_width_studs": 70.0,
        }
        delta = evaluate("BARRIER", guide, params, seed=0)
        self.assertLess(delta[40][10], 5.0)
        self.assertGreater(delta[40][25], 40.0)
        self.assertEqual(delta, evaluate("BARRIER", guide, params, seed=0))

    def test_applying_delta_is_in_place_and_counts_affected_samples(self):
        grid = flat_grid(9, 9, value=10.0)
        delta = [[0.0] * 9 for _ in range(9)]
        delta[4][4] = 12.5
        changed = apply_landform_delta(grid, delta)
        self.assertIsNotNone(changed)
        self.assertEqual(changed, 1)
        self.assertEqual(grid[4][4], 22.5)

    def test_generator_does_not_mutate_input_and_rejects_invalid_inputs(self):
        grid = flat_grid(9, 9)
        original = copy.deepcopy(grid)
        with self.assertRaisesRegex(ValueError, "Unsupported landform kind"):
            build_landform_delta(grid, 0, 0, 1, 1, [(0, 0), (1, 1)], "UNKNOWN")
        with self.assertRaisesRegex(ValueError, "at least 3 distinct"):
            build_landform_delta(grid, 0, 0, 1, 1, [(0, 0), (1, 1)], "MASSIF")
        with self.assertRaisesRegex(ValueError, "sample spacing must be positive"):
            build_landform_delta(grid, 0, 0, 0, 1, [(0, 0), (8, 0)], "RIDGE")
        self.assertEqual(grid, original)


if __name__ == "__main__":
    unittest.main()
