# SPDX-License-Identifier: MIT
"""Tests for the two-dimensional river water and sediment solver."""
import copy
import unittest

from rblxterrain.shaping import simulate_river_hydrology


class RiverHydrology2DTests(unittest.TestCase):
    def setUp(self):
        self.grid = [
            [max(0.0, 8.0 - min(x, 7) * 0.8) for x in range(13)]
            for _ in range(9)
        ]

    def test_depth_averaged_water_is_conserved_across_grid_storage_and_exits(self):
        grid = copy.deepcopy(self.grid)
        result = simulate_river_hydrology(
            grid, 0.0, 0.0, 1.0, 1.0,
            [(0.0, 4.0), (12.0, 4.0)],
            width=8.0, discharge_m3_s=1.5, roughness=0.035,
            time_step_seconds=1.0, simulation_steps=128,
            sediment_capacity=0.15, erosion_rate_m_per_hour=12.0,
            deposition_rate_m_per_hour=12.0,
        )
        self.assertEqual(result["model"], "2D depth-averaged shallow-water grid")
        self.assertGreater(result["active_cell_count"], 13)
        self.assertGreater(result["source_cell_count"], 0)
        self.assertGreater(result["outlet_cell_count"], 0)
        self.assertGreater(result["max_water_depth_m"], 0.0)
        self.assertAlmostEqual(
            result["water_in_m3"],
            result["water_out_m3"] + result["water_stored_m3"],
            places=6,
        )
        self.assertGreater(result["water_downstream_m3"], 0.0)

    def test_sediment_is_conserved_between_bed_changes_transport_and_storage(self):
        grid = copy.deepcopy(self.grid)
        result = simulate_river_hydrology(
            grid, 0.0, 0.0, 1.0, 1.0,
            [(0.0, 4.0), (12.0, 4.0)],
            width=8.0, discharge_m3_s=1.5, roughness=0.035,
            time_step_seconds=1.0, simulation_steps=128,
            sediment_capacity=0.15, erosion_rate_m_per_hour=12.0,
            deposition_rate_m_per_hour=12.0,
        )
        self.assertGreater(result["sediment_eroded_m3"], 0.0)
        self.assertGreaterEqual(result["sediment_deposited_m3"], 0.0)
        self.assertGreaterEqual(result["sediment_exported_m3"], 0.0)
        self.assertGreaterEqual(result["sediment_stored_m3"], 0.0)
        self.assertAlmostEqual(
            result["sediment_eroded_m3"],
            result["sediment_deposited_m3"] +
            result["sediment_exported_m3"] +
            result["sediment_stored_m3"],
            places=6,
        )
        self.assertNotEqual(grid, self.grid)

    def test_active_cell_budget_stops_unbounded_river_domains(self):
        with self.assertRaisesRegex(ValueError, "active cells"):
            simulate_river_hydrology(
                copy.deepcopy(self.grid), 0.0, 0.0, 1.0, 1.0,
                [(0.0, 4.0), (12.0, 4.0)],
                width=8.0, simulation_steps=1, max_active_cells=16,
            )

    def test_invalid_physical_parameters_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "roughness"):
            simulate_river_hydrology(
                copy.deepcopy(self.grid), 0.0, 0.0, 1.0, 1.0,
                [(0.0, 4.0), (12.0, 4.0)],
                width=8.0, roughness=0.0,
            )


if __name__ == "__main__":
    unittest.main()
