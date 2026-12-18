# SPDX-License-Identifier: MIT
"""Binary Roblox MeshPart chunk package encoding and regular-grid LOD helpers."""
import math
import os
import struct

MESH_MAGIC = b"RBLXMESH"
MESH_FORMAT_VERSION = 2
MESH_HEADER = struct.Struct("<8sIII")
MESH_VERTEX_V1 = struct.Struct("<fffBBB")
MESH_VERTEX_V2 = struct.Struct("<fffBBBff")
TEXTURE_MAX_DIMENSION = 256
MAX_MESH_PACKAGE_BYTES = 128 * 1024 * 1024
MAX_MESH_PACKAGE_TEXTURE_BYTES = 64 * 1024 * 1024
MESH_TRIANGLE = struct.Struct("<III")
MAX_MESH_BINARY_TRIANGLES = 19998


def validate_mesh_package_budgets(mesh_payload_bytes, texture_payload_bytes, manifest_bytes=0):
    """Enforce the payload budgets shared with the Studio companion."""
    values = tuple(int(value) for value in (
        mesh_payload_bytes, texture_payload_bytes, manifest_bytes
    ))
    if any(value < 0 for value in values):
        raise ValueError("Mesh package byte counts cannot be negative")
    mesh_bytes, texture_bytes, metadata_bytes = values
    if texture_bytes > MAX_MESH_PACKAGE_TEXTURE_BYTES:
        raise ValueError(
            "Mesh package RGBA textures use %d bytes; the maximum is %d. "
            "Reduce texture resolution or split the export into smaller packages."
            % (texture_bytes, MAX_MESH_PACKAGE_TEXTURE_BYTES)
        )
    total = mesh_bytes + texture_bytes + metadata_bytes
    if total > MAX_MESH_PACKAGE_BYTES:
        raise ValueError(
            "Mesh package payload uses %d bytes; the maximum is %d. "
            "Export fewer chunks per package."
            % (total, MAX_MESH_PACKAGE_BYTES)
        )
    return {
        "mesh_bytes": mesh_bytes,
        "texture_bytes": texture_bytes,
        "manifest_bytes": metadata_bytes,
        "total_bytes": total,
    }


def _finite_triplet(value, label):
    if len(value) != 3:
        raise ValueError("%s must contain exactly three values" % label)
    result = tuple(float(component) for component in value)
    if not all(math.isfinite(component) for component in result):
        raise ValueError("%s contains a non-finite component" % label)
    return result


def encode_mesh_binary(vertices, triangles, colors, uvs=None):
    """Encode local XYZ positions, exact RGB vertex colors and zero-based triangles.

    The format is little-endian:
      header: 8-byte magic, uint32 version, uint32 vertex count, uint32 triangle count
      v1 vertices: float32 x/y/z followed by uint8 r/g/b (15 bytes)
      v2 render vertices: float32 x/y/z, uint8 r/g/b and float32 u/v (23 bytes)
      triangles: three uint32 zero-based vertex indices (12 bytes)
    """
    vertex_values = [_finite_triplet(vertex, "Vertex") for vertex in vertices]
    color_values = []
    for color in colors:
        if len(color) != 3:
            raise ValueError("Each vertex color must contain exactly three channels")
        channels = []
        for channel in color:
            if isinstance(channel, bool) or int(channel) != channel or not 0 <= int(channel) <= 255:
                raise ValueError("Vertex color channels must be integer bytes from 0 to 255")
            channels.append(int(channel))
        color_values.append(tuple(channels))
    if not vertex_values:
        raise ValueError("A mesh chunk must contain at least one vertex")
    if len(color_values) != len(vertex_values):
        raise ValueError("Vertex color count must match vertex count")
    uv_values = None
    if uvs is not None:
        if len(uvs) != len(vertex_values):
            raise ValueError("UV count must match vertex count")
        uv_values = []
        for uv in uvs:
            if len(uv) != 2:
                raise ValueError("Each vertex UV must contain exactly two values")
            value = tuple(float(component) for component in uv)
            if not all(math.isfinite(component) for component in value):
                raise ValueError("Vertex UV contains a non-finite component")
            if any(component < 0.0 or component > 1.0 for component in value):
                raise ValueError("Vertex UV coordinates must be within the normalized 0..1 range")
            uv_values.append(value)
    triangle_values = []
    if len(triangles) > MAX_MESH_BINARY_TRIANGLES:
        raise ValueError("Mesh chunk exceeds the %d-triangle export cap" % MAX_MESH_BINARY_TRIANGLES)
    for triangle in triangles:
        if len(triangle) != 3:
            raise ValueError("Every mesh triangle must have exactly three indices")
        if any(isinstance(index, bool) or int(index) != index for index in triangle):
            raise ValueError("Mesh triangle indices must be integers")
        indices = tuple(int(index) for index in triangle)
        if len(set(indices)) != 3:
            raise ValueError("Mesh triangles cannot repeat a vertex index")
        if any(index < 0 or index >= len(vertex_values) for index in indices):
            raise ValueError("Mesh triangle index is outside the vertex array")
        triangle_values.append(indices)
    if not triangle_values:
        raise ValueError("A mesh chunk must contain at least one triangle")

    version = MESH_FORMAT_VERSION if uv_values is not None else 1
    output = bytearray(MESH_HEADER.pack(
        MESH_MAGIC, version, len(vertex_values), len(triangle_values)
    ))
    for index, (position, color) in enumerate(zip(vertex_values, color_values)):
        if uv_values is not None:
            output.extend(MESH_VERTEX_V2.pack(*(position + color + uv_values[index])))
        else:
            output.extend(MESH_VERTEX_V1.pack(*(position + color)))
    for triangle in triangle_values:
        output.extend(MESH_TRIANGLE.pack(*triangle))
    return bytes(output)


