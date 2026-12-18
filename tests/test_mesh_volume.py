# SPDX-License-Identifier: MIT
import unittest
from collections import Counter

from rblxterrain.mesh_volume import build_collision_volume, rasterize_displaced_heightfield


class MeshVolumeTests(unittest.TestCase):
    def _edge_counts(self, pieces):
        edges = Counter()
        for piece in pieces:
            vertices = piece["vertices"]
            for triangle in piece["triangles"]:
                for a, b in ((triangle[0], triangle[1]), (triangle[1], triangle[2]), (triangle[2], triangle[0])):
                    pa, pb = vertices[a], vertices[b]
                    key = tuple(sorted((tuple(round(v, 5) for v in pa), tuple(round(v, 5) for v in pb))))
                    edges[key] += 1
        return edges

    def test_horizontally_displaced_surface_rasterizes_to_a_heightfield(self):
        vertices = []
        for z in range(3):
            for x in range(3):
                shift = 0.5 if z == 1 and x == 1 else 0.0
                vertices.append((x * 5.0 + shift, 10.0 + x * 2.0 + z * 3.0, z * 5.0))
        grid, width, depth, center_x, center_z = rasterize_displaced_heightfield(vertices, 3, 3)
        self.assertAlmostEqual(width, 10.0)
        self.assertAlmostEqual(depth, 10.0)
        self.assertEqual(len(grid), 3)
        self.assertTrue(all(len(row) == 3 for row in grid))
        self.assertTrue(all(value is not None for row in grid for value in row))

    def test_folded_horizontal_surface_is_rejected(self):
        z_rows = (0.0, 5.0, 0.0)
        vertices = [
            (x * 5.0, z * 10.0, z_rows[z])
            for z in range(3) for x in range(3)
        ]
        with self.assertRaises(ValueError):
            rasterize_displaced_heightfield(vertices, 3, 3)

    def test_flat_heightfield_produces_closed_volumetric_shell(self):
        pieces = build_collision_volume(
            [[10.0, 10.0, 10.0], [10.0, 10.0, 10.0], [10.0, 10.0, 10.0]],
            16.0, 16.0, (0.0, 0.0, 0.0),
            bottom_depth_studs=16.0, voxel_size_studs=8.0,
        )
        self.assertTrue(pieces)
        self.assertTrue(all(piece["triangles"] for piece in pieces))
        self.assertTrue(all(count == 2 for count in self._edge_counts(pieces).values()))

    def test_cave_capsule_is_carved_into_the_solid_volume(self):
        pieces = build_collision_volume(
            [[32.0] * 5 for _ in range(5)],
            32.0, 32.0, (0.0, 0.0, 0.0),
            bottom_depth_studs=48.0, voxel_size_studs=4.0,
            cave_segments=[{
                "start": [-8.0, 20.0, 0.0],
                "end": [8.0, 20.0, 0.0],
                "radius": 4.5,
            }],
            cave_chambers=[{"center": [0.0, 20.0, 0.0], "radius": 5.0}],
        )
        self.assertTrue(pieces)
        self.assertTrue(all(count == 2 for count in self._edge_counts(pieces).values()))
        self.assertGreater(sum(len(piece["triangles"]) for piece in pieces), 100)

    def test_generated_overhang_is_part_of_collision_volume(self):
        height_grid = [[0.0, 5.0, 10.0, 15.0, 20.0] for _ in range(5)]
        pieces = build_collision_volume(
            height_grid,
            32.0, 32.0, (0.0, 0.0, 0.0),
            bottom_depth_studs=16.0, voxel_size_studs=4.0,
            overhangs=[{
                "origin": [-12.0, 4.0, 0.0],
                "direction": [-1.0, 0.0],
                "length": 16.0,
                "half_width": 4.0,
                "thickness": 8.0,
            }],
        )
        def surface_at(x, z):
            fx = max(0.0, min(4.0, (x + 16.0) / 8.0))
            x0 = int(fx)
            x1 = min(4, x0 + 1)
            amount = fx - x0
            return height_grid[0][x0] * (1.0 - amount) + height_grid[0][x1] * amount
        vertices = [vertex for piece in pieces for vertex in piece["vertices"]]
        self.assertTrue(any(y > surface_at(x, z) + 0.5 for x, y, z in vertices))
        self.assertTrue(all(count == 2 for count in self._edge_counts(pieces).values()))

    def test_collision_output_is_split_under_mesh_triangle_cap(self):
        pieces = build_collision_volume(
            [[20.0] * 9 for _ in range(9)],
            64.0, 64.0, (0.0, 0.0, 0.0),
            bottom_depth_studs=32.0, voxel_size_studs=4.0,
            max_triangles=64, max_vertices=256, max_pieces=512,
        )
        self.assertGreater(len(pieces), 1)
        self.assertTrue(all(len(piece["triangles"]) <= 64 for piece in pieces))
        self.assertTrue(all(len(piece["vertices"]) <= 256 for piece in pieces))
        for piece in pieces:
            self.assertTrue(
                all(count == 2 for count in self._edge_counts([piece]).values()),
                "Each collision MeshPart must be a closed two-manifold surface",
            )



    def test_authored_closed_mesh_is_accepted_and_open_mesh_is_rejected(self):
        from rblxterrain.mesh_volume import validate_closed_triangle_mesh
        vertices = [
            (-1.0, -1.0, -1.0), (1.0, -1.0, -1.0),
            (1.0, 1.0, -1.0), (-1.0, 1.0, -1.0),
            (-1.0, -1.0, 1.0), (1.0, -1.0, 1.0),
            (1.0, 1.0, 1.0), (-1.0, 1.0, 1.0),
        ]
        triangles = [
            (0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7),
            (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
            (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7),
        ]
        result = validate_closed_triangle_mesh(vertices, triangles)
        self.assertTrue(result["watertight"])
        self.assertTrue(result["consistently_oriented"])
        self.assertEqual(result["triangle_count"], 12)
        with self.assertRaisesRegex(ValueError, "watertight"):
            validate_closed_triangle_mesh(vertices, triangles[:-2])

    def test_authored_collision_mesh_rejects_degenerate_and_non_finite_faces(self):
        from rblxterrain.mesh_volume import validate_closed_triangle_mesh
        with self.assertRaisesRegex(ValueError, "degenerate"):
            validate_closed_triangle_mesh(
                [(0, 0, 0), (1, 0, 0), (2, 0, 0), (0, 1, 0)],
                [(0, 1, 2)],
            )
        with self.assertRaisesRegex(ValueError, "non-finite"):
            validate_closed_triangle_mesh(
                [(0, 0, 0), (1, 0, 0), (0, float("nan"), 0), (0, 0, 1)],
                [(0, 1, 2)],
            )


if __name__ == "__main__":
    unittest.main()
