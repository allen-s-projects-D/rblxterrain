# SPDX-License-Identifier: MIT
"""Binary Roblox MeshPart chunk package encoding and regular-grid LOD helpers."""
import math
import os
import struct

MESH_MAGIC = b"RBLXMESH"
MESH_FORMAT_VERSION = 1
MESH_HEADER = struct.Struct("<8sIII")
MESH_VERTEX = struct.Struct("<fffBBB")
MESH_TRIANGLE = struct.Struct("<III")
MAX_MESH_BINARY_TRIANGLES = 19998


def _finite_triplet(value, label):
    if len(value) != 3:
        raise ValueError("%s must contain exactly three values" % label)
    result = tuple(float(component) for component in value)
    if not all(math.isfinite(component) for component in result):
        raise ValueError("%s contains a non-finite component" % label)
    return result


def encode_mesh_binary(vertices, triangles, colors):
    """Encode local XYZ positions, exact RGB vertex colors and zero-based triangles.

    The format is little-endian:
      header: 8-byte magic, uint32 version, uint32 vertex count, uint32 triangle count
      vertices: float32 x/y/z followed by uint8 r/g/b (15 bytes)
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

    output = bytearray(MESH_HEADER.pack(
        MESH_MAGIC, MESH_FORMAT_VERSION, len(vertex_values), len(triangle_values)
    ))
    for position, color in zip(vertex_values, color_values):
        output.extend(MESH_VERTEX.pack(*(position + color)))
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
    if version != MESH_FORMAT_VERSION:
        raise ValueError("Mesh binary version is unsupported")
    if vertex_count < 3 or triangle_count < 1 or triangle_count > MAX_MESH_BINARY_TRIANGLES:
        raise ValueError("Mesh binary has invalid vertex or triangle counts")
    expected_size = MESH_HEADER.size + vertex_count * MESH_VERTEX.size + triangle_count * MESH_TRIANGLE.size
    if len(raw) != expected_size:
        raise ValueError("Mesh binary byte length does not match its declared counts")
    vertices, colors = [], []
    offset = MESH_HEADER.size
    for _ in range(vertex_count):
        x, y, z, red, green, blue = MESH_VERTEX.unpack_from(raw, offset)
        if not all(math.isfinite(value) for value in (x, y, z)):
            raise ValueError("Mesh binary contains a non-finite vertex")
        vertices.append((x, y, z))
        colors.append((red, green, blue))
        offset += MESH_VERTEX.size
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


def write_mesh_binary(path, vertices, triangles, colors):
    """Write one validated binary chunk and return compact package statistics."""
    payload = encode_mesh_binary(vertices, triangles, colors)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(payload)
    return {
        "bytes": len(payload),
        "vertex_count": len(vertices),
        "triangle_count": len(triangles),
    }
