# SPDX-License-Identifier: MIT
"""Regression tests for the continuous terrain surface composition system."""
import unittest

from rblxterrain.materials import load_palette
from rblxterrain.surfaces import (
    build_surface_material_fields,
    material_names_from_ids,
    paint_colors_from_surface_fields,
)
from rblxterrain.pbr import bake_pbr_texture_maps, build_pbr_paint_grid


def _grid(rows, columns, value):
    return [[value for _ in range(columns)] for _ in range(rows)]


def _build_fields(
    heights, *, width=400.0, depth=400.0, origin_x=0.0,
    water_distance=None, season="SUMMER", geology="AUTO",
    snow=0.15, moisture=0.62, slopes=None, aspect=None,
):
    rows, columns = len(heights), len(heights[0])
    palette = load_palette()
    slopes = slopes or _grid(rows, columns, 0.14)
    return build_surface_material_fields(
        heights,
        slopes,
        _grid(rows, columns, 0.36),
        _grid(rows, columns, moisture),
        _grid(rows, columns, 2),
        _grid(rows, columns, snow),
        _grid(rows, columns, 0.08),
        palette,
        seed=42,
        world_span=36864.0,
        origin_x=origin_x,
        origin_z=0.0,
        width_studs=width,
        depth_studs=depth,
        height_range_studs=900.0,
        water_proximity_studs=160.0,
        topsoil_depth_studs=12.0,
        slope_degrees_grid=[
            [float(value) * 90.0 for value in row] for row in slopes
        ],
        aspect_degrees_grid=(
            _grid(rows, columns, aspect) if aspect is not None else None
        ),
        curvature_index_grid=_grid(rows, columns, 0.12),
        water_distance_grid=water_distance,
        season=season,
        geology_profile=geology,
        variation_strength=0.16,
        blend_strength=1.0,
    ), palette


