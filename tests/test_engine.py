# SPDX-License-Identifier: MIT
import math
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from rblxterrain import TerrainConfig, generate_heightfield, apply_hydraulic_erosion, apply_thermal_erosion, apply_river_carving
from rblxterrain.export import write_heightmap_png, write_heightmap_metadata
from rblxterrain.engine import generate_heightfield_steps, iter_hydraulic_erosion, iter_thermal_erosion

class TerrainConfigDefaultTests(unittest.TestCase):
    def test_starter_config_is_modest_and_uses_a_random_seed(self):
        with patch(
            "rblxterrain.engine.secrets.randbelow",
            side_effect=[123456, 654321],
        ) as random_seed:
            first = TerrainConfig()
            second = TerrainConfig()

        self.assertEqual((first.width, first.depth, first.world_span), (2048.0, 2048.0, 2048.0))
        self.assertEqual(first.height, 512.0)
        self.assertEqual(first.resolution, 129)
        self.assertEqual((first.seed, second.seed), (123456, 654321))
        random_seed.assert_any_call(2_147_483_648)
        self.assertEqual(random_seed.call_count, 2)

    def test_explicit_seed_overrides_random_default(self):
        with patch("rblxterrain.engine.secrets.randbelow", return_value=999):
            config = TerrainConfig(seed=42)
        self.assertEqual(config.seed, 42)


