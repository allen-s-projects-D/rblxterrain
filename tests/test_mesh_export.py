# SPDX-License-Identifier: MIT
import math
import unittest

from rblxterrain.mesh_export import (
    MESH_HEADER,
    MESH_MAGIC,
    decode_mesh_binary,
    encode_mesh_binary,
    grid_lod_indices,
    MAX_MESH_PACKAGE_BYTES,
    MAX_MESH_PACKAGE_TEXTURE_BYTES,
    validate_mesh_package_budgets,
)


class MeshExportTests(unittest.TestCase):
    def setUp(self):
        self.vertices = [(0, 0, 0), (1, 0, 0), (0, 0, 1), (1, 0, 1)]
        self.colors = [(10, 20, 30), (40, 50, 60), (70, 80, 90), (100, 110, 120)]
        # Positive Roblox Y winding on a flat X/Z plane.
        self.triangles = [(0, 3, 1), (0, 2, 3)]

    def test_binary_round_trip_preserves_vertices_colors_and_indices(self):
        payload = encode_mesh_binary(self.vertices, self.triangles, self.colors)
        result = decode_mesh_binary(payload)
        self.assertEqual(payload[:8], MESH_MAGIC)
        self.assertEqual(result["vertices"], [tuple(map(float, v)) for v in self.vertices])
        self.assertEqual(result["colors"], self.colors)
        self.assertEqual(result["triangles"], self.triangles)
        self.assertEqual(len(payload), MESH_HEADER.size + 4 * 15 + 2 * 12)

    def test_uv_binary_round_trip_preserves_normalized_coordinates(self):
        uvs = [(0, 1), (1, 1), (0, 0), (1, 0)]
        payload = encode_mesh_binary(self.vertices, self.triangles, self.colors, uvs=uvs)
        result = decode_mesh_binary(payload)
        self.assertEqual(result["version"], 2)
        self.assertEqual(result["uvs"], [tuple(map(float, uv)) for uv in uvs])
        self.assertEqual(len(payload), MESH_HEADER.size + 4 * 23 + 2 * 12)

    def test_uv_binary_rejects_out_of_range_coordinates(self):
        with self.assertRaisesRegex(ValueError, "normalized 0..1"):
            encode_mesh_binary(self.vertices, self.triangles, self.colors, uvs=[(0, 0), (1, 0), (1.1, 0), (0, 1)])

    def test_binary_rejects_non_finite_vertices(self):
        with self.assertRaisesRegex(ValueError, "non-finite"):
            encode_mesh_binary([(0, 0, 0), (1, 0, 0), (math.nan, 0, 1)],
                               [(0, 1, 2)], [(0, 0, 0)] * 3)

    def test_binary_rejects_invalid_colors_and_triangle_indices(self):
        with self.assertRaisesRegex(ValueError, "integer bytes"):
            encode_mesh_binary(self.vertices, self.triangles, [(256, 0, 0)] * 4)
        with self.assertRaisesRegex(ValueError, "outside"):
            encode_mesh_binary(self.vertices, [(0, 1, 4)], self.colors)
        with self.assertRaisesRegex(ValueError, "repeat"):
            encode_mesh_binary(self.vertices, [(0, 1, 1)], self.colors)

    def test_binary_rejects_corrupt_lengths_and_headers(self):
        payload = encode_mesh_binary(self.vertices, self.triangles, self.colors)
        with self.assertRaisesRegex(ValueError, "magic"):
            decode_mesh_binary(b"BADMAGIC" + payload[8:])
        with self.assertRaisesRegex(ValueError, "byte length"):
            decode_mesh_binary(payload[:-1])

    def test_package_payload_budgets_accept_boundary_and_reject_overflow(self):
        result = validate_mesh_package_budgets(
            MAX_MESH_PACKAGE_BYTES - 1024, 512, 512
        )
        self.assertEqual(result["total_bytes"], MAX_MESH_PACKAGE_BYTES)
        with self.assertRaisesRegex(ValueError, "package payload"):
            validate_mesh_package_budgets(
                MAX_MESH_PACKAGE_BYTES - 100, 50, 100
            )
        with self.assertRaisesRegex(ValueError, "RGBA textures"):
            validate_mesh_package_budgets(
                0, MAX_MESH_PACKAGE_TEXTURE_BYTES + 1, 0
            )
        with self.assertRaisesRegex(ValueError, "cannot be negative"):
            validate_mesh_package_budgets(-1, 0, 0)

    def test_texture_rgba_is_bounded_and_top_down(self):
        from rblxterrain.mesh_export import encode_texture_rgba
        colors = [(x * 10, z * 20, 30) for z in range(3) for x in range(4)]
        payload, width, height = encode_texture_rgba(colors, 4, 3, max_dimension=3)
        self.assertEqual((width, height), (3, 3))
        self.assertEqual(len(payload), width * height * 4)
        self.assertEqual(tuple(payload[:4]), (0, 0, 30, 255))
        self.assertEqual(tuple(payload[-4:]), (30, 40, 30, 255))

    def test_lod_preserves_both_grid_edges_for_non_divisible_strides(self):
        lod = grid_lod_indices(8, 7, 4)
        self.assertEqual(lod["x_samples"], [0, 4, 7])
        self.assertEqual(lod["z_samples"], [0, 4, 6])
        self.assertEqual(lod["source_indices"], [0, 4, 7, 32, 36, 39, 48, 52, 55])
        self.assertEqual(len(lod["triangles"]), 8)

    def test_lod_reduces_triangle_count_and_faces_upward(self):
        high = grid_lod_indices(17, 17, 1)
        medium = grid_lod_indices(17, 17, 2)
        low = grid_lod_indices(17, 17, 4)
        self.assertEqual(len(high["triangles"]), 512)
        self.assertEqual(len(medium["triangles"]), 128)
        self.assertEqual(len(low["triangles"]), 32)
        # Flat X/Z surface: first triangle (a, c, b) has positive Roblox Y.
        flat = grid_lod_indices(2, 2, 1)
        a, c, b = flat["triangles"][0]
        points = [(0, 0, 0), (1, 0, 0), (0, 0, 1), (1, 0, 1)]
        pa, pc, pb = points[a], points[c], points[b]
        u = (pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2])
        v = (pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2])
        normal_y = u[2] * v[0] - u[0] * v[2]
        self.assertGreater(normal_y, 0)


if __name__ == "__main__":
    unittest.main()
