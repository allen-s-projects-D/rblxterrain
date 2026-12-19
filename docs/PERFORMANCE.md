# Large-world generation and performance

## Interactive generation

The **Generate Terrain** operator uses Blender's modal event loop in the interactive UI. It advances numerical work in bounded batches, updates Blender's progress indicator and status text, and responds to **Esc** between batches. Cancelling before commit removes the staged mesh and retains the previous terrain object and its Roblox mesh-chunk collection.

The procedural heightfield engine exposes `generate_heightfield_steps()`. The NumPy path yields after row slabs; the pure-Python fallback yields after small row groups. The layer evaluator forwards these events. Hydraulic erosion yields after bounded droplet groups, and thermal erosion yields while calculating and applying row batches. Mesh vertex/face construction and attribute work also expose progress checkpoints.

The synchronous `generate_heightfield()`, `apply_hydraulic_erosion()` and `apply_thermal_erosion()` APIs remain available for scripts, exporters and unit tests. They consume the same iterators to preserve the existing behavior and output.

Blender data-block access and mesh commits remain on Blender's main thread. The optional **Use Isolated Generation Worker** setting runs the initial pure-Python/NumPy base heightfield calculation in a separate background Blender process and returns the result to the main process; the worker script imports no `bpy` APIs and does not access scene data. The modal operator receives row-batch progress and terminates the child when cancelled. The default remains the existing cooperative in-process path. The worker covers base heightfield generation plus the hydraulic erosion and combined thermal/scree numerical stages. Other layers (continental shaping, river carving, region masks), mesh creation, UV transfer and export continue on the foreground Blender process. Benchmark both modes for the target world sizes because process startup and result serialization can outweigh parallel execution for small previews.

## Starter generation defaults

New scenes begin with a 2,048 × 2,048-stud footprint, a 129 × 129 authoring grid, a 512-stud vertical range and a 512 MiB generation-memory guard. This is a deliberately modest first-generation setup (16,641 vertices) rather than a preconfigured large world. The seed is generated for the add-on session and can be replaced at any time with the refresh button beside Seed in Quick Access. Increase dimensions, resolution and the memory budget deliberately as the project and hardware allow. The memory estimate is a planning bound, not a guarantee for every computer.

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

**Estimate Generation Memory** reports the effective resolution and a conservative peak-RAM estimate before starting generation. **Generation RAM Limit (MiB)** refuses a generation request whose estimate exceeds the configured limit (default 512 MiB).

The estimate accounts for numeric heightfield/scratch arrays, Blender mesh vertices and faces, custom attributes, and temporary construction lists. Python-list fallback storage is estimated more generously than NumPy storage. It is a planning estimate rather than an exact measurement of Blender's allocator, GPU memory, other applications, or operating-system pressure. Leave a safety margin on memory-constrained systems.

## Auto regeneration

**Auto Regenerate Terrain** is disabled by default because a full mesh rebuild can be expensive. When enabled, changes to terrain settings, procedural layer properties, World Designer region properties, and region-curve transforms/geometry are debounced into one rebuild after the configured quiet period (0.8 seconds by default). This is intended for iterative authoring, not for bulk scripts or large batches of edits.

Auto Regenerate becomes active only after a generated terrain mesh with a valid generation signature exists. It uses the same modal generation path as the Generate / Regenerate Terrain button, so it retains the configured memory preflight, 1.1-million-vertex safety cap and Esc cancellation. A refused or cancelled generation does not retry continuously; correct the resolution or memory settings and make another edit or regenerate manually. Disable the setting before working at high resolutions or when several expensive changes are planned.

The measurement-style selector is display-only and does not schedule terrain generation. Sculpt/paint editing, landform-guide application, environmental scattering, and export operations keep their dedicated update/generation actions.

## Caches

- Scalar lattice-noise corner hashes use a bounded LRU cache (262,144 entries). It improves reuse for overlapping world-coordinate fields and neighboring tile calculations.
- Priority-Flood and MFD drainage results are keyed by the full float64 source-grid content and kept in a small serialized LRU cache capped at 48 MiB and three entries. Cache reads return detached values so callers cannot mutate the stored analysis.
- Caches live for the current Blender Python process. Reloading the extension or restarting Blender clears them. The noise module exposes `noise_cache_info()` and `clear_noise_cache()`; the drainage cache exposes `cache_info()` and `clear_cache()` for profiling and memory control.

The cache does not reuse results when elevation samples, dimensions or values change. It therefore cannot cause an edited heightfield to reuse an unrelated drainage field.

## Sidebar search and large-scene traversal

