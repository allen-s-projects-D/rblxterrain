# Roblox export contract

## Heightmap sampling and dimensions

Production heightmaps use one pixel per 4 × 4-stud Roblox Terrain voxel. Each tile is therefore exactly:

`pixel_width = width_studs / 4`

`pixel_height = depth_studs / 4`

No exported image may exceed 4056 pixels when environment generation is enabled (the halo is reserved inside the 4,096-sample engine limit). Larger maps are split into balanced tiles; each world minimum bound (`origin - extent / 2`) and every tile edge must align to the 4-stud grid. The default maximum tile setting is 8192 studs, resulting in no more than 2048 pixels along either axis before balanced splitting.

The exporter builds its erosion delta once over the complete world domain. It does not rerun erosion independently per tile. Each tile is generated with a one-voxel halo; the halo is used for slope calculation and discarded before writing. Adjacent tiles therefore evaluate their shared boundary gradients from the same world samples, and changing the tile size must not change the assembled height or automatic-colormap byte streams.

The primary height PNG is an unsigned, big-endian, 16-bit grayscale PNG. Each tile also includes `Height8.png`, an 8-bit grayscale compatibility fallback using the exact same minimum/maximum elevations and world mapping. Try the 16-bit image first; if the installed Studio build rejects its bit depth, use `Height8.png` with the same colormap and selection settings. The companion plugin reads the separate raw16 stream and is independent of either PNG bit depth. The material PNG is an 8-bit RGB PNG written from exact palette bytes. Every tile also contains `Biome.raw8`, one unsigned-byte biome ID per height sample in the same top-down row orientation, and `Geology.json`, a versioned sidecar with cave segments, cave chambers, overhang descriptors and per-biome strata profiles. Neither PNG is passed through Blender's image/color-management pipeline. No smoothing, resampling or antialiasing is applied to material keys.

## Shared elevation mapping

Every tile uses the same fixed world-height range. The PNG is not normalized independently to each tile's observed minimum and maximum. The accompanying `Height.json` records sample count, exact stud dimensions, 4-stud spacing, tile origin, world envelope, minimum/maximum import elevation, sea level, actual observed elevations, seed and axis mapping.

Each tile also contains `Studio.txt`, which states the Terrain Editor selection size and position. Selection Y size is exactly `maximum_y - minimum_y`; selection Y position is their midpoint. Use those values exactly. Keep the PNG dimensions unchanged. The black-to-white range is fixed for every tile, while the actual sea plane remains at the configured `sea_level_y`.

Before export, the Blender operator validates that the generated source object's world size, origin, seed and profiles still match the active settings; it also rejects object transforms and incomplete edit attributes. Sculpt, building-pad, road, river, deformation-brush and connected-erosion edits are captured as world-stud deltas from `RBLX_BaseElevation`. Chunk meshes are sampled back into the master grid by their stored global vertex ranges. The deltas are applied to the current procedural field before heightmaps and automatic material maps are written.

## Material keys

`data/roblox_material_palette.json` is editable. It starts with the documented stock Terrain material RGB keys and classification thresholds. The exported colormap contains only colors defined by the active palette. When no explicit paint grid is present, the automatic surface material map is derived from deterministic world-coordinate temperature, moisture, elevation and slope fields. Blender paint colors are converted from linear color to sRGB and quantized to the nearest configured key before export. `Biome.raw8` remains the underlying generated biome field even when the user overrides the surface colormap with vertex paint.

Expanded Terrain has 21 built-in terrain slots (2–22) and 41 additional custom slots (23–63); indices 0 and 1 are reserved for Air and Water. This tool treats custom definitions as additions and therefore validates custom indices in the 23–63 range. Custom entries declare the exact RGB key, fixed slot index, base material and optional material variant. Keep the palette JSON with each exported tile; the exporter stores a snapshot in the tile folder.

## Orientation test

The package includes a 64 × 64 L-shaped raised landmark. Import this fixture first. It should appear in the southwest corner, with its long stroke toward negative X (west) and its foot toward negative Z (south). This detects mirroring or 90-degree rotation before the full world is imported.

## Import paths

### Roblox Terrain Editor

Use `Height.png` and `Colormap.png` with Terrain Editor → Create → Import. Enter the selection size and position from that tile's `Studio.txt`. If the current Studio build rejects the 16-bit image, select `Height8.png` instead; its elevation bounds are identical. Confirm the chosen bit depth during Studio validation because Roblox's public importer documentation does not specify PNG bit-depth support. This is the recommended path for large tiles and native Terrain workflows.

### RBLX Terrain Studio companion plugin

