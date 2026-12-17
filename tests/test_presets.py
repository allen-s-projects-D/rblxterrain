# SPDX-License-Identifier: MIT
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from rblxterrain.presets import (
    CATEGORY_IDS,
    PRESET_SCHEMA_VERSION,
    create_preset,
    delete_user_preset,
    load_all_presets,
    load_builtin_catalog,
    load_preset_json,
    save_user_preset,
    validate_preset,
    write_preset_json,
)


class BuiltinPresetCatalogTests(unittest.TestCase):
    def test_builtin_catalog_contains_every_requested_reusable_category(self):
        catalog = load_builtin_catalog(
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "terrain_presets.json")
        )
        self.assertGreaterEqual(len(catalog), 20)
        self.assertEqual({item["category"] for item in catalog}, CATEGORY_IDS)
        self.assertEqual(len({item["id"] for item in catalog}), len(catalog))

    def test_builtin_mountain_guides_have_valid_geometry_and_landform_types(self):
        catalog = load_builtin_catalog(
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "terrain_presets.json")
        )
        formations = [item for item in catalog if item["category"] == "MOUNTAIN_FORMATION"]
        self.assertGreaterEqual(len(formations), 3)
        self.assertTrue(all(item["payload"]["geometry"]["points"] for item in formations))
        self.assertTrue(any(item["payload"]["kind"] == "MASSIF" for item in formations))

    def test_environment_collections_only_reference_supported_asset_keys(self):
        from rblxterrain.environment import ASSET_CATALOG
        catalog = load_builtin_catalog(
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "terrain_presets.json")
        )
        collections = [item for item in catalog if item["category"] == "ENVIRONMENT_COLLECTION"]
        self.assertTrue(collections)
        self.assertTrue(all(
            set(item["payload"]["asset_keys"]).issubset(ASSET_CATALOG)
            for item in collections
        ))

    def test_builtin_material_profiles_use_the_existing_roblox_palette_schema(self):
        catalog = load_builtin_catalog(
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "terrain_presets.json")
        )
        profiles = [item for item in catalog if item["category"] == "MATERIAL_PROFILE"]
        self.assertGreaterEqual(len(profiles), 3)
        self.assertTrue(all(item["payload"]["palette"]["materials"] for item in profiles))


class PresetValidationTests(unittest.TestCase):
    def make_river(self):
        return create_preset(
            "RIVER_CONFIGURATION", "Test River",
            {"parameters": {"river_discharge_m3_s": 3.0}},
        )

    def test_valid_preset_is_normalized_and_json_serializable(self):
        preset = self.make_river()
        self.assertEqual(preset["schema_version"], PRESET_SCHEMA_VERSION)
        self.assertEqual(preset["category"], "RIVER_CONFIGURATION")
        self.assertEqual(preset["payload"]["parameters"]["river_discharge_m3_s"], 3.0)
        json.dumps(preset, allow_nan=False)

    def test_unsupported_schema_format_and_category_are_rejected(self):
        preset = self.make_river()
        with self.assertRaisesRegex(ValueError, "format"):
            validate_preset(dict(preset, format="unknown"))
        with self.assertRaisesRegex(ValueError, "schema version"):
            validate_preset(dict(preset, schema_version=999))
        with self.assertRaisesRegex(ValueError, "category"):
            validate_preset(dict(preset, category="EXECUTABLE_CODE"))

    def test_unknown_parameters_and_invalid_numbers_are_rejected(self):
        preset = self.make_river()
        preset["payload"]["parameters"]["arbitrary_python"] = "__import__('os')"
        with self.assertRaisesRegex(ValueError, "unsupported field"):
            validate_preset(preset)
        preset = self.make_river()
        preset["payload"]["parameters"]["river_discharge_m3_s"] = float("nan")
        with self.assertRaisesRegex(ValueError, "finite range"):
            validate_preset(preset)
        preset = self.make_river()
        preset["payload"]["parameters"]["river_simulation_steps"] = True
        with self.assertRaisesRegex(ValueError, "integer"):
            validate_preset(preset)

    def test_invalid_environment_asset_keys_are_rejected_safely(self):
        base = create_preset(
            "ENVIRONMENT_COLLECTION", "Bad Collection",
            {"asset_keys": ["tree_pine"]},
        )
        for keys in ([], ["missing_asset"], ["tree_pine", "tree_pine"], [["unhashable"]]):
            candidate = json.loads(json.dumps(base))
            candidate["payload"]["asset_keys"] = keys
            with self.subTest(keys=keys):
                with self.assertRaises(ValueError):
                    validate_preset(candidate)

    def test_mountain_geometry_must_match_formation_type(self):
        preset = {
            "format": "RBLX Terrain Studio Preset",
            "schema_version": 1,
            "id": "user_geometry_test",
            "category": "MOUNTAIN_FORMATION",
            "name": "Open Massif",
            "payload": {
                "kind": "MASSIF", "parameters": {},
                "geometry": {"cyclic": False, "points": [[0, 0, 0], [1, 1, 0], [2, 0, 0]]},
            },
        }
        with self.assertRaisesRegex(ValueError, "closure"):
            validate_preset(preset)

    def test_region_presets_require_closed_geometry_and_lake_type(self):
        preset = {
            "format": "RBLX Terrain Studio Preset",
            "schema_version": 1,
            "id": "user_region_test",
            "category": "LAKE_CONFIGURATION",
            "name": "Open Lake",
            "payload": {
                "region_parameters": {"feature_type": "LAKE"},
                "geometry": {"cyclic": False, "points": [[0, 0], [1, 0], [1, 1]]},
            },
        }
        with self.assertRaisesRegex(ValueError, "closed polygon"):
            validate_preset(preset)

    def test_palette_profile_uses_existing_palette_validation(self):
        from rblxterrain.materials import load_palette
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "roblox_material_palette.json")
        palette = load_palette(path)
        preset = create_preset("MATERIAL_PROFILE", "Stock", {"palette": palette})
        self.assertEqual(preset["payload"]["palette"]["materials"][0]["name"], palette["materials"][0]["name"])


