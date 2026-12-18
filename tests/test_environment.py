# SPDX-License-Identifier: MIT
import math
import re
import unittest
from pathlib import Path

from rblxterrain.environment import (
    ASSET_CATALOG,
    _propagate_fire_events,
    _footprints_overlap,
    _collision_filter,
    _generate_seed_dispersal_candidates,
    _ecological_survivor_ids,
    asset_catalog_manifest,
    build_environment_manifest,
)


def sample_fields(origin_x, origin_z, sample_width, sample_depth, columns, rows):
    min_x = origin_x - sample_width * 0.5
    min_z = origin_z - sample_depth * 0.5
    heights, slopes, biomes = [], [], []
    for row in range(rows):
        world_z = min_z + 2.0 + row * 4.0
        height_row, slope_row, biome_row = [], [], []
        for column in range(columns):
            world_x = min_x + 2.0 + column * 4.0
            height_row.append(
                0.58 + 0.08 * math.sin(world_x / 31.0) * math.cos(world_z / 25.0)
            )
            slope_row.append(0.12)
            biome_row.append(2)  # Temperate forest.
        heights.append(height_row)
        slopes.append(slope_row)
        biomes.append(biome_row)
    return heights, slopes, biomes


def scatter(height, slope, biome, width, depth, origin_x, origin_z,
            sample_width, sample_depth, **options):
    return build_environment_manifest(
        height, slope, biome, width, depth, origin_x, origin_z,
        vertical_range_studs=900.0, sea_level_y=12.0, seed=42,
        sample_width_studs=sample_width, sample_depth_studs=sample_depth,
        interaction_buffer_studs=64.0,
        collision_enabled=options.pop("collision_enabled", True),
        defer_collision_to_studio=options.pop("defer_collision_to_studio", False),
        ecology_enabled=options.pop("ecology_enabled", True),
        runtime_ecology_enabled=options.pop("runtime_ecology_enabled", False),
        ecology_years=options.pop("ecology_years", 30), lod_enabled=True,
        tree_density=options.pop("tree_density", 1.0),
        rock_density=options.pop("rock_density", 0.55),
        vegetation_density=options.pop("vegetation_density", 0.3),
        tree_spacing_studs=options.pop("tree_spacing_studs", 16.0),
        rock_spacing_studs=options.pop("rock_spacing_studs", 12.0),
        vegetation_spacing_studs=options.pop("vegetation_spacing_studs", 8.0),
        max_instances_per_tile=options.pop("max_instances_per_tile", 12000),
        **options
    )


