# SPDX-License-Identifier: MIT
import math
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from rblxterrain.cache import grid_digest
from rblxterrain.performance import (
    resolve_resolution,
    estimate_generation_memory,
    validate_tile_boundaries,
    ProcessMemorySampler,
    calibrate_memory_ratio,
    adaptive_sample_indices,
    adaptive_sample_indices_flat,
)


class GridDigestTests(unittest.TestCase):
    def test_numpy_and_pure_python_digest_paths_are_identical(self):
        grid = [
            [0.0, 1.25, -2.5],
            [3.75, 4.0, 8.125],
        ]
        numpy_digest = grid_digest(grid)
        with patch.dict(sys.modules, {"numpy": None}):
            fallback_digest = grid_digest(grid)
        self.assertEqual(numpy_digest, fallback_digest)

    def test_digest_changes_when_a_sample_changes(self):
        original = [[0.0, 1.0], [2.0, 3.0]]
        changed = [[0.0, 1.0], [2.0, 3.0001]]
        self.assertNotEqual(grid_digest(original), grid_digest(changed))


class ResolutionAndMemoryTests(unittest.TestCase):
    def test_manual_resolution_preserves_existing_odd_grid_contract(self):
        self.assertEqual(resolve_resolution(1024, 512, 128, "MANUAL"), 129)
        self.assertEqual(resolve_resolution(1024, 512, 129, "MANUAL"), 129)

    def test_adaptive_resolution_tracks_world_scale(self):
        preview = resolve_resolution(36864, 24576, 257, "PREVIEW")
        authoring = resolve_resolution(36864, 24576, 257, "AUTHORING")
        detailed = resolve_resolution(36864, 24576, 257, "DETAIL")
        self.assertLess(preview, authoring)
        self.assertLess(authoring, detailed)
        self.assertEqual(detailed % 2, 1)
        self.assertLessEqual(detailed * detailed, 1100000)

    def test_resolution_rejects_invalid_modes_and_dimensions(self):
        with self.assertRaisesRegex(ValueError, "positive and finite"):
            resolve_resolution(0, 100, 33, "PREVIEW")
        with self.assertRaisesRegex(ValueError, "Unknown"):
            resolve_resolution(100, 100, 33, "UNSUPPORTED")

    def test_memory_estimate_is_monotonic_and_fallback_is_more_conservative(self):
        small = estimate_generation_memory(129, 129, numpy_available=True)
        large = estimate_generation_memory(257, 257, numpy_available=True)
        fallback = estimate_generation_memory(257, 257, numpy_available=False)
        self.assertLess(small["estimated_peak_bytes"], large["estimated_peak_bytes"])
        self.assertGreater(fallback["estimated_peak_bytes"], large["estimated_peak_bytes"])
        self.assertEqual(large["vertices"], 257 * 257)
        self.assertTrue(math.isfinite(large["estimated_peak_mb"]))



    def test_calibrated_memory_estimate_uses_observed_multiplier(self):
        baseline = estimate_generation_memory(129, 129, numpy_available=True)
        calibrated = estimate_generation_memory(
            129, 129, numpy_available=True, calibration_ratio=2.0
        )
        self.assertAlmostEqual(
            calibrated["calibrated_peak_bytes"],
            baseline["estimated_peak_bytes"] * 2.0,
            delta=1,
        )
        with self.assertRaisesRegex(ValueError, "calibration ratio"):
            estimate_generation_memory(33, 33, calibration_ratio=0.1)

    def test_calibration_moves_toward_measured_growth_and_ignores_missing_samples(self):
        self.assertAlmostEqual(
            calibrate_memory_ratio(1.0, 1000, 2000, smoothing=0.5), 1.5
        )
        self.assertEqual(calibrate_memory_ratio(1.75, 1000, None), 1.75)
        self.assertEqual(calibrate_memory_ratio(1.75, 1000, 0), 1.75)

    def test_process_memory_sampler_records_peak_growth(self):
        from unittest.mock import patch
        snapshots = [
            {"rss_bytes": 1000, "peak_rss_bytes": 1500, "measurement_source": "psutil+resource"},
            {"rss_bytes": 1500, "peak_rss_bytes": 1800, "measurement_source": "psutil+resource"},
            {"rss_bytes": 1200, "peak_rss_bytes": 2200, "measurement_source": "psutil+resource"},
        ]
        with patch("rblxterrain.performance.process_memory_snapshot", side_effect=snapshots):
            sampler = ProcessMemorySampler()
            sampler.sample()
            result = sampler.finish()
        self.assertTrue(result["is_measurement"])
        self.assertEqual(result["baseline_rss_bytes"], 1000)
        self.assertEqual(result["peak_rss_bytes"], 2200)
        self.assertEqual(result["observed_growth_bytes"], 700)
        self.assertEqual(result["sampled_rss_growth_bytes"], 500)
        self.assertEqual(result["high_water_growth_bytes"], 700)
        self.assertEqual(result["peak_sampled_rss_bytes"], 1500)
        self.assertEqual(result["peak_process_high_water_bytes"], 2200)
        self.assertGreaterEqual(result["elapsed_seconds"], 0.0)

    def test_adaptive_preview_indices_preserve_bounds_and_sample_budget(self):
        rows, columns = 40, 80
        grid = [
            [0.0 if x < 39 else (1.0 if x < 41 else 0.0) for x in range(columns)]
            for _ in range(rows)
        ]
        x_indices = adaptive_sample_indices(grid, 16, axis="X")
        z_indices = adaptive_sample_indices(grid, 12, axis="Z")
        from array import array
        flat = array("f", (value for row in grid for value in row))
        flat_x_indices = adaptive_sample_indices_flat(flat, columns, rows, 16, axis="X")
        self.assertEqual(x_indices[0], 0)
        self.assertEqual(x_indices[-1], columns - 1)
        self.assertEqual(z_indices[0], 0)
        self.assertEqual(z_indices[-1], rows - 1)
        self.assertLessEqual(len(x_indices), 16)
        self.assertLessEqual(len(z_indices), 12)
        self.assertEqual(sorted(set(x_indices)), x_indices)
        self.assertEqual(flat_x_indices, x_indices)
        self.assertTrue(any(38 <= index <= 42 for index in x_indices))


