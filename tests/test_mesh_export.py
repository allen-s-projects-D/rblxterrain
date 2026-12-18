# SPDX-License-Identifier: MIT
import math
import unittest

from rblxterrain.pbr import bake_pbr_texture_maps
from rblxterrain.materials import validate_palette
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

    def test_authored_image_pixels_resample_to_top_down_rgba(self):
        from rblxterrain.mesh_export import encode_image_pixels_rgba
        # Blender pixel order is bottom-left, bottom-right, top-left, top-right.
        pixels = [
            1.0, 0.0, 0.0, 1.0,  0.0, 1.0, 0.0, 1.0,
            0.0, 0.0, 1.0, 1.0,  1.0, 1.0, 1.0, 1.0,
        ]
        payload, width, height = encode_image_pixels_rgba(
            pixels, 2, 2, color_space="DATA"
        )
        self.assertEqual((width, height), (2, 2))
        self.assertEqual(tuple(payload[:4]), (0, 0, 255, 255))
        self.assertEqual(tuple(payload[4:8]), (255, 255, 255, 255))
        self.assertEqual(tuple(payload[8:12]), (255, 0, 0, 255))
        self.assertEqual(tuple(payload[12:16]), (0, 255, 0, 255))

    def test_authored_albedo_converts_linear_rgb_and_respects_common_atlas_size(self):
        from rblxterrain.mesh_export import encode_image_pixels_rgba
        pixels = [0.5, 0.5, 0.5, 1.0] * 4
        payload, width, height = encode_image_pixels_rgba(
            pixels, 2, 2, output_size=(4, 3), color_space="LINEAR"
        )
        self.assertEqual((width, height), (4, 3))
        self.assertEqual(len(payload), 4 * 3 * 4)
        self.assertEqual(tuple(payload[:4]), (188, 188, 188, 255))

    def test_pbr_data_image_uses_red_channel_without_color_transform(self):
        from rblxterrain.mesh_export import encode_image_pixels_rgba
        pixels = [
            0.25, 0.9, 0.1, 1.0, 0.75, 0.1, 0.8, 1.0,
        ]
        payload, width, height = encode_image_pixels_rgba(
            pixels, 2, 1, channel_mode="GRAY", color_space="DATA"
        )
        self.assertEqual((width, height), (2, 1))
        self.assertEqual(tuple(payload[:4]), (64, 64, 64, 255))
        self.assertEqual(tuple(payload[4:8]), (191, 191, 191, 255))

    def test_albedo_layers_blend_in_linear_light_with_optional_mask(self):
        from rblxterrain.mesh_export import blend_albedo_rgba8_layers
        base = bytes((255, 255, 255, 255))
        overlay = bytes((0, 0, 0, 255))
        half_mask = bytes((128, 128, 128, 255))
        blended = blend_albedo_rgba8_layers(
            base, overlay, 1, 1, mask_rgba=half_mask
        )
        # Equal linear-light white/black produces sRGB ~= 188, not 128.
        self.assertEqual(tuple(blended), (187, 187, 187, 255))
        unchanged = blend_albedo_rgba8_layers(
            base, overlay, 1, 1, mask_rgba=bytes((0, 0, 0, 255))
        )
        self.assertEqual(unchanged, base)
        opaque_overlay = blend_albedo_rgba8_layers(
            base, overlay, 1, 1, opacity=1.0
        )
        self.assertEqual(opaque_overlay, overlay)

    def test_albedo_layer_compositing_respects_overlay_alpha_and_opacity(self):
        from rblxterrain.mesh_export import blend_albedo_rgba8_layers
        base = bytes((255, 0, 0, 255))
        overlay = bytes((0, 0, 255, 128))
        full_mask = bytes((255, 255, 255, 255))
        half_opacity = blend_albedo_rgba8_layers(
            base, overlay, 1, 1, mask_rgba=full_mask, opacity=0.5
        )
        self.assertEqual(half_opacity[3], 255)
        self.assertGreater(half_opacity[0], 0)
        self.assertGreater(half_opacity[2], 0)

    def test_albedo_layer_compositing_rejects_mismatched_or_invalid_inputs(self):
        from rblxterrain.mesh_export import blend_albedo_rgba8_layers
        with self.assertRaisesRegex(ValueError, "matching RGBA8 dimensions"):
            blend_albedo_rgba8_layers(bytes(4), bytes(8), 1, 1)
        with self.assertRaisesRegex(ValueError, "mask must match"):
            blend_albedo_rgba8_layers(
                bytes(4), bytes(4), 1, 1, mask_rgba=bytes(8)
            )
        with self.assertRaisesRegex(ValueError, "opacity"):
            blend_albedo_rgba8_layers(
                bytes(4), bytes(4), 1, 1, opacity=float("nan")
            )

    def test_pbr_layers_blend_masks_and_renormalize_tangent_normals(self):
        from rblxterrain.mesh_export import blend_pbr_rgba8_layers
        base_gray = bytes((64, 64, 64, 255))
        overlay_gray = bytes((192, 192, 192, 255))
        full_mask = bytes((255, 255, 255, 255))
        gray = blend_pbr_rgba8_layers(
            base_gray, overlay_gray, 1, 1, mode="GRAY",
            mask_rgba=full_mask, opacity=0.5,
        )
        self.assertEqual(gray, bytes((128, 128, 128, 255)))

        base_normal = bytes((127, 127, 255, 255))
        overlay_normal = bytes((255, 127, 127, 255))
        normal = blend_pbr_rgba8_layers(
            base_normal, overlay_normal, 1, 1, mode="NORMAL",
            mask_rgba=full_mask, opacity=0.5,
        )
        vector = tuple(component / 127.5 - 1.0 for component in normal[:3])
        self.assertAlmostEqual(sum(component * component for component in vector), 1.0, places=2)
        # Multiple overlays can be composed serially without losing the
        # unit-length tangent-space invariant.
        second_normal = bytes((127, 255, 127, 255))
        multilayer = blend_pbr_rgba8_layers(
            normal, second_normal, 1, 1, mode="NORMAL",
            mask_rgba=full_mask, opacity=0.35,
        )
        multilayer_vector = tuple(component / 127.5 - 1.0 for component in multilayer[:3])
        multilayer_length = sum(component * component for component in multilayer_vector)
        self.assertAlmostEqual(multilayer_length, 1.0, places=2)
        with self.assertRaisesRegex(ValueError, "mode"):
            blend_pbr_rgba8_layers(base_gray, overlay_gray, 1, 1, mode="BAD")

    def test_udim_uv_integer_boundaries_follow_face_interior_tile(self):
        from rblxterrain.mesh_export import map_udim_uv_to_atlas
        right_tile = {"columns": 2, "rows": 1, "tiles": [1002]}
        right_face = ((1.0, 0.1), (1.2, 0.1), (1.2, 0.3), (1.0, 0.3))
        mapped = map_udim_uv_to_atlas(
            (1.0, 0.1), right_tile,
            face_center=(1.1, 0.2), face_uvs=right_face,
        )
        self.assertEqual(mapped, (0.5, 0.1))

        left_tile = {"columns": 1, "rows": 1, "tiles": [1001]}
        left_face = ((0.8, 0.1), (1.0, 0.1), (1.0, 0.3), (0.8, 0.3))
        mapped = map_udim_uv_to_atlas(
            (1.0, 0.1), left_tile,
            face_center=(0.9, 0.2), face_uvs=left_face,
        )
        self.assertEqual(mapped, (1.0, 0.1))

    def test_udim_uv_rejects_missing_tile_covered_by_face(self):
        from rblxterrain.mesh_export import map_udim_uv_to_atlas
        layout = {"columns": 3, "rows": 1, "tiles": [1001, 1003]}
        face = ((0.2, 0.1), (2.2, 0.1), (2.2, 0.3), (0.2, 0.3))
        with self.assertRaisesRegex(ValueError, "spans missing tile 1002"):
            map_udim_uv_to_atlas(
                (0.2, 0.1), layout,
                face_center=(1.2, 0.2), face_uvs=face,
            )

    def test_udim_atlas_packs_tiles_in_udim_row_order(self):
        from rblxterrain.mesh_export import pack_udim_tiles_rgba8
        red = bytes((255, 0, 0, 255))
        green = bytes((0, 255, 0, 255))
        blue = bytes((0, 0, 255, 255))
        payload, width, height = pack_udim_tiles_rgba8(
            {1001: red, 1002: green, 1011: blue},
            columns=2, rows=2, cell_size=1,
        )
        self.assertEqual((width, height), (2, 2))
        # Top row is UDIM 1011 then the unused 1012 cell; bottom is 1001,1002.
        self.assertEqual(payload, bytes((0, 0, 255, 255, 0, 0, 0, 0,
                                         255, 0, 0, 255, 0, 255, 0, 255)))

    def test_rgba8_resampling_keeps_dimensions_and_endpoints(self):
        from rblxterrain.mesh_export import resize_rgba8_image
        source = bytes((0, 0, 0, 255, 255, 255, 255, 255))
        resized = resize_rgba8_image(source, 2, 1, (3, 1))
        self.assertEqual(resized, bytes((0, 0, 0, 255, 128, 128, 128, 255,
                                         255, 255, 255, 255)))

    def test_authored_image_rejects_invalid_pixel_buffers(self):
        from rblxterrain.mesh_export import encode_image_pixels_rgba
        with self.assertRaisesRegex(ValueError, "buffer length"):
            encode_image_pixels_rgba([0.0] * 12, 2, 2)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            encode_image_pixels_rgba([float("nan"), 0.0, 0.0, 1.0], 1, 1)

    def test_palette_preserves_validated_pbr_overrides(self):
        palette = validate_palette({
            "materials": [{
                "name": "CustomStone",
                "rgb": [12, 34, 56],
                "pbr": {"roughness": 0.37, "metalness": 0.12, "normal_strength": 0.8},
            }]
        })
        self.assertEqual(palette["materials"][0]["pbr"], {
            "roughness": 0.37, "metalness": 0.12, "normal_strength": 0.8,
        })

    def test_palette_rejects_invalid_or_unknown_pbr_values(self):
        for pbr in ({"roughness": 1.1}, {"metalness": -0.1},
                    {"normal_strength": float("nan")}, {"specular": 0.5}):
            with self.subTest(pbr=pbr):
                with self.assertRaises(ValueError):
                    validate_palette({
                        "materials": [{"name": "CustomStone", "rgb": [12, 34, 56], "pbr": pbr}]
                    })

    def test_pbr_baker_emits_aligned_deterministic_maps_with_palette_overrides(self):
        names = ["Grass", "Rock", "Rock", "Grass"]
        positions = [
            (0.0, 10.0, 0.0), (4.0, 10.0, 0.0),
            (0.0, 10.0, 4.0), (4.0, 10.0, 4.0),
        ]
        overrides = {"Rock": {"roughness": 0.42, "metalness": 0.2, "normal_strength": 0.9}}
        first = bake_pbr_texture_maps(names, 2, 2, positions, overrides)
        self.assertEqual(first, bake_pbr_texture_maps(names, 2, 2, positions, overrides))
        self.assertEqual(set(first), {"normal", "roughness", "metalness"})
        for payload, width, height in first.values():
            self.assertEqual((width, height), (2, 2))
            self.assertEqual(len(payload), 16)
        roughness, _, _ = first["roughness"]
        metalness, _, _ = first["metalness"]
        self.assertEqual(roughness[4:8], bytes((107, 107, 107, 255)))
        self.assertEqual(metalness[4:8], bytes((51, 51, 51, 255)))
        normal, _, _ = first["normal"]
        self.assertTrue(any(normal[i:i + 3] != bytes((127, 127, 255))
                            for i in range(0, len(normal), 4)))
        flat_normal, _, _ = bake_pbr_texture_maps(
            ["Air"] * 4, 2, 2, positions
        )["normal"]
        self.assertEqual(flat_normal[:4], bytes((127, 127, 255, 255)))

    def test_pbr_baker_rejects_invalid_world_coordinates_and_dimensions(self):
        with self.assertRaisesRegex(ValueError, "matching material"):
            bake_pbr_texture_maps(["Grass"], 2, 2, [(0, 0, 0)] * 4)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            bake_pbr_texture_maps(
                ["Grass"] * 4, 2, 2,
                [(0, 0, 0), (1, 0, 0), (0, 0, 1), (float("inf"), 0, 1)],
            )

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
