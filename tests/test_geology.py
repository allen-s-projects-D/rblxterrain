# SPDX-License-Identifier: MIT
import builtins
import math
import unittest
from unittest import mock

from rblxterrain.geology import (
    apply_scree_transport,
    build_snow_ice_fields,
    compute_surface_morphology,
    simulate_snow_glacier,
)


def as_lists(value):
    return value.tolist() if hasattr(value, "tolist") else value


class SurfaceMorphologyTests(unittest.TestCase):
    def test_flat_surface_has_zero_slope_curvature_and_stable_aspect(self):
        grid = [[12.0 for _ in range(7)] for _ in range(5)]
        result = compute_surface_morphology(grid, 10.0, 20.0)
        slope = as_lists(result["slope_degrees"])
        curvature = as_lists(result["curvature_index"])
        aspect = as_lists(result["aspect_degrees"])
        self.assertTrue(all(abs(value) < 1e-8 for row in slope for value in row))
        self.assertTrue(all(abs(value) < 1e-8 for row in curvature for value in row))
        self.assertTrue(all(value == 0.0 for row in aspect for value in row))

    def test_plane_returns_physical_slope_and_downhill_compass_aspect(self):
        grid = [
            [float(x * 5) for x in range(7)]
            for _ in range(5)
        ]
        result = compute_surface_morphology(grid, 10.0, 20.0)
        slope = as_lists(result["slope_degrees"])
        aspect = as_lists(result["aspect_degrees"])
        expected = math.degrees(math.atan(0.5))
        self.assertAlmostEqual(slope[2][3], expected, places=5)
        self.assertAlmostEqual(aspect[2][3], 270.0, places=5)

    def test_curvature_distinguishes_convex_ridges_from_concave_hollows(self):
        hill = [
            [20.0 - (x - 3) ** 2 - (y - 3) ** 2 for x in range(7)]
            for y in range(7)
        ]
        hollow = [
            [(x - 3) ** 2 + (y - 3) ** 2 for x in range(7)]
            for y in range(7)
        ]
        hill_curvature = as_lists(
            compute_surface_morphology(hill, 10.0, 10.0)["curvature_index"]
        )
        hollow_curvature = as_lists(
            compute_surface_morphology(hollow, 10.0, 10.0)["curvature_index"]
        )
        self.assertLess(hill_curvature[3][3], 0.0)
        self.assertGreater(hollow_curvature[3][3], 0.0)

    def test_scalar_fallback_matches_numpy_morphology(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("NumPy is unavailable")
        grid = [
            [float(math.sin(x * 0.3) + math.cos(y * 0.2)) for x in range(9)]
            for y in range(7)
        ]
        fast = compute_surface_morphology(grid, 8.0, 12.0)
        original_import = builtins.__import__

        def no_numpy(name, *args, **kwargs):
            if name == "numpy":
                raise ImportError("NumPy disabled for fallback verification")
            return original_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=no_numpy):
            scalar = compute_surface_morphology(grid, 8.0, 12.0)
        for key in ("slope_degrees", "aspect_degrees", "curvature_index"):
            fast_values = as_lists(fast[key])
            for y in range(len(grid)):
                for x in range(len(grid[0])):
                    self.assertAlmostEqual(
                        scalar[key][y][x], fast_values[y][x], places=4
                    )

    def test_invalid_spacing_and_non_finite_elevations_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "spacing"):
            compute_surface_morphology([[0.0] * 3 for _ in range(3)], 0.0, 1.0)
        bad = [[0.0] * 3 for _ in range(3)]
        bad[1][1] = float("nan")
        with self.assertRaisesRegex(ValueError, "non-finite"):
            compute_surface_morphology(bad, 1.0, 1.0)


