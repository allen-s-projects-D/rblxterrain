# SPDX-License-Identifier: MIT
import unittest

from rblxterrain.hydrology import simulate_2d_surface_hydrology


class SurfaceHydrology2DTests(unittest.TestCase):
    def test_closed_basin_water_balance_and_determinism(self):
        grid = [[float(x + z) for x in range(7)] for z in range(7)]
        first_grid = [row[:] for row in grid]
        second_grid = [row[:] for row in grid]
        first = simulate_2d_surface_hydrology(
            first_grid, 4.0, 4.0,
            rainfall_mm_per_hour=35.0,
            infiltration_mm_per_hour=5.0,
            duration_seconds=120.0,
            time_step_seconds=5.0,
            open_boundary=False,
        )
        second = simulate_2d_surface_hydrology(
            second_grid, 4.0, 4.0,
            rainfall_mm_per_hour=35.0,
            infiltration_mm_per_hour=5.0,
            duration_seconds=120.0,
            time_step_seconds=5.0,
            open_boundary=False,
        )
        self.assertEqual(first_grid, second_grid)
        self.assertAlmostEqual(
            first["water_input_m3"],
            first["water_infiltrated_m3"] + first["water_outlet_m3"] + first["water_stored_m3"],
            places=9,
        )
        self.assertAlmostEqual(first["water_balance_error_m3"], 0.0, places=9)
        self.assertGreater(first["water_stored_m3"], 0.0)

    def test_open_boundary_drains_and_exports_sediment(self):
        grid = [[float(12 - z * 0.4) for _ in range(7)] for z in range(7)]
        stats = simulate_2d_surface_hydrology(
            grid, 4.0, 4.0,
            rainfall_mm_per_hour=80.0,
            infiltration_mm_per_hour=0.0,
            duration_seconds=180.0,
            time_step_seconds=5.0,
            sediment_capacity=0.5,
            erosion_rate_mm_per_hour=25.0,
            deposition_rate_mm_per_hour=5.0,
            open_boundary=True,
        )
        self.assertGreater(stats["water_outlet_m3"], 0.0)
        self.assertGreater(stats["flowed_cell_count"], 0)
        self.assertAlmostEqual(
            stats["sediment_eroded_m3"],
            stats["sediment_deposited_m3"] + stats["sediment_exported_m3"] + stats["sediment_stored_m3"],
            places=8,
        )
        self.assertAlmostEqual(stats["sediment_balance_error_m3"], 0.0, places=8)

    def test_flat_closed_terrain_conserves_water_without_erosion(self):
        grid = [[10.0 for _ in range(5)] for _ in range(5)]
        before = [row[:] for row in grid]
        stats = simulate_2d_surface_hydrology(
            grid, 4.0, 4.0, rainfall_mm_per_hour=20.0,
            infiltration_mm_per_hour=0.0, duration_seconds=60.0,
            time_step_seconds=10.0, erosion_rate_mm_per_hour=10.0,
            open_boundary=False,
        )
        self.assertEqual(grid, before)
        self.assertAlmostEqual(stats["water_input_m3"], stats["water_stored_m3"], places=9)
        self.assertEqual(stats["sediment_eroded_m3"], 0.0)

    def test_cell_step_budget_and_invalid_parameters_are_rejected(self):
        grid = [[0.0 for _ in range(5)] for _ in range(5)]
        with self.assertRaisesRegex(ValueError, "Manning roughness"):
            simulate_2d_surface_hydrology(grid, 4, 4, manning_roughness=0.0)
        large_grid = [[0.0 for _ in range(100)] for _ in range(100)]
        with self.assertRaisesRegex(ValueError, "cell-step budget"):
            simulate_2d_surface_hydrology(
                large_grid, 4, 4, duration_seconds=5000,
                time_step_seconds=10,
            )


if __name__ == "__main__":
    unittest.main()