For a native Heightmap/Colormap import that uses custom palette entries, first load the four files from one tile folder in the companion plugin and click **Prepare custom slots for native heightmap import**. The plugin validates the current stock material colors and configures only empty additional slots declared in `palette.json`. It refuses occupied custom slots with a different base material, variant or tint. This ensures that the native importer sees the same material colors exported by Blender.

For direct voxel writes with Milestone 3 features, select all six files from the same tile folder: `Height.raw16`, `Colormap.raw24`, `Height.json`, `palette.json`, `Biome.raw8` and `Geology.json`. Legacy packages may omit the last two files and retain the former surface/rock-subsurface behavior. The companion writes 4-stud voxel channels, applies each biome's topsoil, subsoil, fractured-rock and bedrock depth bands, and writes liquid occupancy below sea level. Cave tunnel segments and junction chambers remove voxel occupancy; oriented cliff shelves add rock occupancy. The feature sidecars are validated before terrain writes and are bucketed by 128 × 128 pixel regions while processing chunks. It configures an additional custom slot only when the slot is empty; an occupied slot must exactly match the palette's base material, variant and color or the import stops with a conflict. Built-in material slots are resolved by their existing base material and are never overwritten. After writing, the plugin reads back five cells (four corners and the center) and verifies expected occupancy/material, including any cave or overhang feature affecting those samples. Large imports are streamed through bounded voxel-write blocks; working column data is limited to the active XY block rather than the full tile. There is no fixed total voxel-cell cap per tile. Heightmap/colormap imports remain surface-only and cannot encode caves or overhangs. Shared-edge portals connect cave segments across adjacent export tiles, and feature dimensions adapt to small valid tiles.

## Environment instance manifests

When environmental generation is enabled, every tile contains `Instances.json` and the package root contains `EnvironmentAssets.json`. The current per-tile schema is version 2 (the importer remains compatible with version 1) and records:

- Tile name, world origin and exact width/depth. The Studio companion checks these values against `Height.json` before placement.
- Required `asset_key` values, category counts, seed, scatter density and spacing, clustering scale, scale range and pre-budget candidate count.
- Stable placement IDs and Roblox world-space position, surface normal, yaw in radians, uniform scale, biome ID/name and sampled surface slope.

Candidate lattices are anchored to absolute world coordinates, not the tile origin. The same candidate retains its ID and transform when the export is partitioned into different tiles. A one-cell halo supplies the height, slope and biome context near the tile edge. Each candidate is included in exactly one tile's half-open bounds, avoiding duplicate placements along shared edges. A deterministic priority-hash budget is applied after candidates are generated; when a tile reaches that budget, changing tile size may change which candidates are retained.

`EnvironmentAssets.json` lists all supported template keys and identifies `ServerStorage/RBLXTerrainAssets` as the asset library. Add each required key as a direct child Model or BasePart. The companion validates all required assets before modifying Workspace, aligns the asset's local up axis to the sampled surface normal, applies seeded yaw and scale, anchors cloned parts and removes script descendants. It groups each imported tile under `Workspace/RBLX_Environment/<tile name>`. The generated folder is replaced on tile re-import only when it is marked as generated by the companion; other same-named folders are protected.

Environment placement is a separate Studio action and is not part of native Heightmap/Colormap import or voxel terrain writing. Select the six terrain files plus that same tile's `Instances.json`, then click **Place environment instances**. Placement supports cancellation and a single Undo operation. See `docs/ENVIRONMENT.md` for asset authoring and operational limits.

## Mesh route

Heightmaps represent one surface height at each X/Z coordinate. They cannot represent caves or overhangs. Use mesh chunks or the Studio companion direct voxel importer with the `Biome.raw8` and `Geology.json` sidecars for those features. Mesh chunk planning keeps each regular-grid patch below 20,000 triangles and no horizontal side above 2,048 studs. Mesh export preflight checks dimensions, triangle count, one material slot, object scale and rotation, and palette names.

The direct voxel companion source and build instructions are in `roblox-studio-plugin/`.


## Actual mesh chunk packages

The separate mesh route exports Blender chunk geometry instead of converting it into a heightmap. Run Create Roblox Mesh Chunks, then Export Roblox Mesh Package. The exporter reads each chunk object's current vertices and paint colors, so edits made to the chunk objects are included. It rejects non-grid topology, unapplied chunk rotation/scale and chunks exceeding 19,998 triangles or 2,048 horizontal studs.

Volumetric collision supports horizontal X/Z sculpting when the projected mesh remains covered and single-valued; the exporter rasterizes the triangles back to a regular collision grid and rejects folds, overlapping projections and holes. Manual cave graphs and chamber markers are also exported as collision voids. Use native voxel Terrain for arbitrary freeform underground topology.

