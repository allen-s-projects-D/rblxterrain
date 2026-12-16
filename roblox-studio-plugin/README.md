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

New exports use mesh binary version 2. In Blender, create Roblox Mesh Chunks; the default is one render mesh per chunk with native Roblox Automatic render fidelity and atomic/SLIM streaming when enabled. Custom three-tier camera-distance LOD is optional and costs more memory. Configure volumetric collision and optionally set a preuploaded Roblox image asset ID and world repeat size, then export MeshPackage.json and all referenced .meshbin files. Version-2 vertex records contain local positions, vertex colors and world-aligned X/Z UV coordinates; version-1 packages remain readable. In Studio, load the package and choose **Place mesh chunks with dynamic LOD**. The companion requires the standard StarterPlayerScripts container under StarterPlayer, then installs or updates a marked LocalScript there. For a custom three-tier package, it creates all three render tiers for each chunk. The controller uses camera-to-bounding-sphere distance and hysteresis to switch High, Medium and Low locally. Single-tier packages create only the High mesh and do not install the custom tier controller.

When Workspace.StreamingEnabled is enabled, imported chunk Models use atomic model streaming and engine SLIM for distant rendering. The default single-tier package contains one render MeshPart per chunk. In custom three-tier mode, the three variants remain present while a chunk is streamed in; complete chunk streaming removes them together when the client no longer needs that chunk. With streaming disabled, the chunk contents remain loaded. SLIM is a distant visual representation, not collision geometry.

Collision is one individually closed signed-distance volume per chunk. It closes the top, bottom and chunk sides, subtracts generated and authored curve-defined cave tunnels/chambers, and includes generated cliff shelves. Edge validation confirms that each undirected edge has exactly two oppositely wound incident faces. If the mesh would exceed Roblox's per-MeshPart triangle/vertex caps, the exporter coarsens the SDF sampling up to 128 studs; it refuses the export if a closed result still cannot fit. A 1.5-million-point field budget bounds per-chunk allocations. The exporter samples the actual deformed mesh with a BVH so horizontal vertex movement is supported, but the source must retain regular grid topology and a continuous vertically sampleable upper surface. Arbitrary underground sculpted cavities and strongly folded surfaces are not inferred. Collision fidelity remains Roblox's approximate physics representation, not exact triangle collision.

To persist reusable assets, select the same package and click **Publish/update persistent mesh assets**. Choose a creator type/name/ID first. The plugin uploads each LOD/collision mesh, versions already-registered assets, and stores asset IDs as StringValues under ReplicatedStorage/RBLXTerrainMeshAssets. Save the place to persist the registry. Publishing is explicit and separate from placement. The implementation uses AssetService asset-creation APIs and therefore depends on the current Studio beta/permission support for a locally loaded plugin. A partial upload cannot be undone from the place; Studio Undo only reverts local registry edits.

Version-1 packages remain importable with the legacy package-wide render tier and surface collision proxy. Version 2 uses an optional custom client LOD controller, UV-enabled binary meshes and one closed collision volume per terrain chunk. The companion validates the manifest and all binary files before Workspace modification, batches placement, supports cancellation and records placement as one Studio Undo. The Blender authoring workflow also supports discrete biome painting and cave tunnels defined by marked Blender 3D Curves. See docs/MESH_EXPORT.md for the binary contract, asset publishing restrictions and performance limits.
