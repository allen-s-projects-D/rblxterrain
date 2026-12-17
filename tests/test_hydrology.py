# SPDX-License-Identifier: MIT
import unittest

from rblxterrain.hydrology import apply_river_carving, analyze_watersheds
from rblxterrain.cache import cache_info, clear_cache


class HydrologyTests(unittest.TestCase):
    def test_priority_flood_mfd_results_are_cached_and_returned_detached(self):
        clear_cache()
        grid = [
            [float(30 - x * 0.4 - y * 0.7 + (x * y % 3) * 0.02) for x in range(13)]
            for y in range(9)
        ]
        first = analyze_watersheds(grid)
        initial = cache_info()
        self.assertEqual(initial["entries"], 1)
        first["filled_grid"][4][6] = -99999.0
        second = analyze_watersheds(grid)
        later = cache_info()
        self.assertNotEqual(second["filled_grid"][4][6], -99999.0)
        self.assertGreater(later["hits"], initial["hits"])
        self.assertLessEqual(later["bytes"], later["max_bytes"])

    def test_d8_river_carving_uses_rectangular_row_major_grid(self):
        width, height = 13, 9
        grid = [
            [1.2 - y * 0.08 + abs(x - 6) * 0.004 for x in range(width)]
            for y in range(height)
        ]
        original = [row[:] for row in grid]
        result = apply_river_carving(grid, strength=0.04, threshold_ratio=0.001)
        self.assertIs(result, grid)
        self.assertEqual(len(result), height)
        self.assertEqual(len(result[0]), width)
        self.assertTrue(any(
            result[y][x] < original[y][x]
            for y in range(height) for x in range(width)
        ))


if __name__ == "__main__":
    unittest.main()
