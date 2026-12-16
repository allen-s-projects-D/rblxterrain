# SPDX-License-Identifier: MIT
import unittest

from rblxterrain.hydrology import apply_river_carving


class HydrologyTests(unittest.TestCase):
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