class ScreeTransportTests(unittest.TestCase):
    def test_scree_reduces_over_talus_slopes_and_conserves_material(self):
        grid = [[float(100 - x * 15) for x in range(11)] for _ in range(9)]
        original_sum = sum(sum(row) for row in grid)
        original_range = (
            max(value for row in grid[1:-1] for value in row[1:-1])
            - min(value for row in grid[1:-1] for value in row[1:-1])
        )
        result = as_lists(apply_scree_transport(
            grid, 10.0, 10.0, talus_angle_degrees=20.0,
            strength=0.25, iterations=4,
        ))
        result_sum = sum(sum(row) for row in result)
        result_range = (
            max(value for row in result[1:-1] for value in row[1:-1])
            - min(value for row in result[1:-1] for value in row[1:-1])
        )
        self.assertAlmostEqual(result_sum, original_sum, places=6)
        self.assertLess(result_range, original_range)
        self.assertTrue(all(math.isfinite(value) for row in result for value in row))
        self.assertEqual(result[0], grid[0])
        self.assertEqual(result[-1], grid[-1])
        self.assertTrue(all(result[y][0] == grid[y][0] for y in range(len(grid))))
        self.assertTrue(all(result[y][-1] == grid[y][-1] for y in range(len(grid))))

    def test_scree_is_deterministic_and_noops_below_talus_angle(self):
        flat = [[5.0 for _ in range(7)] for _ in range(7)]
        unchanged = as_lists(apply_scree_transport(
            flat, 10.0, 10.0, talus_angle_degrees=34.0,
            strength=0.2, iterations=3,
        ))
        self.assertEqual(unchanged, flat)
        slope = [[float(20 - x) for x in range(7)] for _ in range(7)]
        first = apply_scree_transport(slope, 1.0, 1.0, iterations=3)
        second = apply_scree_transport(slope, 1.0, 1.0, iterations=3)
        self.assertEqual(as_lists(first), as_lists(second))

    def test_scalar_fallback_matches_numpy_scree_transport(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("NumPy is unavailable")
        grid = [[float(40 - x * 4 - y * 1.2) for x in range(9)] for y in range(8)]
        fast = as_lists(apply_scree_transport(
            grid, 3.0, 4.0, talus_angle_degrees=28.0, strength=0.3, iterations=2
        ))
        original_import = builtins.__import__

        def no_numpy(name, *args, **kwargs):
            if name == "numpy":
                raise ImportError("NumPy disabled for fallback verification")
            return original_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=no_numpy):
            scalar = apply_scree_transport(
                grid, 3.0, 4.0, talus_angle_degrees=28.0,
                strength=0.3, iterations=2,
            )
        for y in range(len(grid)):
            for x in range(len(grid[0])):
                self.assertAlmostEqual(scalar[y][x], fast[y][x], places=5)

    def test_invalid_talus_settings_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Talus angle"):
            apply_scree_transport([[0.0] * 3 for _ in range(3)], 1, 1, talus_angle_degrees=90)


class SnowIceFieldTests(unittest.TestCase):
    def test_north_facing_and_concave_samples_retain_more_snow(self):
        temperature = [[0.30 for _ in range(5)] for _ in range(5)]
        moisture = [[0.8 for _ in range(5)] for _ in range(5)]
        slope = [[15.0 for _ in range(5)] for _ in range(5)]
        aspect = [[0.0 for _ in range(5)] for _ in range(5)]
        aspect[2][3] = 180.0
        curvature = [[0.0 for _ in range(5)] for _ in range(5)]
        curvature[2][2] = 0.8
        result = build_snow_ice_fields(temperature, moisture, slope, aspect, curvature)
        snow = as_lists(result["snow_cover"])
        ice = as_lists(result["glacier_ice"])
        self.assertGreater(snow[2][2], snow[2][3])
        self.assertGreater(ice[2][2], 0.0)

    def test_snow_cover_is_finite_and_bounded(self):
        temperature = [[0.2, 0.6], [0.1, 0.4]]
        moisture = [[0.0, 0.5], [1.0, 0.8]]
        slope = [[0.0, 50.0], [20.0, 80.0]]
        result = build_snow_ice_fields(temperature, moisture, slope)
        for field in result.values():
            values = as_lists(field)
            self.assertTrue(all(0.0 <= value <= 1.0 for row in values for value in row))
            self.assertTrue(all(math.isfinite(value) for row in values for value in row))


