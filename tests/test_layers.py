# SPDX-License-Identifier: MIT
"""Tests for the non-destructive procedural terrain layer system."""
import copy
import unittest

from rblxterrain.layers import (
    DEFAULT_LAYER_STACK,
    blend_heightfields,
    build_region_mask_grid,
    evaluate_layer_stack,
    validate_layer_stack,
)


RECT_A = [(-2.0, -2.0), (2.0, -2.0), (2.0, 2.0), (-2.0, 2.0)]
RECT_B = [(2.0, -2.0), (6.0, -2.0), (6.0, 2.0), (2.0, 2.0)]


def layer(kind, name, **values):
    result = {
        "layer_id": name.lower().replace(" ", "_"),
        "name": name,
        "kind": kind,
        "enabled": True,
        "opacity": 1.0,
        "blend_mode": "MIX",
        "mask_mode": "NONE",
        "mask_regions": "",
    }
    result.update(values)
    return result


def grid(rows=5, columns=5, value=0.25):
    return [[float(value) for _ in range(columns)] for _ in range(rows)]


class LayerStackValidationTests(unittest.TestCase):
    def test_default_water_layer_uses_generic_lake_basin_name(self):
        lake_layer = next(
            item for item in DEFAULT_LAYER_STACK
            if item["kind"] == "LAKE_BASIN"
        )
        from rblxterrain.layers import LAYER_TYPES
        self.assertEqual(lake_layer["name"], "Lake Basins")
        self.assertEqual(LAYER_TYPES["LAKE_BASIN"]["label"], "Lake Basins")


    def test_default_stack_has_required_generation_stages(self):
        self.assertEqual(DEFAULT_LAYER_STACK[0]["kind"], "BASE_LANDMASS")
        self.assertEqual(
            {item["kind"] for item in DEFAULT_LAYER_STACK},
            {
                "BASE_LANDMASS", "CONTINENTAL_MOUNTAINS",
                "HYDRAULIC_EROSION", "RIVER_VALLEYS", "LAKE_BASIN",
                "REGIONAL_ELEVATION", "THERMAL_EROSION",
                "BIOME_DISTRIBUTION",
            },
        )
        specs = [
            dict(item, layer_id="default_%d" % index)
            for index, item in enumerate(DEFAULT_LAYER_STACK)
        ]
        self.assertTrue(validate_layer_stack(specs))

    def test_stack_requires_one_enabled_base_landmass_at_index_zero(self):
        base = layer("BASE_LANDMASS", "Base")
        mountain = layer("CONTINENTAL_MOUNTAINS", "Mountains")
        with self.assertRaisesRegex(ValueError, "Base Landmass"):
            validate_layer_stack([mountain, base])
        with self.assertRaisesRegex(ValueError, "cannot be disabled"):
            validate_layer_stack([dict(base, enabled=False), mountain])
        with self.assertRaisesRegex(ValueError, "full opacity"):
            validate_layer_stack([dict(base, opacity=0.5), mountain])
        with self.assertRaisesRegex(ValueError, "cannot be region-masked"):
            validate_layer_stack([dict(base, mask_mode="INCLUDE"), mountain])
        with self.assertRaisesRegex(ValueError, "Exactly one"):
            validate_layer_stack([base, mountain, layer("BASE_LANDMASS", "Second Base")])

    def test_stack_rejects_duplicate_ids_invalid_opacity_and_blend_modes(self):
        base = layer("BASE_LANDMASS", "Base")
        mountain = layer("CONTINENTAL_MOUNTAINS", "Mountains")
        with self.assertRaisesRegex(ValueError, "identities must be unique"):
            validate_layer_stack([base, dict(mountain, layer_id=base["layer_id"])])
        with self.assertRaisesRegex(ValueError, "opacity"):
            validate_layer_stack([base, dict(mountain, opacity=1.5)])
        with self.assertRaisesRegex(ValueError, "blend mode"):
            validate_layer_stack([base, dict(mountain, blend_mode="UNKNOWN")])


