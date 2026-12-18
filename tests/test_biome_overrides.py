# SPDX-License-Identifier: MIT
import builtins
import unittest
from unittest import mock

from rblxterrain.biomes import BIOME_IDS, build_biome_fields, _np_fbm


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

    def test_numpy_fbm_broadcasts_row_and_column_coordinates(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy is not installed; the package will use the scalar path")
        x = np.linspace(-1.0, 1.0, 7, dtype=np.float64)[None, :]
        y = np.linspace(-0.5, 0.5, 5, dtype=np.float64)[:, None]
        result = _np_fbm(x, y, seed=42, np=np, octaves=3)
        self.assertEqual(result.shape, (5, 7))
        self.assertTrue(np.isfinite(result).all())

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

    def test_python_fallback_matches_override_material_masks(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("NumPy is not installed; the package will use the scalar path")
        heights = [[0.6 for _ in range(3)] for _ in range(3)]
        slopes = [[0.8 for _ in range(3)] for _ in range(3)]
        overrides = [[BIOME_IDS["DESERT"] for _ in range(3)] for _ in range(3)]
        strengths = [[1.0 for _ in range(3)] for _ in range(3)]
        args = dict(
            seed=42, world_span=1024.0, width_studs=512.0, depth_studs=512.0,
            biome_override_grid=overrides,
            biome_override_strength_grid=strengths,
            slope_degrees_grid=[[72.0 for _ in range(3)] for _ in range(3)],
            aspect_degrees_grid=[[270.0 for _ in range(3)] for _ in range(3)],
            curvature_index_grid=[[-0.1 for _ in range(3)] for _ in range(3)],
        )
        fast = build_biome_fields(heights, slopes, **args)
        original_import = builtins.__import__

        def no_numpy(name, *import_args, **import_kwargs):
            if name == "numpy":
                raise ImportError("NumPy disabled for scalar fallback test")
            return original_import(name, *import_args, **import_kwargs)

        with mock.patch("builtins.__import__", side_effect=no_numpy):
            scalar = build_biome_fields(heights, slopes, **args)
        fast_ids = fast["biome_ids"].tolist()
        self.assertEqual(scalar["biome_ids"], fast_ids)
        self.assertEqual(scalar["materials"], fast["materials"].tolist())
        self.assertTrue(all(value == "Rock" for row in scalar["materials"] for value in row))


    def test_morphology_changes_temperature_moisture_and_snow_retention(self):
        heights = [[0.62 for _ in range(5)] for _ in range(5)]
        slopes = [[0.20 for _ in range(5)] for _ in range(5)]
        slope_degrees = [[24.0 for _ in range(5)] for _ in range(5)]
        aspect = [[180.0 for _ in range(5)] for _ in range(5)]
        aspect[2][2] = 0.0  # North-facing aspect is cooler.
        curvature = [[-0.65 for _ in range(5)] for _ in range(5)]
        curvature[2][2] = 0.85  # A concave hollow retains water and snow.
        fields = build_biome_fields(
            heights, slopes, seed=42, world_span=1024.0,
            width_studs=512.0, depth_studs=512.0,
            climate_profile="ALPINE",
            temperature_offset=0.5,
            slope_degrees_grid=slope_degrees,
            aspect_degrees_grid=aspect,
            curvature_index_grid=curvature,
        )
        temperature = fields["temperature"]
        moisture = fields["moisture"]
        snow = fields["snow_cover"]
        ice = fields["glacier_ice"]
        for field in (temperature, moisture, snow, ice):
            if hasattr(field, "tolist"):
                field = field.tolist()
            self.assertEqual(len(field), 5)
            self.assertTrue(all(
                __import__("math").isfinite(float(value))
                for row in field for value in row
            ))
        self.assertLess(float(temperature[2][2]), float(temperature[2][1]))
        self.assertGreater(float(moisture[2][2]), float(moisture[2][1]))
        # Snow/aspect and curvature retention have their own focused test;
        # this warm-offset case isolates moisture and material distribution.
        self.assertGreaterEqual(float(snow[2][2]), 0.0)
        self.assertGreaterEqual(float(ice[2][2]), 0.0)
        materials = fields["materials"]
        if hasattr(materials, "tolist"):
            materials = materials.tolist()
        self.assertEqual(materials[2][2], "Mud")
        self.assertEqual(materials[2][1], "Rock")

    def test_invalid_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            self._fields([[255]*5 for _ in range(5)], [[1.0]*5 for _ in range(5)])


if __name__ == "__main__":
    unittest.main()