class SurfaceCompositionTests(unittest.TestCase):
    def test_surface_fields_are_bounded_and_use_valid_palette_ids(self):
        heights = [
            [0.04 + 0.025 * x + 0.01 * y for x in range(7)]
            for y in range(6)
        ]
        fields, palette = _build_fields(heights)
        material_count = len(palette["materials"])
        for key in ("surface_primary_material_ids", "surface_secondary_material_ids",
                    "surface_blend", "surface_export_material_ids",
                    "vegetation_coverage", "soil_depth_studs",
                    "erosion_exposure", "water_proximity", "geology_id"):
            self.assertEqual(len(fields[key]), 6)
            self.assertEqual(len(fields[key][0]), 7)
        for row in fields["surface_blend"]:
            for value in row:
                self.assertGreaterEqual(float(value), 0.0)
                self.assertLessEqual(float(value), 0.5)
        for key in ("surface_primary_material_ids", "surface_secondary_material_ids",
                    "surface_export_material_ids"):
            for row in fields[key]:
                for value in row:
                    self.assertGreaterEqual(int(value), 0)
                    self.assertLess(int(value), material_count)
        exported = material_names_from_ids(fields["surface_export_material_ids"], palette)
        known_names = {entry["name"] for entry in palette["materials"]}
        self.assertTrue(all(name in known_names for row in exported for name in row))

    def test_blended_mesh_colors_are_linear_rgba(self):
        heights = [[0.18 + 0.015 * x for x in range(5)] for _ in range(5)]
        fields, palette = _build_fields(heights)
        colors = paint_colors_from_surface_fields(fields, palette)
        self.assertEqual(len(colors), 5)
        self.assertEqual(len(colors[0]), 5)
        for row in colors:
            for color in row:
                self.assertEqual(len(color), 4)
                self.assertTrue(all(0.0 <= float(channel) <= 1.0 for channel in color))
                self.assertAlmostEqual(float(color[3]), 1.0, places=5)

    def test_pbr_paint_grid_uses_palette_defaults_and_surface_blends(self):
        palette = load_palette()
        names = [entry["name"] for entry in palette["materials"]]
        grass_id = names.index("Grass")
        rock_id = names.index("Rock")
        grid = build_pbr_paint_grid(
            [[grass_id, grass_id]],
            [[rock_id, rock_id]],
            [[0.0, 0.5]],
            palette,
        )
        self.assertEqual(len(grid), 1)
        self.assertEqual(len(grid[0]), 2)
        self.assertEqual(grid[0][0][3], 1.0)
        from rblxterrain.materials import linear_channel_to_srgb
        grass = next(item for item in palette["materials"] if item["name"] == "Grass")
        rock = next(item for item in palette["materials"] if item["name"] == "Rock")
        expected = (
            (grass.get("pbr", {}).get("roughness", 0.9)
             + rock.get("pbr", {}).get("roughness", 0.84)) * 0.5,
            (grass.get("pbr", {}).get("metalness", 0.0)
             + rock.get("pbr", {}).get("metalness", 0.0)) * 0.5,
            (grass.get("pbr", {}).get("normal_strength", 0.34)
             + rock.get("pbr", {}).get("normal_strength", 0.62)) * 0.5,
        )
        for actual, target in zip(grid[0][1][:3], expected):
            self.assertAlmostEqual(linear_channel_to_srgb(actual), target, places=5)

    def test_vertex_pbr_paint_overrides_palette_derived_maps(self):
        from rblxterrain.materials import srgb_channel_to_linear
        positions = [
            (0.0, 0.0, 0.0), (4.0, 0.0, 0.0),
            (0.0, 0.0, 4.0), (4.0, 0.0, 4.0),
        ]
        paint = [(
            srgb_channel_to_linear(0.25),
            srgb_channel_to_linear(0.6),
            srgb_channel_to_linear(0.9),
            1.0,
        )] * 4
        maps = bake_pbr_texture_maps(
            ["Grass"] * 4, 2, 2, positions,
            pbr_paint_colors=paint,
        )
        self.assertEqual(maps["roughness"][0][0], round(0.25 * 255.0))
        self.assertEqual(maps["metalness"][0][0], round(0.6 * 255.0))

    def test_submerged_samples_are_locked_to_water_material(self):
        fields, palette = _build_fields(_grid(4, 4, -0.08))
        names = [entry["name"] for entry in palette["materials"]]
        self.assertIn("Water", names)
        water_id = names.index("Water")
        for row in fields["surface_primary_material_ids"]:
            self.assertTrue(all(int(value) == water_id for value in row))
        for row in fields["surface_secondary_material_ids"]:
            self.assertTrue(all(int(value) == water_id for value in row))
        for row in fields["surface_blend"]:
            self.assertTrue(all(float(value) == 0.0 for value in row))
        for row in fields["surface_export_material_ids"]:
            self.assertTrue(all(int(value) == water_id for value in row))

    def test_water_distance_controls_proximity(self):
        heights = _grid(4, 4, 0.25)
        near = _build_fields(heights, water_distance=_grid(4, 4, 4.0))[0]
        far = _build_fields(heights, water_distance=_grid(4, 4, 600.0))[0]
        self.assertGreater(
            sum(float(value) for row in near["water_proximity"] for value in row) / 16.0,
            sum(float(value) for row in far["water_proximity"] for value in row) / 16.0,
        )

    def test_slope_aspect_changes_moisture_supported_vegetation(self):
        heights = _grid(5, 5, 0.38)
        north_facing = _build_fields(
            heights, aspect=0.0, snow=0.0, moisture=0.5
        )[0]
        south_facing = _build_fields(
            heights, aspect=180.0, snow=0.0, moisture=0.5
        )[0]
        north_vegetation = sum(
            float(value) for row in north_facing["vegetation_coverage"] for value in row
        ) / 25.0
        south_vegetation = sum(
            float(value) for row in south_facing["vegetation_coverage"] for value in row
        ) / 25.0
        self.assertGreater(north_vegetation, south_vegetation)

    def test_missing_aspect_uses_neutral_exposure(self):
        heights = _grid(5, 5, 0.38)
        neutral = _build_fields(heights, aspect=None, snow=0.0)[0]
        east_facing = _build_fields(heights, aspect=90.0, snow=0.0)[0]
        for y in range(5):
            for x in range(5):
                self.assertAlmostEqual(
                    float(neutral["vegetation_coverage"][y][x]),
                    float(east_facing["vegetation_coverage"][y][x]),
                    places=6,
                )

    def test_season_changes_vegetation_and_geology_profile_is_selectable(self):
        heights = _grid(5, 5, 0.46)
        summer = _build_fields(heights, season="SUMMER", snow=0.55)[0]
        winter = _build_fields(heights, season="WINTER", snow=0.55)[0]
        summer_vegetation = sum(float(v) for row in summer["vegetation_coverage"] for v in row)
        winter_vegetation = sum(float(v) for row in winter["vegetation_coverage"] for v in row)
        self.assertGreater(summer_vegetation, winter_vegetation)

        igneous = _build_fields(heights, geology="IGNEOUS")[0]
        metamorphic = _build_fields(heights, geology="METAMORPHIC")[0]
        self.assertTrue(all(int(v) == 1 for row in igneous["geology_id"] for v in row))
        self.assertTrue(all(int(v) == 2 for row in metamorphic["geology_id"] for v in row))

    def test_surface_noise_and_dither_are_world_coordinate_stable_across_tiles(self):
        full_heights = [
            [0.16 + 0.014 * x + 0.004 * y for x in range(9)]
            for y in range(5)
        ]
        whole, _ = _build_fields(full_heights, width=800.0, depth=400.0)
        left_heights = [row[:5] for row in full_heights]
        left, _ = _build_fields(
            left_heights, width=400.0, depth=400.0, origin_x=-200.0
        )
        for key in ("surface_primary_material_ids", "surface_secondary_material_ids",
                    "surface_blend", "surface_export_material_ids"):
            for y in range(5):
                for x in range(5):
                    self.assertAlmostEqual(
                        float(whole[key][y][x]),
                        float(left[key][y][x]),
                        places=6,
                    )

    def test_mesh_pbr_maps_accept_per_vertex_material_blends(self):
        positions = [
            (0.0, 0.0, 0.0), (4.0, 0.0, 0.0),
            (0.0, 0.0, 4.0), (4.0, 0.0, 4.0),
        ]
        maps = bake_pbr_texture_maps(
            ["Grass"] * 4, 2, 2, positions,
            material_overrides={
                "Grass": {"roughness": 0.2, "metalness": 0.0, "normal_strength": 0.3},
                "Rock": {"roughness": 0.9, "metalness": 0.1, "normal_strength": 0.8},
            },
            secondary_material_names=["Rock"] * 4,
            blend_weights=[0.25] * 4,
        )
        self.assertEqual(set(maps), {"normal", "roughness", "metalness"})
        for payload, width, height in maps.values():
            self.assertEqual(width, 2)
            self.assertEqual(height, 2)
            self.assertEqual(len(payload), 2 * 2 * 4)

    def test_invalid_surface_controls_are_rejected(self):
        heights = _grid(3, 3, 0.2)
        with self.assertRaises(ValueError):
            _build_fields(heights, season="MONSOON")
        with self.assertRaises(ValueError):
            _build_fields(heights, geology="UNKNOWN")


if __name__ == "__main__":
    unittest.main()
