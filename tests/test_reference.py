# SPDX-License-Identifier: MIT
import os
import struct
import tempfile
import unittest

from rblxterrain.reference import (
    blend_reference_heightfield,
    downsample_reference_grid,
    read_esri_ascii_grid,
    read_srtm_hgt,
    sample_reference_to_target,
)


class ReferenceGridImportTests(unittest.TestCase):
    def test_srtm_hgt_reader_handles_big_endian_samples_and_nodata(self):
        samples = (
            10, 20, 30,
            40, -32768, 60,
            70, 80, 90,
        )
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "N00E000.hgt")
            with open(path, "wb") as stream:
                stream.write(struct.pack(">9h", *samples))
            result = read_srtm_hgt(
                path, vertical_units_to_studs=2.0,
                default_cell_spacing_m=25.0,
            )
        self.assertEqual(result["source_format"], "SRTM HGT")
        self.assertEqual(result["source_tile"], "N00E000")
        self.assertEqual(result["minimum_elevation"], 20.0)
        self.assertEqual(result["maximum_elevation"], 180.0)
        self.assertEqual(result["cell_spacing_studs"], 25.0 / 0.28)
        self.assertEqual(result["valid_mask"][1][1], 0.0)
        self.assertEqual(result["values"][0][2], 60.0)

    def test_esri_ascii_reader_parses_six_line_header_and_nodata(self):
        content = (
            "ncols 3\n"
            "nrows 3\n"
            "xllcorner 100\n"
            "yllcorner 200\n"
            "cellsize 10\n"
            "NODATA_value -9999\n"
            "1 2 3\n"
            "4 -9999 6\n"
            "7 8 9\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "sample.asc")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(content)
            result = read_esri_ascii_grid(
                path, horizontal_units_to_studs=2.0,
                vertical_units_to_studs=3.0,
            )
        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["columns"], 3)
        self.assertEqual(result["cell_spacing_studs"], 20.0)
        self.assertEqual(result["values"][0], [3.0, 6.0, 9.0])
        self.assertEqual(result["valid_mask"][1][1], 0.0)
        self.assertEqual(result["minimum_elevation"], 3.0)
        self.assertEqual(result["maximum_elevation"], 27.0)

    def test_reference_downsampling_preserves_world_extent_and_endpoints(self):
        values = [[float(x + y) for x in range(9)] for y in range(7)]
        mask = [[1.0 for _ in row] for row in values]
        reduced, reduced_mask = downsample_reference_grid(values, mask, max_dimension=5)
        self.assertEqual(len(reduced), 4)
        self.assertEqual(len(reduced[0]), 5)
        self.assertAlmostEqual(reduced[0][0], values[0][0])
        self.assertAlmostEqual(reduced[-1][-1], values[-1][-1])
        self.assertTrue(all(value == 1.0 for row in reduced_mask for value in row))

    def test_reference_sampling_maps_extent_and_handles_partial_coverage(self):
        source = [
            [0.0, 0.5, 1.0],
            [0.2, 0.4, 0.6],
            [0.4, 0.5, 0.6],
        ]  # Image rows are stored bottom (south) to top (north).
        mask = [[1.0] * 3 for _ in range(3)]
        mask[1][1] = 0.0
        values, coverage = sample_reference_to_target(
            source, mask,
            source_origin_x=0.0, source_origin_z=0.0,
            source_width_studs=20.0, source_depth_studs=20.0,
            target_rows=3, target_columns=3,
            target_origin_x=0.0, target_origin_z=0.0,
            target_width_studs=20.0, target_depth_studs=20.0,
        )
        self.assertAlmostEqual(float(values[0][0]), 0.0)
        self.assertAlmostEqual(float(values[2][2]), 0.6)
        self.assertEqual(float(coverage[1][1]), 0.0)
        self.assertEqual(float(coverage[0][0]), 1.0)

    def test_reference_blending_respects_strength_and_mask(self):
        base = [[0.2, 0.2], [0.2, 0.2]]
        reference = [[0.8, 0.8], [0.8, 0.8]]
        coverage = [[1.0, 0.5], [0.0, 1.0]]
        result = blend_reference_heightfield(base, reference, coverage, strength=0.5)
        result = result.tolist() if hasattr(result, "tolist") else result
        self.assertAlmostEqual(result[0][0], 0.5)
        self.assertAlmostEqual(result[0][1], 0.35)
        self.assertAlmostEqual(result[1][0], 0.2)
        self.assertAlmostEqual(result[1][1], 0.5)


    def test_nan_nodata_samples_are_ignored_during_resampling(self):
        values = [
            [0.0, 0.25, 0.5, 0.75],
            [0.1, float("nan"), 0.6, 0.8],
            [0.2, 0.4, 0.7, 0.9],
            [0.3, 0.5, 0.8, 1.0],
        ]
        mask = [[1.0] * 4 for _ in range(4)]
        mask[1][1] = 0.0
        downsampled, downsampled_mask = downsample_reference_grid(
            values, mask, max_dimension=3
        )
        self.assertTrue(all(
            __import__("math").isfinite(float(value))
            for row in downsampled for value in row
        ))
        self.assertTrue(all(
            0.0 <= float(value) <= 1.0
            for row in downsampled_mask for value in row
        ))
        sampled, coverage = sample_reference_to_target(
            values, mask,
            source_origin_x=0.0, source_origin_z=0.0,
            source_width_studs=30.0, source_depth_studs=30.0,
            target_rows=4, target_columns=4,
            target_origin_x=0.0, target_origin_z=0.0,
            target_width_studs=30.0, target_depth_studs=30.0,
        )
        self.assertEqual(float(coverage[1][1]), 0.0)
        self.assertTrue(all(
            __import__("math").isfinite(float(value))
            for row in sampled for value in row
        ))

    def test_invalid_source_data_and_scale_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "bad.hgt")
            with open(path, "wb") as stream:
                stream.write(b"not-a-heightmap")
            with self.assertRaisesRegex(ValueError, "invalid|truncated"):
                read_srtm_hgt(path)
        with self.assertRaisesRegex(ValueError, "positive"):
            sample_reference_to_target(
                [[0.0] * 3 for _ in range(3)], [[1.0] * 3 for _ in range(3)],
                source_origin_x=0.0, source_origin_z=0.0,
                source_width_studs=0.0, source_depth_studs=10.0,
                target_rows=3, target_columns=3,
                target_origin_x=0.0, target_origin_z=0.0,
                target_width_studs=10.0, target_depth_studs=10.0,
            )


if __name__ == "__main__":
    unittest.main()
