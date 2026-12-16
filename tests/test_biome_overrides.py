# SPDX-License-Identifier: MIT
import unittest
from rblxterrain.biomes import BIOME_IDS, build_biome_fields


class BiomeOverrideTests(unittest.TestCase):
    def _fields(self, overrides, strengths):
        height = [[0.6 for _ in range(5)] for _ in range(5)]
        slope = [[0.1 for _ in range(5)] for _ in range(5)]
        return build_biome_fields(
            height, slope, seed=42, world_span=1024.0,
            width_studs=512.0, depth_studs=512.0,
            biome_override_grid=overrides,
            biome_override_strength_grid=strengths,
        )

    def test_full_strength_override_replaces_land_samples(self):
        overrides = [[BIOME_IDS["DESERT"] for _ in range(5)] for _ in range(5)]
        strengths = [[1.0 for _ in range(5)] for _ in range(5)]
        values = self._fields(overrides, strengths)["biome_ids"]
        values = values.tolist() if hasattr(values, "tolist") else values
        self.assertTrue(all(value == BIOME_IDS["DESERT"] for row in values for value in row))

    def test_zero_strength_does_not_apply_override(self):
        overrides = [[BIOME_IDS["DESERT"] for _ in range(5)] for _ in range(5)]
        strengths = [[0.0 for _ in range(5)] for _ in range(5)]
        normal = self._fields([[0]*5 for _ in range(5)], strengths)["biome_ids"]
        unchanged = self._fields(overrides, strengths)["biome_ids"]
        normal = normal.tolist() if hasattr(normal, "tolist") else normal
        unchanged = unchanged.tolist() if hasattr(unchanged, "tolist") else unchanged
        self.assertEqual(normal, unchanged)

    def test_partial_strength_is_deterministic(self):
        overrides = [[BIOME_IDS["ALPINE"] for _ in range(5)] for _ in range(5)]
        strengths = [[0.45 for _ in range(5)] for _ in range(5)]
        first = self._fields(overrides, strengths)["biome_ids"]
        second = self._fields(overrides, strengths)["biome_ids"]
        first = first.tolist() if hasattr(first, "tolist") else first
        second = second.tolist() if hasattr(second, "tolist") else second
        self.assertEqual(first, second)

    def test_invalid_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            self._fields([[255]*5 for _ in range(5)], [[1.0]*5 for _ in range(5)])


if __name__ == "__main__":
    unittest.main()
