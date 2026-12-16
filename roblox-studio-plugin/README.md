# RBLX Terrain Studio — Roblox Studio companion

This is the Studio-side counterpart to the Blender extension. It imports one tile's raw export files and writes native 4-stud Terrain voxels through `Terrain:WriteVoxelChannels`.

## Build with Rojo

Use Rojo 7.5 or newer. From this directory:

```bash
rojo build default.project.json --plugin RBLXTerrainStudio.rbxm
```

Install the resulting plugin model in Roblox Studio's plugins folder, restart Studio, and enable RBLX Terrain Studio.

## Import a tile

Direct voxel writes are streamed in bounded blocks; there is no fixed per-tile voxel-cell ceiling. Keep each export tile within the add-on's 4096-pixel-per-axis package limit. For surface-only imports, the native Terrain heightmap importer remains available.

Select the six terrain files from the *same* exported tile folder for Milestone 3 terrain features. For environmental placement, also select that folder's optional `Instances.json`:

- `Height.raw16`: top-down, unsigned big-endian 16-bit height samples.
- `Colormap.raw24`: top-down, exact RGB palette keys.
- `Height.json`: tile sample count, world dimensions, origin, vertical range, sea level and axes.
- `palette.json`: exact RGB-to-material entries and optional Expanded Terrain slot definitions.
- `Biome.raw8`: one unsigned-byte biome ID per pixel, top-down.
- `Geology.json`: versioned cave tunnel/chamber graphs, cliff overhangs, biome lookup and depth-based strata profiles.

Older packages can still be imported with the original four files. For new packages, `Biome.raw8` and `Geology.json` must be selected together. `Instances.json` is optional and is validated against the selected tile's `Height.json`.

For a native Heightmap/Colormap import that uses custom materials, first click **Prepare custom slots for native heightmap import**. This validates the stock palette colors against the current place and configures only empty additional slots from 23–63. Existing slots must match the declared base material, variant and tint. The operation is undoable; if any conflict is found, it stops before applying slot changes.

For direct voxel import, click **Write voxel Terrain**. The plugin caches each source pixel, builds bounded voxel write regions, and shows progress. Cancellation stops before the next write. The importer wraps all Terrain writes in a ChangeHistoryService recording: a complete or partially completed import is one undoable action, while a failure before any voxel write cancels the recording. Use one Studio Undo to revert a partial import. After a complete write, the plugin reads back the unique corner and center positions and checks voxel occupancy plus the expected stock material or custom material slot. It reports completion only when every sampled position passes.

## Environmental instance placement

In the companion, click Generate missing starter assets to create all missing primitive template Models for the 17 catalog keys under ServerStorage/RBLXTerrainAssets. Existing templates are never overwritten. These starter Models are placeholders for pipeline and layout work; replace them with custom direct-child Models/BaseParts when production art is ready. For custom templates, enable Archivable and set each pivot at its base contact point. See docs/ENVIRONMENT.md. Select the six terrain files plus the matching Instances.json, then click Place environment instances.

## Capabilities

- Writes native 4-stud solid material and occupancy channels.
- Uses exact palette RGB keys to resolve surface materials.
- Applies biome-specific topsoil, subsoil, fractured-rock and bedrock materials at their configured depths.
- Writes liquid occupancy below sea level.
- Supports 21 stock terrain slots (2–22) and fixed additional custom slots (23–63) when Expanded Terrain is enabled in the place. Built-in slots are resolved and preserved; occupied custom slots must match the exported palette exactly.
- Carves deterministic connected tunnel segments and junction chambers from `Geology.json`.
- Writes oriented rock ledges as additional solid voxel occupancy to create cliff overhangs.
- Uses 128 × 128-pixel spatial buckets so tunnel and shelf checks stay local to each import chunk. Adjacent export tiles receive deterministic matching cave portals at their shared edges. Cave and overhang geometry adapts to small valid tiles instead of being disabled by a 256-stud minimum.
- Reads back the unique four tile corners and center after a completed import, checking solid occupancy, surface material/material index and water occupancy where applicable.
- Bounded voxel-write blocks (at most one million cells per Terrain API write); no fixed total per-tile cell cap.
- Validates version 1 and 2 environmental manifests, tile bounds, transforms, collision radii and ecological metadata before cloning.
- Applies Roblox Model SLIM and MeshPart automatic render fidelity when requested; SLIM requires instance streaming and distant composites are not physical.
- Generates missing primitive starter Models for every environment key in one undoable operation, preserving pre-existing custom templates.
- Places environment assets in cancellable batches with a single Studio Undo recording.
- Rejects malformed raw lengths, invalid sample counts, non-4-stud spacing, unknown RGB keys and conflicting custom material slot configurations.

GitHub Actions compiles the Luau source and builds the plugin model with Rojo on each push and pull request. This is a syntax/package check, not a substitute for a real Studio import and undo test.

The native Terrain Editor heightmap/colormap workflow remains a surface-only alternative. Heightmaps cannot encode caves or overhangs; these require the companion's direct voxel writer. The companion streams the terrain in bounded blocks and supports the package's full 4096 × 4096-pixel tile dimensions. See `docs/ROBLOX_EXPORT.md`.


## Mesh chunk package import

Milestone 5 adds a separate mesh path. In Blender, create Roblox Mesh Chunks and export the MeshPackage. In Studio, select MeshPackage.json and all referenced .meshbin files, choose the render LOD tier and collision settings, then click Place mesh chunks. The companion validates the full package before Workspace changes, builds anchored MeshParts with AssetService EditableMesh APIs, and creates optional invisible simplified collision proxies. Placement is batched, cancellable and one Undo recording. See docs/MESH_EXPORT.md for the binary contract, API permissions and limitations. Studio plugins can normally use EditableMesh in edit mode without the published-experience permission toggle; Team Create or runtime use may require Allow Mesh & Image APIs.
