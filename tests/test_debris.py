# SPDX-License-Identifier: MIT
import unittest

from rblxterrain.debris import build_scree_fan_features


class ScreeFanGenerationTests(unittest.TestCase):
    def test_local_steep_sources_produce_editable_sorted_fan_meshes(self):
        rows = columns = 15
        terrain = [
            [float(20.0 - y * 0.3 - x * 0.2) for x in range(columns)]
            for y in range(rows)
        ]
        slope = [[0.0 for _ in range(columns)] for _ in range(rows)]
        aspect = [[90.0 for _ in range(columns)] for _ in range(rows)]
        slope[7][7] = 72.0
        features = build_scree_fan_features(
            terrain, slope, aspect,
            width_studs=140.0, depth_studs=140.0,
            maximum_fans=4, fan_length_studs=20.0,
            fan_width_studs=16.0, deposit_depth_studs=3.0,
            coarse_grain_mm=128.0, fine_grain_mm=0.25,
        )
        self.assertEqual(len(features), 1)
        fan = features[0]
        self.assertEqual(fan["source_sample"], (7, 7))
        self.assertEqual(fan["grain_sorting"], "coarse apex to fine toe")
        self.assertTrue(fan["faces"])
        self.assertEqual(len(fan["vertices"]), len(fan["grain_size_mm"]))
        self.assertEqual(len(fan["vertices"]), len(fan["deposit_thickness_studs"]))
        self.assertGreater(fan["grain_size_mm"][0], fan["grain_size_mm"][-1])
        self.assertGreater(max(fan["deposit_thickness_studs"]), 0.0)
        for x, y, _z in fan["vertices"]:
            self.assertLessEqual(abs(x), 70.0)
            self.assertLessEqual(abs(y), 70.0)

    def test_rejects_invalid_grain_size_ranges(self):
        terrain = [[10.0 for _ in range(7)] for _ in range(7)]
        slope = [[0.0 for _ in range(7)] for _ in range(7)]
        aspect = [[0.0 for _ in range(7)] for _ in range(7)]
        with self.assertRaisesRegex(ValueError, "grain-size"):
            build_scree_fan_features(
                terrain, slope, aspect,
                width_studs=60.0, depth_studs=60.0,
                coarse_grain_mm=1.0, fine_grain_mm=2.0,
            )


if __name__ == "__main__":
    unittest.main()