The exporter checks native voxel Geology.json feature counts against Studio limits (96 cave segments, 64 chambers and 48 overhangs per tile) before writing the package. Manual cave features that exceed these limits must be split into separate exports or moved to the mesh collision route.

The package consists of MeshPackage.json, versioned mesh binaries and RGBA texture sidecars. Render mesh binaries use a 20-byte header, 23-byte vertex records (local float32 Roblox XYZ, sRGB uint8 RGB and normalized float32 UVs), and 12-byte triangle records. Collision binaries retain the 15-byte vertex format. Manifest version 3 carries render LODs, texture dimensions/format, effective collision voxel size/depth, per-chunk origins and collision-piece references. Versions 1 and 2 remain supported.

When enabled, chunks contain LOD0/LOD1/LOD2 grids at source strides 1/2/4. Each tier preserves the last grid row and column. Studio installs or updates a LocalScript under StarterPlayerScripts. When all three render meshes have been published and registered, the client creates only the active tier through AssetService and destroys the previous tier after a successful load. If any of the three render-mesh assets is unavailable, Studio retains all three render parts and switches local visibility. A missing albedo texture asset also requires this compatibility path. PBR image assets are optional; their absence falls back to color-atlas-only rendering without disabling asset-backed geometry LOD. Both modes use camera distance to each chunk's bounding sphere and configurable thresholds with hysteresis. Roblox Automatic/Performance MeshPart render fidelity remains an additional engine-managed optimization. Version-1 packages retain the legacy package-wide tier selector.

Collision is a separate sampled signed-distance volume built from the edited heightfield. It closes the terrain top, bottom and four sides, subtracts generated cave tunnel capsules and chambers (including generated entrance shafts), and unions generated cliff shelves/overhangs. The extracted closed surface is split into one or more collision MeshPart payloads under per-mesh limits. Its voxel size adapts upward to the source mesh spacing (capped at 128 studs) so it does not oversample geometry the source mesh cannot represent; the effective step is recorded in the manifest. A per-chunk 1.5-million-point field budget bounds memory. Collision remains active independently of whichever render LOD is visible; visible render MeshParts have CanCollide and CanTouch disabled.

This is a sampled heightfield volume. Horizontal sculpting is supported when the projected surface remains single-valued, and manually authored cave graphs and chambers are included in the collision voids. Arbitrary multi-valued freeform underground topology still requires native voxel Terrain. Roblox collision fidelity remains approximate, not exact triangle physics; multi-piece boundaries and cave passages must be accepted in a real Studio/playtest session.

Studio imports the mesh package by selecting MeshPackage.json, every referenced .meshbin file and every referenced .rgba texture sidecar. It creates objects beneath Workspace/RBLX_TerrainMeshes/<source name>. The package replacement is protected by a generated-folder marker, creation is batched and cancellable, and one Studio Undo reverts the package placement. MeshPart generation uses AssetService EditableMesh APIs. Standard Studio plugin edit mode can normally use them; Team Create or in-experience use may require Mesh & Image API permissions.

For persistent reuse, click **Publish/update persistent mesh assets** after loading a package. The Studio companion publishes each render LOD and collision piece as a Mesh asset, creates new assets or versions already registered assets, and saves asset IDs as StringValues under ReplicatedStorage/RBLXTerrainMeshAssets/<package>. Save the place to retain this registry. Publishing is separate from placement and is never automatic. The implementation uses AssetService:CreateAssetAsync() and CreateAssetVersionAsync(), which currently require the applicable asset-creation capability/permissions and a locally loaded Studio plugin. A failed or partial operation reports its state; successfully uploaded inventory assets cannot be deleted through place Undo. When the registered asset is inaccessible to the experience owner or fails to load, placement falls back to the package's local binary payload.


## Unified world export, diagnostics and handoff

Use **Output & Roblox Export → Preview Roblox World Export** before producing a package. The preview computes the same balanced 4-stud tile layout used by the exporter, creates a wireframe footprint for every tile in the viewport, and lists each tile's dimensions and world-space center. The All / None / Invert controls and individual checkboxes determine which tiles are written. Rebuilding the preview preserves tile choices when tile identities remain unchanged. Changing world width/depth, origin, tile size or the global environment-halo setting invalidates the selection so it cannot silently apply to a different grid.

Choose **Export Complete Roblox World Package** to write the selected tiles. A partial tile selection is supported for incremental work, but the package is explicitly marked partial_export, lists every expected and intentionally unselected tile, and reports a PARTIAL status. Do not treat a partial package as a complete world replacement in Studio.

