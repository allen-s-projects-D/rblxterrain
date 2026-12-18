# Mesh chunk export and world optimization

The mesh path supports camera-distance LOD, volumetric collision meshes and reusable Roblox mesh assets. The current mesh package manifest is version 3; the Studio companion continues to accept version 1 and 2 packages for backward compatibility.

## Blender export

1. Generate a regular terrain mesh.
2. Choose **Create Roblox Mesh Chunks**. Each patch retains shared border samples and stays within the 19,998-triangle and 2,048-stud horizontal-side limits.
3. Sculpt the chunk objects as needed. Vertical and horizontal edits are carried into render output. Collision rasterizes the edited X/Z surface back onto a regular grid; it rejects holes, folds and overlapping projections because the volume model requires one elevation per X/Z coordinate. Use native voxel Terrain for arbitrary underground caves or freeform overhang meshes.
4. Configure the render LOD distances and volumetric collision settings, then choose **Export Roblox Mesh Package**.
5. Keep `MeshPackage.json`, every referenced `.meshbin` file and all color/PBR `.rgba` sidecars together. Every chunk contains an albedo atlas plus aligned tangent-space normal, roughness and metalness maps. Render binaries use a 20-byte header, 23-byte vertex records (float32 local Roblox X/Y/Z, uint8 sRGB RGB and float32 UV), and 12-byte triangle records. Collision binaries retain 15-byte vertex records.

The exporter validates regular-grid topology and transforms before writing the package. It copies the active Blender UV map into each chunk and preserves face-corner UV seams by splitting render vertices. Every LOD retains the last row and column even when the source sample count is not divisible by the reduction stride. Ordinary image UVs must be finite and within 0..1. File-backed UDIM images may use UV tiles outside 0..1 and are packed into a bounded shared atlas during export.

## Authored UV maps and texture images

The active UV map on the source terrain is copied into every generated mesh chunk. The exporter reads face-corner UVs and splits render vertices when neighboring faces assign different coordinates to a shared terrain point. This preserves seams and UV islands across High/Medium/Low LODs. Reduced LODs sample each coarse cell's corner UV from the source faces inside that cell. Ordinary images use normalized 0..1 UVs. File-backed UDIM tiles are packed into one bounded normalized atlas, and source UVs are remapped while preserving face-corner seams.

The active UV map controls all per-chunk texture images. An optional authored albedo image replaces the generated color atlas. Up to seven additional albedo overlays (eight authored layers total) can be blended over the base using optional grayscale masks and independent opacity settings; compositing is performed in linear light. Optional tangent-normal, roughness and metalness images replace their generated maps independently. Each PBR map also accepts up to three ordered masked overlays with independent opacity; scalar maps blend their grayscale values, while tangent normals are decoded, interpolated and renormalized after every layer. Images are resampled to the atlas dimensions recorded in the package. Blender albedo pixels are treated as scene-linear and converted to sRGB; PBR data images must be marked Non-Color. Normal maps must use Roblox's OpenGL tangent-space convention. Roughness and metalness read the red channel as grayscale. Unassigned images use the existing generated paint/palette/PBR bake.

### File-backed UDIM support

- Set the Blender image source to Tiled and save the image tiles as external files with a <UDIM> token in the image filepath (for example terrain_albedo.<UDIM>.png).
- Assign the same UDIM tile-number set and tile layout to every authored albedo, mask and PBR image in the export. Mixed ordinary and tiled authored images are rejected because their UV domains would not align.
- The exporter reads each tile as a temporary ordinary Blender image, resamples it, and packs it into a single per-chunk atlas. The complete atlas is limited to 256 pixels per side; larger tile grids reduce each tile's cell resolution to fit.
- UV islands are remapped from UDIM coordinates into the packed atlas while preserving face-corner seams across all render LODs. UVs that reference a missing tile are rejected.
- Each output sidecar remains one RGBA8 image per material map, so the Roblox package format and Studio importer do not need a separate UDIM runtime format.

