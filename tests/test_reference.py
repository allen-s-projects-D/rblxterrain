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
    read_geospatial_dem_sources,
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


class GeospatialRasterImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import numpy  # noqa: F401
            import rasterio  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Optional rasterio dependency is not installed")

    def _write_tiff(self, path, values, transform, crs="EPSG:32615",
                    scale=1.0, offset=0.0):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        data = np.asarray(values, dtype=np.float32)
        with rasterio.open(
            path, "w", driver="GTiff", width=data.shape[1], height=data.shape[0],
            count=1, dtype="float32", crs=crs, transform=transform,
            nodata=-9999.0,
        ) as target:
            target.write(data, 1)
            target.scales = (float(scale),)
            target.offsets = (float(offset),)

    def test_adjacent_geotiffs_are_reprojected_and_mosaicked(self):
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as directory:
            first = os.path.join(directory, "west.tif")
            second = os.path.join(directory, "east.tif")
            self._write_tiff(
                first, [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
                from_origin(500000, 4500030, 10, 10),
            )
            self._write_tiff(
                second, [[100, 101, 102], [103, 104, 105], [106, 107, 108]],
                from_origin(500020, 4500030, 10, 10),
            )
            result = read_geospatial_dem_sources(
                [first, second], horizontal_units_to_studs=1.0,
                vertical_units_to_studs=1.0, max_dimension=32,
            )
        self.assertEqual(result["source_format"], "Geospatial DEM mosaic")
        self.assertEqual(result["metadata"]["target_crs"], "EPSG:32615")
        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["columns"], 5)
        self.assertEqual(result["values"][1][2], 6.0)
        self.assertEqual(result["metadata"]["mosaic_overlap_rule"], "first source wins in input order")

    def test_each_geotiff_band_scale_and_offset_is_applied_before_mosaicking(self):
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as directory:
            first = os.path.join(directory, "west_scaled.tif")
            second = os.path.join(directory, "east_scaled.tif")
            self._write_tiff(
                first, [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
                from_origin(500000, 4500030, 10, 10),
                scale=2.0, offset=10.0,
            )
            self._write_tiff(
                second, [[100, 101, 102], [103, 104, 105], [106, 107, 108]],
                from_origin(500020, 4500030, 10, 10),
                scale=0.5, offset=-5.0,
            )
            result = read_geospatial_dem_sources(
                [first, second], horizontal_units_to_studs=1.0,
                vertical_units_to_studs=3.0, max_dimension=32,
            )
        # The overlap column keeps the first source, after its own band
        # conversion. Pixels unique to the second source use its conversion.
        self.assertAlmostEqual(result["values"][1][2], 66.0)
        self.assertAlmostEqual(result["values"][1][3], 141.0)
        self.assertAlmostEqual(result["minimum_elevation"], 36.0)
        self.assertAlmostEqual(result["maximum_elevation"], 147.0)
        sources = result["metadata"]["sources"]
        self.assertEqual(sources[0]["band_scale"], 2.0)
        self.assertEqual(sources[0]["band_offset"], 10.0)
        self.assertEqual(sources[1]["band_scale"], 0.5)
        self.assertEqual(sources[1]["band_offset"], -5.0)

    def test_vertical_datum_transform_accepts_explicit_source_and_target_crs(self):
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "vertical_datum.tif")
            self._write_tiff(
                source, [[100.0, 101.0, 102.0], [103.0, 104.0, 105.0],
                         [106.0, 107.0, 108.0]],
                from_origin(500000, 4500030, 10, 10),
            )
            result = read_geospatial_dem_sources(
                [source],
                source_vertical_crs="EPSG:5703",
                target_vertical_crs="EPSG:5703",
                horizontal_units_to_studs=1.0,
                vertical_units_to_studs=1.0,
                max_dimension=32,
            )
        self.assertAlmostEqual(result["values"][1][1], 104.0, places=4)
        self.assertEqual(result["metadata"]["source_vertical_crs"], "EPSG:5703")
        self.assertEqual(result["metadata"]["target_vertical_crs"], "EPSG:5703")
        operation = result["metadata"]["vertical_datum_operations"][0]
        self.assertEqual(operation["source_vertical_crs"], "EPSG:5703")
        self.assertEqual(operation["target_vertical_crs"], "EPSG:5703")
        self.assertTrue(operation["operation"])

    def test_target_vertical_datum_requires_source_vertical_definition(self):
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "missing_vertical_crs.tif")
            self._write_tiff(
                source, [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
                from_origin(500000, 4500030, 10, 10),
            )
            with self.assertRaisesRegex(ValueError, "Set Source Vertical CRS explicitly"):
                read_geospatial_dem_sources(
                    [source], target_vertical_crs="EPSG:5703",
                    horizontal_units_to_studs=1.0,
                    vertical_units_to_studs=1.0,
                )

    def test_vertical_datum_conversion_rejects_non_vertical_crs_inputs(self):
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "invalid_vertical_crs.tif")
            self._write_tiff(
                source, [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
                from_origin(500000, 4500030, 10, 10),
            )
            with self.assertRaisesRegex(ValueError, "Source Vertical CRS must identify a vertical datum"):
                read_geospatial_dem_sources(
                    [source],
                    source_vertical_crs="EPSG:4326",
                    target_vertical_crs="EPSG:5703",
                    horizontal_units_to_studs=1.0,
                    vertical_units_to_studs=1.0,
                )

    def test_geotiff_can_be_reprojected_from_geographic_crs(self):
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "geographic.tif")
            self._write_tiff(
                source,
                [[10, 11, 12], [13, 14, 15], [16, 17, 18]],
                from_origin(-93.0, 45.03, 0.01, 0.01),
                crs="EPSG:4326",
            )
            result = read_geospatial_dem_sources(
                [source], target_crs="EPSG:32615",
                horizontal_units_to_studs=1.0,
                vertical_units_to_studs=1.0,
            )
        self.assertEqual(result["metadata"]["target_crs"], "EPSG:32615")
        self.assertGreater(result["cell_spacing_x_studs"], 0.0)
        self.assertGreater(result["cell_spacing_y_studs"], 0.0)
        self.assertGreaterEqual(result["minimum_elevation"], 10.0 - 1e-4)
        self.assertLessEqual(result["maximum_elevation"], 18.0 + 1e-4)
        self.assertLess(result["minimum_elevation"], result["maximum_elevation"])

    def test_unreferenced_raster_requires_explicit_source_crs(self):
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "no_crs.tif")
            self._write_tiff(
                source, [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
                from_origin(500000, 4500030, 10, 10), crs=None,
            )
            with self.assertRaisesRegex(ValueError, "no embedded CRS"):
                read_geospatial_dem_sources([source])


if __name__ == "__main__":
    unittest.main()
