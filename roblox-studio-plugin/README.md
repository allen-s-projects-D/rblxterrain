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

In the companion, click Generate procedural environment assets to create missing parametric reference Models for all 39 catalog keys under ServerStorage/RBLXTerrainAssets. All existing templates are preserved, including reference models from earlier versions. Newly generated reference assets include the three custom LOD groups `RBLXTerrainLOD0/1/2`; older templates without those groups continue to use the native SLIM/Automatic fallback. To regenerate a reference key with the new LOD groups, explicitly rename or delete its existing template first. Replace reference geometry with authored meshes when production art is ready. For custom templates, enable Archivable and set each pivot at its base contact point. See docs/ENVIRONMENT.md. Select the six terrain files plus the matching Instances.json, then click Place environment instances.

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
- Uses client-side camera-distance switching with hysteresis for templates that contain all three `RBLXTerrainLOD0/1/2` groups. Other templates fall back to Roblox Model SLIM and MeshPart Automatic fidelity; SLIM requires instance streaming and distant composites are not physical.
- Generates missing parametric reference Models with three LOD groups for every environment key in one undoable operation, preserving pre-existing custom templates.
- Places environment assets in cancellable batches with a single Studio Undo recording.
- Rejects malformed raw lengths, invalid sample counts, non-4-stud spacing, unknown RGB keys and conflicting custom material slot configurations.

GitHub Actions compiles the Luau source and builds the plugin model with Rojo on each push and pull request. This is a syntax/package check, not a substitute for a real Studio import and undo test.

The native Terrain Editor heightmap/colormap workflow remains a surface-only alternative. Heightmaps cannot encode caves or overhangs; these require the companion's direct voxel writer. The companion streams the terrain in bounded blocks and supports the package's full 4096 × 4096-pixel tile dimensions. See `docs/ROBLOX_EXPORT.md`.


## Mesh chunk package import

The current mesh package manifest format is version 3. The importer retains compatibility with manifest versions 1 and 2. In Blender, create Roblox Mesh Chunks, enable the render tiers and volumetric collision, then export MeshPackage.json, all referenced .meshbin files and all color/PBR .rgba sidecars. In Studio, select the manifest, every referenced mesh binary and every referenced color/PBR RGBA texture sidecar, then choose **Place mesh chunks with dynamic LOD**. The companion installs the camera-distance LocalScript only when at least one chunk has all three persistent render assets and its albedo atlas registered. That controller uses camera-to-bounding-sphere distance and hysteresis to switch High, Medium and Low locally, keeping only the active tier loaded. Chunks without a complete render asset registry use a single LOD0 MeshPart with Roblox RenderFidelity.Automatic; unused LOD1/2 meshes are not instantiated. PBR image assets are optional and missing maps fall back to albedo-only appearance. Environment LOD uses the existing StarterPlayerScripts container and reports a clear setup error rather than trying to instantiate the non-creatable StarterPlayerScripts class.

Collision is a separate watertight signed-distance volume. It closes the top, bottom and chunk sides, subtracts generated cave tunnels/chambers and includes generated cliff shelves. Every collision piece is a separate invisible collidable MeshPart. The minimum extraction interval is 16 studs with 256 studs of bottom depth. The exporter adapts the effective step to the source sample spacing (capped at 128 studs) and records it per chunk. A per-chunk signed-field budget prevents excessive allocations; use a larger voxel size or smaller bottom depth if export reports that the budget is exceeded. Horizontal X/Z sculpting is rasterized onto a regular collision grid when the edited projection remains covered and single-valued. Folds, overlapping projections and holes are rejected. Collision fidelity still controls Roblox's approximate physics representation, not exact triangle collision.

To persist reusable assets, select the same package and click **Publish/update persistent mesh assets**. Choose a creator type/name/ID first. The plugin uploads each LOD/collision mesh and each color/PBR map as Image assets, versions already-registered assets, and stores asset IDs as StringValues under ReplicatedStorage/RBLXTerrainMeshAssets. Save the place to persist the registry. Publishing is explicit and separate from placement. The implementation uses AssetService asset-creation APIs and therefore depends on the current Studio beta/permission support for a locally loaded plugin. A partial upload cannot be undone from the place; Studio Undo only reverts local registry edits.

