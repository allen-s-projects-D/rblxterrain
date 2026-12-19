#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measure terrain generation, erosion, morphology, biome and cache performance.

Run this on the lowest-spec computer that is expected to author the world.
The output records actual process RSS where the host OS exposes it; it is not
a synthetic Roblox client measurement.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rblxterrain.engine import TerrainConfig, generate_heightfield, apply_hydraulic_erosion
from rblxterrain.geology import compute_surface_morphology
from rblxterrain.biomes import build_biome_fields
from rblxterrain.materials import load_palette
from rblxterrain.performance import (
    ProcessMemorySampler,
    estimate_generation_memory,
    process_memory_snapshot,
)
from rblxterrain.cache import (
    cache_info,
    clear_cache,
    get_cached_key,
    grid_digest,
    store_cached_key,
)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolution", type=int, default=257, help="Odd heightfield samples per axis")
    parser.add_argument("--width", type=float, default=4096.0, help="World width in studs")
    parser.add_argument("--depth", type=float, default=4096.0, help="World depth in studs")
    parser.add_argument("--height", type=float, default=512.0, help="Vertical terrain range in studs")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--erosion-iterations", type=int, default=32)
    parser.add_argument("--output", default="performance-benchmark.json")
    return parser.parse_args()


def main():
    args = parse_args()
    if args.resolution < 17 or args.resolution > 1025 or args.resolution % 2 == 0:
        raise SystemExit("--resolution must be an odd number from 17 through 1025")
    if args.width <= 0 or args.depth <= 0 or args.height <= 0 or args.erosion_iterations < 0:
        raise SystemExit("World dimensions and height must be positive; erosion iterations cannot be negative")

    try:
        import numpy  # noqa: F401
        numpy_available = True
    except ImportError:
        numpy_available = False

    estimate = estimate_generation_memory(
        args.resolution, args.resolution, numpy_available=numpy_available
    )
    baseline = process_memory_snapshot()
    sampler = ProcessMemorySampler()
    stages = []

    def run_stage(name, operation):
        started = time.perf_counter()
        result = operation()
        elapsed = time.perf_counter() - started
        sample = sampler.sample()
        stages.append({
            "name": name,
            "elapsed_seconds": elapsed,
            "rss_bytes_after_stage": sample.get("rss_bytes"),
            "peak_rss_bytes_after_stage": sample.get("peak_rss_bytes"),
            "measurement_source": sample.get("measurement_source"),
        })
        return result

    clear_cache()
    config = TerrainConfig(
        width=args.width,
        depth=args.depth,
        world_span=max(args.width, args.depth),
        resolution=args.resolution,
        height=args.height,
        seed=args.seed,
    )
    grid = run_stage("heightfield_generation", lambda: generate_heightfield(config))

    if args.erosion_iterations:
        run_stage(
            "hydraulic_erosion",
            lambda: apply_hydraulic_erosion(
                grid, args.erosion_iterations, 0.035, 3.0, 0.3, args.seed,
                0.32, 0.015, 0.01,
            ),
        )

    dx = args.width / float(args.resolution - 1)
    dz = args.depth / float(args.resolution - 1)
    morphology = run_stage(
        "surface_morphology",
        lambda: compute_surface_morphology(
            grid, dx, dz, height_scale=args.height
        ),
    )
    slopes = [
        [max(0.0, min(1.0, float(value) / 90.0)) for value in row]
        for row in morphology["slope_degrees"]
    ]
    palette = load_palette()
    biome_fields = run_stage(
        "biome_and_surface_fields",
        lambda: build_biome_fields(
            grid, slopes, seed=args.seed,
            world_span=max(args.width, args.depth),
            origin_x=0.0, origin_z=0.0,
            width_studs=args.width, depth_studs=args.depth,
            climate_profile="TEMPERATE", palette=palette,
            slope_degrees_grid=morphology["slope_degrees"],
            aspect_degrees_grid=morphology["aspect_degrees"],
            curvature_index_grid=morphology["curvature_index"],
            height_range_studs=args.height,
        ),
    )

    cache_key = run_stage(
        "heightfield_content_digest",
        lambda: grid_digest(grid),
    )
    run_stage(
        "bounded_field_cache_store",
        lambda: store_cached_key("benchmark-heightfield", cache_key, grid),
    )
    cached = run_stage(
        "bounded_field_cache_reuse",
        lambda: get_cached_key("benchmark-heightfield", cache_key),
    )

    memory = sampler.finish()
    output = {
        "format": "RBLX Terrain Performance Benchmark",
        "format_version": 1,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "machine": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "python": sys.version,
            "cpu_count": os.cpu_count(),
            "numpy_available": numpy_available,
        },
        "workload": {
            "width_studs": args.width,
            "depth_studs": args.depth,
            "height_studs": args.height,
            "resolution_x": args.resolution,
            "resolution_z": args.resolution,
            "erosion_iterations": args.erosion_iterations,
            "height_samples": args.resolution * args.resolution,
            "biome_field_names": sorted(biome_fields.keys()),
            "cache_reuse_succeeded": cached is not None,
        },
        "estimate": estimate,
        "baseline_memory": baseline,
        "measured_memory": memory,
        "stages": stages,
        "cache": cache_info(),
    }
    output_path = Path(args.output).expanduser().resolve()
    output_path.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(output_path),
        "estimated_peak_mib": estimate["estimated_peak_mb"],
        "observed_growth_mib": (
            memory["observed_growth_bytes"] / (1024.0 * 1024.0)
            if memory["observed_growth_bytes"] is not None else None
        ),
        "elapsed_seconds": memory["elapsed_seconds"],
        "cache": cache_info(),
    }, indent=2))


if __name__ == "__main__":
    main()