def decode_mesh_binary(data):
    """Decode and validate a mesh payload. Primarily used by regression tests."""
    raw = bytes(data)
    if len(raw) < MESH_HEADER.size:
        raise ValueError("Mesh binary is shorter than its header")
    magic, version, vertex_count, triangle_count = MESH_HEADER.unpack_from(raw, 0)
    if magic != MESH_MAGIC:
        raise ValueError("Mesh binary has an invalid magic signature")
    if version not in (1, 2):
        raise ValueError("Mesh binary version is unsupported")
    vertex_record = MESH_VERTEX_V2 if version == 2 else MESH_VERTEX_V1
    if vertex_count < 3 or triangle_count < 1 or triangle_count > MAX_MESH_BINARY_TRIANGLES:
        raise ValueError("Mesh binary has invalid vertex or triangle counts")
    expected_size = MESH_HEADER.size + vertex_count * vertex_record.size + triangle_count * MESH_TRIANGLE.size
    if len(raw) != expected_size:
        raise ValueError("Mesh binary byte length does not match its declared counts")
    vertices, colors, uvs = [], [], []
    offset = MESH_HEADER.size
    for _ in range(vertex_count):
        if version == 2:
            x, y, z, red, green, blue, u, v = vertex_record.unpack_from(raw, offset)
            if not all(math.isfinite(value) for value in (u, v)) or not 0.0 <= u <= 1.0 or not 0.0 <= v <= 1.0:
                raise ValueError("Mesh binary contains invalid UV coordinates")
            uvs.append((u, v))
        else:
            x, y, z, red, green, blue = vertex_record.unpack_from(raw, offset)
        if not all(math.isfinite(value) for value in (x, y, z)):
            raise ValueError("Mesh binary contains a non-finite vertex")
        vertices.append((x, y, z))
        colors.append((red, green, blue))
        offset += vertex_record.size
    triangles = []
    for _ in range(triangle_count):
        triangle = MESH_TRIANGLE.unpack_from(raw, offset)
        if len(set(triangle)) != 3 or any(index >= vertex_count for index in triangle):
            raise ValueError("Mesh binary contains an invalid triangle index")
        triangles.append(triangle)
        offset += MESH_TRIANGLE.size
    return {
        "version": version,
        "vertices": vertices,
        "colors": colors,
        "uvs": uvs if version == 2 else None,
        "triangles": triangles,
    }