class PhysicalCryosphereTests(unittest.TestCase):
    def test_seasonal_snowpack_compaction_and_glacier_mass_balance(self):
        terrain = [
            [float(x * 5.0 + y * 1.5) for x in range(9)]
            for y in range(7)
        ]
        cold = [[0.10 for _ in range(9)] for _ in range(7)]
        warm = [[0.95 for _ in range(9)] for _ in range(7)]
        moisture = [[0.9 for _ in range(9)] for _ in range(7)]
        cold_result = simulate_snow_glacier(
            terrain, cold, moisture, 10.0, 10.0,
            years=8, ice_flow_scale=1.0,
        )
        warm_result = simulate_snow_glacier(
            terrain, warm, moisture, 10.0, 10.0,
            years=8, ice_flow_scale=1.0,
        )
        cold_ice = cold_result["glacier_ice_thickness_m"]
        warm_ice = warm_result["glacier_ice_thickness_m"]
        cold_snow = cold_result["snow_depth_m"]
        warm_snow = warm_result["snow_depth_m"]
        try:
            import numpy as np
            cold_ice = np.asarray(cold_ice).tolist()
            warm_ice = np.asarray(warm_ice).tolist()
            cold_snow = np.asarray(cold_snow).tolist()
            warm_snow = np.asarray(warm_snow).tolist()
        except ImportError:
            pass
        self.assertGreater(max(value for row in cold_ice for value in row), 1.0)
        self.assertEqual(max(value for row in warm_ice for value in row), 0.0)
        self.assertGreater(max(value for row in cold_snow for value in row), 0.0)
        self.assertEqual(max(value for row in warm_snow for value in row), 0.0)
        self.assertAlmostEqual(cold_result["mass_balance_error_m3"], 0.0, places=5)
        self.assertAlmostEqual(warm_result["mass_balance_error_m3"], 0.0, places=5)
        self.assertGreater(cold_result["stored_water_equivalent_m3"], 0.0)


    def test_glacier_flow_locks_the_outer_ring_for_tile_seams(self):
        terrain = [
            [float(x * 7.0 + y * 2.0) for x in range(9)]
            for y in range(7)
        ]
        temperature = [[0.10 for _ in range(9)] for _ in range(7)]
        moisture = [[0.9 for _ in range(9)] for _ in range(7)]
        baseline = simulate_snow_glacier(
            terrain, temperature, moisture, 10.0, 10.0,
            years=8, ice_flow_scale=0.0,
        )["glacier_ice_thickness_m"]
        flowing = simulate_snow_glacier(
            terrain, temperature, moisture, 10.0, 10.0,
            years=8, ice_flow_scale=1.0,
        )["glacier_ice_thickness_m"]
        baseline = as_lists(baseline)
        flowing = as_lists(flowing)
        for x in range(9):
            self.assertAlmostEqual(flowing[0][x], baseline[0][x], places=6)
            self.assertAlmostEqual(flowing[-1][x], baseline[-1][x], places=6)
        for y in range(7):
            self.assertAlmostEqual(flowing[y][0], baseline[y][0], places=6)
            self.assertAlmostEqual(flowing[y][-1], baseline[y][-1], places=6)

    def test_active_mask_keeps_water_cells_free_of_snow_and_ice(self):
        terrain = [[10.0 for _ in range(7)] for _ in range(7)]
        cold = [[0.05 for _ in range(7)] for _ in range(7)]
        moisture = [[0.9 for _ in range(7)] for _ in range(7)]
        mask = [[1.0 for _ in range(7)] for _ in range(7)]
        for y in range(7):
            mask[y][0] = 0.0
            mask[y][-1] = 0.0
        result = simulate_snow_glacier(
            terrain, cold, moisture, 10.0, 10.0,
            years=4, active_mask=mask,
        )
        snow = as_lists(result["snow_depth_m"])
        ice = as_lists(result["glacier_ice_thickness_m"])
        for y in range(7):
            self.assertEqual(snow[y][0], 0.0)
            self.assertEqual(snow[y][-1], 0.0)
            self.assertEqual(ice[y][0], 0.0)
            self.assertEqual(ice[y][-1], 0.0)
        self.assertGreater(max(value for row in snow for value in row), 0.0)
        self.assertAlmostEqual(result["mass_balance_error_m3"], 0.0, places=5)

    def test_numpy_and_scalar_cryosphere_paths_match_with_land_mask(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("NumPy is unavailable")
        terrain = [
            [float(x * 3.0 + y * 2.0) for x in range(8)]
            for y in range(7)
        ]
        cold = [[0.08 for _ in range(8)] for _ in range(7)]
        moisture = [[0.75 for _ in range(8)] for _ in range(7)]
        mask = [[1.0 for _ in range(8)] for _ in range(7)]
        for y in range(7):
            mask[y][0] = 0.0
            mask[y][-1] = 0.0
        fast = simulate_snow_glacier(
            terrain, cold, moisture, 8.0, 12.0,
            years=4, active_mask=mask,
        )
        original_import = builtins.__import__

        def no_numpy(name, *args, **kwargs):
            if name == "numpy":
                raise ImportError("NumPy disabled for scalar cryosphere parity")
            return original_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=no_numpy):
            scalar = simulate_snow_glacier(
                terrain, cold, moisture, 8.0, 12.0,
                years=4, active_mask=mask,
            )
        for key in (
            "snow_water_equivalent_m", "snow_depth_m",
            "glacier_ice_thickness_m",
        ):
            left = as_lists(fast[key])
            right = as_lists(scalar[key])
            for y in range(len(terrain)):
                for x in range(len(terrain[0])):
                    self.assertAlmostEqual(left[y][x], right[y][x], places=5)
        self.assertAlmostEqual(
            fast["mass_balance_error_m3"], scalar["mass_balance_error_m3"],
            places=5,
        )

    def test_cryosphere_rejects_invalid_physical_parameters(self):
        grid = [[10.0 for _ in range(5)] for _ in range(5)]
        climate = [[0.2 for _ in range(5)] for _ in range(5)]
        with self.assertRaisesRegex(ValueError, "years"):
            simulate_snow_glacier(
                grid, climate, climate, 4.0, 4.0, years=0
            )
        with self.assertRaisesRegex(ValueError, "temperature"):
            simulate_snow_glacier(
                grid, climate, climate, 4.0, 4.0,
                temperature_min_c=20.0, temperature_max_c=20.0,
            )


if __name__ == "__main__":
    unittest.main()
