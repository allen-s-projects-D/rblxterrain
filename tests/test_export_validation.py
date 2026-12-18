# SPDX-License-Identifier: MIT
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest

from rblxterrain.engine import TerrainConfig
from rblxterrain.export_validation import (
    audit_export_package,
    audit_mesh_chunk_package,
    audit_streaming_thin_features,
    estimate_export_size,
    plan_export_tiles,
    regions_for_tile,
    validate_roblox_material_compatibility,
    _check_png,
)
from rblxterrain.materials import load_palette
from rblxterrain.mesh_export import encode_mesh_binary
from rblxterrain.roblox_package import export_roblox_tiles, export_roblox_tiles_steps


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

    def test_large_world_plan_remains_4_stud_aligned_and_tile_bounded(self):
        plan = plan_export_tiles(
            65536, 32768, origin_x_studs=12000, origin_z_studs=-8000,
            tile_size_studs=8192, environment_enabled=True,
        )
        self.assertEqual(plan["expected_tile_count"], 32)
        self.assertTrue(all(tile["width_pixels"] <= plan["maximum_core_pixels"] for tile in plan["tiles"]))
        self.assertTrue(all(tile["height_pixels"] <= plan["maximum_core_pixels"] for tile in plan["tiles"]))
        for tile in plan["tiles"]:
            self.assertEqual(tile["width_studs"], tile["width_pixels"] * 4)
            self.assertEqual(tile["depth_studs"], tile["height_pixels"] * 4)
            self.assertAlmostEqual((tile["min_x_studs"] / 4) % 1, 0)
            self.assertAlmostEqual((tile["min_z_studs"] / 4) % 1, 0)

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

    def test_png_validator_requires_complete_26_byte_ihdr_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "header.png")
            header = (
                b"\x89PNG\r\n\x1a\n"
                + struct.pack(">I", 13) + b"IHDR"
                + struct.pack(">IIBB", 2, 2, 16, 0)
            )
            self.assertEqual(len(header), 26)
            for length in (0, 8, 23, 24, 25):
                with self.subTest(length=length):
                    with open(path, "wb") as stream:
                        stream.write(header[:length])
                    with self.assertRaisesRegex(ValueError, "valid PNG header"):
                        _check_png(path, 2, 2, 16, 0, "Height.png")
            with open(path, "wb") as stream:
                stream.write(header)
            _check_png(path, 2, 2, 16, 0, "Height.png")

    def test_tile_continuity_audit_detects_edited_shared_edge_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._export(directory)
            left_path = os.path.join(directory, manifest["tiles"][0]["height_raw16"])
            right_path = os.path.join(directory, manifest["tiles"][1]["height_raw16"])
            with open(left_path, "r+b") as stream:
                stream.seek((manifest["tiles"][0]["width_pixels"] - 1) * 2)
                stream.write(struct.pack(">H", 0))
            with open(right_path, "r+b") as stream:
                stream.seek(0)
                stream.write(struct.pack(">H", 65535))
            audit = audit_export_package(directory, manifest)
            seam = audit["tile_continuity"]["seams"][0]
            self.assertGreater(seam["maximum_elevation_step_studs"], 0.0)

    def test_tile_continuity_report_checks_neighbors(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._export(directory)
            audit = audit_export_package(directory, manifest)
            continuity = audit["tile_continuity"]
            self.assertEqual(continuity["tile_pair_count"], 1)
            seam = continuity["seams"][0]
            self.assertEqual(seam["samples_compared"], 2)
            self.assertIn("maximum_elevation_step_studs", seam)
            self.assertIn("material_mismatch_samples", seam)
            self.assertIn("biome_mismatch_samples", seam)
            self.assertIn("cave_portals", seam)
            self.assertIn("hydrology", continuity)


    def test_streaming_audit_warns_for_thin_overhangs_and_cave_roofs(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._export(directory)
            tile = manifest["tiles"][0]
            geology_path = os.path.join(directory, tile["geology_json"])
            metadata_path = os.path.join(directory, tile["metadata"])
            with open(geology_path, "r", encoding="utf-8") as stream:
                geology = json.load(stream)
            with open(metadata_path, "r", encoding="utf-8") as stream:
                metadata = json.load(stream)
            min_x = tile["origin_x_studs"] - tile["width_studs"] * 0.5
            min_z = tile["origin_z_studs"] - tile["depth_studs"] * 0.5
            x, z = min_x + 2.0, min_z + 2.0
            geology["overhangs"] = [{"thickness": 20.0}]
            point = [x, float(metadata["heightmap_maximum_y_studs"]) + 80.0, z]
            geology["cave_segments"] = [{
                "start": point, "end": point, "radius": 4.0, "network": 1,
            }]
            with open(geology_path, "w", encoding="utf-8") as stream:
                json.dump(geology, stream)
            result = audit_streaming_thin_features(directory, [tile])
            self.assertEqual(result["status"], "WARNING")
            self.assertEqual(result["minimum_recommended_thickness_studs"], 64.0)
            self.assertEqual(result["thin_overhang_count"], 1)
            self.assertGreater(result["thin_cave_roof_sample_count"], 0)
            audit = audit_export_package(directory, manifest)
            self.assertTrue(audit["valid"], audit["errors"])
            self.assertEqual(audit["streaming_integrity"]["thin_overhang_count"], 1)
            self.assertTrue(any("streaming" in warning.lower() for warning in audit["warnings"]))

    def test_export_checkpoint_resumes_completed_tiles_without_regenerating_them(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = TerrainConfig(
                width=16, depth=8, world_span=32, resolution=17,
                height=128, seed=42,
            )
            checkpoint_path = os.path.join(directory, "ExportCheckpoint.json")
            common = {
                "tile_size_studs": 8,
                "include_orientation_test": False,
                "environment_enabled": False,
                "cave_count": 0,
                "overhang_density": 0.0,
                "include_caves": False,
                "checkpoint_path": checkpoint_path,
                "checkpoint_signature": "stable-input-signature",
            }
            steps = export_roblox_tiles_steps(cfg, directory, **common)
            first_update = next(steps)
            self.assertEqual(first_update["stage"], "export_tile")
            with open(checkpoint_path, "r", encoding="utf-8") as stream:
                checkpoint = json.load(stream)
            self.assertEqual(len(checkpoint["tiles"]), 1)
            steps.close()

            completed_names = set(checkpoint["completed_tile_names"])
            remaining = [
                name for name in checkpoint["expected_tile_names"]
                if name not in completed_names
            ]
            resumed = export_roblox_tiles_steps(
                cfg, directory,
                resume_tiles=checkpoint["tiles"],
                tile_names_to_export=remaining,
                **common,
            )
            while True:
                try:
                    next(resumed)
                except StopIteration as completed:
                    manifest = completed.value
                    break
            self.assertEqual(manifest["tile_count"], manifest["expected_tile_count"])
            self.assertTrue(os.path.isfile(os.path.join(directory, "StudioHandoff.json")))
            self.assertTrue(os.path.isfile(checkpoint_path))

    def test_export_writes_report_handoff_and_validates_all_tiles(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._export(directory)
            audit = audit_export_package(directory, manifest)
            self.assertTrue(audit["valid"], audit["errors"])
            self.assertIn(audit["status"], ("PASS", "PARTIAL"))
            self.assertEqual(audit["expected_tile_count"], 2)
            self.assertEqual(audit["exported_tile_count"], 2)
            for filename in ("ExportReport.json", "ExportReport.txt", "StudioHandoff.json"):
                self.assertTrue(os.path.isfile(os.path.join(directory, filename)))
            with open(os.path.join(directory, "StudioHandoff.json"), encoding="utf-8") as stream:
                handoff = json.load(stream)
            self.assertEqual(len(handoff["tiles"]), 2)
            self.assertFalse(handoff["partial_export"])
            self.assertEqual(handoff["format_version"], 2)
            self.assertEqual(handoff["studio_import"]["mode"], "MULTISELECT_FLAT_FILES")
            self.assertEqual(len(handoff["studio_import_files"]), 12)
            for tile in handoff["tiles"]:
                self.assertIn("Height.raw16", tile["file_aliases"])
                for alias in tile["file_aliases"].values():
                    self.assertTrue(os.path.isfile(os.path.join(directory, alias)))
            self.assertEqual(len(set(handoff["studio_import_files"])), len(handoff["studio_import_files"]))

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


class StudioImportContractTests(unittest.TestCase):
    def test_plugin_enforces_manifest_preflight_safe_replacement_and_bounded_writes(self):
        plugin_path = Path(__file__).resolve().parents[1] / "roblox-studio-plugin" / "RBLXTerrainStudio.plugin.lua"
        source = plugin_path.read_text(encoding="utf-8")
        self.assertIn('worldHandoffButton.Activated:Connect', source)
        self.assertIn('handoff.format_version ~= 2', source)
        self.assertIn('handoff.validation_valid ~= true', source)
        self.assertIn('Terrain:ReadVoxels(region, 4)', source)
        self.assertIn('Terrain:WriteVoxelChannels(region, 4, channels)', source)
        self.assertIn('MAX_TERRAIN_VOXELS_PER_CALL = 4194304', source)
        self.assertIn('voxelCount > MAX_TERRAIN_VOXELS_PER_CALL', source)
        self.assertIn('Terrain write region is not aligned to the 4-stud voxel grid', source)
        self.assertIn('RBLX_Terrain_ImportRegistry', source)
        self.assertIn('RBLXTerrainAllowUnregisteredTerrainWrite', source)
        self.assertIn('ChangeHistoryService:TryBeginRecording', source)
        self.assertIn('One Studio Undo removes the import', source)



if __name__ == "__main__":
    unittest.main()