def grid_lod_indices(samples_x, samples_z, stride=1):
    """Build endpoint-preserving sample and upward-facing triangle indices for a grid.

    Blender terrain uses X/Y for the surface plane and Z for elevation. After
    mapping Blender (X, Y, Z) to Roblox (X, Z, Y), winding is reversed so faces
    point toward positive Roblox Y.
    """
    nx, nz, step = int(samples_x), int(samples_z), int(stride)
    if nx < 2 or nz < 2:
        raise ValueError("LOD grid needs at least 2x2 samples")
    if step < 1:
        raise ValueError("LOD stride must be at least one")
    x_samples = list(range(0, nx, step))
    z_samples = list(range(0, nz, step))
    if x_samples[-1] != nx - 1:
        x_samples.append(nx - 1)
    if z_samples[-1] != nz - 1:
        z_samples.append(nz - 1)
    source_indices = [z * nx + x for z in z_samples for x in x_samples]
    lod_width = len(x_samples)
    triangles = []
    for z in range(len(z_samples) - 1):
        for x in range(lod_width - 1):
            a = z * lod_width + x
            b = a + 1
            d = a + lod_width
            c = d + 1
            triangles.append((a, c, b))
            triangles.append((a, d, c))
    return {
        "x_samples": x_samples,
        "z_samples": z_samples,
        "source_indices": source_indices,
        "triangles": triangles,
        "samples_x": len(x_samples),
        "samples_z": len(z_samples),
    }


def write_mesh_binary(path, vertices, triangles, colors, uvs=None):
    """Write one validated binary chunk and return compact package statistics."""
    payload = encode_mesh_binary(vertices, triangles, colors, uvs=uvs)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(payload)
    return {
        "bytes": len(payload),
        "vertex_count": len(vertices),
        "triangle_count": len(triangles),
    }



def encode_texture_rgba(colors, samples_x, samples_z, max_dimension=TEXTURE_MAX_DIMENSION):
    """Create a bounded top-down RGBA texture from the chunk's vertex-color field."""
    nx, nz = int(samples_x), int(samples_z)
    if nx < 2 or nz < 2 or len(colors) != nx * nz:
        raise ValueError("Texture baking requires one color per regular-grid vertex")
    limit = int(max_dimension)
    if limit < 2 or limit > 1024:
        raise ValueError("Texture maximum dimension must be from 2 to 1024")
    width = min(nx, limit)
    height = min(nz, limit)
    output = bytearray(width * height * 4)
    offset = 0
    for y in range(height):
        source_z = int(round(y * (nz - 1) / max(1, height - 1)))
        for x in range(width):
            source_x = int(round(x * (nx - 1) / max(1, width - 1)))
            color = colors[source_z * nx + source_x]
            if len(color) != 3:
                raise ValueError("Texture source colors must contain RGB triplets")
            for channel in color:
                if isinstance(channel, bool) or int(channel) != channel or not 0 <= int(channel) <= 255:
                    raise ValueError("Texture source channels must be integer bytes from 0 to 255")
                output[offset] = int(channel)
                offset += 1
            output[offset] = 255
            offset += 1
    return bytes(output), width, height


def _linear_to_srgb(value):
    value = max(0.0, min(1.0, float(value)))
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