The Free Albedo Brush paints arbitrary RGB into the base-color field for MeshPart export. Native Terrain still uses the exact Roblox material palette and cannot retain arbitrary per-pixel RGB.

## Palette-driven PBR maps

Every version-3 chunk contains four aligned RGBA8 images: color, tangent-space normal, roughness and metalness. The normal map follows Roblox's OpenGL tangent-space convention, with neutral RGB `(127,127,255)`; UV U follows +world X and UV V follows -world Z. Procedural micro-relief is deterministic in world coordinates so shared chunk-border samples receive the same pattern. Roughness and metalness are palette-driven grayscale maps. Stock terrain materials use conservative non-metallic defaults. Custom palette entries may override `pbr.roughness`, `pbr.metalness` and `pbr.normal_strength` with values from 0 to 1. For example, a custom palette material can include:

```json
{
  "name": "WeatheredIron",
  "rgb": [92, 96, 101],
  "pbr": {
    "roughness": 0.72,
    "metalness": 0.86,
    "normal_strength": 0.48
  }
}
```

Omitting `pbr` uses the stock material defaults or the generic non-metallic fallback for a new custom material.

Optional authored images can be assigned in **Output & Roblox Export**. The authored albedo image replaces the vertex-color atlas; up to seven albedo overlays can be composited over it using optional grayscale masks and independent opacity settings. Tangent-normal, roughness and metalness images independently replace their generated counterparts and each accepts up to three ordered masked overlays. All maps are resampled to the same chunk atlas dimensions. Albedo is read from Blender scene-linear pixels and encoded to sRGB. PBR images are data textures: set them to Non-Color; normal images must use Roblox OpenGL tangent-space convention; roughness and metalness use the red channel as grayscale. Unassigned maps retain the generated paint/palette output.

Palette defaults initialize an independent `RBLX_PBRPaint` point-color layer on every generated terrain mesh. Click **Use PBR Paint Layer** and paint in Vertex Paint Mode to override roughness (R), metalness (G) and normal strength (B) independently of the albedo material. The layer is copied into mesh chunks and its manual edits are preserved when compatible terrain is regenerated. Its channels are normalized 0–1 values; the extension converts them into the roughness/metalness maps and the amplitude of the deterministic tangent-space normal map. Older meshes without this attribute continue to use palette-derived PBR settings. All maps must have identical dimensions and valid RGBA8 byte lengths. Albedo and PBR maps share the 64 MiB texture-sidecar and 128 MiB complete-package budgets. Publish the color and all three PBR maps as persistent Roblox Image assets before placing the package to get a full `SurfaceAppearance`. During Studio import the companion writes the published asset URIs into the place-persistent `SurfaceAppearance.*Content` properties. During client-side LOD replacement, the controller first tries the optional mixed-content Asset ID path; when that Studio feature is not enabled/available, it loads each asset into a client-side `EditableImage` with `AssetService:CreateEditableImageAsync` and passes `Content.fromObject` maps to `CreateSurfaceAppearanceAsync`, using the stable EditableImage-only API. The client caches these images per streamed chunk and releases them when the chunk streams out. If any PBR image is missing from the registry or cannot be loaded, the importer deliberately falls back to the color atlas only. For the runtime EditableImage fallback, image assets must be owned by, or associated with, the experience creator so `AssetService:CreateEditableImageAsync` can read them. Artist UV islands/seams and authored base-color/PBR maps are supported on the regular heightfield topology. Albedo supports one base image plus seven masked overlays; each of the three PBR maps supports up to three ordered masked overlays. UDIM images are packed from external tile files into a normalized atlas of at most 256 pixels per side. The package still publishes one image sidecar per map; multi-resolution texture streaming and per-map texture sets remain outside the current package format.

## Camera-distance render LOD

When **Export three mesh LOD tiers** is enabled, every chunk exports:
- LOD 0: full grid resolution.
- LOD 1: every second source sample.
- LOD 2: every fourth source sample.

