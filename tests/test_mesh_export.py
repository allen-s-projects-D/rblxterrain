# SPDX-License-Identifier: MIT
import math
import struct
import unittest

from rblxterrain.mesh_export import (
    MESH_HEADER,
    MESH_MAGIC,
    MESH_HEADER,
    decode_mesh_binary,
    encode_mesh_binary,
    grid_lod_indices,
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
        self.assertEqual(result["version"], 2)
        self.assertEqual(result["uvs"], [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)])
        self.assertEqual(len(payload), MESH_HEADER.size + 4 * 23 + 2 * 12)

    def test_legacy_version_one_binary_remains_readable(self):
        header = MESH_HEADER.pack(MESH_MAGIC, 1, len(self.vertices), len(self.triangles))
        payload = bytearray(header)
        for position, color in zip(self.vertices, self.colors):
            payload.extend(struct.pack("<fffBBB", *(position + color)))
        for triangle in self.triangles:
            payload.extend(struct.pack("<III", *triangle))
        result = decode_mesh_binary(payload)
        self.assertEqual(result["version"], 1)
        self.assertEqual(result["vertices"], [tuple(map(float, point)) for point in self.vertices])
        self.assertEqual(result["colors"], self.colors)
        self.assertEqual(result["triangles"], self.triangles)
        self.assertIsNone(result["uvs"])

    def test_binary_round_trip_preserves_authored_uvs(self):
        uvs = [(0.0, 0.0), (8.0, 0.0), (0.0, 8.0), (8.0, 8.0)]
        result = decode_mesh_binary(encode_mesh_binary(self.vertices, self.triangles, self.colors, uvs))
        self.assertEqual(result["uvs"], uvs)

    def test_binary_rejects_non_finite_uv_coordinates(self):
        with self.assertRaisesRegex(ValueError, "non-finite"):
            encode_mesh_binary(self.vertices, self.triangles, self.colors,
                               [(0, 0), (1, 0), (math.nan, 1), (1, 1)])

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