### Region-specific export policy

Each enabled World Designer region now has three export controls:

- **Export Caves & Overhangs** includes or excludes generated cave networks, chambers and cliff shelves for tiles intersecting that region.
- **Export Environment** includes or excludes per-tile Instances.json placements in those tiles.
- **Export Water Features** includes or excludes region-associated water meshes.

Tile-level cave and environment policy is selected from the highest-priority overlapping region. Region overlap uses the polygon's conservative world-space bounding box, so a tile that touches a region's bounding box receives that region's policy even when the tile only clips a corner of the actual polygon. Water objects use their assigned region when one exists; otherwise their world-space bounds are matched against the region bounds and the highest-priority overlap supplies the policy. Global export toggles still apply. Export-only flags do not invalidate or regenerate the procedural terrain field.

### Automated package checks

The exporter validates the generated package before reporting success. It identifies missing expected tiles, duplicate names or row/column positions, unexpected tiles, changed tile dimensions or origins, absent files, incorrect raw stream lengths, incorrect PNG dimensions/bit depth/color encoding, inconsistent Height.json metadata, malformed Geology.json and tile-mismatched Instances.json. It also validates referenced hydrology mesh headers and byte lengths.

When a MeshChunks/MeshPackage.json is present under the export root, validation checks render LOD binaries, RGBA color/PBR textures, collision piece counts, binary versions and byte lengths, per-mesh triangle/vertex limits and aggregate mesh/texture budgets. Collision volume extraction itself validates the generated watertight pieces before writing. The separate mesh route remains an authored MeshPart workflow; the unified native Terrain operation does not regenerate MeshChunks from the source heightfield.

The material preflight compares configured stock material RGB values with the project's Roblox material palette and validates custom slots in the Expanded Terrain range (23–63). A custom slot palette produces a warning that Expanded Terrain must be enabled in the destination Studio place. The material report distinguishes errors from configuration warnings; resolve errors before exporting.

### Estimates and generated files

The preview reports a planning estimate for uncompressed terrain raster streams, PNG working data, per-tile sidecar allowance and peak active-tile working memory. It accounts for the selected NumPy or pure-Python calculation path and the terrain/environment halo. This is a conservative planning estimate, not an exact Blender allocator measurement or a prediction of compressed PNG size. Water mesh payload bytes are added after the actual water geometry has been written.

A successful complete export writes:

- **package.json** — terrain tile manifest, expected/selected grid, feature settings and estimate.
- **ExportReport.json** and **ExportReport.txt** — validation status, diagnostics, checked files, feature summary and export estimates.
- **StudioHandoff.json** — expected/exported tile coverage, tile file selections, native terrain import order, environment placement information, and optional paths for water and existing MeshPart packages.
- **Hydrology/MeshPackage.json** and its referenced Water mesh files, when supported water geometry is present.
- Per-tile **Geology.json** (caves/chambers/overhangs/strata) and optional **Instances.json** (environment placement).

The handoff manifest describes the order and files needed by the Studio companion. It does not bypass Studio's import permissions or turn multiple Terrain/mesh placement operations into one atomic Roblox Studio transaction. Native terrain, water meshes and environment instances remain distinct import actions in Studio so each can be validated and undone safely.

## Surface materials and native voxel resolution

Automatic surface composition is evaluated from the tile halo heightfield and morphology so neighboring tiles share climate, snow, slope, aspect, curvature and world-noise samples. The surface solver returns two material palette IDs and a continuous weight, plus soil, erosion, vegetation, water-influence and geology fields.

The native Terrain colormap remains restricted to exact RGB entries from the active palette. The exporter therefore uses deterministic absolute-world-coordinate dithering between the primary and secondary material keys at the existing 4-stud material pixel spacing. It does not write blended or interpolated RGB colors into Colormap.png or Colormap.raw24. Hand-painted samples override this automatic result; unchanged automatic samples retain generated blend/dither behavior.

The native terrain surface still inherits Roblox's 4 × 4 × 4 stud voxel grid. Smoother occupancy does not provide arbitrary geometric resolution. Use the custom mesh route for high-control cliffs, overhangs, layered outcrops, detailed debris fans and other features that need geometry beyond the voxel grid.

Expanded Terrain must be enabled in Studio before using additional terrain material slots or MaterialVariants. Custom slots remain limited to the add-on's validated slot range (23–63) and are configured only when the target slots are available. Verify the package's exact palette snapshot and the Studio companion's material compatibility report before applying a tile.


## Manifest-driven Studio world import (StudioHandoff v2)