def encode_image_pixels_rgba(
    pixels, source_width, source_height, *,
    output_size=None, max_dimension=TEXTURE_MAX_DIMENSION,
    color_space="DATA", channel_mode="RGBA",
):
    """Resample Blender-style bottom-up image pixels into top-down RGBA8.

    color_space="LINEAR" converts RGB to sRGB for albedo assets.
    color_space="DATA" preserves numeric channel values for normal/PBR maps.
    channel_mode="GRAY" replicates the source red channel into RGB, which is
    the expected representation for roughness and metalness sidecars.
    """
    width, height = int(source_width), int(source_height)
    if width < 1 or height < 1:
        raise ValueError("Source image dimensions must be positive")
    if output_size is None:
        limit = int(max_dimension)
        if limit < 2 or limit > 1024:
            raise ValueError("Image maximum dimension must be from 2 to 1024")
        scale = min(1.0, limit / float(max(width, height)))
        out_width = max(1, int(round(width * scale)))
        out_height = max(1, int(round(height * scale)))
    else:
        if len(output_size) != 2:
            raise ValueError("Image output size must contain width and height")
        out_width, out_height = int(output_size[0]), int(output_size[1])
        if out_width < 1 or out_height < 1 or out_width > 1024 or out_height > 1024:
            raise ValueError("Image output dimensions must be from 1 to 1024")
    if len(pixels) != width * height * 4:
        raise ValueError("Image pixel buffer length does not match its dimensions")
    color_mode = str(color_space).upper()
    channel_mode = str(channel_mode).upper()
    if color_mode not in ("DATA", "LINEAR"):
        raise ValueError("Image color space must be DATA or LINEAR")
    if channel_mode not in ("RGBA", "RGB", "GRAY"):
        raise ValueError("Image channel mode must be RGBA, RGB or GRAY")

    def sample(x, y, channel):
        # The caller supplies Blender's bottom-up source row after mapping
        # the top-down destination row into the source pixel grid.
        source_y = y
        x0, y0 = int(math.floor(x)), int(math.floor(source_y))
        x1, y1 = min(width - 1, x0 + 1), min(height - 1, y0 + 1)
        tx, ty = x - x0, source_y - y0
        a = float(pixels[(y0 * width + x0) * 4 + channel])
        b = float(pixels[(y0 * width + x1) * 4 + channel])
        c = float(pixels[(y1 * width + x0) * 4 + channel])
        d = float(pixels[(y1 * width + x1) * 4 + channel])
        value = (a * (1.0 - tx) + b * tx) * (1.0 - ty) + (
            c * (1.0 - tx) + d * tx
        ) * ty
        if not math.isfinite(value):
            raise ValueError("Source image contains non-finite pixel values")
        return max(0.0, min(1.0, value))

    output = bytearray(out_width * out_height * 4)
    for y in range(out_height):
        source_y = (
            (out_height - 1 - y) * (height - 1) / float(max(1, out_height - 1))
        )
        for x in range(out_width):
            source_x = x * (width - 1) / float(max(1, out_width - 1))
            if channel_mode == "GRAY":
                value = sample(source_x, source_y, 0)
                channels_rgb = (value, value, value)
                alpha = 1.0
            else:
                channels_rgb = tuple(
                    sample(source_x, source_y, index) for index in range(3)
                )
                alpha = sample(source_x, source_y, 3) if channel_mode == "RGBA" else 1.0
            if color_mode == "LINEAR":
                channels_rgb = tuple(_linear_to_srgb(value) for value in channels_rgb)
            offset = (y * out_width + x) * 4
            output[offset:offset + 4] = bytes(
                int(round(max(0.0, min(1.0, value)) * 255.0))
                for value in (*channels_rgb, alpha)
            )
    return bytes(output), out_width, out_height


def _srgb_to_linear(value):
    value = max(0.0, min(1.0, float(value)))
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def blend_albedo_rgba8_layers(
    base_rgba, overlay_rgba, width, height, *,
    mask_rgba=None, opacity=1.0,
):
    """Composite one authored overlay over an sRGB RGBA8 base atlas.

    Optional mask red-channel values control per-pixel overlay coverage.
    Alpha compositing and RGB blending occur in linear light to avoid dark
    seams and incorrect midpoint colors.
    """
    width, height = int(width), int(height)
    if width < 1 or height < 1:
        raise ValueError("Albedo layer dimensions must be positive")
    expected_bytes = width * height * 4
    base = bytes(base_rgba)
    overlay = bytes(overlay_rgba)
    mask = bytes(mask_rgba) if mask_rgba is not None else None
    if len(base) != expected_bytes or len(overlay) != expected_bytes:
        raise ValueError("Albedo layers must have matching RGBA8 dimensions")
    if mask is not None and len(mask) != expected_bytes:
        raise ValueError("Albedo mask must match the layer RGBA8 dimensions")
    strength = float(opacity)
    if not math.isfinite(strength) or not 0.0 <= strength <= 1.0:
        raise ValueError("Albedo layer opacity must be finite and from 0 to 1")

    output = bytearray(expected_bytes)
    for pixel in range(width * height):
        offset = pixel * 4
        base_alpha = base[offset + 3] / 255.0
        mask_weight = mask[offset] / 255.0 if mask is not None else 1.0
        overlay_alpha = overlay[offset + 3] / 255.0 * mask_weight * strength
        output_alpha = overlay_alpha + base_alpha * (1.0 - overlay_alpha)
        if output_alpha <= 1e-12:
            output[offset:offset + 4] = b"\x00\x00\x00\x00"
            continue
        for channel in range(3):
            base_linear = _srgb_to_linear(base[offset + channel] / 255.0)
            overlay_linear = _srgb_to_linear(overlay[offset + channel] / 255.0)
            premultiplied = (
                overlay_linear * overlay_alpha
                + base_linear * base_alpha * (1.0 - overlay_alpha)
            )
            linear_value = premultiplied / output_alpha
            output[offset + channel] = int(round(
                _linear_to_srgb(linear_value) * 255.0
            ))
        output[offset + 3] = int(round(output_alpha * 255.0))
    return bytes(output)