The Studio companion uses the standard `StarterPlayer.StarterPlayerScripts` container and inserts or updates the generated `RBLXTerrainMeshLODController` LocalScript. Each chunk is tagged for local camera-distance evaluation. The controller measures distance from the camera to the chunk's bounding sphere, then switches the visible tier using `LocalTransparencyModifier`. It evaluates at 5 updates per second by default and uses hysteresis to avoid rapid switching around thresholds.

Default transitions are High → Medium at 600 studs and Medium → Low at 1,600 studs, with 100 studs of hysteresis on each transition. The Blender controls allow these thresholds to be changed. The low threshold must be greater than the medium threshold.

Three-tier export is opt-in and is disabled by default. Asset-backed camera-distance LOD requires all three render-mesh assets and, when an albedo atlas exists, its registered image asset. The importer places only LOD 0 initially; the client creates the requested tier from its asset ID at a distance threshold, then destroys the previous tier, keeping one render MeshPart active per chunk. A failed load preserves the previous tier. If the complete render-mesh/albedo registry is unavailable, the importer creates only LOD 0 and uses Roblox `RenderFidelity.Automatic`; unused LOD 1/2 meshes are not instantiated, and no custom distance controller is attached to that chunk. This keeps the compatibility path to one render mesh rather than three resident meshes. PBR images are optional: when the render-mesh/albedo assets are registered but one or more PBR images are not, camera-distance LOD remains asset-backed and the client uses the color atlas without SurfaceAppearance. Version 1 packages retain their legacy package-wide tier selector.

Every imported chunk is configured with `ModelStreamingMode.Atomic`, so its render MeshParts and collision proxies stream into and out of the client together when `Workspace.StreamingEnabled` is enabled. Single-tier and legacy chunks also use Roblox `ModelLevelOfDetail.SLIM` for distant static rendering; dynamic camera-distance packages use their own controller instead. SLIM is a rendering optimization, not collision or raycast geometry. With instance streaming disabled, chunks remain resident in the client DataModel.

## Watertight terrain, cave and overhang collision

The collision exporter now evaluates a 3D signed-distance volume from the edited chunk heightfield. It extracts a closed surface around the terrain solid, including the top, bottom and four chunk sides, using marching tetrahedra. This removes the previous zero-thickness surface-proxy limitation.

The volume also incorporates the generated geology descriptors:
- Cave networks become carved capsule tunnels; a generated entrance shaft connects each network to its terrain surface.
- Cave chambers are subtracted as spherical volumes.
- Cliff shelves/overhangs are unioned into the collision solid as oriented volumes.

The closed collision surface is spatially partitioned at signed-field planes. Each partition is capped before extraction, so each exported MeshPart is independently watertight and validated against the vertex/triangle limits. The importer caps the package at 128 collision pieces per chunk. Roblox still cooks each MeshPart with the selected approximate collision fidelity, so seam contact and cave passages require Studio/runtime acceptance checks. Collision parts are invisible, anchored and collidable; visible LOD parts have collision and touch disabled. Collision remains active regardless of which render LOD is visible.

**Collision Volume Voxel Size** is the minimum extraction interval (default 16 studs). The exporter adapts it to the chunk's source X/Z sample spacing, up to 128 studs, so collision sampling does not needlessly exceed the source mesh detail. The effective interval is recorded per chunk in MeshPackage.json. **Collision Volume Bottom Depth** controls how far the solid extends below the lowest terrain sample (default 256 studs). The extractor caps each chunk's signed-field grid at 1.5 million sample points to bound Blender memory use. If a chunk exceeds the cap, increase voxel size or reduce bottom depth and export again. Horizontal vertex movement is supported when the edited surface remains fully covered and single-valued in X/Z. The exporter rasterizes the projected triangles onto a regular collision grid; it rejects folds, overlapping projections and uncovered samples. Use the native voxel route for arbitrary sculpted caves and overhangs.