The global sidebar search builds a normalized index of property labels, aliases, section names and action keywords once per Blender RNA settings schema. Keystrokes reuse that index and parse the query terms once per draw; the cache is cleared when the extension registers or unregisters. Search matches retain the same all-terms behavior.

World Designer region curves live in the **RBLX World Regions** collection. Sidebar listing, generation signatures, export policies and region-bound stamping iterate that collection rather than every object in a large terrain scene. Existing scenes without the collection retain a compatibility fallback to the scene object list.

The pure-Python field digest path packs values into one contiguous float64 buffer instead of allocating a pickle object for every sample. Both the NumPy and fallback paths use the same canonical big-endian float64 representation, and the workstation benchmark reports the digest stage separately so cache-key cost is visible.

## Local region regeneration

World Designer already stores the previous and current region bounds and writes terrain elevations only within their union, including the feather transition. The ordered regional stack is recomputed to preserve overlapping priorities and downstream layers, while untouched mesh vertices remain unchanged. Manual sculpt offsets, material paint and biome overrides remain separate edit layers.

This is localized mesh mutation, not a fully sparse layer solver: region profiles and overlap metadata may still be evaluated over the authoring grid. Use the lowest resolution that preserves the regional shape while planning the world; increase density for local sculpt work.

## Tile-boundary validation

Connected multi-tile mosaic assembly now compares every touching edge before shared samples are assembled. Diagnostics report the touching tile names, edge orientation, sample count, maximum elevation difference, and whether the sample lattices match. Connected shaping and erosion operators display a warning when an edge differs beyond tolerance.

For compatibility, a mismatched but otherwise valid shared edge is still averaged during mosaic assembly, as it was before this validation was added. The warning makes the seam visible but does not silently discard the artist's edits. Correct the seam in Blender or regenerate adjacent tiles with matching world settings before production export.

## Export-time seams and Studio import budgets

The Roblox package audit reads only the outer row/column edges of adjacent tile rasters (memory-mapped) and compares elevation samples using the fixed world elevation mapping, material RGB keys and biome IDs. It also checks shared world bounds, cave portal pairs, hydrology mesh payload/boundary edges and collision package integrity. Material/biome mismatches are warnings because a true ecological or geological transition can cross a tile edge; extreme elevation steps and invalid tile geometry block the handoff. The diagnostics are pre-import checks, not a physical proof of water junction or collision continuity.

The Studio handoff stages uniquely named flat dependency files and imports one terrain tile at a time. Tile rasters are limited to 4,096 samples per axis, and individual Studio file selections are subject to the 100 MB file limit. Terrain writes use 4-stud grid-aligned regions no larger than 1,000,000 voxels each; the Roblox API currently allows up to 4,194,304 voxels per read/write operation. The plugin verifies a small corner/center read-back set after each tile and uses a Workspace registry to protect unrelated Terrain during replacement. The first import automatically scans up to 4,194,304 total voxels per tile for an empty destination; larger first-time tiles require the explicit RBLXTerrainAllowUnregisteredTerrainWrite Workspace attribute only after an operator confirms that the target is empty. This opt-in avoids an infeasible whole-world scan but deliberately bypasses the automatic empty-target proof.

The Studio importer yields between bounded writes and package batches, reports progress, supports cancellation and records complete/partial operations as one Undo. Real Studio-scale responsiveness, cancellation, save/reopen and physics continuity still need the acceptance workflow in docs/STUDIO_VALIDATION.md.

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

## Large-world generation, memory and caching

### Local region regeneration

**Update Region Locally (Fast)** now evaluates the stored world-base elevation only in the edited region's bounding window plus a two-sample analysis halo. It reapplies every enabled region overlay against that cropped world-coordinate window, recomputes morphology and biome/surface fields for the crop, and writes only the affected mesh vertices and point attributes. The two-sample halo keeps slope, aspect and curvature estimates stable at the write-window boundary. Existing sculpt offsets and hand-painted material samples are retained.

This path deliberately uses the saved world-base field and skips the global procedural layer stack. Use **Update Selected Region** when changing a global base/continental/erosion layer; that operation runs the full ordered layer stack. Local fast updates do not make global layer edits local by silently skipping upstream dependencies.

### Bounded content-addressed field cache

Generation reuses cached results when both the upstream heightfield digest and every relevant operation setting match. Cached outputs include the base landmass/reference blend, continental mountain shaping, hydraulic erosion, river carving, thermal/scree transport, and biome/surface fields. The cache uses the same 48 MiB process-wide LRU ceiling and three-entry limit as the drainage cache. Oversized values are rejected instead of forcing the cache over its cap. Edits to seed, layer parameters, upstream height, region masks, palette, morphology or climate produce a different signature and cannot reuse stale fields.