The root StudioHandoff.json now describes one complete import rather than a list of unrelated manual actions. The exporter writes a flat, uniquely named StudioImport_* payload file for every tile dependency and every referenced mesh package file. This is deliberate: Studio's file picker returns File instances by basename, not a navigable directory tree, so the root handoff plus its staged aliases must be selected together.

1. Export the complete world and run **Validate Existing Export Package**. The handoff is importable only when the package audit is valid and all expected tiles are selected.
2. In the RBLX Terrain Studio companion, click **Import complete world from StudioHandoff.json**. Select the root StudioHandoff.json and every filename listed by studio_import_files in the same multi-file picker operation. Do not rename the staged files.
3. The plugin validates the handoff version, complete rectangular row/column grid, unique dependencies, tile metadata and raw payload dimensions, material palette, geology data, neighboring-tile report, water and MeshPart packages, environment templates, target grid alignment and replacement destinations before the first Terrain write.
4. It imports native voxel Terrain tile-by-tile, then places the matching environment instances, hydrology meshes (rivers, lake surfaces, waterfalls and runoff), and optional custom MeshPart chunks. Each Terrain tile is read back at its unique corner and center sample locations before the import continues.
5. Progress is reported during preflight and bounded Terrain/mesh/environment batches. **Cancel** stops at the next safe operation boundary. A preflight failure makes no changes; an import failure or cancellation records the partial work as one Studio Undo action.

### Destination safety and large worlds

Native Terrain imports are recorded in Workspace/RBLX_Terrain_ImportRegistry with their exact 4-stud-aligned bounds and package ID. Re-import is permitted only for a registered tile with the same name and exact bounds. A new unregistered tile is checked for existing non-Air Terrain before writing; overlapping or differently sized registered regions are rejected. Use the original tile grid when updating an imported world. Repartitioning a registered world requires undoing/removing its old Terrain first.

The importer writes in blocks of at most 1,000,000 voxels, below Roblox's documented 4,194,304-voxel maximum for each Terrain API operation. All ReadVoxels/WriteVoxelChannels regions use resolution 4 and grid-aligned bounds. Exported terrain tile raster axes remain capped at 4,096 samples.

For a first import whose target region contains more than 4,194,304 total voxels, the plugin cannot afford to read every voxel to prove that the destination is empty. After independently verifying that the entire target region is empty, an operator may set the Workspace attribute RBLXTerrainAllowUnregisteredTerrainWrite to true and retry. This is an explicit trust-based bypass of the empty-region scan, not an automatic emptiness check. Remove/disable the attribute after the first successful import; subsequent replacements of the same registered tile use the exact-bounds registry and do not need the bypass. Never enable it over terrain that must be preserved.

Studio's multi-file picker rejects a selection if any individual file exceeds 100 MB. The exporter keeps each tile's staged raw stream below that per-file bound at the 4,096-pixel tile limit. The mesh importer also enforces its existing 128 MiB mesh / 64 MiB texture package budgets; split oversized mesh packages before handoff. Environment geometry is not embedded in the handoff: the destination place must contain the referenced authored Model/BasePart templates under ServerStorage/RBLXTerrainAssets.

### Export-time tile continuity report

Before import, the package audit compares every adjacent tile pair in the selected export:

- shared world-space tile extents and row/column adjacency;
- neighboring height samples using the shared, fixed elevation mapping (extreme steps are errors; large local steps are warnings);
- material RGB and biome ID border differences (diagnostics, since a real material/biome boundary may cross a tile edge);
- cave portal counts and matching network/world-space positions;
- water mesh binary integrity plus exact shared boundary edges between nearby chunks of the same reach/lake feature;
- mesh collision binary/piece integrity and the aligned native Terrain sample boundary.

The report intentionally does not claim to prove Roblox physics contact or every water-to-bank/junction connection. Those require the Studio visual, walk/raycast and save/reopen acceptance checks in docs/STUDIO_VALIDATION.md. A legitimate material/biome transition is reported as a warning rather than being treated as corrupt geometry.


## Streaming-thickness diagnostics

`ExportReport.json`, `ExportReport.txt` and `StudioHandoff.json` include a `streaming_integrity` report. It checks authored overhang thickness and samples cave roof cover against the exported 16-bit height field. Features below 64 studs (16 native 4-stud voxels) are listed as warnings with tile, feature ID, measured thickness, voxel equivalent and risk band. These warnings do not invalidate the package automatically because actual visibility depends on the client streaming configuration. Use the low-end client and tile-boundary acceptance matrix in `docs/STUDIO_VALIDATION.md` before release.
