# Mesh chunk export and world optimization

Milestone 5.2 hardens closed collision export, supports optional custom camera-distance LOD, native chunk streaming, manual authoring inputs and UV-enabled Roblox mesh assets. The package manifest is version 2; the Studio companion continues to accept version 1 packages for backward compatibility.

## Blender export

1. Generate a regular terrain mesh.
2. Choose **Create Roblox Mesh Chunks**. Each patch retains shared border samples and stays within the 19,998-triangle and 2,048-stud horizontal-side limits.
3. Sculpt the chunk objects as needed. Vertical and horizontal vertex movement is preserved by the render mesh. With collision enabled, the exporter builds a BVH from the deformed surface and samples its upper envelope onto the signed-distance grid. The source must retain its regular grid topology and a continuous surface that can be sampled vertically; arbitrary underground mesh cavities and strongly folded surfaces are not reconstructed.
4. By default, export one render mesh per chunk with Roblox Automatic render fidelity. Enable custom three-tier meshes only when their extra memory cost is acceptable. Configure optional UV texture settings and volumetric collision, then choose **Export Roblox Mesh Package**.
5. Keep `MeshPackage.json` and every referenced `.meshbin` file together. Version-2 binaries have a 20-byte header, 23-byte vertex records (float32 local Roblox X/Y/Z, uint8 sRGB RGB and two float32 UV coordinates), and 12-byte triangle records (three uint32 zero-based indices). Version-1 binaries remain readable.

The exporter validates regular-grid topology and transforms before writing the package. LOD meshes retain the last row and column even when the source sample count is not divisible by the reduction stride. UVs are world-aligned X/Z coordinates divided by the configured repeat size, maintaining phase across adjacent chunks. An optional Roblox image asset ID applies a preuploaded image texture to every render LOD; image creation and upload remain external to this package.

## Render LOD and streaming

The memory-efficient default exports one High render mesh per chunk. With **Custom three-tier LOD meshes** disabled, Roblox Automatic MeshPart render fidelity and engine SLIM (when instance streaming is enabled) provide native distance-based render optimization without placing three custom render MeshParts per chunk.

When **Export custom three-tier LOD meshes** is enabled, every chunk exports:
- LOD 0: full grid resolution.
- LOD 1: every second source sample.
- LOD 2: every fourth source sample.

The Studio companion creates all three render MeshParts per chunk. It requires the standard `StarterPlayer.StarterPlayerScripts` container to exist, then inserts or updates the generated `RBLXTerrainMeshLODController` LocalScript and tags each chunk model for local camera-distance evaluation. The controller measures distance from the camera to the chunk's bounding sphere, then switches the visible tier using `LocalTransparencyModifier`. It evaluates at 5 updates per second by default and uses hysteresis to avoid rapid switching around thresholds.

For optional custom three-tier mode, default transitions are High → Medium at 600 studs and Medium → Low at 1,600 studs, with 100 studs of hysteresis. The Blender controls allow these thresholds to be changed; the low threshold must exceed the medium threshold. Single-tier mode does not install the custom controller and uses native Roblox Automatic fidelity.

All three custom MeshParts remain present while a custom-tier chunk is streamed to a client. The importer marks chunk models Atomic and sets Model.LevelOfDetail to SLIM when Workspace.StreamingEnabled is true, allowing the engine to stream complete chunks out and render a distant composite. Streaming must be enabled in the place; with streaming disabled, all chunk instances and all custom LOD variants remain loaded. For the default single-tier mode, only the High mesh is placed, with RenderFidelity.Automatic and engine SLIM. Version 1 packages retain their legacy package-wide tier selector.

## Watertight terrain, cave and overhang collision

The collision exporter now evaluates a 3D signed-distance volume from the edited chunk heightfield. It extracts a closed surface around the terrain solid, including the top, bottom and four chunk sides, using marching tetrahedra. This removes the previous zero-thickness surface-proxy limitation.

The volume incorporates generated and authored geology descriptors:
- Generated cave networks become carved capsule tunnels; a generated entrance shaft connects each network to its terrain surface. Marked Blender 3D Curves become authored centerline tunnels, clipped to tile/chunk bounds with interpolated endpoints.
- Cave chambers are subtracted as spherical volumes.
- Cliff shelves/overhangs are unioned into the collision solid as oriented volumes.

Each chunk exports one individually closed collision MeshPart. The exporter validates that every undirected edge belongs to exactly two oppositely wound triangles. It no longer splits the boundary surface into arbitrary open fragments or caps artificial cuts across cave paths. Collision parts are invisible, anchored and collidable; visible LOD parts have collision and touch disabled. Collision remains active regardless of which render LOD is visible.

