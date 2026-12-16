# SPDX-License-Identifier: MIT
import unittest
from collections import Counter

from rblxterrain.mesh_volume import build_collision_volume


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
                "origin": [-12.0, -2.0, 0.0],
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
            max_triangles=64, max_vertices=256,
        )
        self.assertGreater(len(pieces), 1)
        self.assertTrue(all(len(piece["triangles"]) <= 64 for piece in pieces))
        self.assertTrue(all(len(piece["vertices"]) <= 256 for piece in pieces))
        for piece in pieces:
            self.assertTrue(
                all(count == 2 for count in self._edge_counts([piece]).values()),
                "Each collision MeshPart must be a closed two-manifold surface",
            )


if __name__ == "__main__":
    unittest.main()
