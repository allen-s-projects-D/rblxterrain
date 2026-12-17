# SPDX-License-Identifier: MIT
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from rblxterrain.analysis import (
    BIOME_COLORS,
    bilinear_sample,
    biome_color,
    colorize_values,
    estimate_terrain_statistics,
    heat_color,
    marching_squares_segments,
    resample_polyline,
)


class HeatmapTests(unittest.TestCase):
    def test_heatmap_is_clamped_and_returns_rgba(self):
        colors = colorize_values([-2.0, 0.0, 2.0])
        self.assertEqual(len(colors), 3)
        self.assertTrue(all(len(color) == 4 for color in colors))
        self.assertEqual(colors[0][3], 1.0)
        self.assertEqual(colors[0][:3], heat_color(-2.0, -2.0, 2.0))
        self.assertEqual(colors[-1][:3], heat_color(2.0, -2.0, 2.0))

    def test_logarithmic_heatmap_handles_zero_and_large_dynamic_range(self):
        low = heat_color(0.0, 0.0, 100000.0, logarithmic=True)
        high = heat_color(100000.0, 0.0, 100000.0, logarithmic=True)
        self.assertNotEqual(low, high)

    def test_non_finite_samples_receive_an_invalid_color(self):
        colors = colorize_values([0.0, float("nan"), 1.0])
        self.assertEqual(colors[1], (0.35, 0.0, 0.35, 1.0))

    def test_biome_palette_is_stable_and_unknowns_are_visible(self):
        self.assertEqual(len(BIOME_COLORS), 9)
        self.assertEqual(biome_color(1), BIOME_COLORS[1])
        self.assertEqual(biome_color(999), (0.8, 0.0, 0.8))


class GridAnalysisTests(unittest.TestCase):
    def test_bilinear_sample_returns_center_interpolation(self):
        grid = [[0.0, 2.0], [4.0, 6.0]]
        self.assertAlmostEqual(bilinear_sample(grid, 0.5, 0.5), 3.0)
        self.assertAlmostEqual(bilinear_sample(grid, -5.0, 9.0), 4.0)

    def test_bilinear_sample_rejects_ragged_fields(self):
        with self.assertRaises(ValueError):
            bilinear_sample([[0.0, 1.0], [2.0]], 0.5, 0.5)

    def test_marching_squares_extracts_a_vertical_contour(self):
        grid = [[0.0, 1.8], [0.0, 1.8]]
        segments = marching_squares_segments(grid, 1.0)
        self.assertEqual(len(segments), 1)
        level, first, second = segments[0]
        self.assertEqual(level, 1.0)
        self.assertAlmostEqual(first[0], 5.0 / 9.0)
        self.assertAlmostEqual(second[0], 5.0 / 9.0)
        self.assertAlmostEqual(first[1], 0.0)
        self.assertAlmostEqual(second[1], 1.0)

    def test_marching_squares_includes_exact_maximum_contour_level(self):
        segments = marching_squares_segments([[0.0, 1.0], [0.0, 1.0]], 1.0)
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0][0], 1.0)

    def test_marching_squares_deduplicates_exact_level_corner_crossings(self):
        # One exact-level corner is shared by two contour branches. It should
        # produce two segments meeting at that point rather than a duplicate edge.
        segments = marching_squares_segments([[0.0, 2.0], [1.0, 0.0]], 1.0)
        self.assertEqual(len(segments), 2)
        shared = segments[0][2]
        self.assertEqual(shared, (0.0, 1.0))
        self.assertEqual(segments[1][2], shared)

    def test_marching_squares_returns_nothing_for_a_flat_field(self):
        self.assertEqual(marching_squares_segments([[5.0] * 3 for _ in range(3)], 1.0), [])

    def test_marching_squares_validates_interval_and_shape(self):
        with self.assertRaises(ValueError):
            marching_squares_segments([[0.0, 1.0], [1.0, 2.0]], 0.0)
        with self.assertRaises(ValueError):
            marching_squares_segments([[0.0, 1.0], [1.0]], 1.0)

    def test_contour_limits_bound_output(self):
        grid = [[float(x + y) for x in range(40)] for y in range(40)]
        segments = marching_squares_segments(
            grid, 0.25, max_segments=30, max_cells=100000, max_levels=1000
        )
        self.assertLessEqual(len(segments), 30)


class CrossSectionTests(unittest.TestCase):
    def test_polyline_resampling_keeps_endpoints_and_regular_stations(self):
        points = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)]
        samples = resample_polyline(points, 5.0)
        self.assertEqual(samples, [
            (0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (10.0, 0.0, 0.0)
        ])

    def test_polyline_resampling_handles_multiple_segments(self):
        points = [(0.0, 0.0, 0.0), (3.0, 0.0, 0.0), (3.0, 4.0, 0.0)]
        samples = resample_polyline(points, 2.5)
        self.assertAlmostEqual(math.dist(samples[0], samples[1]), 2.5)
        self.assertAlmostEqual(samples[-1][0], 3.0)
        self.assertAlmostEqual(samples[-1][1], 4.0)

    def test_polyline_rejects_zero_length_and_invalid_spacing(self):
        with self.assertRaises(ValueError):
            resample_polyline([(0, 0, 0), (0, 0, 0)], 2.0)
        with self.assertRaises(ValueError):
            resample_polyline([(0, 0, 0), (1, 0, 0)], 0.0)


class TerrainStatisticsTests(unittest.TestCase):
    def test_statistics_report_elevation_slope_density_and_raster_estimate(self):
        result = estimate_terrain_statistics(
            [10.0, 20.0, 30.0, 40.0],
            [0.0, 0.5, 1.0, 0.5],
            8.0, 8.0, 8192, 4, 2, 2,
        )
        self.assertEqual(result["minimum_elevation"], 10.0)
        self.assertEqual(result["maximum_elevation"], 40.0)
        self.assertAlmostEqual(result["average_slope_degrees"], 45.0)
        self.assertEqual(result["vertex_count"], 4)
        self.assertEqual(result["triangle_count_estimate"], 2)
        self.assertEqual(result["export_sample_count"], 4)
        self.assertEqual(result["export_tile_count"], 1)
        self.assertEqual(result["export_estimate_bytes"], 4 * 12 + 8192)

    def test_statistics_reject_invalid_dimensions_and_slopes(self):
        with self.assertRaises(ValueError):
            estimate_terrain_statistics([0.0], [0.5], 0.0, 10.0)
        with self.assertRaises(ValueError):
            estimate_terrain_statistics([0.0], [1.1], 10.0, 10.0)


if __name__ == "__main__":
    unittest.main()
