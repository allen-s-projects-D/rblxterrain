# Large-world generation and performance

## Interactive generation

The **Generate Terrain** operator uses Blender's modal event loop in the interactive UI. It advances numerical work in bounded batches, updates Blender's progress indicator and status text, and responds to **Esc** between batches. Cancelling before commit removes the staged mesh and retains the previous terrain object and its Roblox mesh-chunk collection.

The procedural heightfield engine exposes `generate_heightfield_steps()`. The NumPy path yields after row slabs; the pure-Python fallback yields after small row groups. The layer evaluator forwards these events. Hydraulic erosion yields after bounded droplet groups, and thermal erosion yields while calculating and applying row batches. Mesh vertex/face construction and attribute work also expose progress checkpoints.

The synchronous `generate_heightfield()`, `apply_hydraulic_erosion()` and `apply_thermal_erosion()` APIs remain available for scripts, exporters and unit tests. They consume the same iterators to preserve the existing behavior and output.

Blender data-block access and mesh commits remain on Blender's main thread. This implementation does not create persistent Python worker threads or mutate `bpy` data from a background worker. Pure numerical stages are cooperatively scheduled through the modal operator; isolated process workers can be introduced later for calculations with a serialization boundary and verified platform support.

## Resolution strategies

**World Dimensions → Resolution Strategy** selects the sample density:

| Strategy | Target spacing | Use |
|---|---:|---|
| Manual | Grid Resolution | Preserve an explicit square sample count. |
| Large World Preview | ~256 studs | Broad landmass and region planning. |
| World Authoring | ~64 studs | General region and landform editing. |
| High Detail | ~16 studs | Close-up sculpt and feature work. |

Automatic modes calculate an odd square resolution from the larger world dimension and cap it at the existing 1.1-million-vertex generation budget. The final sample spacing can be coarser than the target when the cap is reached. Manual mode preserves the existing resolution control and rounds even values up to the next odd number.

Adaptive resolution changes the authoring mesh density only. Roblox production heightmap export remains on its existing 4-stud-per-pixel sampling and tile limits. Use a new generated authoring mesh when switching strategies; do not interpret preview resolution as export resolution.

## RAM preflight

**Estimate Generation Memory** reports the effective resolution and a conservative peak-RAM estimate before starting generation. **Generation RAM Limit (MiB)** refuses a generation request whose estimate exceeds the configured limit (default 4,096 MiB).

The estimate accounts for numeric heightfield/scratch arrays, Blender mesh vertices and faces, custom attributes, and temporary construction lists. Python-list fallback storage is estimated more generously than NumPy storage. It is a planning estimate rather than an exact measurement of Blender's allocator, GPU memory, other applications, or operating-system pressure. Leave a safety margin on memory-constrained systems.

## Caches

- Scalar lattice-noise corner hashes use a bounded LRU cache (262,144 entries). It improves reuse for overlapping world-coordinate fields and neighboring tile calculations.
- Priority-Flood and MFD drainage results are keyed by the full float64 source-grid content and kept in a small serialized LRU cache capped at 48 MiB and three entries. Cache reads return detached values so callers cannot mutate the stored analysis.
- Caches live for the current Blender Python process. Reloading the extension or restarting Blender clears them. The noise module exposes `noise_cache_info()` and `clear_noise_cache()`; the drainage cache exposes `cache_info()` and `clear_cache()` for profiling and memory control.

The cache does not reuse results when elevation samples, dimensions or values change. It therefore cannot cause an edited heightfield to reuse an unrelated drainage field.

## Local region regeneration

World Designer already stores the previous and current region bounds and writes terrain elevations only within their union, including the feather transition. The ordered regional stack is recomputed to preserve overlapping priorities and downstream layers, while untouched mesh vertices remain unchanged. Manual sculpt offsets, material paint and biome overrides remain separate edit layers.

This is localized mesh mutation, not a fully sparse layer solver: region profiles and overlap metadata may still be evaluated over the authoring grid. Use the lowest resolution that preserves the regional shape while planning the world; increase density for local sculpt work.

## Tile-boundary validation

Connected multi-tile mosaic assembly now compares every touching edge before shared samples are assembled. Diagnostics report the touching tile names, edge orientation, sample count, maximum elevation difference, and whether the sample lattices match. Connected shaping and erosion operators display a warning when an edge differs beyond tolerance.

For compatibility, a mismatched but otherwise valid shared edge is still averaged during mosaic assembly, as it was before this validation was added. The warning makes the seam visible but does not silently discard the artist's edits. Correct the seam in Blender or regenerate adjacent tiles with matching world settings before production export.

## Adaptive large-world preview

**Create Adaptive World Preview** builds a separate visual proxy from the already-generated source mesh. It samples at most 256 vertices per axis, preserves the source transform and sampled material-paint colors, and does not regenerate noise or modify the authoring mesh. Recreate the proxy after editing or regenerating the source.

The existing **Create 4-Stud Terrain Preview** remains an exact voxel-spacing inspection tool for small regions. It retains its cell budget and is not replaced by the decimated preview.

## Validation

Run the pure Python suite:

```bash
python -m unittest discover -s tests -v
```

Run Blender registration and authoring smoke coverage:

```bash
blender --background --factory-startup --python tests/blender_smoke.py
```

The Blender compatibility workflow runs both on Blender 4.5 LTS, 5.2 and 5.3.


## Geological analysis and reference input

The generator computes physical slope/aspect and curvature fields once per generated authoring mesh, then reuses those fields for biome, moisture and snow/ice classification. The working-memory estimate includes additional surface-analysis and talus arrays. The talus stage leaves the outer sample ring unchanged so its transport cannot independently perturb tile border samples.

SRTM HGT and ESRI ASCII Grid files are downsampled to a maximum 2,048 samples on the longer axis before being stored as a packed Blender image. The source footprint remains based on the original raster dimensions and cell spacing, not the downsampled pixel count. DEM sampling is bilinear and validity-mask aware; locations outside the source footprint or inside NoData-only neighborhoods do not alter the procedural base. Use the coarsest reference resolution that still describes the landforms relevant to the current world scale.