class TerrainEngineTests(unittest.TestCase):
    def test_deterministic_and_dimensions(self):
        cfg=TerrainConfig(resolution=33,seed=42)
        a=generate_heightfield(cfg); b=generate_heightfield(cfg)
        if hasattr(a, "tolist"):
            a, b = a.tolist(), b.tolist()
        self.assertEqual(a,b)
        self.assertEqual(len(a),33); self.assertEqual(len(a[0]),33)
    def test_adjacent_tiles_share_exact_edge_samples(self):
        left=generate_heightfield(TerrainConfig(width=32,depth=32,world_span=256,origin_x=0,origin_y=0,resolution=33,seed=42))
        right=generate_heightfield(TerrainConfig(width=32,depth=32,world_span=256,origin_x=32,origin_y=0,resolution=33,seed=42))
        self.assertEqual([row[-1] for row in left],[row[0] for row in right])

    def test_incremental_heightfield_matches_synchronous_api(self):
        cfg = TerrainConfig(resolution=33, seed=42)
        steps = generate_heightfield_steps(cfg, batch_rows=5)
        updates = []
        while True:
            try:
                updates.append(next(steps))
            except StopIteration as completed:
                incremental = completed.value
                break
        synchronous = generate_heightfield(cfg)
        if hasattr(synchronous, "tolist"):
            synchronous = synchronous.tolist()
            incremental = incremental.tolist()
        self.assertEqual(incremental, synchronous)
        self.assertGreater(len(updates), 1)
        self.assertEqual(updates[-1]["progress"], 1.0)


    def test_spawned_process_generation_matches_synchronous_api(self):
        from rblxterrain.workers import generate_heightfield_process_steps
        cfg = TerrainConfig(resolution=17, seed=43)
        steps = generate_heightfield_process_steps(cfg, poll_seconds=0.02)
        updates = []
        while True:
            try:
                updates.append(next(steps))
            except StopIteration as completed:
                isolated = completed.value
                break
        synchronous = generate_heightfield(cfg)
        if hasattr(synchronous, "tolist"):
            synchronous = synchronous.tolist()
            isolated = isolated.tolist()
        self.assertEqual(isolated, synchronous)
        self.assertTrue(all(
            update.get("stage") == "base" and 0.0 <= update.get("progress", -1) <= 1.0
            for update in updates
        ))
        self.assertGreaterEqual(len(updates), 1)
        progress = [update["progress"] for update in updates]
        self.assertEqual(progress, sorted(progress))

    def test_isolated_hydraulic_erosion_matches_in_process_result(self):
        from rblxterrain.workers import generate_grid_process_steps
        parameters = {
            "iterations": 160,
            "rain": 0.035,
            "capacity": 2.4,
            "deposition": 0.28,
            "seed": 91,
            "inertia": 0.32,
            "evaporation": 0.015,
            "minimum_slope": 0.01,
        }
        source = [[float(40 - x * 0.6 - y * 0.3 + ((x * y) % 7) * 0.05)
                   for x in range(17)] for y in range(17)]
        expected = [row[:] for row in source]
        expected_steps = iter_hydraulic_erosion(
            expected,
            parameters["iterations"], parameters["rain"], parameters["capacity"],
            parameters["deposition"], parameters["seed"], parameters["inertia"],
            parameters["evaporation"], parameters["minimum_slope"],
        )
        for _ in expected_steps:
            pass
        worker_steps = generate_grid_process_steps(
            "hydraulic_erosion", [row[:] for row in source], parameters,
            poll_seconds=0.02,
        )
        updates = []
        while True:
            try:
                updates.append(next(worker_steps))
            except StopIteration as completed:
                actual = completed.value
                break
        self.assertEqual(actual, expected)
        self.assertTrue(updates)
        progress = [update["progress"] for update in updates]
        self.assertEqual(progress, sorted(progress))
        self.assertTrue(all(update["stage"] == "erosion" for update in updates))

    def test_isolated_thermal_scree_matches_in_process_result(self):
        from rblxterrain.geology import iter_scree_transport
        from rblxterrain.workers import generate_grid_process_steps
        parameters = {
            "iterations": 2,
            "scree_iterations": 2,
            "talus": 0.035,
            "strength": 0.18,
            "scree_angle": 32.0,
            "scree_strength": 0.14,
            "height_scale": 180.0,
            "spacing_x": 2.0,
            "spacing_y": 2.5,
        }
        source = [[float(20 + 0.35 * x + 0.18 * y + ((x * y) % 5) * 0.07)
                   for x in range(17)] for y in range(17)]
        expected = [row[:] for row in source]
        thermal_steps = iter_thermal_erosion(
            expected, parameters["iterations"], parameters["talus"], parameters["strength"]
        )
        while True:
            try:
                next(thermal_steps)
            except StopIteration as completed:
                expected = completed.value
                break
        scree_steps = iter_scree_transport(
            expected, parameters["spacing_x"], parameters["spacing_y"],
            talus_angle_degrees=parameters["scree_angle"],
            strength=parameters["scree_strength"],
            iterations=parameters["scree_iterations"],
            height_scale=parameters["height_scale"],
        )
        while True:
            try:
                next(scree_steps)
            except StopIteration as completed:
                expected = completed.value
                break
        worker_steps = generate_grid_process_steps(
            "thermal_scree", [row[:] for row in source], parameters,
            poll_seconds=0.02,
        )
        updates = []
        while True:
            try:
                updates.append(next(worker_steps))
            except StopIteration as completed:
                actual = completed.value
                break
        self.assertEqual(actual, expected)
        self.assertTrue(updates)
        progress = [update["progress"] for update in updates]
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[-1], 1.0)

    def test_hydraulic_erosion_iterator_matches_compatibility_wrapper(self):
        base = [[float(20 - x - y) for x in range(17)] for y in range(17)]
        synchronous = [row[:] for row in base]
        incremental = [row[:] for row in base]
        apply_hydraulic_erosion(synchronous, iterations=100, seed=17)
        steps = iter_hydraulic_erosion(incremental, iterations=100, seed=17, batch_drops=13)
        progress = []
        while True:
            try:
                progress.append(next(steps))
            except StopIteration as completed:
                incremental = completed.value
                break
        self.assertEqual(incremental, synchronous)
        self.assertGreater(len(progress), 1)
        self.assertEqual(progress[-1]["progress"], 1.0)

    def test_thermal_erosion_iterator_matches_compatibility_wrapper(self):
        base = [[0.0 for _ in range(17)] for _ in range(17)]
        base[8][8] = 1.0
        synchronous = [row[:] for row in base]
        incremental = [row[:] for row in base]
        apply_thermal_erosion(synchronous, iterations=2, talus=0.01, strength=0.3)
        steps = iter_thermal_erosion(incremental, iterations=2, talus=0.01, strength=0.3, batch_rows=4)
        progress = []
        while True:
            try:
                progress.append(next(steps))
            except StopIteration as completed:
                incremental = completed.value
                break
        self.assertEqual(incremental, synchronous)
        self.assertGreater(len(progress), 2)
        self.assertEqual(progress[-1]["progress"], 1.0)

    def test_seed_changes_output(self):
        a=generate_heightfield(TerrainConfig(resolution=33,seed=42))
        b=generate_heightfield(TerrainConfig(resolution=33,seed=43))
        if hasattr(a, "tolist"):
            a, b = a.tolist(), b.tolist()
        self.assertNotEqual(a,b)
    def test_erosion_preserves_grid_shape_and_finite_bathymetry(self):
        grid=generate_heightfield(TerrainConfig(resolution=33))
        apply_hydraulic_erosion(grid,iterations=25)
        apply_thermal_erosion(grid,iterations=2)
        self.assertEqual(len(grid),33)
        self.assertTrue(all(math.isfinite(v) for row in grid for v in row))
    def test_hydraulic_droplets_can_reach_grid_edge_without_wrapping(self):
        # A downhill plane encourages droplets to leave the interior. The
        # simulation must stop at the boundary rather than wrap or index past it.
        grid = [[float(20 - x - y) for x in range(9)] for y in range(9)]
        result = apply_hydraulic_erosion(
            grid, iterations=200, rain=0.035, capacity=3.0,
            deposition=0.3, seed=11,
        )
        self.assertIs(result, grid)
        self.assertEqual(len(grid), 9)
        self.assertTrue(all(math.isfinite(value) for row in grid for value in row))

    def test_river_carving_preserves_shape_and_finite_bathymetry(self):
        grid=generate_heightfield(TerrainConfig(resolution=33, seed=42))
        before=sum(sum(row) for row in grid)
        apply_river_carving(grid,strength=0.05,threshold_ratio=0.001)
        after=sum(sum(row) for row in grid)
        self.assertLess(after,before)
        self.assertEqual(len(grid),33)
        self.assertTrue(all(math.isfinite(v) for row in grid for v in row))
    def test_heightmap_is_16bit_png(self):
        grid=[[0.0,0.5],[0.75,1.0]]
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"height.png")
            write_heightmap_png(path,grid)
            with open(path,"rb") as f: data=f.read()
            self.assertEqual(data[:8],b"\x89PNG\r\n\x1a\n")
            self.assertEqual(data[24],16)
            sidecar=write_heightmap_metadata(path,grid,1024,2048,500,42)
            self.assertTrue(os.path.exists(sidecar))
            with open(sidecar,encoding="utf-8") as f: metadata=f.read()
            self.assertIn('"maximum_elevation_studs": 500.0',metadata)

    def test_thermal_erosion_conserves_material_and_relaxes_a_peak(self):
        grid = [[0.0 for _ in range(9)] for _ in range(9)]
        grid[4][4] = 1.0
        before = sum(sum(row) for row in grid)
        apply_thermal_erosion(grid, iterations=2, talus=0.01, strength=0.3)
        after = sum(sum(row) for row in grid)
        self.assertAlmostEqual(after, before, places=10)
        self.assertGreaterEqual(grid[4][4], 0.0)
        self.assertLess(grid[4][4], 1.0)
        self.assertGreater(sum(sum(row) for row in grid), 0.0)
        self.assertTrue(all(math.isfinite(value) for row in grid for value in row))

    def test_hydraulic_erosion_is_deterministic_and_tracks_removed_sediment(self):
        base = [
            [max(0.0, 1.0 - 0.03 * math.sqrt((x - 12) ** 2 + (y - 12) ** 2)) for x in range(25)]
            for y in range(25)
        ]
        first = [row[:] for row in base]
        second = [row[:] for row in base]
        before = sum(sum(row) for row in base)
        apply_hydraulic_erosion(first, iterations=500, rain=0.035, seed=19)
        apply_hydraulic_erosion(second, iterations=500, rain=0.035, seed=19)
        self.assertEqual(first, second)
        self.assertNotEqual(first, base)
        self.assertAlmostEqual(sum(sum(row) for row in first), before, places=6)
        self.assertTrue(all(math.isfinite(value) for row in first for value in row))

if __name__ == "__main__": unittest.main()