class PresetJsonLibraryTests(unittest.TestCase):
    def test_json_write_and_load_round_trip(self):
        preset = create_preset(
            "CAVE_CONFIGURATION", "Deep Cave",
            {"parameters": {"cave_count": 4, "cave_radius_studs": 20.0}},
            author="Terrain Artist", tags=["cave", "limestone"],
        )
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "share", "deep_cave.json")
            write_preset_json(path, preset)
            loaded = load_preset_json(path)
        self.assertEqual(loaded, preset)

    def test_user_presets_round_trip_and_can_be_deleted(self):
        preset = create_preset(
            "BIOME_CONFIGURATION", "Cold Forest",
            {"parameters": {"climate_profile": "ALPINE", "biome_temperature_offset": -0.1}},
        )
        with tempfile.TemporaryDirectory() as directory:
            path, saved = save_user_preset(directory, preset)
            loaded = load_preset_json(path)
            combined = load_all_presets(
                os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "terrain_presets.json"),
                directory,
            )
            self.assertEqual(loaded["id"], saved["id"])
            self.assertIn(saved["id"], {item["id"] for item in combined})
            delete_user_preset(directory, saved["id"])
            self.assertFalse(os.path.exists(path))

    def test_builtin_presets_cannot_be_deleted_from_user_library(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "built in"):
                delete_user_preset(directory, "builtin_mountain_ridge")

    def test_user_library_duplicate_ids_are_rejected(self):
        builtin_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "terrain_presets.json")
        preset = create_preset(
            "CAVE_CONFIGURATION", "Duplicate",
            {"parameters": {"cave_count": 1}},
            preset_id="user_duplicate_id",
        )
        with tempfile.TemporaryDirectory() as directory:
            save_user_preset(directory, preset)
            duplicate = dict(preset, name="Duplicate Again")
            category = os.path.join(directory, duplicate["category"])
            os.makedirs(category, exist_ok=True)
            with open(os.path.join(category, "duplicate_again.json"), "w", encoding="utf-8") as stream:
                json.dump(duplicate, stream)
            with self.assertRaisesRegex(ValueError, "duplicate preset IDs"):
                load_all_presets(builtin_path, directory)

    def test_malformed_json_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "bad.json")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write("{ not json")
            with self.assertRaises(json.JSONDecodeError):
                load_preset_json(path)


if __name__ == "__main__":
    unittest.main()