**Collision Volume Voxel Size** is the minimum extraction interval (default 16 studs). The exporter adapts it to the chunk's source X/Z sample spacing, up to 128 studs, so collision sampling does not needlessly exceed the source mesh detail. The effective interval is recorded per chunk in MeshPackage.json. **Collision Volume Bottom Depth** controls how far the solid extends below the lowest terrain sample (default 256 studs). The extractor caps each chunk's signed-field grid at 1.5 million sample points. It retries at progressively coarser intervals (up to 128 studs) when the result would exceed Roblox's 19,998-triangle or 30,000-vertex limit. If the limits still cannot be met, export stops before package files are written and asks for a smaller terrain chunk or reduced bottom depth. Horizontal vertex displacement is supported by resampling the actual upper surface through a BVH; export rejects only degenerate footprints, missed vertical samples and source topology incompatible with the grid LOD pipeline.

This is a volume derived from the sampled upper surface and generated/authored cave descriptors, not a watertight reconstruction of arbitrary manually sculpted underground cavities. Authored cave tunnels are provided by marked 3D Curve centerlines; a dedicated node graph for branching chambers and freeform underground editing is not included. Roblox still approximates MeshPart collision according to the selected fidelity; PreciseConvexDecomposition is not an exact triangle-for-triangle physics surface. The volume improves closed boundaries and cave passage geometry, but cannot guarantee exact collision for every concave shape.

## Persistent Roblox mesh assets

The Studio companion separates asset publishing from placement:

1. Select the version 2 package and its referenced binary files.
2. Enter an asset-name prefix and choose User or Group ownership. Leave Creator ID blank for the logged-in Studio user, or enter a group/user ID as appropriate.
3. Click **Publish/update persistent mesh assets**. The plugin uploads the selected render tier(s) and the per-chunk collision mesh, creates new Mesh assets when no registry entry exists, and creates a new version for an existing registered asset.
4. The returned asset IDs are stored as StringValues under `ReplicatedStorage/RBLXTerrainMeshAssets/<package>`. Save the place to preserve the registry.
5. Click **Place mesh chunks**. The importer uses registered asset IDs when available and falls back to the package binaries when an asset is not registered or cannot be loaded.

Publishing is an explicit operation; importing or placing a package does not upload assets. The companion must be installed as a locally loaded Studio plugin (not only loaded from the Creator Store) for these APIs. The current compatibility path uses `AssetService:CreateAssetAsync()` and `CreateAssetVersionAsync()` with the `AssetCreateUpdate` capability. Roblox currently documents restrictions for these methods: they must be called from a locally loaded Studio plugin, and Studio asset-publishing beta/permission availability can affect whether a publish succeeds. The companion catches API failures and preserves the successful IDs in the place registry. If an upload fails partway through, already-uploaded assets remain in the creator inventory even if the place changes are undone. Studio Undo only reverts the local registry changes; it cannot delete uploaded inventory assets.

Asset ownership and sharing still apply when a place later loads the persistent mesh IDs. Keep the registry folder with the place and ensure the experience owner can use the published assets.

## Studio import and limits

Select `MeshPackage.json` and every referenced `.meshbin` file using **Select mesh chunk package files**. Choose collision enable/disable and fidelity, then click **Place mesh chunks with dynamic LOD**. The importer validates the manifest and every binary payload before modifying Workspace, creates chunks under `Workspace/RBLX_TerrainMeshes/<source name>/Chunk_####`, and records placement as one cancellable Studio Undo action.

The plugin only replaces a prior package folder marked as generated by RBLX Terrain. It also only updates its own generated LOD controller and registry containers; same-named unmarked user objects are protected. Asset publishing has its own explicit button and a separate undo recording for local registry changes.

## Render and physics settings

Render fidelity supports Roblox `Automatic` or `Performance`. Automatic is the default for engine-managed distance-based rendering. Cast-shadow output is configurable. Collision fidelity supports Box, Hull, Default or PreciseConvexDecomposition; choose based on gameplay need and physics cost. Decorative/non-walkable chunks can disable collision at export or import time.

## Performance guidance

Keep chunks geographically bounded and avoid using maximum triangle counts as a target. A custom three-tier package contains three render MeshParts per chunk plus the independent collision mesh; the default single-tier package uses one render mesh per chunk. Enable custom tiers only when the extra instance and mesh-memory budget is acceptable. Use the coarsest collision voxel size that preserves the needed walkable/cave geometry. For large worlds, enable Workspace.StreamingEnabled before publishing, keep chunk extents spatially bounded, and profile client part counts, draw calls, collision cost and memory in a running experience.

The native Terrain/voxel workflow remains the recommended route when Roblox Terrain streaming, voxel material behavior or complex cave topology is the priority. Mesh chunks are an alternative for editable custom terrain geometry.
