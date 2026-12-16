# SPDX-License-Identifier: MIT
"""Shared package limits enforced by the Blender exporter and Studio importer."""

MAX_ENVIRONMENT_INSTANCES_PER_TILE = 50000
MAX_MESH_CHUNKS = 1000
MAX_COLLISION_PIECES_PER_CHUNK = 128


def normalize_environment_instance_limit(value):
    """Normalize zero to the maximum importable placement count."""
    if isinstance(value, bool):
        raise ValueError("Maximum instances per tile must be an integer from 0 to %d" %
                         MAX_ENVIRONMENT_INSTANCES_PER_TILE)
    try:
        limit = int(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Maximum instances per tile must be an integer from 0 to %d" %
                         MAX_ENVIRONMENT_INSTANCES_PER_TILE) from None
    if limit != value or limit < 0 or limit > MAX_ENVIRONMENT_INSTANCES_PER_TILE:
        raise ValueError("Maximum instances per tile must be from 0 to %d" %
                         MAX_ENVIRONMENT_INSTANCES_PER_TILE)
    return MAX_ENVIRONMENT_INSTANCES_PER_TILE if limit == 0 else limit