Version-1 packages remain importable with the legacy package-wide render tier and surface collision proxy. Version 2 introduced dynamic client LOD and multi-piece volume collision. Version 3 adds UV-bearing render binaries, an albedo atlas and aligned normal, roughness and metalness PBR sidecars. Version-3 chunks include aligned color, tangent-space normal, roughness and metalness maps. PBR images must be published as persistent Image assets; when the full set is registered, the companion attaches a Roblox SurfaceAppearance. Without all published maps it uses the color-only compatibility appearance. The companion validates mesh binaries and PBR sidecars before Workspace modification, batches placement, supports cancellation and records placement as one Studio Undo. See docs/MESH_EXPORT.md for the binary contract, asset publishing restrictions and performance limits.


## Import a complete world from StudioHandoff.json

Use **Import complete world from StudioHandoff.json** for the normal production handoff. In one PromptImportFilesAsync selection, choose the root StudioHandoff.json and every flat filename listed in studio_import_files. The exporter stages unique StudioImport_* aliases because the Studio picker supplies File objects by basename rather than preserving a selectable directory hierarchy. Do not rename these files. If the picker returns no files because at least one file is over 100 MB, reduce the export/package size and retry.

The importer validates the entire handoff before writing: format/version and audit status; full rectangular tile grid; all required staged aliases; raw dimensions/byte lengths; matching Height.json tile bounds; palette, biome and geology data; continuity diagnostics; water and custom MeshPart manifests/binaries/textures/collision pieces; environment asset keys and destination folders; and native Terrain target bounds/replacement records. A missing environment template under ServerStorage/RBLXTerrainAssets is a hard preflight error. The EnvironmentAssets.json catalog is an asset-key/reference description, not a bundle of production Models; provide authored Models/BaseParts or generate the parametric reference assets in the plugin first.

On success, the plugin writes native Terrain tiles sequentially, places the associated environment instances, then places water/waterfall/runoff meshes and custom mesh chunks. Terrain read-back runs for each tile. Status text reports the current preflight/import phase and tile/block counts. The Cancel button stops at the next safe batch boundary. One ChangeHistory recording covers the world import so one Undo reverts a complete or partial operation. Preflight failures do not start a recording or change the place.

### Native Terrain replacement safety

The plugin tracks imported Terrain in Workspace/RBLX_Terrain_ImportRegistry. A registered tile can be replaced only when the tile name and exact 4-stud-aligned X/Y/Z bounds match. New/unregistered regions are checked for existing non-Air Terrain; overlapping registered tiles or mismatched bounds are rejected. Use the same tile grid for re-exports. If changing the partition, undo/remove the old registered Terrain before importing the new layout.

Each native Terrain API call is bounded to 1,000,000 voxels and uses resolution 4 with grid-aligned regions, below Roblox's API maximum of 4,194,304 voxels per operation. A first-import target with more than 4,194,304 total voxels cannot be scanned exhaustively within the plugin's automatic empty-target safety budget. After verifying that the entire target is empty, explicitly set Workspace attribute RBLXTerrainAllowUnregisteredTerrainWrite=true and retry. This bypasses the empty-target scan; it does not validate that the target is empty. Remove/disable the attribute after successful first import. Exact registered replacements do not use this bypass.

The exporter checks neighboring tile extents, elevation steps, material and biome edge changes, cave portal matching, water mesh payload/boundary edges and collision package integrity before writing the handoff. These are preflight diagnostics, not proof of runtime physics or every channel junction. Visually inspect water-to-bank contacts and use walk/raycast tests for native and MeshPart collision in Studio. See docs/STUDIO_VALIDATION.md for full-world and large-world acceptance.

 
## Large-world vegetation sectors and streaming

Environment instances from all six families are placed beneath `Workspace/RBLX_Environment/<TileName>`, grouped into spatial-sector Models on a 256-stud X/Z grid. Each sector records its cell coordinates and size, uses `ModelStreamingMode.Atomic`, and requests `ModelLevelOfDetail.SLIM`. This lets Roblox stream nearby forest, ground-cover, riparian, rock, deadwood and ice groups as a unit and simplify them at distance; authored per-asset custom LOD groups continue to work inside the sector.

The contents remain authored Model/BasePart clones so placements can be independently streamed, positioned and assigned collision. Roblox can automatically batch identical MeshParts into GPU draw calls when they share MeshContent and the same SurfaceAppearance or TextureContent. Reuse one uploaded mesh/image asset across repeated placements; uploading identical geometry separately or giving each clone a different texture/SurfaceAppearance prevents that draw-call batching. This engine optimization does not remove per-instance hierarchy, replication, physics or streaming costs. Keep persistent models to an absolute minimum, keep each sector spatially local, and test with Workspace streaming enabled. Validate dense areas and repeated crossings on the lowest-spec client you support; see `docs/STUDIO_VALIDATION.md`.