This is a volume derived from a single-valued heightfield plus generated or manually authored cave/chamber/overhang descriptors, not a reconstruction of arbitrary freeform underground topology. A custom mesh edited into a cave or overhang that has no corresponding descriptor will not automatically become a carved collision feature. Roblox still approximates MeshPart collision according to the selected fidelity; PreciseConvexDecomposition is not an exact triangle-for-triangle physics surface. The volume improves closed boundaries and cave passage geometry, but cannot guarantee exact collision for every concave shape.

### Authored freeform collision meshes

For underground caves, arches, tunnels or irregular overhang solids, create a separate Blender mesh object for each authored collision volume and set its custom Boolean property `rblxterrain_collision_source` to true (for example, in the Blender Python Console: `bpy.context.object["rblxterrain_collision_source"] = True`). The exporter transforms that mesh into Roblox coordinates and adds it as an independent collision MeshPart alongside the generated terrain volume. The source must be finite, consistently wound, closed and watertight; open boundaries, duplicate/non-manifold edges and degenerate triangles are rejected. The object must fit entirely inside one terrain mesh chunk in X/Z; split it into separate closed volumes before export if it crosses a chunk boundary. Each source is limited to 30,000 vertices, 19,998 triangles and the chunk's 128-piece collision limit. The validator does not detect self-intersections, so inspect complex volumes in Blender and test collision in Studio. Leave the render terrain mesh unchanged; this feature adds collision geometry rather than attempting to infer a cave from arbitrary edits to the heightfield.

## Persistent Roblox mesh assets

The Studio companion separates asset publishing from placement:

1. Select the version 3 package, every referenced mesh binary and every referenced color/PBR RGBA texture sidecar. Earlier manifest versions 1 and 2 do not include texture sidecars.
2. Enter an asset-name prefix and choose User or Group ownership. Leave Creator ID blank for the logged-in Studio user, or enter a group/user ID as appropriate.
3. Click **Publish/update persistent mesh assets**. The plugin uploads every render LOD and collision piece, creates new Mesh assets when no registry entry exists, and creates a new version for an existing registered asset.
4. The returned asset IDs are stored as StringValues under `ReplicatedStorage/RBLXTerrainMeshAssets/<package>`. Save the place to preserve the registry.
5. Click **Place mesh chunks**. The importer uses registered asset IDs when available and falls back to the package binaries when an asset is not registered or cannot be loaded.

Publishing is an explicit operation; importing or placing a package does not upload assets. The companion must be installed as a locally loaded Studio plugin (not only loaded from the Creator Store) for these APIs. The current compatibility path uses `AssetService:CreateAssetAsync()` and `CreateAssetVersionAsync()` with the `AssetCreateUpdate` capability. These methods require a locally loaded Studio plugin and asset-creation permission for the selected creator. Studio may prompt for access or reject uploads when the signed-in account lacks the required permission. The companion catches API failures and preserves the successful IDs in the place registry. If an upload fails partway through, already-uploaded assets remain in the creator inventory even if the place changes are undone. Studio Undo only reverts the local registry changes; it cannot delete uploaded inventory assets.

Asset ownership and sharing still apply when a place later loads the persistent mesh IDs. Keep the registry folder with the place and ensure the experience owner can use the published assets.

## Studio import and limits

Select `MeshPackage.json`, every referenced `.meshbin` file and every referenced `.rgba` texture sidecar using **Select mesh chunk package files**. Choose collision enable/disable and fidelity, then click **Place mesh chunks with dynamic LOD**. The importer validates the manifest and every binary payload before modifying Workspace, creates chunks under `Workspace/RBLX_TerrainMeshes/<source name>/Chunk_####`, and records placement as one cancellable Studio Undo action.

The plugin only replaces a prior package folder marked as generated by RBLX Terrain. It also only updates its own generated LOD controller and registry containers; same-named unmarked user objects are protected. Asset publishing has its own explicit button and a separate undo recording for local registry changes.

## Render and physics settings

