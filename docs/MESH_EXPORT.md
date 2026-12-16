# Mesh chunk export and world optimization

Milestone 5 adds a real geometry path alongside the existing Roblox Terrain heightmap/voxel path. It exports the actual Blender chunk meshes as independent Roblox MeshPart payloads, then lets the Studio companion construct anchored MeshParts from EditableMesh data.

## Blender export

1. Generate a regular terrain mesh.
2. Choose Create Roblox Mesh Chunks. Each patch shares its original boundary vertices with its neighbors and remains within the 19,998 triangle and 2,048-stud horizontal-side limits.
3. Sculpt the chunk objects as needed. Mesh export reads the chunk objects themselves, not the procedural heightfield, so vertex edits after chunking are retained.
4. Choose the Mesh chunk optimization settings and click Export Roblox Mesh Package.
5. Keep MeshPackage.json and every .meshbin file together. The package records world-space chunk origins, bounds, per-LOD payloads, collision payloads, triangle and vertex counts, and render settings.

The binary format is versioned and little-endian. A 20-byte header is followed by 15-byte vertex records (float32 local Roblox X/Y/Z plus uint8 sRGB red/green/blue) and 12-byte triangle records (three uint32 zero-based indices). The exporter reverses surface winding during Blender-to-Roblox axis mapping so front faces point toward positive Roblox Y.

## Render LOD and collision

When Export three mesh LOD tiers is enabled, each chunk includes:
- LOD 0: every source grid sample.
- LOD 1: every second sample.
- LOD 2: every fourth sample.

Each reduced grid retains the last row and column even when the grid dimensions are not divisible by the stride, preserving the patch boundary. The Studio companion can select one tier for the whole package. It does not dynamically switch among these three exported payloads by camera distance. When instance streaming is enabled, the companion also sets Model SLIM on individual chunk models as an additional Roblox far-field representation.

The collision proxy is an independent, decimated copy of the surface mesh. Its stride is configurable (default 4). It is invisible, anchored, queryable and collidable; the visible terrain mesh has collision and touch disabled. Collision fidelity can be Box, Hull, Default or PreciseConvexDecomposition. The proxy is an approximate surface collision shape, not a watertight volumetric shell, cave collider or exact copy of the render mesh. The collision option can be disabled in Blender or at import time.

Render fidelity supports Roblox Automatic or Performance. Performance is the default for large static terrain. Cast-shadow output is configurable. Studio placement is batched and cancellable, and the entire package import is one ChangeHistoryService Undo recording.

## Studio requirements and limits

The companion uses AssetService:CreateEditableMesh(), EditableMesh batch APIs, AssetService:CreateDataModelContentAsync() when available, and AssetService:CreateMeshPartAsync(); it does not assign a MeshPart MeshId. Batched vertex, face and corner-color creation reduces the number of API calls for each chunk. Standard Studio plugin edit mode can use EditableMesh without enabling the published-experience API toggle; Team Create and in-experience use may require Allow Mesh & Image APIs. When the static-content conversion API is available, the importer bakes each mesh into DataModel-scoped opaque Content and destroys the editable copy. Older Studio builds fall back to EditableMesh-backed content retained for the Studio session. The importer validates every binary payload before modifying Workspace and enforces the per-chunk mesh limits.

In Studio, select MeshPackage.json and every .meshbin file using Select mesh chunk package files, set the LOD tier, collision toggle/fidelity and batch size, then click Place mesh chunks. Output is grouped under Workspace/RBLX_TerrainMeshes/<source name>/Chunk_####. Re-import replaces only a prior plugin-generated package folder; a same-named unmarked folder is protected.

The geometry is created as MeshParts in the current Studio DataModel. Static opaque content is DataModel-scoped, not a permanent asset-library upload; verify save/reopen behavior in the target Studio build before treating it as a final place-delivery artifact. This workflow does not upload/publish mesh assets to Roblox's asset inventory, generate UV textures or author artist-quality materials. Vertex color is transferred from RBLX_MaterialPaint using the active palette's exact sRGB keys.

## Performance guidance

Use fewer triangles per visible chunk than the hard cap where practical. Keep chunks geographically bounded; don't combine a whole continent into one mesh/model. Prefer Performance render fidelity, modest collision fidelity and coarser collision stride for distant terrain. Disable collisions on decorative or non-walkable chunks. Keep the visible render and collision proxy as separate MeshParts so gameplay raycasts can use the simplified collision surface without requiring the full render geometry.

The heightmap/voxel workflow remains the recommended route when native Terrain behavior, voxel caves, strata, overhang occupancy, or large streaming Terrain systems are required. Mesh chunks are a separate alternative for editable custom terrain geometry.