def blend_pbr_rgba8_layers(
    base_rgba, overlay_rgba, width, height, *,
    mode="GRAY", mask_rgba=None, opacity=1.0,
):
    """Composite one Non-Color PBR layer over a baked/authored RGBA8 map.

    GRAY mode blends the red channel as a linear scalar and replicates it to
    RGB. NORMAL mode decodes tangent-space vectors, interpolates them, then
    normalizes the result so layered normals remain unit length.
    """
    width, height = int(width), int(height)
    if width < 1 or height < 1:
        raise ValueError("PBR layer dimensions must be positive")
    expected = width * height * 4
    base = bytes(base_rgba)
    overlay = bytes(overlay_rgba)
    mask = bytes(mask_rgba) if mask_rgba is not None else None
    if len(base) != expected or len(overlay) != expected:
        raise ValueError("PBR layers must have matching RGBA8 dimensions")
    if mask is not None and len(mask) != expected:
        raise ValueError("PBR mask must match the layer RGBA8 dimensions")
    blend_mode = str(mode).upper()
    if blend_mode not in ("GRAY", "NORMAL"):
        raise ValueError("PBR blend mode must be GRAY or NORMAL")
    strength = float(opacity)
    if not math.isfinite(strength) or not 0.0 <= strength <= 1.0:
        raise ValueError("PBR layer opacity must be finite and from 0 to 1")

    def decoded_length_squared(rgb):
        return sum((channel / 127.5 - 1.0) ** 2 for channel in rgb)

    output = bytearray(expected)
    for pixel in range(width * height):
        offset = pixel * 4
        base_alpha = base[offset + 3] / 255.0
        coverage = (mask[offset] / 255.0) if mask is not None else 1.0
        overlay_weight = overlay[offset + 3] / 255.0 * coverage * strength
        output_alpha = overlay_weight + base_alpha * (1.0 - overlay_weight)
        if output_alpha <= 1e-12:
            output[offset:offset + 4] = b"\x00\x00\x00\x00"
            continue
        base_weight = base_alpha * (1.0 - overlay_weight)
        if blend_mode == "GRAY":
            value = (
                (base[offset] / 255.0) * base_weight
                + (overlay[offset] / 255.0) * overlay_weight
            ) / output_alpha
            gray = int(round(max(0.0, min(1.0, value)) * 255.0))
            output[offset:offset + 3] = bytes((gray, gray, gray))
        else:
            base_vector = [
                base[offset + channel] / 127.5 - 1.0 for channel in range(3)
            ]
            overlay_vector = [
                overlay[offset + channel] / 127.5 - 1.0 for channel in range(3)
            ]
            vector = [
                base_vector[channel] * base_weight
                + overlay_vector[channel] * overlay_weight
                for channel in range(3)
            ]
            magnitude = math.sqrt(sum(component * component for component in vector))
            if magnitude <= 1e-12:
                vector = (0.0, 0.0, 1.0)
            else:
                vector = tuple(component / magnitude for component in vector)
            encoded = [
                int(round(max(0.0, min(1.0, component * 0.5 + 0.5)) * 255.0))
                for component in vector
            ]

            # Independent 8-bit rounding can move a normalized tangent vector
            # noticeably off the unit sphere (especially around 45-degree
            # diagonals). Search the six one-byte neighbors and choose the
            # smallest decoded-length error, breaking ties by least byte change.
            best = tuple(encoded)
            best_score = (abs(decoded_length_squared(best) - 1.0), 0)
            for channel in range(3):
                for adjustment in (-1, 1):
                    candidate = list(encoded)
                    candidate[channel] = max(0, min(255, candidate[channel] + adjustment))
                    candidate = tuple(candidate)
                    score = (
                        abs(decoded_length_squared(candidate) - 1.0),
                        abs(adjustment),
                    )
                    if score < best_score:
                        best = candidate
                        best_score = score
            output[offset:offset + 3] = bytes(best)
        output[offset + 3] = int(round(output_alpha * 255.0))
    return bytes(output)