class LayerBlendTests(unittest.TestCase):
    def test_mix_applies_opacity_and_spatial_mask(self):
        base = grid(3, 3, 0.2)
        candidate = grid(3, 3, 0.8)
        mask = [[1.0, 0.5, 0.0] for _ in range(3)]
        result = blend_heightfields(base, candidate, 0.5, "MIX", mask)
        self.assertAlmostEqual(result[1][0], 0.5)
        self.assertAlmostEqual(result[1][1], 0.35)
        self.assertAlmostEqual(result[1][2], 0.2)

    def test_max_min_and_subtract_blends_are_directional(self):
        base = [[0.5, 0.5, 0.5], [0.5, 0.5, 0.5]]
        candidate = [[0.8, 0.2, 0.1], [0.8, 0.2, 0.1]]
        maximum = blend_heightfields(base, candidate, 1.0, "MAX")
        minimum = blend_heightfields(base, candidate, 1.0, "MIN")
        subtract = blend_heightfields(base, candidate, 1.0, "SUBTRACT")
        expected = {
            "maximum": [[0.8, 0.5, 0.5], [0.8, 0.5, 0.5]],
            "minimum": [[0.5, 0.2, 0.1], [0.5, 0.2, 0.1]],
            "subtract": [[0.2, 0.2, 0.1], [0.2, 0.2, 0.1]],
        }
        for actual, expected_grid in (
            (maximum, expected["maximum"]),
            (minimum, expected["minimum"]),
            (subtract, expected["subtract"]),
        ):
            for actual_row, expected_row in zip(actual, expected_grid):
                for actual_value, expected_value in zip(actual_row, expected_row):
                    self.assertAlmostEqual(actual_value, expected_value, places=12)

    def test_blending_rejects_dimension_mismatch_and_invalid_mask(self):
        with self.assertRaisesRegex(ValueError, "match"):
            blend_heightfields(grid(), [[0.0, 0.0], [0.0, 0.0]])
        with self.assertRaisesRegex(ValueError, "between zero and one"):
            blend_heightfields(grid(), grid(), mask_grid=[[1.0] * 5 for _ in range(4)] + [[2.0] * 5])


class RegionMaskTests(unittest.TestCase):
    def setUp(self):
        self.regions = [
            {"name": "West Region", "polygon": RECT_A, "transition_distance": 0.0},
            {"name": "East Region", "polygon": RECT_B, "transition_distance": 0.0},
        ]

    def test_include_mask_contains_only_named_region(self):
        mask = build_region_mask_grid(
            5, 9, self.regions, width=8, depth=4,
            mask_mode="INCLUDE", mask_regions="West Region",
        )
        self.assertEqual(mask[2][2], 1.0)
        self.assertEqual(mask[2][7], 0.0)

    def test_exclude_mask_is_inverse_of_named_region_union(self):
        include = build_region_mask_grid(
            5, 9, self.regions, width=8, depth=4,
            mask_mode="INCLUDE", mask_regions="West Region",
        )
        exclude = build_region_mask_grid(
            5, 9, self.regions, width=8, depth=4,
            mask_mode="EXCLUDE", mask_regions="West Region",
        )
        for y in range(5):
            for x in range(9):
                self.assertAlmostEqual(include[y][x] + exclude[y][x], 1.0)

    def test_multiple_regions_combine_as_a_union_and_fade_edges(self):
        mask = build_region_mask_grid(
            5, 9, self.regions, width=8, depth=4,
            mask_mode="INCLUDE", mask_regions="West Region, East Region",
        )
        self.assertEqual(mask[2][3], 1.0)
        self.assertEqual(mask[2][7], 1.0)
        faded = build_region_mask_grid(
            5, 9, [
                {"name": "West Region", "polygon": RECT_A, "transition_distance": 2.0}
            ],
            width=8, depth=4, mask_mode="INCLUDE",
            mask_regions="West Region",
        )
        self.assertGreater(faded[2][1], faded[2][0])

    def test_mask_rejects_missing_names_and_empty_selection(self):
        with self.assertRaisesRegex(ValueError, "Choose at least one"):
            build_region_mask_grid(
                5, 5, self.regions, width=8, depth=4,
                mask_mode="INCLUDE", mask_regions="",
            )
        with self.assertRaisesRegex(ValueError, "missing"):
            build_region_mask_grid(
                5, 5, self.regions, width=8, depth=4,
                mask_mode="EXCLUDE", mask_regions="Missing Region",
            )


