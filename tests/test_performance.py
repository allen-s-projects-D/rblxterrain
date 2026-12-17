# SPDX-License-Identifier: MIT
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from rblxterrain.performance import (
    resolve_resolution,
    estimate_generation_memory,
    validate_tile_boundaries,
)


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
        tile["depth"] = 3.0
        result = validate_tile_boundaries([
            self.tile("left", left, 1.0, 1.0), tile,
        ])
        self.assertFalse(result["valid"])
        self.assertIn("different sample lattices", result["edges"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