def resize_rgba8_image(payload, source_width, source_height, output_size):
    """Bilinearly resize a top-down RGBA8 payload without color-space conversion."""
    width, height = int(source_width), int(source_height)
    out_width, out_height = int(output_size[0]), int(output_size[1])
    raw = bytes(payload)
    if width < 1 or height < 1 or len(raw) != width * height * 4:
        raise ValueError("RGBA8 source payload length does not match its dimensions")
    if out_width < 1 or out_height < 1 or out_width > 1024 or out_height > 1024:
        raise ValueError("RGBA8 output dimensions must be from 1 to 1024")
    if (width, height) == (out_width, out_height):
        return raw
    output = bytearray(out_width * out_height * 4)
    for y in range(out_height):
        source_y = y * (height - 1) / float(max(1, out_height - 1))
        y0 = int(math.floor(source_y))
        y1 = min(height - 1, y0 + 1)
        ty = source_y - y0
        for x in range(out_width):
            source_x = x * (width - 1) / float(max(1, out_width - 1))
            x0 = int(math.floor(source_x))
            x1 = min(width - 1, x0 + 1)
            tx = source_x - x0
            target = (y * out_width + x) * 4
            for channel in range(4):
                a = raw[(y0 * width + x0) * 4 + channel]
                b = raw[(y0 * width + x1) * 4 + channel]
                c = raw[(y1 * width + x0) * 4 + channel]
                d = raw[(y1 * width + x1) * 4 + channel]
                top = a * (1.0 - tx) + b * tx
                bottom = c * (1.0 - tx) + d * tx
                output[target + channel] = int(round(top * (1.0 - ty) + bottom * ty))
    return bytes(output)


def pack_udim_tiles_rgba8(tile_payloads, columns, rows, cell_size):
    """Pack pre-encoded UDIM tiles into a bounded, bottom-left-origin atlas.

    tile_payloads maps UDIM numbers (1001 + U + 10*V) to square RGBA8 cell
    payloads. Empty cells remain transparent; callers validate UV references.
    The resulting atlas uses square texel cells even when it is not square.
    """
    columns, rows, cell_size = int(columns), int(rows), int(cell_size)
    if columns < 1 or rows < 1 or cell_size < 1 or columns * cell_size > 256 or rows * cell_size > 256:
        raise ValueError("UDIM atlas must fit within 256 pixels per side")
    cell_bytes = cell_size * cell_size * 4
    width, height = columns * cell_size, rows * cell_size
    output = bytearray(width * height * 4)
    for tile_number, payload in tile_payloads.items():
        number = int(tile_number)
        if number < 1001:
            raise ValueError("UDIM tile numbers must start at 1001")
        offset = number - 1001
        column, row = offset % 10, offset // 10
        if column >= columns or row >= rows:
            raise ValueError("UDIM tile number lies outside the declared atlas grid")
        raw = bytes(payload)
        if len(raw) != cell_bytes:
            raise ValueError("UDIM tile payload must match the square cell dimensions")
        destination_x = column * cell_size
        destination_y = (rows - 1 - row) * cell_size
        for source_row in range(cell_size):
            source_start = source_row * cell_size * 4
            destination_start = ((destination_y + source_row) * width + destination_x) * 4
            output[destination_start:destination_start + cell_size * 4] = raw[
                source_start:source_start + cell_size * 4
            ]
    return bytes(output), width, height



