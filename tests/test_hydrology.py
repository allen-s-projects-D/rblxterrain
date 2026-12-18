# SPDX-License-Identifier: MIT
import unittest

from rblxterrain.hydrology import apply_river_carving, analyze_watersheds, iter_river_carving
from rblxterrain.cache import cache_info, clear_cache, get_cached_key, store_cached_key


class HydrologyTests(unittest.TestCase):
    def test_river_carving_iterator_matches_synchronous_wrapper(self):
        source = [
            [1.2 - y * 0.08 + abs(x - 6) * 0.004 for x in range(13)]
            for y in range(9)
        ]
        synchronous = [row[:] for row in source]
        incremental = [row[:] for row in source]
        apply_river_carving(synchronous, strength=0.04, threshold_ratio=0.001)
        steps = iter_river_carving(incremental, strength=0.04, threshold_ratio=0.001)
        updates = []
        while True:
            try:
                updates.append(next(steps))
            except StopIteration as completed:
                incremental = completed.value
                break
        self.assertEqual(incremental, synchronous)
        self.assertGreater(len(updates), 1)
        self.assertEqual(updates[-1]["progress"], 1.0)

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


    def test_explicit_dependency_key_cache_returns_detached_values(self):
        clear_cache()
        value = [[1.0, 2.0], [3.0, 4.0]]
        self.assertTrue(store_cached_key("terrain-height", "signature-1", value))
        first = get_cached_key("terrain-height", "signature-1")
        self.assertEqual(first, value)
        first[0][0] = -100.0
        second = get_cached_key("terrain-height", "signature-1")
        self.assertEqual(second, value)
        info = cache_info()
        self.assertEqual(info["entries"], 1)
        self.assertLessEqual(info["bytes"], info["max_bytes"])
        self.assertGreaterEqual(info["hits"], 2)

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