class LargeWorldIntegrationContractTests(unittest.TestCase):
    def test_generation_uses_field_cache_and_memory_measurement(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "operators.py").read_text(encoding="utf-8")
        self.assertIn("ProcessMemorySampler()", source)
        self.assertIn("calibrate_memory_ratio(", source)
        self.assertIn('get_cached_key("terrain-base"', source)
        self.assertIn('get_cached_key("terrain-layer"', source)
        self.assertIn('get_cached_key("terrain-biome"', source)
        self.assertIn('store_cached_key("terrain-layer"', source)
        self.assertIn('"world_base_elevation": _world_base_elevation_signature(source)', source)

    def test_local_region_rebuild_uses_a_cropped_window_and_partial_attribute_writes(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "world_designer.py").read_text(encoding="utf-8")
        self.assertIn("def _rebuild_region_area_local(", source)
        self.assertIn("if force_local:", source)
        self.assertIn("_write_point_attribute_window(", source)
        self.assertIn("padding = 2", source)

    def test_preview_uses_three_lods_and_curvature_adaptive_sampling(self):
        root = Path(__file__).resolve().parents[1]
        analysis = (root / "analysis_ops.py").read_text(encoding="utf-8")
        preview = (root / "preview_ops.py").read_text(encoding="utf-8")
        ui = (root / "ui.py").read_text(encoding="utf-8")
        self.assertIn('("OVERVIEW", "Overview (128)"', analysis)
        self.assertIn('("BALANCED", "Balanced (256)"', analysis)
        self.assertIn('("DETAIL", "Detail (512)"', analysis)
        self.assertIn("adaptive_sample_indices_flat(", preview)
        self.assertIn('column.prop(settings, "world_preview_lod")', ui)

    def test_export_is_tile_modal_and_checkpoint_resumable(self):
        root = Path(__file__).resolve().parents[1]
        operators = (root / "operators.py").read_text(encoding="utf-8")
        exporter = (root / "rblxterrain" / "roblox_package.py").read_text(encoding="utf-8")
        self.assertIn("def modal(self, context, event):", operators)
        self.assertIn("yield from export_roblox_tiles_steps(", operators)
        self.assertIn("ExportCheckpoint.json", operators)
        self.assertIn("def export_roblox_tiles_steps(", exporter)
        self.assertIn("RBLX Terrain Export Checkpoint", exporter)
        self.assertIn("if bpy.app.background or context.window is None:", operators)

    def test_environment_placements_are_grouped_into_atomic_stream_sectors(self):
        root = Path(__file__).resolve().parents[1]
        plugin = (root / "roblox-studio-plugin" / "RBLXTerrainStudio.plugin.lua").read_text(encoding="utf-8")
        self.assertIn("spatialSectorSize = 256", plugin)
        self.assertIn("RBLXTerrainSpatialSector", plugin)
        self.assertIn("sector.ModelStreamingMode = Enum.ModelStreamingMode.Atomic", plugin)
        self.assertIn("sector.LevelOfDetail = Enum.ModelLevelOfDetail.SLIM", plugin)

class TileBoundaryValidationTests(unittest.TestCase):
    def tile(self, name, grid, origin_x, origin_y):
        return {
            "name": name,
            "grid": grid,
            "origin_x": origin_x,
            "origin_y": origin_y,
            "width": 2.0,
            "depth": 2.0,
        }

    def test_matching_edges_validate(self):
        left = [[0.0, 1.0, 2.0], [1.0, 2.0, 3.0], [2.0, 3.0, 4.0]]
        right = [[2.0, 3.0, 4.0], [3.0, 4.0, 5.0], [4.0, 5.0, 6.0]]
        result = validate_tile_boundaries([
            self.tile("left", left, 1.0, 1.0),
            self.tile("right", right, 3.0, 1.0),
        ])
        self.assertTrue(result["valid"])
        self.assertEqual(result["shared_edge_count"], 1)
        self.assertEqual(result["edges"][0]["max_error"], 0.0)

    def test_mismatched_edges_are_reported_with_maximum_delta(self):
        left = [[0.0, 1.0, 2.0] for _ in range(3)]
        right = [[3.0, 4.0, 5.0] for _ in range(3)]
        result = validate_tile_boundaries([
            self.tile("left", left, 1.0, 1.0),
            self.tile("right", right, 3.0, 1.0),
        ])
        self.assertFalse(result["valid"])
        self.assertEqual(result["mismatched_edge_count"], 1)
        self.assertEqual(result["edges"][0]["max_error"], 1.0)

    def test_different_edge_lattices_are_invalid(self):
        left = [[0.0, 1.0, 2.0] for _ in range(3)]
        right = [[2.0, 3.0, 4.0] for _ in range(4)]
        tile = self.tile("right", right, 3.0, 1.0)
        tile["depth"] = 2.0
        result = validate_tile_boundaries([
            self.tile("left", left, 1.0, 1.0), tile,
        ])
        self.assertFalse(result["valid"])
        self.assertIn("different sample lattices", result["edges"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