The cache is an optimization, not persistent project storage. It is intentionally cleared when Blender exits, and a cache miss always falls back to the deterministic calculation. Cache hit/miss/byte summaries are recorded after generation.

### Memory estimate calibration

The memory preflight starts with the conservative resolution-based estimate, then multiplies it by a per-user calibration ratio (bounded 0.5–8.0). Generation samples process RSS during modal progress and reads the OS process high-water mark where available. After a measured generation, the ratio moves gradually toward observed growth divided by the uncalibrated estimate; runs without a usable measurement do not change the ratio. The UI exposes the multiplier, estimated peak, observed RAM growth, elapsed generation time and last field-cache summary.

RSS sampling is best-effort: psutil is used when installed, with the platform resource high-water API as a fallback. These measurements include the Blender process and its resident libraries, not only the terrain arrays. They are calibration evidence for future estimates, not a hard guarantee against OS memory pressure.

### Adaptive preview LOD

The whole-world preview has three maximum density presets: **Overview (128)**, **Balanced (256)** and **Detail (512)** samples per axis. Adaptive curvature sampling preserves the full preview bounds and concentrates samples near high gradients and second-difference curvature (ridges/cliffs), spending fewer vertices in broad flat regions. Disable adaptive sampling to use uniformly spaced samples. This only changes the inspection proxy; it does not alter the authoring mesh or exported tile samples.

### Resumable Roblox tile export

The Roblox package exporter now yields after each completed tile. The Blender export operator is modal and handles Escape between tile jobs. After each finished tile, it atomically writes **ExportCheckpoint.json** with the selected tile grid, input signature and completed tile descriptors. Run the same export again to resume in the same output directory. A checkpoint is accepted only when the terrain config, export settings, selected tile list, region settings, manual cave data, paint, sculpt and biome override inputs match. Completed tile payloads are checked for existence before reuse; the final package audit validates their contents.

The checkpoint remains until water geometry, tile continuity, thin-feature streaming diagnostics and the final package report succeed. If the inputs changed, the operator rejects the stale checkpoint; select a fresh output directory or delete the old checkpoint to start over. Cancellation occurs between tiles rather than interrupting a partially written tile. The active tile is regenerated on retry if a previous process stopped before its checkpoint was committed.

### Reproducible workstation benchmark

Run the benchmark on the lowest-spec authoring computer you intend to support:

```bash
python scripts/benchmark_performance.py --resolution 257 --width 8192 --depth 8192 --erosion-iterations 32 --output low-end-257.json
python scripts/benchmark_performance.py --resolution 385 --width 8192 --depth 8192 --erosion-iterations 64 --output low-end-385.json
```

The JSON records machine/OS/Python information, estimator output, measured RSS growth and process peak where available, stage timings for base generation, erosion, morphology and biome fields, and cache reuse. Repeat after a cold start and after a warm run; keep the benchmark output with the project when comparing hardware. For Blender-specific memory, run the normal modal Generate and Export operations and record their UI metrics separately. A standalone Python run is not a substitute for measuring Blender's own process footprint.

## Roblox client performance and streaming

Roblox memory and frame time must be measured in a real client. Use Studio **View → Performance Stats**, Developer Console **Memory** categories and MicroProfiler captures. Record client memory before loading the world, after entering a dense area, while crossing tile seams, after streaming out, and after revisiting the area. Track p50/p95 frame time, load/reload latency, GraphicsMeshParts/texture memory, physics cost and any persistent memory growth. Do not use the uncompressed export-size estimate as a proxy for client memory.

Vegetation/environment placements are grouped under 256-stud spatial sector Models within each exported tile. The sector Models use atomic model streaming and SLIM model LOD, while authored per-asset LOD groups remain available. Roblox automatically batches identical MeshParts into draw calls when MeshContent and matching SurfaceAppearance or TextureContent are shared; reuse templates and persistent asset IDs to retain this optimization. The placed hierarchy still contains individual Instances, so instance count, replication, streaming and collision overhead remain. Keep Persistent models rare and prefer the default streaming radii until device testing demonstrates a need to change them.

The export report includes **streaming_integrity**. Terrain overhangs thinner than 64 studs and cave roof samples with less than 64 studs of cover are warnings, not automatic export failures. The threshold is 16 native Terrain voxels at 4 studs each. Increase vulnerable feature thickness or verify the feature under the intended StreamingMinRadius on a real client. The diagnostics are conservative geometric risk indicators, not a prediction of exact streaming behavior.

For the Studio-side streaming acceptance matrix, see `docs/STUDIO_VALIDATION.md`.