def map_udim_uv_to_atlas(uv, layout, *, face_center=None, face_uvs=None):
    """Map UDIM UVs into a packed atlas while resolving exact tile edges per face.

    Exact integer UV coordinates are shared by two tiles. The polygon's UV
    center determines which side owns that edge, preventing a face in tile
    1002 from being rejected because its left edge is exactly U=1.0.
    """
    u, v = float(uv[0]), float(uv[1])
    columns = int(layout["columns"])
    rows = int(layout["rows"])
    tiles = {int(number) for number in layout["tiles"]}
    if columns < 1 or rows < 1:
        raise ValueError("UDIM atlas dimensions must be positive")
    if not math.isfinite(u) or not math.isfinite(v) or u < -1e-6 or v < -1e-6:
        raise ValueError("UDIM UV coordinates must be finite and non-negative")
    center_u, center_v = (
        (float(face_center[0]), float(face_center[1]))
        if face_center is not None else (u, v)
    )
    if not math.isfinite(center_u) or not math.isfinite(center_v):
        raise ValueError("UDIM face UV center must be finite")

    def tile_at(value, center, maximum):
        nearest = round(value)
        if value > 0.0 and abs(value - nearest) <= 1e-7:
            if center > nearest + 1e-7:
                tile = int(nearest)
            else:
                tile = int(nearest) - 1
        else:
            tile = int(math.floor(value))
        if tile < 0 or tile >= maximum:
            raise ValueError("UDIM UV coordinate lies outside the declared atlas grid")
        return tile

    tile_u = tile_at(u, center_u, columns)
    tile_v = tile_at(v, center_v, rows)
    tile_number = 1001 + tile_u + 10 * tile_v
    if tile_number not in tiles:
        raise ValueError(
            "Active UV map references missing UDIM tile %d. Add that tile or adjust the UV islands."
            % tile_number
        )

    # A quad can cross more than one tile without placing a vertex inside each
    # one. Validate the face's conservative UV bounding rectangle too, so a
    # missing intermediate tile cannot silently become a transparent atlas hole.
    if face_uvs:
        face_values = [(float(point[0]), float(point[1])) for point in face_uvs]
        if not all(
            math.isfinite(point[0]) and math.isfinite(point[1])
            and point[0] >= -1e-6 and point[1] >= -1e-6
            for point in face_values
        ):
            raise ValueError("UDIM face UV coordinates must be finite and non-negative")
        min_u = min(point[0] for point in face_values)
        max_u = max(point[0] for point in face_values)
        min_v = min(point[1] for point in face_values)
        max_v = max(point[1] for point in face_values)
        first_u = tile_at(min_u, center_u, columns)
        last_u = tile_at(max_u, center_u, columns)
        first_v = tile_at(min_v, center_v, rows)
        last_v = tile_at(max_v, center_v, rows)
        for row in range(first_v, last_v + 1):
            for column in range(first_u, last_u + 1):
                number = 1001 + column + 10 * row
                if number not in tiles:
                    raise ValueError(
                        "UDIM face spans missing tile %d. Add the tile or split/adjust the UV island."
                        % number
                    )

    mapped = (u / float(columns), v / float(rows))
    if any(value < -1e-6 or value > 1.000001 for value in mapped):
        raise ValueError("Packed UDIM UV coordinates lie outside the normalized atlas")
    return tuple(max(0.0, min(1.0, value)) for value in mapped)


def write_image_texture_rgba(
    path, pixels, source_width, source_height, *,
    output_size=None, max_dimension=TEXTURE_MAX_DIMENSION,
    color_space="DATA", channel_mode="RGBA",
):
    """Write an authored Blender image as an aligned RGBA8 package sidecar."""
    payload, width, height = encode_image_pixels_rgba(
        pixels, source_width, source_height,
        output_size=output_size, max_dimension=max_dimension,
        color_space=color_space, channel_mode=channel_mode,
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(payload)
    return {"bytes": len(payload), "width": width, "height": height}


def write_texture_rgba(path, colors, samples_x, samples_z,
                       max_dimension=TEXTURE_MAX_DIMENSION):
    """Write a raw RGBA8 texture sidecar suitable for EditableImage.WritePixelsBuffer."""
    import os
    payload, width, height = encode_texture_rgba(
        colors, samples_x, samples_z, max_dimension=max_dimension
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(payload)
    return {"bytes": len(payload), "width": width, "height": height}
