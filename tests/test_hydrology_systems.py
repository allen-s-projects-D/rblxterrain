# SPDX-License-Identifier: MIT
"""Regression tests for watershed routing, connected channel extraction and coast shaping."""

import unittest

from rblxterrain.hydrology import (
    STUDS_TO_METERS,
    analyze_watersheds,
    apply_coastal_shaping,
    carve_river_network,
    extract_river_network,
    simulate_2d_surface_hydrology,
    trace_downstream,
)
from rblxterrain.water_geometry import (
    build_river_water_volume,
    build_surface_water_mesh,
    build_waterfall_volume,
)


def sloped_terrain(rows=17, columns=19):
    return [
        [140.0 - y * 2.1 - x * 0.65 + 4.0 * abs(x - columns // 2) / columns
         for x in range(columns)]
        for y in range(rows)
    ]


class WatershedAnalysisTests(unittest.TestCase):
    def test_all_interior_samples_have_strictly_downhill_receivers(self):
        grid = sloped_terrain()
        result = analyze_watersheds(grid)
        width = result["width"]
        filled = result["filled_grid"]
        for y in range(1, len(grid) - 1):
            for x in range(1, len(grid[0]) - 1):
                receiver = result["receivers"][y * width + x]
                self.assertGreaterEqual(receiver, 0)
                ry, rx = divmod(receiver, width)
                self.assertLess(filled[ry][rx], filled[y][x])
                self.assertLessEqual(abs(rx - x), 1)
                self.assertLessEqual(abs(ry - y), 1)

    def test_outlet_areas_account_for_every_sample(self):
        result = analyze_watersheds(sloped_terrain())
        self.assertGreater(result["basin_count"], 0)
        self.assertAlmostEqual(
            sum(outlet["area_cells"] for outlet in result["outlets"]),
            result["width"] * result["height"],
            places=6,
        )
        self.assertTrue(all(value >= 1 for row in result["basin_ids"] for value in row))

    def test_downstream_trace_terminates_at_a_world_boundary(self):
        result = analyze_watersheds(sloped_terrain())
        path = trace_downstream(result, 8, 8)
        self.assertGreaterEqual(len(path), 2)
        x, y = path[-1]
        self.assertTrue(
            x in (0, result["width"] - 1)
            or y in (0, result["height"] - 1)
        )
        self.assertEqual(len(path), len(set(path)))

    def test_network_reaches_are_connected_and_follow_receivers(self):
        result = analyze_watersheds(sloped_terrain(25, 25))
        network = extract_river_network(
            result, minimum_accumulation_cells=3, minimum_order=1
        )
        self.assertGreater(network["channel_cell_count"], 0)
        self.assertGreater(len(network["reaches"]), 0)
        width = result["width"]
        for reach in network["reaches"]:
            self.assertGreaterEqual(len(reach["cells"]), 2)
            for first, second in zip(reach["cells"], reach["cells"][1:]):
                x, y = first
                nx, ny = second
                self.assertEqual(
                    result["receivers"][y * width + x],
                    ny * width + nx,
                )

    def test_basin_filter_keeps_only_one_terminal_catchment(self):
        result = analyze_watersheds(sloped_terrain(25, 25))
        target = result["outlets"][0]["basin_id"]
        network = extract_river_network(
            result, minimum_accumulation_cells=2, basin_id=target
        )
        for reach in network["reaches"]:
            self.assertEqual(reach["basin_id"], target)

    def test_flat_filled_depressions_keep_a_terminating_d8_graph(self):
        flat = [[12.0 for _ in range(13)] for _ in range(13)]
        result = analyze_watersheds(flat)
        self.assertAlmostEqual(
            sum(item["area_cells"] for item in result["outlets"]),
            13 * 13,
            places=6,
        )
        for y in range(1, 12):
            for x in range(1, 12):
                path = trace_downstream(result, x, y)
                self.assertGreaterEqual(len(path), 2)
                self.assertEqual(len(path), len(set(path)))

    def test_lake_spill_path_forces_a_downstream_river_reach(self):
        result = analyze_watersheds(sloped_terrain(25, 25))
        path = trace_downstream(result, 12, 12)
        basin_id = result["basin_ids"][12][12]
        network = extract_river_network(
            result,
            minimum_accumulation_cells=100000.0,
            minimum_order=1,
            basin_id=basin_id,
            mandatory_paths=[path],
        )
        self.assertGreaterEqual(network["channel_cell_count"], len(path))
        self.assertGreaterEqual(len(network["reaches"]), 1)
        cells = {
            (x, y)
            for reach in network["reaches"]
            for x, y in reach["cells"]
        }
        self.assertTrue(set(path).issubset(cells))

    def test_invalid_grids_and_thresholds_are_rejected(self):
        with self.assertRaises(ValueError):
            analyze_watersheds([[1.0, 2.0], [3.0, 4.0]])
        result = analyze_watersheds(sloped_terrain())
        with self.assertRaises(ValueError):
            extract_river_network(result, minimum_accumulation_cells=0)


class RiverValleyTests(unittest.TestCase):
    def test_channel_and_valley_carving_widen_with_higher_order(self):
        grid = [[100.0 for _ in range(41)] for _ in range(41)]
        reach = {
            "cells": [(x, 20) for x in range(3, 22)],
            "stream_order": 3,
        }
        stats = carve_river_network(
            grid, [reach], 4.0, 4.0, 900.0,
            channel_width_studs=16.0, channel_depth_studs=8.0,
            valley_width_studs=80.0, valley_depth_studs=20.0,
        )
        self.assertGreater(stats["changed_cells"], 0)
        self.assertLess(grid[20][12], 100.0)
        self.assertLess(grid[18][12], 100.0)
        self.assertEqual(grid[0][0], 100.0)


class WaterSurfaceTests(unittest.TestCase):
    def test_runoff_solver_can_return_water_depth_and_surface_fields(self):
        grid = [[20.0 for _ in range(5)] for _ in range(5)]
        stats = simulate_2d_surface_hydrology(
            grid, 4.0, 4.0, rainfall_mm_per_hour=25.0,
            infiltration_mm_per_hour=0.0, duration_seconds=3600.0,
            time_step_seconds=60.0, open_boundary=False,
            erosion_rate_mm_per_hour=0.0, deposition_rate_mm_per_hour=0.0,
            return_water_grid=True,
        )
        depths = stats["water_depth_grid_m"]
        surfaces = stats["water_surface_grid_studs"]
        self.assertEqual(len(depths), 5)
        self.assertEqual(len(depths[0]), 5)
        self.assertAlmostEqual(depths[2][2], 0.025, places=6)
        self.assertAlmostEqual(
            surfaces[2][2] - grid[2][2],
            depths[2][2] / STUDS_TO_METERS,
            places=6,
        )

    def test_surface_water_mesh_joins_only_contiguous_wet_samples(self):
        surfaces = [
            [2.0, 2.0, 2.0],
            [2.0, 2.0, 2.0],
            [2.0, 2.0, 2.0],
        ]
        depths = [
            [0.01, 0.01, 0.01],
            [0.01, 0.0, 0.01],
            [0.01, 0.01, 0.01],
        ]
        mesh = build_surface_water_mesh(
            surfaces, depths, 0.0, 0.0, 4.0, 4.0,
        )
        self.assertEqual(mesh["wet_sample_count"], 8)
        self.assertEqual(mesh["wet_cell_count"], 0)
        self.assertEqual(mesh["triangles"], [])

    def test_river_water_volume_is_closed_and_tracks_varying_depth(self):
        mesh = build_river_water_volume(
            [(0, 0, 4, 2.0), (4, 0, 3, 2.5), (8, 2, 1, 3.0)],
            2.0,
        )
        edge_counts = {}
        for triangle in mesh["triangles"]:
            for a, b in zip(triangle, triangle[1:] + triangle[:1]):
                edge = tuple(sorted((a, b)))
                edge_counts[edge] = edge_counts.get(edge, 0) + 1
        self.assertTrue(edge_counts)
        self.assertTrue(all(count == 2 for count in edge_counts.values()))
        self.assertGreater(max(v[2] for v in mesh["vertices"]), 4.0)

    def test_waterfall_volume_is_closed_and_requires_minimum_drop(self):
        mesh = build_waterfall_volume(
            (0, 0, 20), (4, 0, 5), 3.0,
            minimum_drop_studs=8.0,
        )
        edge_counts = {}
        for triangle in mesh["triangles"]:
            for a, b in zip(triangle, triangle[1:] + triangle[:1]):
                edge = tuple(sorted((a, b)))
                edge_counts[edge] = edge_counts.get(edge, 0) + 1
        self.assertTrue(all(count == 2 for count in edge_counts.values()))
        with self.assertRaises(ValueError):
            build_waterfall_volume((0, 0, 5), (4, 0, 4), 3.0, minimum_drop_studs=2.0)


class CoastalShapingTests(unittest.TestCase):
    def test_beach_tidal_shelf_and_cliff_lip_are_shaped(self):
        grid = [
            [-5.0 if x < 10 else 20.0 for x in range(21)]
            for _ in range(21)
        ]
        stats = apply_coastal_shaping(
            grid, 4.0, 4.0, 0.0,
            beach_width_studs=12.0, beach_height_studs=1.0,
            tidal_flat_width_studs=8.0, tidal_flat_depth_studs=1.0,
            cliff_band_width_studs=8.0, cliff_lip_height_studs=5.0,
            generate_islands=False,
        )
        self.assertGreater(stats["changed_cells"], 0)
        self.assertLess(grid[10][10], 20.0)
        self.assertGreater(grid[10][11], grid[10][10])

    def test_optional_world_edge_can_be_treated_as_a_coast(self):
        land = [[10.0 for _ in range(9)] for _ in range(9)]
        no_shore = [row[:] for row in land]
        shore = [row[:] for row in land]
        stats_without = apply_coastal_shaping(
            no_shore, 4.0, 4.0, 0.0,
            beach_width_studs=8.0, beach_height_studs=1.0,
            tidal_flat_width_studs=0.0, cliff_band_width_studs=0.0,
            generate_islands=False, boundary_is_shore=False,
        )
        stats_with = apply_coastal_shaping(
            shore, 4.0, 4.0, 0.0,
            beach_width_studs=8.0, beach_height_studs=1.0,
            tidal_flat_width_studs=0.0, cliff_band_width_studs=0.0,
            generate_islands=False, boundary_is_shore=True,
        )
        self.assertEqual(stats_without["changed_cells"], 0)
        self.assertGreater(stats_with["changed_cells"], 0)
        self.assertLess(shore[4][0], no_shore[4][0])

    def test_offshore_islets_are_seeded_and_deterministic(self):
        source = [[-4.0 for _ in range(25)] for _ in range(25)]
        a = [row[:] for row in source]
        b = [row[:] for row in source]
        stats_a = apply_coastal_shaping(
            a, 4.0, 4.0, 0.0, beach_width_studs=0.0,
            cliff_band_width_studs=0.0, generate_islands=True,
            island_spacing_studs=24.0, island_radius_studs=12.0,
            island_peak_height_studs=16.0, island_seed=73,
        )
        stats_b = apply_coastal_shaping(
            b, 4.0, 4.0, 0.0, beach_width_studs=0.0,
            cliff_band_width_studs=0.0, generate_islands=True,
            island_spacing_studs=24.0, island_radius_studs=12.0,
            island_peak_height_studs=16.0, island_seed=73,
        )
        self.assertGreater(stats_a["offshore_islands"], 0)
        self.assertEqual(stats_a["island_centers"], stats_b["island_centers"])
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
