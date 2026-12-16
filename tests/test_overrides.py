# SPDX-License-Identifier: MIT
import unittest
from rblxterrain.overrides import resample_delta_grid, apply_sculpt_delta, resample_color_grid
from rblxterrain.materials import load_palette, palette_color_linear, nearest_palette_material_name

class OverrideLayerTests(unittest.TestCase):
    def test_sculpt_delta_resamples_bilinearly(self):
        source = [[0.0, 2.0], [4.0, 6.0]]
        result = resample_delta_grid(source, 3, 3)
        self.assertEqual(result, [[0.0, 1.0, 2.0], [2.0, 3.0, 4.0], [4.0, 5.0, 6.0]])

    def test_sculpt_delta_is_applied_in_world_height_units(self):
        heights = [[0.25, 0.25], [0.25, 0.25]]
        apply_sculpt_delta(heights, [[0.0, 10.0], [20.0, 30.0]], height_scale=100.0)
        self.assertAlmostEqual(heights[0][1], 0.35)
        self.assertAlmostEqual(heights[1][0], 0.45)

    def test_paint_grid_resamples_each_rgba_channel(self):
        red = (1.0, 0.0, 0.0, 1.0)
        blue = (0.0, 0.0, 1.0, 1.0)
        result = resample_color_grid([[red, blue], [red, blue]], 3, 2)
        self.assertTrue(all(abs(float(result[0][0][i]) - red[i]) < 1e-6 for i in range(4)))
        self.assertTrue(all(abs(float(result[0][2][i]) - blue[i]) < 1e-6 for i in range(4)))
        self.assertAlmostEqual(float(result[0][1][0]), 0.5)
        self.assertAlmostEqual(float(result[0][1][2]), 0.5)

    def test_palette_linear_roundtrip_maps_to_exact_material(self):
        palette = load_palette()
        rock = next(item for item in palette["materials"] if item["name"] == "Rock")
        self.assertEqual(nearest_palette_material_name(palette_color_linear(rock) + (1.0,), palette), "Rock")

if __name__ == "__main__":
    unittest.main()
