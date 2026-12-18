# SPDX-License-Identifier: MIT
"""Tests for deterministic regional terrain and climate blending."""

import math
import unittest

from rblxterrain.regions import (
    BIOME_IDS,
    apply_region_layers,
    combine_biome_overrides,
    polygon_bounds,
    region_weight,
    signed_distance_to_polygon,
    validate_polygon,
)


RECT = [(-4.0, -4.0), (4.0, -4.0), (4.0, 4.0), (-4.0, 4.0)]


def make_region(**changes):
    values = {
        "polygon": RECT,
        "enabled": True,
        "priority": 0,
        "profile": "CUSTOM",
        "climate": "TEMPERATE",
        "biome": "AUTO",
        "transition_distance": 0.0,
        "elevation_offset": 0.0,
        "noise_amplitude": 0.0,
        "noise_frequency": 3.5,
        "macro_relief": 1.0,
        "hill_relief": 1.0,
        "mountain_relief": 1.0,
        "ridge_frequency": 4.5,
        "range_direction": 30.0,
        "ridge_sharpness": 0.7,
        "valley_strength": 0.5,
        "erosion_strength": 0.0,
        "snow_coverage_bias": 0.0,
        "seed_offset": 0,
    }
    values.update(changes)
    return values


def flat_grid(rows=9, columns=9, value=0.4):
    return [[value for _ in range(columns)] for _ in range(rows)]


class RegionGeometryTests(unittest.TestCase):
    def test_polygon_rejects_degenerate_or_repeated_points(self):
        with self.assertRaises(ValueError):
            validate_polygon([(0, 0), (1, 1), (2, 2)])
        with self.assertRaises(ValueError):
            validate_polygon([(0, 0), (4, 4), (0, 4), (4, 0), (5, 5)])
        points = validate_polygon([(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)])
        self.assertEqual(len(points), 4)

    def test_signed_distance_is_positive_inside(self):
        self.assertGreater(signed_distance_to_polygon(0, 0, RECT), 0)
        self.assertLess(signed_distance_to_polygon(8, 0, RECT), 0)

    def test_bounds_expand_by_transition_padding(self):
        self.assertEqual(polygon_bounds(RECT, 2), (-6, 6, -6, 6))

    def test_transition_weight_is_monotonic_and_smooth(self):
        values = [region_weight(value, 10) for value in (-10, -5, 0, 5, 10)]
        self.assertEqual(values[0], 0.0)
        self.assertAlmostEqual(values[2], 0.5)
        self.assertEqual(values[-1], 1.0)
        self.assertEqual(values, sorted(values))