Render fidelity supports Roblox `Automatic` or `Performance`. Performance is the default for large static terrain. Cast-shadow output is configurable. Collision fidelity supports Box, Hull, Default, PreciseConvexDecomposition and Tunable. Tunable uses the exported `collision.precision` value (0–1) when the Studio companion creates each collision proxy; lower values favor lower-cost coarser collision and higher values favor precision. These modes remain engine-generated approximations; even Tunable and PreciseConvexDecomposition are not exact triangle-for-triangle collision. Decorative/non-walkable chunks can disable collision at export or import time.

## Performance guidance

Keep chunks geographically bounded and avoid using maximum triangle counts as a target. The exporter and importer share hard limits of 1,000 chunks per package, 128 collision pieces per chunk, 128 MiB total selected package payload and 64 MiB across all color/PBR RGBA texture sidecars. A three-tier package without registered render assets contains three render MeshParts per chunk plus the independent collision pieces. Asset-backed LOD loading keeps one render MeshPart active per chunk after each successful transition. Atomic model streaming unloads whole chunks outside the configured streaming region when `Workspace.StreamingEnabled` is enabled; it does not unload hidden LOD tiers inside a loaded chunk. With streaming disabled, all imported chunks remain resident. All packages remain subject to instance, collision, draw-call and memory budgets. Use the coarsest collision voxel size that preserves the needed walkable/cave geometry. For very large open worlds, stream chunks and profile client part counts, draw calls, collision cost and memory in the target experience.

The native Terrain/voxel workflow remains the recommended route when Roblox Terrain streaming, voxel material behavior or complex cave topology is the priority. Mesh chunks are an alternative for editable custom terrain geometry.

## Blended surface color and PBR

The generated mesh stores a continuous linear-color blend between its primary and secondary palette materials. Mesh package texture sidecars convert those linear colors to sRGB bytes, preserving material transitions instead of snapping the result to the nearest palette material. The normal, roughness and metalness maps use the same per-vertex blend weight to interpolate the two materials' PBR settings.

A vertex whose current paint differs from RBLX_AutomaticMaterialPaint is treated as manually painted and uses its selected palette material for PBR. Automatic vertices use the stored primary/secondary surface IDs and blend weight. This keeps a mixed manually painted/automatic terrain from applying stale procedural PBR blends over artist overrides.

The mesh route is the high-detail complement to native Terrain. It is intended for cliffs, overhangs, sharp rock formations, independently editable debris features and other surfaces that benefit from direct geometry and texture control. Studio mesh publishing still depends on the relevant Mesh and Image API permissions and asset-owner authorization in the target experience.

## Asset publishing and Mesh/Image API permissions

The Studio companion's **Publish/update persistent mesh assets** action publishes each chunk LOD/collision mesh and each color/PBR image separately. New Mesh and Image assets are created with AssetService:CreatePlatformContentAsync; the returned version-pinned Content URI is stored in ReplicatedStorage/RBLXTerrainMeshAssets/<package name>. Existing Mesh and Image asset IDs are updated with AssetService:CreateAssetVersionAsync because Roblox has not enabled CreatePlatformContentAsync UpdateTarget versioning for those two asset types yet. The registry records the asset ID and last published version. Uploads that succeed before a later failure remain in the creator inventory; rerunning the operation reuses recorded IDs.

Asset upload permission is distinct from runtime EditableMesh/EditableImage permission. For a locally installed plugin, enable **File > Studio Settings > Advanced > Allow Local Plugins To Create Assets**. For a Creator Store plugin, allow its one-time Asset Creation permission under **Plugins > Manage Plugins**. The selected user or group must be able to create assets; group publishing requires the group ID and an appropriate group role. If Studio displays the one-time permission prompt, allow it and click Publish/update again rather than retrying continuously.

For use of EditableMesh or EditableImage in a published experience, separately enable **Allow Mesh / Image APIs** under **Experience Settings > Security**, or **Enable Mesh / Image APIs** in the Creator Dashboard experience's **Configure > Settings**. Assets loaded or edited through the APIs must be owned by or shared with the experience owner (and the logged-in Studio user must have access when editing in Studio). Enabling the experience API toggle does not grant asset-upload permission to a Studio plugin, and enabling plugin asset publishing does not enable those APIs in a published game.
