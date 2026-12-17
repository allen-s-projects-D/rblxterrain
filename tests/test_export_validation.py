# SPDX-License-Identifier: MIT
import json
import os
import tempfile
import unittest

from rblxterrain.engine import TerrainConfig
from rblxterrain.export_validation import (
    audit_export_package,
    audit_mesh_chunk_package,
    estimate_export_size,
    plan_export_tiles,
    regions_for_tile,
    validate_roblox_material_compatibility,
)
from rblxterrain.materials import load_palette
from rblxterrain.mesh_export import encode_mesh_binary
from rblxterrain.roblox_package import export_roblox_tiles


class ExportPlanningTests(unittest.TestCase):
    def test_tile_plan_is_balanced_and_keeps_world_grid_coordinates(self):
        plan = plan_export_tiles(
            32, 16, origin_x_studs=0, origin_z_studs=0,
            tile_size_studs=8, environment_enabled=False,
        )
        self.assertEqual((plan["rows"], plan["columns"]), (2, 4))
        self.assertEqual(plan["expected_tile_count"], 8)
        self.assertTrue(all(tile["width_studs"] == 8 for tile in plan["tiles"]))
        self.assertTrue(all(tile["depth_studs"] == 8 for tile in plan["tiles"]))
        self.assertEqual(plan["tiles"][0]["min_x_studs"], -16)
        self.assertEqual(plan["tiles"][0]["min_z_studs"], -8)
        self.assertEqual(plan["tiles"][-1]["min_x_studs"], 8)
        self.assertEqual(plan["tiles"][-1]["min_z_studs"], 0)

    def test_tile_plan_rejects_unaligned_dimensions_and_unknown_selection(self):
        with self.assertRaisesRegex(ValueError, "divisible by 4"):
            plan_export_tiles(10, 8, tile_size_studs=8, environment_enabled=False)
        with self.assertRaisesRegex(ValueError, "unknown tile"):
            plan_export_tiles(
                16, 8, tile_size_studs=8, environment_enabled=False,
                selected_tile_names=["Tile_R000_C999"],
            )

    def test_partial_selection_records_unselected_tile_names(self):
        plan = plan_export_tiles(
            16, 8, tile_size_studs=8, environment_enabled=False,
            selected_tile_names=["Tile_R000_C000"],
        )
        self.assertEqual(plan["selected_tile_count"], 1)
        self.assertTrue(plan["partial_selection"])
        self.assertEqual(plan["missing_tile_names"], ["Tile_R000_C001"])

    def test_export_estimate_scales_with_sample_count_and_runtime(self):
        small = plan_export_tiles(8, 8, tile_size_studs=8, environment_enabled=False)
        large = plan_export_tiles(16, 8, tile_size_studs=8, environment_enabled=False)
        estimate_small = estimate_export_size(small, numpy_available=True)
        estimate_large = estimate_export_size(large, numpy_available=True)
        estimate_fallback = estimate_export_size(small, numpy_available=False)
        self.assertGreater(estimate_large["estimated_package_bytes"], estimate_small["estimated_package_bytes"])
        self.assertGreater(
            estimate_fallback["estimated_peak_working_bytes"],
            estimate_small["estimated_peak_working_bytes"],
        )
        self.assertTrue(estimate_small["is_estimate"])

    def test_highest_priority_region_controls_tile_policy(self):
        plan = plan_export_tiles(16, 8, tile_size_studs=8, environment_enabled=False)
        tile = plan["tiles"][0]
        regions = [
            {
                "name": "Low Priority",
                "priority": 1,
                "polygon": [[-8, -4], [0, -4], [0, 4], [-8, 4]],
                "export_caves": True,
                "export_environment": True,
                "export_water": True,
            },
            {
                "name": "High Priority",
                "priority": 10,
                "polygon": [[-8, -4], [0, -4], [0, 4], [-8, 4]],
                "export_caves": False,
                "export_environment": False,
                "export_water": False,
            },
        ]
        policy = regions_for_tile(tile, regions)
        self.assertEqual(policy["policy_region"], "High Priority")
        self.assertFalse(policy["include_caves"])
        self.assertFalse(policy["include_environment"])
        self.assertFalse(policy["include_water"])

    def test_default_roblox_palette_passes_and_modified_builtin_fails(self):
        palette = load_palette()
        valid = validate_roblox_material_compatibility(palette)
        self.assertTrue(valid["valid"], valid["errors"])
        modified = dict(palette)
        modified["materials"] = [dict(item) for item in palette["materials"]]
        rock = next(item for item in modified["materials"] if item["name"] == "Rock")
        rock["rgb"] = [0, 0, 0]
        invalid = validate_roblox_material_compatibility(modified)
        self.assertFalse(invalid["valid"])
        self.assertTrue(any("Rock" in item for item in invalid["errors"]))