class RegionFieldTests(unittest.TestCase):
    def _apply(self, grid, regions, **kwargs):
        defaults = dict(
            width=16, depth=16, origin_x=0, origin_y=0,
            world_span=64, vertical_range=1000, seed=42,
            global_climate="TEMPERATE",
        )
        defaults.update(kwargs)
        return apply_region_layers(grid, regions, **defaults)

    def test_elevation_offset_is_applied_inside_region(self):
        result = self._apply(
            flat_grid(),
            [make_region(elevation_offset=100)],
        )
        self.assertAlmostEqual(float(result["height_grid"][4][4]), 0.5)
        self.assertAlmostEqual(float(result["height_grid"][0][0]), 0.4)

    def test_transition_blends_region_to_surrounding_base(self):
        result = self._apply(
            flat_grid(),
            [make_region(elevation_offset=100, transition_distance=4)],
        )
        self.assertGreater(float(result["height_grid"][4][4]), 0.49)
        self.assertAlmostEqual(float(result["height_grid"][0][0]), 0.4)

    def test_priority_controls_overlapping_regions(self):
        result = self._apply(
            flat_grid(),
            [
                make_region(elevation_offset=100, priority=0),
                make_region(elevation_offset=-20, priority=10),
            ],
        )
        self.assertAlmostEqual(float(result["height_grid"][4][4]), 0.38)

    def test_disabled_regions_have_no_effect(self):
        result = self._apply(
            flat_grid(),
            [make_region(enabled=False, elevation_offset=200)],
        )
        self.assertAlmostEqual(float(result["height_grid"][4][4]), 0.4)

    def test_region_biome_override_is_returned(self):
        result = self._apply(
            flat_grid(),
            [make_region(biome="ALPINE")],
        )
        self.assertEqual(int(result["biome_ids"][4][4]), BIOME_IDS["ALPINE"])
        self.assertEqual(int(result["biome_ids"][0][0]), 0)
        self.assertGreater(float(result["biome_strengths"][4][4]), 0.99)

    def test_manual_biome_paint_overrides_full_strength_region(self):
        region_fields = self._apply(
            flat_grid(), [make_region(biome="ALPINE")]
        )
        manual_ids = [[0 for _ in range(9)] for _ in range(9)]
        manual_strengths = [[0.0 for _ in range(9)] for _ in range(9)]
        manual_ids[4][4] = BIOME_IDS["GRASSLAND"]
        manual_strengths[4][4] = 0.35
        ids, strengths = combine_biome_overrides(
            region_fields, manual_ids, manual_strengths
        )
        self.assertEqual(int(ids[4][4]), BIOME_IDS["GRASSLAND"])
        self.assertAlmostEqual(float(strengths[4][4]), 0.35)

    def test_region_climate_bias_is_returned(self):
        result = self._apply(
            flat_grid(),
            [make_region(climate="ALPINE")],
        )
        self.assertLess(float(result["temperature_bias"][4][4]), 0.0)
        self.assertGreater(abs(float(result["moisture_bias"][4][4])), 0.0)

    def test_local_window_matches_full_rebuild_inside_its_bounds(self):
        base = flat_grid()
        full = self._apply(base, [make_region(elevation_offset=90)])
        local = self._apply(
            base, [make_region(elevation_offset=90)],
            window=(2, 7, 2, 7),
        )
        for y in range(2, 7):
            for x in range(2, 7):
                self.assertAlmostEqual(
                    float(local["height_grid"][y][x]),
                    float(full["height_grid"][y][x]),
                    places=6,
                )
        self.assertAlmostEqual(float(local["height_grid"][0][0]), 0.4)

    def test_world_anchored_noise_matches_on_adjacent_tile_edges(self):
        whole = self._apply(
            flat_grid(9, 17),
            [make_region(
                polygon=[(-8, -8), (8, -8), (8, 8), (-8, 8)],
                profile="SNOWY_MOUNTAINS",
                noise_amplitude=180,
                noise_frequency=4.2,
            )],
            width=16, depth=16, world_span=64,
        )
        left = self._apply(
            flat_grid(9, 9),
            [make_region(
                polygon=[(-8, -8), (8, -8), (8, 8), (-8, 8)],
                profile="SNOWY_MOUNTAINS",
                noise_amplitude=180,
                noise_frequency=4.2,
            )],
            width=8, depth=16, origin_x=-4, world_span=64,
        )
        right = self._apply(
            flat_grid(9, 9),
            [make_region(
                polygon=[(-8, -8), (8, -8), (8, 8), (-8, 8)],
                profile="SNOWY_MOUNTAINS",
                noise_amplitude=180,
                noise_frequency=4.2,
            )],
            width=8, depth=16, origin_x=4, world_span=64,
        )
        for y in range(9):
            self.assertAlmostEqual(
                float(whole["height_grid"][y][8]),
                float(left["height_grid"][y][8]),
                places=6,
            )
            self.assertAlmostEqual(
                float(whole["height_grid"][y][8]),
                float(right["height_grid"][y][0]),
                places=6,
            )

    def test_lake_feature_carves_flat_basin_below_water_level(self):
        region = make_region(
            feature_type="LAKE",
            lake_level_offset=0.0,
            lake_depth=50.0,
            flatten_strength=1.0,
            noise_amplitude=0.0,
        )
        result = self._apply(flat_grid(), [region], vertical_range=1000.0)
        self.assertAlmostEqual(float(result["height_grid"][4][4]), -0.05, places=6)
        self.assertEqual(int(result["biome_ids"][4][4]), BIOME_IDS["COASTAL"])

    def test_plateau_feature_flattens_to_configured_elevation(self):
        region = make_region(
            feature_type="PLATEAU",
            feature_elevation=240.0,
            flatten_strength=1.0,
            noise_amplitude=0.0,
        )
        result = self._apply(flat_grid(), [region], vertical_range=1000.0)
        self.assertAlmostEqual(float(result["height_grid"][4][4]), 0.24, places=6)

    def test_region_feature_defaults_choose_expected_profiles(self):
        swamp = self._apply(
            flat_grid(), [make_region(feature_type="SWAMP")]
        )
        forest = self._apply(
            flat_grid(), [make_region(feature_type="FOREST")]
        )
        self.assertEqual(int(swamp["biome_ids"][4][4]), BIOME_IDS["WETLAND"])
        self.assertEqual(int(forest["biome_ids"][4][4]), BIOME_IDS["TEMPERATE_FOREST"])

    def test_snow_coverage_bias_respects_region_transition(self):
        result = self._apply(
            flat_grid(),
            [make_region(snow_coverage_bias=0.65, transition_distance=4.0)],
        )
        self.assertAlmostEqual(float(result["snow_coverage_bias"][4][4]), 0.65, places=5)
        self.assertEqual(float(result["snow_coverage_bias"][0][0]), 0.0)

    def test_regional_erosion_is_deterministic_and_bounded_to_region(self):
        grid = [
            [0.35 + 0.18 * max(0.0, 1.0 - math.hypot(x - 8, y - 8) / 8.0)
             for x in range(17)]
            for y in range(17)
        ]
        region = make_region(
            polygon=[(-8, -8), (8, -8), (8, 8), (-8, 8)],
            transition_distance=4.0, erosion_strength=2.5,
        )
        first = self._apply(grid, [region], width=32, depth=32)
        second = self._apply(grid, [region], width=32, depth=32)
        for y in range(17):
            for x in range(17):
                self.assertAlmostEqual(
                    float(first["height_grid"][y][x]),
                    float(second["height_grid"][y][x]), places=7,
                )
        self.assertAlmostEqual(float(first["height_grid"][0][0]), float(grid[0][0]), places=7)
        differences = [
            abs(float(first["height_grid"][y][x]) - float(grid[y][x]))
            for y in range(2, 15) for x in range(2, 15)
        ]
        self.assertGreater(max(differences), 1e-8)

    def test_invalid_profile_is_rejected(self):
        with self.assertRaises(ValueError):
            self._apply(flat_grid(), [make_region(profile="UNKNOWN")])


if __name__ == "__main__":
    unittest.main()
