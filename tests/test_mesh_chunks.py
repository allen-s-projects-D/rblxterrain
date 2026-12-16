# SPDX-License-Identifier: MIT
import unittest
from rblxterrain.mesh_chunks import plan_grid_chunks, preflight_mesh_metrics, MAX_MESH_TRIANGLES, MAX_MESH_SIDE_STUDS, MAX_MESH_CHUNKS

class MeshChunkTests(unittest.TestCase):
    def test_large_36k_heightfield_is_partitioned_under_studio_mesh_limits(self):
        chunks = plan_grid_chunks(1025, 1025, 36864, 36864)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(chunk["triangles"], MAX_MESH_TRIANGLES)
            self.assertLessEqual(chunk["width_studs"], MAX_MESH_SIDE_STUDS)
            self.assertLessEqual(chunk["depth_studs"], MAX_MESH_SIDE_STUDS)

    def test_adjacent_chunk_bounds_share_exact_vertex_indices(self):
        chunks = plan_grid_chunks(129, 65, 4096, 2048)
        by_row = {}
        for chunk in chunks:
            key = (chunk["z_vertex_start"], chunk["z_vertex_end"])
            by_row.setdefault(key, []).append(chunk)
        for row in by_row.values():
            row.sort(key=lambda c: c["x_vertex_start"])
            for left, right in zip(row, row[1:]):
                self.assertEqual(left["x_vertex_end"], right["x_vertex_start"])
                self.assertEqual(left["z_vertex_start"], right["z_vertex_start"])
                self.assertEqual(left["z_vertex_end"], right["z_vertex_end"])

    def test_preflight_detects_triangle_size_transform_and_material_violations(self):
        report = preflight_mesh_metrics(
            "oversized", (4096, 4096, 512), 40000, 2, (2, 1, 1)
        )
        self.assertFalse(report["valid"])
        self.assertEqual(len(report["errors"]), 4)

    def test_preflight_detects_unapplied_rotation(self):
        report = preflight_mesh_metrics(
            "rotated", (1024, 1024, 300), 12000, 1, (1, 1, 1), (0.0, 0.2, 0.0)
        )
        self.assertFalse(report["valid"])
        self.assertIn("Object rotation is unapplied", report["errors"])

    def test_preflight_accepts_roblox_safe_mesh(self):
        report = preflight_mesh_metrics(
            "safe", (1024, 1024, 300), 12000, 1, (1, 1, 1)
        )
        self.assertTrue(report["valid"])
        self.assertFalse(report["errors"])

    def test_planner_rejects_more_than_supported_chunk_count(self):
        with self.assertRaisesRegex(ValueError, "supported package limit"):
            plan_grid_chunks(
                130, 130, 8192.0, 8192.0,
                max_side_studs=256.0,
                max_chunks=4,
            )

if __name__ == "__main__":
    unittest.main()