class PackageAuditTests(unittest.TestCase):
    @staticmethod
    def _export(directory, selected_tile_names=None):
        cfg = TerrainConfig(
            width=16, depth=8, world_span=32, resolution=17,
            height=128, seed=42,
        )
        return export_roblox_tiles(
            cfg, directory, tile_size_studs=8,
            include_orientation_test=False,
            environment_enabled=False,
            cave_count=0,
            overhang_density=0.0,
            include_caves=False,
            selected_tile_names=selected_tile_names,
        )

    def test_export_writes_report_handoff_and_validates_all_tiles(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._export(directory)
            audit = audit_export_package(directory, manifest)
            self.assertTrue(audit["valid"], audit["errors"])
            self.assertEqual(audit["status"], "PASS")
            self.assertEqual(audit["expected_tile_count"], 2)
            self.assertEqual(audit["exported_tile_count"], 2)
            for filename in ("ExportReport.json", "ExportReport.txt", "StudioHandoff.json"):
                self.assertTrue(os.path.isfile(os.path.join(directory, filename)))
            with open(os.path.join(directory, "StudioHandoff.json"), encoding="utf-8") as stream:
                handoff = json.load(stream)
            self.assertEqual(len(handoff["tiles"]), 2)
            self.assertFalse(handoff["partial_export"])

    def test_audit_identifies_missing_or_mismatched_tile_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._export(directory)
            raw_path = os.path.join(directory, manifest["tiles"][0]["height_raw16"])
            with open(raw_path, "wb") as stream:
                stream.write(b"bad")
            audit = audit_export_package(directory, manifest)
            self.assertFalse(audit["valid"])
            self.assertTrue(any("height_raw16 byte length mismatch" in item for item in audit["errors"]))

    def test_partial_export_is_reported_but_not_misclassified_as_corrupt(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._export(directory, ["Tile_R000_C000"])
            audit = audit_export_package(directory, manifest)
            self.assertTrue(audit["valid"], audit["errors"])
            self.assertEqual(audit["status"], "PARTIAL")
            self.assertEqual(audit["intentionally_unselected_tile_names"], ["Tile_R000_C001"])

    def test_export_refuses_an_incompatible_stock_material_palette(self):
        with tempfile.TemporaryDirectory() as directory:
            palette = load_palette()
            palette["materials"] = [dict(item) for item in palette["materials"]]
            rock = next(item for item in palette["materials"] if item["name"] == "Rock")
            rock["rgb"] = [1, 2, 3]
            palette_path = os.path.join(directory, "incompatible_palette.json")
            with open(palette_path, "w", encoding="utf-8") as stream:
                json.dump(palette, stream)
            cfg = TerrainConfig(
                width=8, depth=8, world_span=16, resolution=17, height=64, seed=42,
            )
            output = os.path.join(directory, "package")
            with self.assertRaisesRegex(ValueError, "material compatibility failed"):
                export_roblox_tiles(
                    cfg, output, tile_size_studs=8, palette_path=palette_path,
                    environment_enabled=False, include_orientation_test=False,
                )
            self.assertFalse(os.path.exists(os.path.join(output, "package.json")))

    def test_audit_reports_tile_position_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._export(directory)
            manifest["tiles"][0]["origin_x_studs"] += 4.0
            audit = audit_export_package(directory, manifest)
            self.assertFalse(audit["valid"])
            self.assertTrue(any("origin_x_studs" in item for item in audit["errors"]))

    def test_mesh_package_audit_accepts_legacy_version_one_render_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            legacy_bytes = encode_mesh_binary(
                [(0, 0, 0), (1, 0, 0), (0, 0, 1)],
                [(0, 1, 2)],
                [(255, 255, 255)] * 3,
            )
            with open(os.path.join(directory, "Legacy.meshbin"), "wb") as stream:
                stream.write(legacy_bytes)
            package = {
                "format": "RBLX Terrain Studio Mesh Chunk Package",
                "format_version": 2,
                "collision": {"enabled": False},
                "chunks": [{
                    "id": 0,
                    "lods": {
                        "0": {
                            "file": "Legacy.meshbin",
                            "vertex_count": 3,
                            "triangle_count": 1,
                        }
                    },
                }],
            }
            with open(os.path.join(directory, "MeshPackage.json"), "w", encoding="utf-8") as stream:
                json.dump(package, stream)
            audit = audit_mesh_chunk_package(directory)
            self.assertTrue(audit["valid"], audit["errors"])
            self.assertEqual(audit["mesh_payload_bytes"], len(legacy_bytes))

    def test_mesh_and_collision_package_audit_accepts_native_binary_versions(self):
        with tempfile.TemporaryDirectory() as directory:
            lod_bytes = encode_mesh_binary(
                [(0, 0, 0), (1, 0, 0), (0, 0, 1)],
                [(0, 1, 2)],
                [(255, 255, 255)] * 3,
                uvs=[(0, 0), (1, 0), (0, 1)],
            )
            collision_bytes = encode_mesh_binary(
                [(0, 0, 0), (1, 0, 0), (0, 0, 1)],
                [(0, 1, 2)],
                [(255, 255, 255)] * 3,
            )
            with open(os.path.join(directory, "Render.meshbin"), "wb") as stream:
                stream.write(lod_bytes)
            with open(os.path.join(directory, "Collision.meshbin"), "wb") as stream:
                stream.write(collision_bytes)
            with open(os.path.join(directory, "Color.rgba"), "wb") as stream:
                stream.write(bytes([255, 255, 255, 255]))
            package = {
                "format": "RBLX Terrain Studio Mesh Chunk Package",
                "format_version": 3,
                "limits": {
                    "maximum_chunks": 1000,
                    "maximum_triangles_per_mesh": 19998,
                    "maximum_collision_pieces_per_chunk": 128,
                    "maximum_package_bytes": 128 * 1024 * 1024,
                    "maximum_texture_bytes": 64 * 1024 * 1024,
                },
                "collision": {"enabled": True},
                "chunks": [{
                    "id": 0,
                    "lods": {
                        "0": {
                            "file": "Render.meshbin",
                            "vertex_count": 3,
                            "triangle_count": 1,
                        }
                    },
                    "texture": {
                        "file": "Color.rgba",
                        "width": 1,
                        "height": 1,
                        "bytes": 4,
                    },
                    "pbr": {"maps": {}},
                    "collision": {
                        "piece_count": 1,
                        "pieces": [{
                            "file": "Collision.meshbin",
                            "vertex_count": 3,
                            "triangle_count": 1,
                        }],
                    },
                }],
            }
            with open(os.path.join(directory, "MeshPackage.json"), "w", encoding="utf-8") as stream:
                json.dump(package, stream)
            audit = audit_mesh_chunk_package(directory)
            self.assertTrue(audit["valid"], audit["errors"])
            self.assertEqual(audit["chunk_count"], 1)
            self.assertEqual(audit["checked_file_count"], 3)


if __name__ == "__main__":
    unittest.main()