class EnvironmentalGenerationTests(unittest.TestCase):
    def test_repeat_generation_is_identical(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        first = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192)
        second = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192)
        self.assertEqual(first, second)
        self.assertGreater(len(first["instances"]), 0)
        self.assertEqual(first["format_version"], 2)
        self.assertTrue(first["generation"]["collision"]["enabled"])
        self.assertTrue(first["generation"]["ecology"]["enabled"])
        self.assertEqual(first["generation"]["lod"]["model_level_of_detail"], "SLIM")

    def test_world_anchored_scatter_is_invariant_to_tile_partition(self):
        full_fields = sample_fields(0, 0, 224, 224, 56, 56)
        full = scatter(*full_fields, 64, 64, 0, 0, 224, 224,
                       collision_enabled=False, ecology_enabled=False)
        split_instances = []
        for origin_x in (-16, 16):
            fields = sample_fields(origin_x, 0, 192, 224, 48, 56)
            split = scatter(*fields, 32, 64, origin_x, 0, 192, 224,
                            collision_enabled=False, ecology_enabled=False)
            split_instances.extend(split["instances"])
        full_by_id = {item["id"]: item for item in full["instances"]}
        split_by_id = {item["id"]: item for item in split_instances}
        self.assertEqual(set(full_by_id), set(split_by_id))
        self.assertEqual(full_by_id, split_by_id)

    def test_water_and_coastal_biome_do_not_receive_land_instances(self):
        height = [[0.0 for _ in range(50)] for _ in range(50)]
        slope = [[0.0 for _ in range(50)] for _ in range(50)]
        water_biome = [[9 for _ in range(50)] for _ in range(50)]
        manifest = scatter(height, slope, water_biome, 40, 40, 0, 0, 200, 200)
        self.assertEqual(manifest["instances"], [])
        self.assertEqual(manifest["generation"]["counts"], {
            "tree": 0, "rock": 0, "vegetation": 0,
            "debris": 0, "riverbank": 0, "ice": 0,
        })

    def test_per_tile_budget_is_deterministic_and_enforced(self):
        height, slope, biome = sample_fields(0, 0, 224, 224, 56, 56)
        options = {
            "max_instances_per_tile": 10,
            "collision_enabled": False,
            "ecology_enabled": False,
            "tree_spacing_studs": 8.0,
            "rock_spacing_studs": 8.0,
            "vegetation_spacing_studs": 8.0,
        }
        first = scatter(height, slope, biome, 64, 64, 0, 0, 224, 224, **options)
        second = scatter(height, slope, biome, 64, 64, 0, 0, 224, 224, **options)
        self.assertGreater(len(first["instances"]), 0)
        self.assertLessEqual(len(first["instances"]), 10)
        self.assertEqual(first, second)
        self.assertGreater(first["generation"]["candidate_count_before_budget"], 10)

    def test_instance_budget_rejects_unlimited_and_overflow_values(self):
        height, slope, biome = sample_fields(0, 0, 264, 264, 67, 67)
        for invalid in (0, -1, 50001):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    scatter(
                        height, slope, biome, 128, 128, 0, 0, 264, 264,
                        max_instances_per_tile=invalid,
                    )

    def test_seed_dispersal_is_deterministic_and_survives_budget_sorting(self):
        height, slope, biome = sample_fields(0, 0, 320, 320, 80, 80)
        options = dict(
            ecology_years=300,
            collision_enabled=False,
            tree_density=0.28, rock_density=0.0, vegetation_density=0.0,
            seed_dispersal_enabled=True,
            seed_dispersal_probability=1.0,
            seed_dispersal_distance_studs=64.0,
            fire_return_interval_years=0,
            max_seedlings_per_tile=10000,
        )
        first = scatter(height, slope, biome, 128, 128, 0, 0, 320, 320, **options)
        second = scatter(height, slope, biome, 128, 128, 0, 0, 320, 320, **options)
        self.assertEqual(first, second)
        ecology = first["generation"]["ecology"]
        self.assertGreater(ecology["seedling_candidates_generated"], 0)
        self.assertEqual(ecology["seed_dispersal_generations_requested"], 3)
        self.assertGreater(ecology["seed_dispersal_generations_generated"], 1)
        self.assertEqual(len(ecology["seedling_candidates_by_generation"]),
                         ecology["seed_dispersal_generations_generated"])
        self.assertTrue(all(
            item["ecology"]["seedling_generation"] in (1, 2, 3)
            for item in first["instances"] if item["ecology"]["seedling"]
        ))
        for item in first["instances"]:
            asset = ASSET_CATALOG[item["asset_key"]]
            scale = item["scale"]
            expected_footprint = [
                round(asset["collision_half_width_studs"] * scale, 4),
                round(asset["collision_half_depth_studs"] * scale, 4),
            ]
            self.assertEqual(
                item["collision_footprint_half_extents_studs"], expected_footprint
            )
        # A small hard budget forces sorting of IDs prefixed with "seed:".
        limited = scatter(
            height, slope, biome, 128, 128, 0, 0, 320, 320,
            max_instances_per_tile=25, **options
        )
        self.assertLessEqual(len(limited["instances"]), 25)
        self.assertEqual(len({item["id"] for item in limited["instances"]}),
                         len(limited["instances"]))
        self.assertTrue(all(
            not any(key.startswith("_") for key in item)
            for item in limited["instances"]
        ))

    def test_seed_generation_lineage_stays_within_total_source_radius(self):
        height, slope, biome = sample_fields(0, 0, 320, 320, 80, 80)
        source = {
            "id": "tree:0:0", "asset_key": "tree_deciduous", "category": "tree",
            "position": [0.0, 534.0, 0.0], "_age_years": 300,
            "_cell_x": 0, "_cell_z": 0, "_seed": 42,
            "_soil_nutrient": 0.9, "_water_availability": 0.7,
        }
        bounds = (-128.0, 128.0, -128.0, 128.0)
        occupied = set()
        first_generation = _generate_seed_dispersal_candidates(
            [source], height, slope, biome, 0, 0, 320, 320, 900, 12, 42,
            0.015, 0.78, 1.28, 300, 0.9, 0.35, 64, 1.0, 20, bounds,
            generation_index=2, generation_count=3, occupied_cells=occupied,
        )
        self.assertTrue(first_generation)
        self.assertTrue(all(
            math.hypot(item["position"][0], item["position"][2]) <= 64.0
            for item in first_generation
        ))
        descendant = first_generation[0]
        self.assertGreaterEqual(descendant["_age_years"], 32)
        second_generation = _generate_seed_dispersal_candidates(
            [descendant], height, slope, biome, 0, 0, 320, 320, 900, 12, 42,
            0.015, 0.78, 1.28, 300, 0.9, 0.35, 64, 1.0, 20, bounds,
            generation_index=3, generation_count=3, occupied_cells=occupied,
        )
        self.assertTrue(second_generation)
        self.assertTrue(all(
            math.hypot(item["position"][0], item["position"][2]) <= 64.0
            for item in second_generation
        ))

    def test_seed_dispersal_sources_must_survive_the_ecology_pass(self):
        doomed = {
            "id": "tree:0:0", "asset_key": "tree_willow", "category": "tree",
            "position": [0.0, 10.0, 0.0], "normal": [0.0, 1.0, 0.0],
            "yaw_radians": 0.0, "scale": 1.0, "collision_radius_studs": 7.5,
            "_priority": 1, "_cell_x": 0, "_cell_z": 0, "_seed": 42,
            "_base_scale": 1.0, "_age_years": 300, "_quality": 1.0,
            "_soil_nutrient": 0.8, "_water_availability": 0.9,
            "_fire_risk": 1.0, "_seedling": False,
        }
        self.assertNotIn(
            doomed["id"],
            _ecological_survivor_ids([doomed], True, 1.0, 300, 1.0, 1.0),
        )
        self.assertNotIn("_fire_event", doomed)

    def test_canopy_and_deadwood_decay_are_exported(self):
        height, slope, biome = sample_fields(0, 0, 288, 288, 72, 72)
        manifest = scatter(
            height, slope, biome, 128, 128, 0, 0, 288, 288,
            tree_density=0.8, rock_density=0.0, vegetation_density=0.0,
            debris_density=1.0, riverbank_density=0.0, ice_density=0.0,
            collision_enabled=False, ecology_years=100,
            seed_dispersal_enabled=False, fire_return_interval_years=0,
        )
        trees = [item for item in manifest["instances"] if item["category"] == "tree"]
        debris = [item for item in manifest["instances"] if item["category"] == "debris"]
        self.assertTrue(trees)
        self.assertTrue(debris)
        for item in trees:
            self.assertGreaterEqual(item["ecology"]["canopy_cover"], 0.0)
            self.assertLessEqual(item["ecology"]["canopy_cover"], 1.0)
        for item in debris:
            self.assertGreaterEqual(item["ecology"]["decay"], 0.0)
            self.assertLessEqual(item["ecology"]["decay"], 1.0)

    def test_ecology_emits_climate_and_disturbance_metadata(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        manifest = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192)
        ecology = manifest["instances"][0]["ecology"]
        for field in ("soil_nutrient", "water_availability", "drought_stress", "fire_event", "seedling"):
            self.assertIn(field, ecology)

    def test_instance_records_include_valid_transform_and_asset_keys(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        manifest = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192)
        for item in manifest["instances"]:
            self.assertIn(item["asset_key"], ASSET_CATALOG)
            self.assertIn(item["category"], ("tree", "rock", "vegetation", "debris", "riverbank", "ice"))
            self.assertEqual(len(item["position"]), 3)
            self.assertEqual(len(item["normal"]), 3)
            self.assertAlmostEqual(sum(value * value for value in item["normal"]), 1.0, places=5)
            self.assertGreater(item["normal"][1], 0)
            self.assertGreaterEqual(item["scale"], 0.25)
            self.assertLessEqual(item["scale"], 2.5)
            self.assertIn("ecology", item)
            self.assertGreaterEqual(item["ecology"]["age_years"], 0)
            self.assertLessEqual(item["ecology"]["age_years"], 30)
            self.assertGreaterEqual(item["ecology"]["growth"], 0.0)
            self.assertLessEqual(item["ecology"]["growth"], 1.0)
            self.assertGreaterEqual(item["ecology"]["health"], 0.0)
            self.assertLessEqual(item["ecology"]["health"], 1.0)
            self.assertGreaterEqual(item["position"][0], -16)
            self.assertLess(item["position"][0], 16)
            self.assertGreaterEqual(item["position"][2], -16)
            self.assertLess(item["position"][2], 16)

    def test_collision_filter_prevents_overlapping_footprints(self):
        height, slope, biome = sample_fields(0, 0, 224, 224, 56, 56)
        manifest = scatter(height, slope, biome, 64, 64, 0, 0, 224, 224)
        instances = manifest["instances"]
        for index, left in enumerate(instances):
            for right in instances[index + 1:]:
                self.assertFalse(_footprints_overlap(left, right, 1.0))

    def test_collision_broad_phase_covers_rotated_footprint_diagonals(self):
        left = {
            "id": "wide:left", "_priority": 1, "asset_key": "rock_boulder",
            "position": [31.0, 0.0, 0.0], "yaw_radians": math.pi / 4,
            "collision_footprint_half_extents_studs": [70.0, 70.0],
        }
        right = {
            "id": "wide:right", "_priority": 2, "asset_key": "rock_boulder",
            "position": [224.0, 0.0, 0.0], "yaw_radians": math.pi / 4,
            "collision_footprint_half_extents_studs": [70.0, 70.0],
        }
        self.assertTrue(_footprints_overlap(left, right, 1.0))
        survivors, rejected = _collision_filter([left, right], 1.0)
        self.assertEqual(rejected, 1)
        self.assertEqual(survivors, [left])

    def test_oriented_footprints_avoid_circle_false_positives_and_rotate_with_yaw(self):
        long_left = {
            "position": (0.0, 0.0, 0.0), "yaw_radians": 0.0,
            "collision_footprint_half_extents_studs": [5.0, 1.0],
        }
        parallel_offset = {
            "position": (0.0, 0.0, 4.0), "yaw_radians": 0.0,
            "collision_footprint_half_extents_studs": [5.0, 1.0],
        }
        self.assertFalse(_footprints_overlap(long_left, parallel_offset, 1.0))
        rotated_crossing = {
            "position": (0.0, 0.0, 0.5), "yaw_radians": math.pi * 0.5,
            "collision_footprint_half_extents_studs": [5.0, 1.0],
        }
        self.assertTrue(_footprints_overlap(long_left, rotated_crossing, 1.0))

        angle = math.pi / 6.0
        along_local_x = {
            "position": (8.0 * math.cos(angle), 0.0, -8.0 * math.sin(angle)),
            "yaw_radians": angle,
            "collision_footprint_half_extents_studs": [5.0, 1.0],
        }
        rotated_parallel = {
            "position": (0.0, 0.0, 0.0), "yaw_radians": angle,
            "collision_footprint_half_extents_studs": [5.0, 1.0],
        }
        self.assertTrue(_footprints_overlap(rotated_parallel, along_local_x, 1.0))

    def test_studio_3d_collision_mode_defers_offline_2d_rejection(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        offline = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192)
        deferred = scatter(
            height, slope, biome, 32, 32, 0, 0, 192, 192,
            defer_collision_to_studio=True,
        )
        self.assertEqual(
            deferred["generation"]["collision"]["mode"],
            "studio_3d_oriented_part_bounds",
        )
        self.assertTrue(deferred["generation"]["collision"]["deferred_to_studio"])
        self.assertEqual(deferred["generation"]["collision"]["rejected_candidates"], 0)
        self.assertGreaterEqual(len(deferred["instances"]), len(offline["instances"]))

    def test_ecology_can_be_disabled(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        enabled = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192)
        disabled = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192, ecology_enabled=False)
        self.assertTrue(enabled["generation"]["ecology"]["enabled"])
        self.assertFalse(disabled["generation"]["ecology"]["enabled"])

    def test_studio_contract_and_additive_manifest_context(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        manifest = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192)
        self.assertEqual(manifest["format_version"], 2)
        self.assertEqual(
            set(manifest["generation"]["counts"]),
            {"tree", "rock", "vegetation", "debris", "riverbank", "ice"},
        )
        self.assertEqual(
            set(manifest["generation"]["ecosystem_groups"]),
            {"forest", "riparian", "natural_debris", "geology", "cryosphere"},
        )
        for item in manifest["instances"]:
            context = item["environmental_context"]
            self.assertTrue(0.0 <= context["water_proximity"] <= 1.0)
            self.assertTrue(0.0 <= context["snow_cover"] <= 1.0)
            self.assertTrue(0.0 <= context["glacier_ice"] <= 1.0)
            self.assertTrue(0.0 <= context["vegetation_coverage"] <= 1.0)
            self.assertTrue(0.0 <= context["biome_transition"] <= 1.0)
            self.assertTrue(context["biome_blend"])

    def test_custom_lod_thresholds_are_exported_and_validated(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        manifest = scatter(
            height, slope, biome, 32, 32, 0, 0, 192, 192,
            lod_medium_distance_studs=250.0,
            lod_low_distance_studs=750.0,
            lod_hysteresis_studs=35.0,
        )
        lod = manifest["generation"]["lod"]
        self.assertEqual(lod["custom_medium_distance_studs"], 250.0)
        self.assertEqual(lod["custom_low_distance_studs"], 750.0)
        self.assertEqual(lod["custom_hysteresis_studs"], 35.0)
        self.assertEqual(lod["custom_template_lod_convention"], [
            "RBLXTerrainLOD0", "RBLXTerrainLOD1", "RBLXTerrainLOD2"
        ])
        for options in (
            {"lod_medium_distance_studs": 10.0},
            {"lod_medium_distance_studs": 500.0, "lod_low_distance_studs": 550.0},
            {"lod_hysteresis_studs": 0.0},
            {"lod_low_distance_studs": 12000.0},
        ):
            with self.subTest(options=options):
                with self.assertRaises(ValueError):
                    scatter(height, slope, biome, 32, 32, 0, 0, 192, 192, **options)

    def test_instance_budget_must_match_studio_hard_limit(self):
        height, slope, biome = sample_fields(0, 0, 256, 256, 9, 9)
        with self.assertRaisesRegex(ValueError, "from 1 to 50000"):
            build_environment_manifest(
                height, slope, biome, 128, 128, 0, 0, 100,
                sample_width_studs=264, sample_depth_studs=264,
                max_instances_per_tile=0,
            )
        with self.assertRaisesRegex(ValueError, "from 1 to 50000"):
            build_environment_manifest(
                height, slope, biome, 128, 128, 0, 0, 100,
                sample_width_studs=264, sample_depth_studs=264,
                max_instances_per_tile=50001,
            )

    def test_seed_dispersal_generation_count_is_bounded(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        with self.assertRaisesRegex(ValueError, "Seed dispersal generations"):
            scatter(height, slope, biome, 32, 32, 0, 0, 192, 192,
                    seed_dispersal_generations=5)


    def test_runtime_ecology_is_opt_in_and_requires_snapshot_ecology(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        offline = scatter(height, slope, biome, 32, 32, 0, 0, 192, 192)
        self.assertFalse(offline["generation"]["ecology"]["runtime_enabled"])
        runtime = scatter(
            height, slope, biome, 32, 32, 0, 0, 192, 192,
            runtime_ecology_enabled=True,
        )
        self.assertTrue(runtime["generation"]["ecology"]["runtime_enabled"])
        self.assertIn("server-authoritative", runtime["generation"]["ecology"]["runtime_model"])
        with self.assertRaisesRegex(ValueError, "requires the environmental ecology"):
            scatter(
                height, slope, biome, 32, 32, 0, 0, 192, 192,
                ecology_enabled=False, runtime_ecology_enabled=True,
            )

    def test_climate_fire_and_seed_dispersal_are_deterministic(self):
        height, slope, biome = sample_fields(0, 0, 224, 224, 56, 56)
        options = {
            "ecology_years": 100,
            "collision_enabled": False,
            "tree_density": 0.28, "rock_density": 0.0, "vegetation_density": 0.0,
            "soil_fertility": 0.9,
            "seasonal_climate_variability": 0.8,
            "fire_return_interval_years": 0,
            "seed_dispersal_probability": 1.0,
            "seed_dispersal_distance_studs": 48.0,
            "max_seedlings_per_tile": 100,
        }
        first = scatter(height, slope, biome, 64, 64, 0, 0, 224, 224, **options)
        second = scatter(height, slope, biome, 64, 64, 0, 0, 224, 224, **options)
        self.assertEqual(first, second)
        seedlings = [
            item for item in first["instances"]
            if item["category"] == "tree" and item["ecology"].get("seedling")
        ]
        self.assertGreater(len(seedlings), 0)
        self.assertTrue(all(item["ecology"]["age_years"] <= 300 for item in seedlings))
        self.assertTrue(all(not item["ecology"]["fire_event"] for item in first["instances"]))
        for item in first["instances"]:
            self.assertIn("soil_nutrient", item["ecology"])
            self.assertIn("water_availability", item["ecology"])
            self.assertIn("drought_stress", item["ecology"])

    def test_fire_spread_propagates_across_multiple_waves_but_stays_bounded(self):
        def candidate(identifier, x, cell_x, seed, burning=False):
            return {
                "id": identifier, "category": "tree", "asset_key": "tree_deciduous",
                "position": (x, 0.0, 0.0), "_cell_x": cell_x, "_cell_z": 0,
                "_seed": seed, "_fire_risk": 1.0, "_water_availability": 0.0,
                "_fire_event": burning, "_fire_spread": False,
            }

        candidates = [
            candidate("ignition", 0.0, 0, 42, True),
            candidate("near", 8.0, 1, 43),
            candidate("middle", 20.0, 2, 44),
            candidate("far", 80.0, 3, 45),
        ]
        stats = _propagate_fire_events(candidates)
        self.assertEqual(stats["ignitions"], 1)
        self.assertEqual(stats["spread"], 2)
        self.assertTrue(candidates[1]["_fire_event"])
        self.assertTrue(candidates[2]["_fire_event"])
        self.assertFalse(candidates[3]["_fire_event"])

    def test_soil_fertility_changes_growth_without_changing_candidate_identity(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        poor = scatter(
            height, slope, biome, 32, 32, 0, 0, 192, 192,
            ecology_years=80, collision_enabled=False,
            tree_density=0.28, rock_density=0.0, vegetation_density=0.0,
            soil_fertility=0.2, seed_dispersal_enabled=False,
        )
        fertile = scatter(
            height, slope, biome, 32, 32, 0, 0, 192, 192,
            ecology_years=80, collision_enabled=False,
            tree_density=0.28, rock_density=0.0, vegetation_density=0.0,
            soil_fertility=0.95, seed_dispersal_enabled=False,
        )
        poor_by_id = {item["id"]: item for item in poor["instances"]}
        fertile_by_id = {item["id"]: item for item in fertile["instances"]}
        shared = set(poor_by_id) & set(fertile_by_id)
        self.assertTrue(shared)
        self.assertTrue(any(
            poor_by_id[key]["ecology"]["biomass"] != fertile_by_id[key]["ecology"]["biomass"]
            for key in shared
        ))

    def test_fire_return_interval_zero_disables_fire_events(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        manifest = scatter(
            height, slope, biome, 32, 32, 0, 0, 192, 192,
            ecology_years=100, fire_return_interval_years=0,
            seed_dispersal_enabled=False,
        )
        self.assertTrue(manifest["instances"])
        self.assertTrue(all(not item["ecology"]["fire_event"] for item in manifest["instances"]))

    def test_asset_catalog_lists_all_template_keys(self):
        catalog = asset_catalog_manifest()
        self.assertEqual(catalog["format_version"], 2)
        self.assertEqual(catalog["asset_folder"], "ServerStorage/RBLXTerrainAssets")
        self.assertEqual(
            {entry["asset_key"] for entry in catalog["assets"]},
            set(ASSET_CATALOG),
        )
        for asset in catalog["assets"]:
            self.assertGreater(asset["collision_radius_studs"], 0)
            if asset["category"] == "tree":
                self.assertGreater(asset["maturity_years"], 0)
            if asset["category"] in ("vegetation", "riverbank"):
                self.assertGreaterEqual(asset["shade_tolerance"], 0)
            if asset["category"] == "debris":
                self.assertGreater(asset["decay_years"], 0)

    def test_studio_starter_asset_catalog_matches_python_catalog(self):
        plugin_path = Path(__file__).resolve().parents[1] / "roblox-studio-plugin" / "RBLXTerrainStudio.plugin.lua"
        source = plugin_path.read_text(encoding="utf-8")
        marker = "local STARTER_ASSET_PRESETS = {"
        self.assertIn(marker, source)
        preset_section = source.split(marker, 1)[1].split("\n}", 1)[0]
        studio_keys = set(re.findall(r"^\s+([a-z0-9_]+)\s*=\s*\{kind=", preset_section, re.MULTILINE))
        self.assertEqual(studio_keys, set(ASSET_CATALOG))

    def test_environment_collection_filters_actual_scatter_asset_keys(self):
        height, slope, biome = sample_fields(0, 0, 192, 192, 48, 48)
        manifest = scatter(
            height, slope, biome, 32, 32, 0, 0, 192, 192,
            allowed_asset_keys=["tree_pine"],
            tree_density=1.0, rock_density=0.8, vegetation_density=0.5,
            collision_enabled=False, ecology_enabled=False,
        )
        self.assertTrue(manifest["instances"])
        self.assertEqual(manifest["generation"]["asset_keys"], ["tree_pine"])
        self.assertEqual(
            {item["asset_key"] for item in manifest["instances"]},
            {"tree_pine"},
        )

    def test_environment_collection_rejects_empty_duplicate_and_unknown_keys(self):
        height, slope, biome = sample_fields(0, 0, 320, 320, 36, 36)
        for keys in ([], ["tree_pine", "tree_pine"], ["not_a_real_asset"]):
            with self.subTest(keys=keys):
                with self.assertRaisesRegex(ValueError, "unique supported"):
                    scatter(
                        height, slope, biome, 16, 16, 0, 0, 320, 320,
                        allowed_asset_keys=keys,
                    )

    def test_environment_manifest_accepts_numpy_height_slope_and_biome_grids(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy is not installed; the package will use the scalar path")
        height = np.full((53, 53), 0.5, dtype=np.float64)
        slope = np.zeros((53, 53), dtype=np.float64)
        biome = np.full((53, 53), 2, dtype=np.int32)
        manifest = scatter(
            height, slope, biome, 64.0, 64.0, 0.0, 0.0,
            208.0, 208.0,
            tree_density=0.0, rock_density=0.0, vegetation_density=0.0,
            debris_density=0.0, riverbank_density=0.0, ice_density=0.0,
            ecology_enabled=False,
        )
        self.assertEqual(manifest["format_version"], 2)
        self.assertEqual(manifest["instances"], [])

    def test_ecosystem_catalog_contains_species_riparian_debris_and_ice_assets(self):
        catalog = asset_catalog_manifest()
        keys = {entry["asset_key"] for entry in catalog["assets"]}
        self.assertTrue({
            "tree_cedar", "tree_birch", "tree_maple",
            "rock_granite", "rock_limestone", "rock_mossy", "rock_columnar_basalt",
            "vegetation_moss", "vegetation_wildflowers", "vegetation_bamboo",
            "vegetation_forest_floor", "riverbank_reeds", "riverbank_cattails",
            "riverbank_sedge", "riverbank_willow_shrub",
            "debris_fallen_log", "debris_stump", "debris_branch_pile", "debris_driftwood",
            "ice_boulder", "ice_spire", "ice_scree",
        }.issubset(keys))
        self.assertEqual(ASSET_CATALOG["riverbank_reeds"]["category"], "riverbank")
        self.assertEqual(ASSET_CATALOG["debris_fallen_log"]["category"], "debris")
        self.assertEqual(ASSET_CATALOG["ice_spire"]["category"], "ice")

    def test_rock_species_follow_surface_geology_id(self):
        height, slope, biome = sample_fields(0, 0, 320, 320, 80, 80)
        sedimentary = [[0 for _ in range(80)] for _ in range(80)]
        igneous = [[1 for _ in range(80)] for _ in range(80)]
        settings = dict(
            tree_density=0.0, rock_density=1.0, vegetation_density=0.0,
            debris_density=0.0, riverbank_density=0.0, ice_density=0.0,
            tree_spacing_studs=16.0, rock_spacing_studs=8.0,
            vegetation_spacing_studs=16.0, debris_spacing_studs=16.0,
            riverbank_spacing_studs=16.0, ice_spacing_studs=16.0,
            collision_enabled=False, ecology_enabled=False,
        )
        sedimentary_manifest = scatter(
            height, slope, biome, 128, 128, 0, 0, 320, 320,
            geology_id_grid=sedimentary, **settings
        )
        igneous_manifest = scatter(
            height, slope, biome, 128, 128, 0, 0, 320, 320,
            geology_id_grid=igneous, **settings
        )
        sedimentary_keys = {
            item["asset_key"] for item in sedimentary_manifest["instances"]
        }
        igneous_keys = {
            item["asset_key"] for item in igneous_manifest["instances"]
        }
        self.assertTrue(sedimentary_keys)
        self.assertTrue(igneous_keys)
        self.assertTrue({"rock_sandstone", "rock_limestone"} & sedimentary_keys)
        self.assertTrue({"rock_basalt", "rock_columnar_basalt"} & igneous_keys)
        self.assertNotEqual(sedimentary_keys, igneous_keys)

    def test_sampled_moisture_is_exported_and_drives_ecology(self):
        height, slope, biome = sample_fields(0, 0, 288, 288, 72, 72)
        moisture = [[0.95 for _ in range(72)] for _ in range(72)]
        water_proximity = [[0.10 for _ in range(72)] for _ in range(72)]
        manifest = scatter(
            height, slope, biome, 128, 128, 0, 0, 288, 288,
            tree_density=0.0, rock_density=0.8, vegetation_density=0.0,
            debris_density=0.0, riverbank_density=0.0, ice_density=0.0,
            tree_spacing_studs=16.0, rock_spacing_studs=16.0,
            vegetation_spacing_studs=16.0, debris_spacing_studs=16.0,
            riverbank_spacing_studs=16.0, ice_spacing_studs=16.0,
            moisture_grid=moisture, water_proximity_grid=water_proximity,
            collision_enabled=False, ecology_enabled=True,
            fire_return_interval_years=0,
        )
        self.assertTrue(manifest["instances"])
        for item in manifest["instances"]:
            self.assertEqual(item["environmental_context"]["moisture"], 0.95)
            self.assertGreater(item["ecology"]["water_availability"], 0.80)
            self.assertLessEqual(item["ecology"]["water_availability"], 1.0)

        dry_moisture = [[0.10 for _ in range(72)] for _ in range(72)]
        dry_manifest = scatter(
            height, slope, biome, 128, 128, 0, 0, 288, 288,
            tree_density=0.0, rock_density=0.8, vegetation_density=0.0,
            debris_density=0.0, riverbank_density=0.0, ice_density=0.0,
            tree_spacing_studs=16.0, rock_spacing_studs=16.0,
            vegetation_spacing_studs=16.0, debris_spacing_studs=16.0,
            riverbank_spacing_studs=16.0, ice_spacing_studs=16.0,
            moisture_grid=dry_moisture, water_proximity_grid=water_proximity,
            collision_enabled=False, ecology_enabled=True,
            fire_return_interval_years=0,
        )
        self.assertTrue(dry_manifest["instances"])
        self.assertTrue(all(
            item["ecology"]["water_availability"] < manifest["instances"][index]["ecology"]["water_availability"]
            for index, item in enumerate(dry_manifest["instances"])
        ))

    def test_riparian_placement_is_driven_by_water_proximity(self):
        height = [[0.62 for _ in range(56)] for _ in range(56)]
        slope = [[0.08 for _ in range(56)] for _ in range(56)]
        biome = [[2 for _ in range(56)] for _ in range(56)]
        dry = [[0.0 for _ in range(56)] for _ in range(56)]
        wet = [[1.0 for _ in range(56)] for _ in range(56)]
        settings = dict(
            tree_density=0.0, rock_density=0.0, vegetation_density=0.0,
            debris_density=0.0, riverbank_density=1.0, ice_density=0.0,
            tree_spacing_studs=16.0, rock_spacing_studs=16.0,
            vegetation_spacing_studs=16.0, debris_spacing_studs=16.0,
            riverbank_spacing_studs=8.0, ice_spacing_studs=16.0,
            collision_enabled=False, ecology_enabled=True,
            fire_return_interval_years=0,
        )
        dry_manifest = scatter(
            height, slope, biome, 64, 64, 0, 0, 224, 224,
            water_proximity_grid=dry,
            **settings
        )
        wet_manifest = scatter(
            height, slope, biome, 64, 64, 0, 0, 224, 224,
            water_proximity_grid=wet,
            **settings
        )
        self.assertEqual(dry_manifest["generation"]["counts"]["riverbank"], 0)
        self.assertGreater(wet_manifest["generation"]["counts"]["riverbank"], 0)
        self.assertTrue(all(
            item["environmental_context"]["water_proximity"] == 1.0
            for item in wet_manifest["instances"]
        ))

    def test_ice_formation_placement_requires_snow_or_glacier_fields(self):
        height = [[0.64 for _ in range(56)] for _ in range(56)]
        slope = [[0.12 for _ in range(56)] for _ in range(56)]
        biome = [[6 for _ in range(56)] for _ in range(56)]
        absent = [[0.0 for _ in range(56)] for _ in range(56)]
        present = [[1.0 for _ in range(56)] for _ in range(56)]
        settings = dict(
            tree_density=0.0, rock_density=0.0, vegetation_density=0.0,
            debris_density=0.0, riverbank_density=0.0, ice_density=1.0,
            tree_spacing_studs=16.0, rock_spacing_studs=16.0,
            vegetation_spacing_studs=16.0, debris_spacing_studs=16.0,
            riverbank_spacing_studs=16.0, ice_spacing_studs=8.0,
            collision_enabled=False, ecology_enabled=False,
        )
        no_ice = scatter(
            height, slope, biome, 64, 64, 0, 0, 224, 224,
            snow_cover_grid=absent, glacier_ice_grid=absent,
            **settings
        )
        ice = scatter(
            height, slope, biome, 64, 64, 0, 0, 224, 224,
            snow_cover_grid=present, glacier_ice_grid=present,
            **settings
        )
        self.assertEqual(no_ice["generation"]["counts"]["ice"], 0)
        self.assertGreater(ice["generation"]["counts"]["ice"], 0)
        self.assertTrue(all(
            item["environmental_context"]["snow_cover"] == 1.0
            for item in ice["instances"]
        ))

    def test_rocks_debris_and_ice_survive_enabled_ecology(self):
        height, slope, biome = sample_fields(0, 0, 224, 224, 56, 56)
        biome = [[6 for _ in row] for row in biome]
        cryosphere = [[1.0 for _ in row] for row in height]
        manifest = scatter(
            height, slope, biome, 64, 64, 0, 0, 224, 224,
            tree_density=0.6, rock_density=0.7, vegetation_density=0.0,
            debris_density=1.0, riverbank_density=0.0, ice_density=1.0,
            tree_spacing_studs=24.0, rock_spacing_studs=16.0,
            vegetation_spacing_studs=16.0, debris_spacing_studs=16.0,
            riverbank_spacing_studs=16.0, ice_spacing_studs=16.0,
            snow_cover_grid=cryosphere, glacier_ice_grid=cryosphere,
            collision_enabled=False, ecology_enabled=True,
            ecology_years=80, fire_return_interval_years=0,
            seed_dispersal_enabled=False,
        )
        categories = {item["category"] for item in manifest["instances"]}
        self.assertTrue({"tree", "rock", "debris", "ice"}.issubset(categories))
        for item in manifest["instances"]:
            if item["category"] in ("rock", "debris", "ice"):
                self.assertIn("ecology", item)
                self.assertEqual(item["ecology"]["growth"], 1.0)
            if item["category"] == "debris":
                self.assertIn("decay", item["ecology"])
                self.assertGreaterEqual(item["ecology"]["decay"], 0.0)
                self.assertLessEqual(item["ecology"]["decay"], 1.0)
        for category in ("rock", "debris", "ice"):
            self.assertGreater(manifest["generation"]["counts"][category], 0)

    def test_biome_transitions_blend_species_and_export_field_context(self):
        height, slope, biome = sample_fields(0, 0, 224, 224, 56, 56)
        for row in range(28):
            biome[row] = [1] * 56
        manifest = scatter(
            height, slope, biome, 64, 64, 0, 0, 224, 224,
            collision_enabled=False, ecology_enabled=False,
        )
        self.assertTrue(manifest["instances"])
        transitioned = [
            item for item in manifest["instances"]
            if item["environmental_context"]["biome_transition"] > 0.0
        ]
        self.assertTrue(transitioned)
        self.assertTrue(all(
            len(item["environmental_context"]["biome_blend"]) > 1
            for item in transitioned
        ))
        self.assertTrue(all(
            0.0 <= item["environmental_context"]["vegetation_coverage"] <= 1.0
            for item in manifest["instances"]
        ))

    def test_invalid_environment_grids_and_scatter_controls_are_rejected(self):
        height = [[0.5, 0.5], [0.5, 0.5]]
        slope = [[0.0, 0.0], [0.0, 0.0]]
        biome = [[2, 2], [2, 2]]
        with self.assertRaisesRegex(ValueError, "must match"):
            build_environment_manifest(height, slope, [[2]], 8, 8, 0, 0, 100, sample_width_studs=144, sample_depth_studs=144)
        with self.assertRaisesRegex(ValueError, "water proximity grid must match"):
            build_environment_manifest(
                height, slope, biome, 8, 8, 0, 0, 100,
                sample_width_studs=144, sample_depth_studs=144,
                water_proximity_grid=[[0.0]],
            )
        with self.assertRaisesRegex(ValueError, "density must be 0-1"):
            build_environment_manifest(
                height, slope, biome, 8, 8, 0, 0, 100,
                tree_density=2.0, sample_width_studs=144, sample_depth_studs=144,
            )
        with self.assertRaisesRegex(ValueError, "spacing at least 8"):
            build_environment_manifest(
                height, slope, biome, 8, 8, 0, 0, 100,
                tree_spacing_studs=4.0, sample_width_studs=144, sample_depth_studs=144,
            )
        with self.assertRaisesRegex(ValueError, "0.25-2.5"):
            build_environment_manifest(
                height, slope, biome, 8, 8, 0, 0, 100,
                minimum_scale=0.1, sample_width_studs=144, sample_depth_studs=144,
            )


if __name__ == "__main__":
    unittest.main()