class LayerEvaluationTests(unittest.TestCase):
    def test_enabled_layers_evaluate_in_stack_order(self):
        specs = [
            layer("BASE_LANDMASS", "Base"),
            layer("CONTINENTAL_MOUNTAINS", "Mountains"),
            layer("THERMAL_EROSION", "Thermal"),
        ]
        order = []

        def base(_current, _layer):
            order.append("base")
            return grid(value=0.2)

        def mountains(current, _layer):
            order.append("mountains")
            return [[value + 0.3 for value in row] for row in current]

        def thermal(current, _layer):
            order.append("thermal")
            return [[value - 0.1 for value in row] for row in current]

        result, applied = evaluate_layer_stack(
            specs,
            {
                "BASE_LANDMASS": base,
                "CONTINENTAL_MOUNTAINS": mountains,
                "THERMAL_EROSION": thermal,
            },
        )
        self.assertEqual(order, ["base", "mountains", "thermal"])
        self.assertAlmostEqual(result[2][2], 0.4)
        self.assertEqual(len(applied), 3)

    def test_disabled_and_zero_opacity_layers_are_skipped(self):
        specs = [
            layer("BASE_LANDMASS", "Base"),
            layer("CONTINENTAL_MOUNTAINS", "Disabled", enabled=False),
            layer("THERMAL_EROSION", "Transparent", opacity=0.0),
        ]
        result, applied = evaluate_layer_stack(
            specs,
            {
                "BASE_LANDMASS": lambda _grid, _layer: grid(value=0.2),
                "CONTINENTAL_MOUNTAINS": lambda current, _layer: [[9.0] * 5 for _ in range(5)],
                "THERMAL_EROSION": lambda current, _layer: [[8.0] * 5 for _ in range(5)],
            },
        )
        self.assertEqual(result, grid(value=0.2))
        self.assertEqual(len(applied), 1)

    def test_reordering_layers_changes_the_result(self):
        base = layer("BASE_LANDMASS", "Base")
        raise_layer = layer("CONTINENTAL_MOUNTAINS", "Raise")
        lower_layer = layer("THERMAL_EROSION", "Lower")

        def run(specs):
            def plus(current, _layer):
                return [[value + 0.4 for value in row] for row in current]

            def multiply(current, _layer):
                return [[value * 0.5 for value in row] for row in current]

            return evaluate_layer_stack(
                specs,
                {
                    "BASE_LANDMASS": lambda _grid, _layer: grid(value=0.2),
                    "CONTINENTAL_MOUNTAINS": plus,
                    "THERMAL_EROSION": multiply,
                },
            )[0]

        first = run([base, raise_layer, lower_layer])
        second = run([base, lower_layer, raise_layer])
        self.assertNotEqual(first, second)
        self.assertAlmostEqual(first[2][2], 0.3)
        self.assertAlmostEqual(second[2][2], 0.5)

    def test_mask_provider_is_applied_to_layer_result(self):
        specs = [
            layer("BASE_LANDMASS", "Base"),
            layer("CONTINENTAL_MOUNTAINS", "Masked", mask_mode="INCLUDE", mask_regions="West"),
        ]
        result, _ = evaluate_layer_stack(
            specs,
            {
                "BASE_LANDMASS": lambda _grid, _layer: grid(value=0.2),
                "CONTINENTAL_MOUNTAINS": lambda current, _layer: [[0.8] * 5 for _ in range(5)],
            },
            mask_builder=lambda _layer: [
                [1.0 if x < 2 else 0.0 for x in range(5)]
                for _ in range(5)
            ],
        )
        self.assertAlmostEqual(result[2][1], 0.8)
        self.assertAlmostEqual(result[2][3], 0.2)


    def test_continental_mountains_are_a_separate_deterministic_layer(self):
        from dataclasses import replace
        from rblxterrain.engine import (
            TerrainConfig,
            apply_continental_mountains,
            generate_heightfield,
        )

        config = TerrainConfig(
            width=2048.0,
            depth=2048.0,
            world_span=8192.0,
            resolution=33,
            seed=42,
            mountain_amplitude=0.85,
        )
        base = generate_heightfield(replace(config, mountain_amplitude=0.0))
        before = base.tolist() if hasattr(base, "tolist") else copy.deepcopy(base)
        first = apply_continental_mountains(base, config, strength=1.0)
        second = apply_continental_mountains(base, config, strength=1.0)
        unchanged = apply_continental_mountains(base, config, strength=0.0)
        first_values = first.tolist() if hasattr(first, "tolist") else first
        second_values = second.tolist() if hasattr(second, "tolist") else second
        unchanged_values = unchanged.tolist() if hasattr(unchanged, "tolist") else unchanged
        self.assertEqual(first_values, second_values)
        self.assertEqual(before, unchanged_values)
        self.assertNotEqual(before, first_values)
        self.assertEqual(before, base.tolist() if hasattr(base, "tolist") else base)



if __name__ == "__main__":
    unittest.main()
