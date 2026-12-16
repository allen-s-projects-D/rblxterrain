# SPDX-License-Identifier: MIT
import unittest

from rblxterrain.caves import clip_manual_cave_features


class ManualCaveAuthoringTests(unittest.TestCase):
    def test_segment_is_clipped_with_radius_overlap(self):
        segments, chambers = clip_manual_cave_features(
            [{"start": [-10.0, -20.0, 5.0], "end": [20.0, -20.0, 5.0], "radius": 2.0}],
            [], 0.0, 10.0, 0.0, 10.0,
        )
        self.assertEqual(len(segments), 1)
        self.assertAlmostEqual(segments[0]["start"][0], -2.0)
        self.assertAlmostEqual(segments[0]["end"][0], 12.0)
        self.assertTrue(segments[0]["authored"])
        self.assertEqual(chambers, [])

    def test_segments_outside_expanded_chunk_are_excluded(self):
        segments, _ = clip_manual_cave_features(
            [{"start": [-20.0, -10.0, -20.0], "end": [-10.0, -10.0, -10.0], "radius": 1.0}],
            [], 0.0, 10.0, 0.0, 10.0,
        )
        self.assertEqual(segments, [])

    def test_chambers_intersecting_chunk_boundary_are_included(self):
        _, chambers = clip_manual_cave_features(
            [], [
                {"center": [11.0, -20.0, 5.0], "radius": 2.0},
                {"center": [20.0, -20.0, 5.0], "radius": 2.0},
            ], 0.0, 10.0, 0.0, 10.0,
        )
        self.assertEqual(len(chambers), 1)
        self.assertTrue(chambers[0]["authored"])

    def test_invalid_radius_and_coordinates_are_rejected(self):
        with self.assertRaises(ValueError):
            clip_manual_cave_features(
                [{"start": [0, 0, 0], "end": [1, 1, 1], "radius": 0}], [], 0, 10, 0, 10
            )
        with self.assertRaises(ValueError):
            clip_manual_cave_features(
                [{"start": [0, 0, float("nan")], "end": [1, 1, 1], "radius": 1}], [], 0, 10, 0, 10
            )


if __name__ == "__main__":
    unittest.main()
