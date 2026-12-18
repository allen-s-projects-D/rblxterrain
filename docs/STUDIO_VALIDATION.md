# Roblox Studio acceptance checklist

This checklist covers the native Terrain heightmap route and the RBLX Terrain Studio companion plugin. It is intentionally a manual checklist: a repository test cannot establish how the current Roblox Studio build imports real place terrain.

## Build and install

1. Build the companion with Rojo 7.5 or newer:

   ```bash
   cd roblox-studio-plugin
   rojo build default.project.json --plugin RBLXTerrainStudio.rbxm
   ```

2. Install the generated plugin model, restart Studio, and enable **RBLX Terrain Studio**.
3. For custom material slots, enable Expanded Terrain on the test place, save, close and reopen the place before testing.

## Heightmap orientation and scale

1. Export the package with the orientation fixture enabled.
2. In Studio, open **Terrain Editor → Create → Import** and import `OrientationTest/Height_L_Test.png` with its matching `Colormap_L_Test.png`. If Studio rejects the 16-bit image, repeat with `Height_L_Test_8bit.png` and record which bit depth is accepted.
3. Enter the size and position values from `OrientationTest/Studio_L_Test.txt` exactly. Do not resize either image.
4. Verify the raised Rock L is southwest: its vertical stroke is toward negative X and its foot toward negative Z. Record any rotation or mirror discrepancy; do not compensate production tiles until the orientation is understood.
5. Export a small rectangular production test area with nonzero origin and nonzero sea level. Verify the imported X/Y/Z selection size and center against every tile's `Studio.txt`.
6. Check low, sea-level, mid-range and maximum-height sample locations against `Height.json`. The black/white limits must be identical across all tiles; sea level must remain at the configured Y plane.

## Tile seams

1. Generate a small area that crosses at least one X boundary and one Z boundary. Include a ridge, a broad slope, a flat pad and at least one painted material transition across a tile edge.
2. Export once as a single tile (when dimensions permit), and again using a smaller tile size.
3. Assemble the raw per-tile row streams in row/column order. The combined `Height.raw16` and `Colormap.raw24` bytes must match the single-tile streams exactly. The automated Python suite checks this invariant, but also visually inspect imported neighboring tiles in Studio.
4. Import adjacent tiles with no scaling or manual repositioning. Inspect each boundary from low and grazing camera angles. There should be no visible height step, missing 4-stud strip, material discontinuity or gap.

## Sculpt, pads and material keys

1. On the small test mesh, sculpt a recognizable raised/indented landmark and create a building pad.
2. Export the Roblox package. Confirm `package.json` reports `sculpted_elevation_applied: true`.
3. Import the tiles and verify both edited shapes are present at the matching world coordinates.
4. Paint a small asymmetric pattern using several palette materials. Verify each material matches its exact documented RGB key. Use a custom palette to check that an unknown or duplicate RGB key is rejected rather than silently changed.
5. If the mesh has been chunked, sculpt across a chunk boundary and repeat the export check. The seam and sculpt continuity must remain intact.

## Companion voxel importer and read-back

1. Select `Height.raw16`, `Colormap.raw24`, `Height.json`, `palette.json`, `Biome.raw8` and `Geology.json` from the same tile folder. The companion streams bounded write blocks and supports the full 4096 × 4096-pixel tile size. Legacy exports may still use the original four files.
2. Use a tile with at least 3 × 3 pixels, then click **Write voxel Terrain**. The progress status should finish with **Read-back verified 5/5 unique samples**. Smaller tiles may contain fewer unique corner/center positions.
3. Confirm the four corners and center report no occupancy or material mismatch. Inspect surface shape, per-biome topsoil/subsoil/bedrock bands, sea-level liquid, cave tunnels/chambers and overhang shelves in the 3D viewport. Verify that caves remain enclosed and do not intersect the surface unintentionally.
4. Undo the import and verify that the Terrain returns to its previous state.
5. For a palette with additional custom materials, load the four tile package files in the companion and click **Prepare custom slots for native heightmap import**. Verify each free fixed slot from 23–63 is configured and the stock slots are only checked, not changed. Repeat with the same palette; it must verify without changing any slot. Then deliberately change one custom slot's tint or base material and verify preparation fails without partial slot changes. Built-in slots 2–22 must remain unchanged.
6. Cancel during a larger small-tile import. Verify the status indicates a partial write and that one Studio Undo restores the pre-import state.

## Environmental instance placement

1. Export a tile with environmental generation enabled and verify version-2 Instances.json, EnvironmentAssets.json, stable placement IDs, yaw-aware collision footprint metadata, ecological attributes, per-category counts and seedling-generation counts. Set Seed Dispersal Generations to 3 and check that the manifest reports the requested count and the actual generated cohort count.
2. In the companion, click Generate procedural environment assets. Verify all missing catalog keys appear under ServerStorage/RBLXTerrainAssets with a ground pivot and LOD0/LOD1/LOD2 groups; click again and verify every existing template is preserved, including old reference templates without custom LOD groups. Undo and verify generated models are removed. For a custom-asset pass, add a Model/BasePart with one exact key and confirm the generator preserves it.
3. Select the six terrain files plus `Instances.json` from the same tile folder. Verify the plugin accepts matching tile metadata and reports the placement count.
4. Remove one required template and retry. The importer must report the missing key before creating or deleting any Workspace tile folder.
5. Click Place environment instances. Confirm the requested models appear under Workspace/RBLX_Environment/<tile name>, with pivots at the surface, up axes aligned to slope and varied yaw/scale. Confirm cloned parts are anchored, scripts are absent and ecological age/growth/health/shade/canopy/decay plus water/snow/glacier/vegetation/biome context attributes are present where the manifest provides them.
6. With Workspace.StreamingEnabled enabled in the place, verify imported Models use ModelStreamingMode.Atomic and stream as a complete unit. With custom LOD disabled, verify placed clones contain only LOD0; the original ServerStorage template must still retain all authored groups. With custom LOD enabled, first use **Publish custom environment LOD assets** and verify numeric RBLXTerrainEnvironmentLODAsset0/1/2 attributes. Verify placed clones initially contain LOD0 and, where provided, `RBLXTerrainCollision`. Move the client camera across both distance thresholds. Confirm each model loads one active render tier, destroys the prior render tier only after a successful load, preserves the prior tier and collision proxy on an invalid/unavailable asset ID, and applies hysteresis without flicker. Verify the `RBLXTerrainCollision` group retains its authored physics flags; if it is absent, hidden LOD0 must remain as the fallback collision proxy. Verify loaded LOD1/LOD2 render parts have collision, touch and query disabled. In a test experience, check third-party asset loading/creator ownership and the required `LoadUnownedAsset` capability for sandboxed scripts. Do not rely on distant SLIM composites for collision/raycasting.
7. Export a dense test tile with **Use Studio 3D Model-Bounds Collision** enabled. In Studio, include elongated and vertically offset multi-part templates, tall branches/overhangs and rotated parts. Verify placements whose LOD0 BasePart oriented bounding boxes overlap are rejected, including vertical intersections, while vertically separated bounds are not rejected solely by their X/Z footprints. Set `RBLXTerrainCollisionIgnore=true` on a helper BasePart and verify it is excluded. Import adjacent tiles and verify the collision pass considers already placed neighboring tiles. Repeat with the setting disabled and verify the legacy deterministic 2D footprint mode still works.
6. Import two adjacent tiles and check their shared edge. There should be no duplicate placement IDs or misplaced instances at the seam. Re-export with a different tile partition and compare the combined manifest IDs/transforms when the per-tile budget is not saturated.
7. Undo and confirm the entire tile placement is removed. Cancel a larger placement partway through and verify one Studio Undo removes all partial clones. Re-import a tile and confirm only the previous plugin-generated tile folder is replaced; an unmarked same-name folder must be protected.

## Runtime ecology acceptance

1. Export a tile once with Live Runtime Ecology disabled and verify the companion does not create `ServerScriptService.RBLXTerrainLiveEcology` or tag imported placements.
2. Export/import with Live Runtime Ecology enabled. Verify the managed Script is created once and a same-name unmarked user Script causes a safe preflight/placement error rather than replacement.
3. Set `Workspace.RBLXTerrainClimateDryness` and `Workspace.RBLXTerrainFirePressure` to values from 0–1. Verify drought stress changes health/growth, a forced `RBLXTerrainFireEvent` creates a bounded local fire event, active fire counts remain capped, and burning plants become dead when their burn interval expires.
4. Verify seedling generations stop at the configured limit, do not exceed the maximum per-tile count, and remain within the configured distance of their original parent lineage. Verify generated seedlings use tagged starter Models and remain anchored.
5. Run with a dense tile and measure server script time, part count, memory and replication cost. Confirm Workspace climate/fire attributes default to no extra drought/fire pressure when unset.

## Authored freeform collision acceptance

1. Create separate closed mesh objects for a tunnel, arch and irregular underground chamber. Set the Boolean object property `rblxterrain_collision_source=true` on each and ensure each object fits wholly within a terrain chunk's X/Z bounds.
2. Export and confirm each valid mesh produces an `authored_closed_mesh` collision record and a separate `.meshbin` collision payload. Open surfaces, inconsistent winding, degenerate triangles, invalid indices, non-finite vertices, chunk-crossing geometry and per-piece/total collision limits must fail with actionable messages.
3. Place the package and test walking/raycasting through the authored tunnel and under the arch on every supported collision fidelity. Check joins with the generated heightfield collision shell. Self-intersecting meshes are not detected by the manifold validator and require independent authoring review.

## Worker, UDIM and layered material validation

1. Generate the same deterministic test tile with **Use Isolated Generation Worker** on and off. Compare the base heightfield, hydraulic-erosion result and combined thermal/scree result. Verify row/droplet progress is monotonic and the final numeric grids are identical. Cancel during base generation, hydraulic erosion and thermal/scree processing with Esc; verify the child process stops and the prior terrain object remains intact. Repeat on each supported OS/Blender matrix entry. Benchmark startup and grid serialization overhead on small previews and large authoring tiles.
2. Use a two- or four-tile external UDIM image set and matching normal/roughness/metalness/mask tile sets. Export and inspect tile placement, UV seam preservation and texture orientation at all three render LODs. Verify a missing tile, missing UV-referenced tile, mismatched image tile set or non-file-backed UDIM pattern is rejected.
3. Verify Albedo Overlay 2–8 masks and opacity, plus separate masked normal/roughness/metalness overlays. Confirm scalar PBR blends are correct and normal vectors remain normalized after blending. Compare ordinary 0..1 and UDIM paths for identical results at corresponding UVs.

## Failure and evidence capture

Check that the importer rejects each of the following before or during import with a useful error:

- Raw byte length that does not equal the dimensions in `Height.json`.
- A colormap RGB triplet absent from `palette.json`.
- A `Biome.raw8` length that does not match the tile sample dimensions.
- A missing companion half of the `Biome.raw8` / `Geology.json` pair.
- A malformed cave segment, chamber, overhang descriptor or strata material name.
- Width/depth inconsistent with four studs per pixel.
- Tile origin not aligned to the 4-stud voxel grid.
- A custom slot that is already occupied by a different material configuration.
- A tile requiring more than the direct voxel import safety limit.
- An `Instances.json` tile origin or dimensions that differ from `Height.json`.
- A missing, invalid or unsupported Model/BasePart asset template.
- A placement with a non-finite transform, invalid surface normal or out-of-tile position.

For a validation report, record the Studio version/build, place setting for Expanded Terrain, plugin build hash, tile dimensions, tile world origin, elevation range, custom slots used, and results for orientation, seams, sculpt, materials, read-back, environmental instance placement and Undo. Attach screenshots of the L fixture, neighboring tile boundaries and companion-plugin completion status.

## Acceptance condition

The cave/overhang/strata path is Studio-validated only after the six-file import, voxel visual inspection, tunnel/ledge continuity, depth-material inspection, five-sample read-back and Undo all pass. Environmental generation is Studio-validated only after asset preflight, placement alignment, adjacent-tile seam review, cancellation and Undo pass with real templates. Milestone 1 should be treated as Studio-validated only after the L fixture, production height mapping, neighboring tile seams, sculpt/pad transfer, exact material mapping, five-sample read-back and Undo all pass in a real Studio session. Automated repository tests and plugin code inspection alone do not meet that condition.


## Mesh chunk package import, dynamic LOD and volumetric collision

1. In Blender, create Roblox Mesh Chunks and export a version-3 package with all three render tiers, RGBA texture atlases and volumetric collision enabled. Confirm the manifest contains the medium/low distance thresholds, hysteresis, volume resolution/depth and per-chunk collision-piece descriptors.
2. For malformed-package checks, verify the companion rejects a missing mesh or texture payload, changed byte length, unsupported magic/version, non-finite vertex or UV, out-of-range triangle index, duplicate file reference, invalid texture dimensions, invalid LOD thresholds and collision piece-count mismatch before it modifies Workspace.
3. Select MeshPackage.json, every referenced .meshbin file and every referenced .rgba texture sidecar. The file picker must expose all three extensions (`json`, `meshbin`, `rgba`). Confirm the importer reports the chunk count. Place the package with the default 600-stud medium threshold, 1,600-stud low threshold and 100-stud hysteresis.
4. For chunks with complete persistent render-mesh/albedo registration, verify RenderLOD0 is initially present and confirm StarterPlayerScripts (the standard, non-creatable container under StarterPlayer) contains the marked RBLXTerrainMeshLODController LocalScript; each asset-backed chunk model must have the LOD collection tag plus center/radius/threshold and asset-ID attributes. For chunks without the complete registry, verify only RenderLOD0 is instantiated and it uses RenderFidelity.Automatic. Confirm a pre-existing unmarked controller with the same name is protected.
5. In a published or local playtest, move the camera through both thresholds. Confirm a chunk switches High → Medium → Low and back again, and that switching is local to each client. Test quick camera movement around the thresholds to confirm hysteresis prevents flicker. Repeat with chunks streamed in/out and with multiple chunks visible.
6. Verify every chunk Model uses ModelStreamingMode.Atomic and streams with its collision proxies when Workspace.StreamingEnabled is enabled. In asset-backed mode verify only the active render tier is loaded per client and the previous render tier is destroyed after a successful transition. In the single-tier fallback, verify only LOD0 is instantiated with RenderFidelity.Automatic; unused LOD1/2 meshes must not be resident. In both modes, visible render parts have CanCollide/CanTouch disabled. When Tunable collision is selected, inspect the CollisionPrecision value on the generated collision proxies and confirm the serialized package precision is applied.
7. Enable collision visualization. Check every collision chunk is a closed volume with top, bottom and side boundaries. Walk and raycast across chunk seams and inspect cave entrances, carved tunnel segments, chambers and generated cliff shelves. Ensure the visible render parts remain non-collidable and the invisible collision pieces are anchored and collidable.
8. Exercise narrow and wide cave passages at the selected voxel resolution. Check that entrances remain connected to the surface, that tunnel voids are not accidentally filled, and that cave branches do not create unsupported thin collision slivers. Verify overhang surfaces have collision where expected.
9. Export a maximum-size chunk at the default 16-stud voxel size and 256-stud bottom depth. Confirm the exporter adapts collision voxel size to the source mesh spacing (maximum 128 studs), the per-chunk field budget does not exceed 1.5 million grid points, and every collision payload remains within 19,998 triangles, 30,000 vertices and the 2 MB binary limit. Repeat with a larger voxel size and reduced bottom depth if the limit is reached.
10. Test Box, Hull, Default and PreciseConvexDecomposition collision fidelity on the chosen target platform. These are Roblox physics approximations; record gaps between rendered cave/ledge surfaces and actual collision behavior rather than assuming triangle-exact contact.
11. Cancel during a multi-chunk import and verify one Studio Undo removes all partial MeshParts and the generated controller/collection changes. Confirm an unmarked same-name Workspace package folder or StarterPlayer script is never replaced.
12. Import legacy version-1 and version-2 packages and confirm their package-wide LOD selector and original collision behavior remain supported. Version-3 UV/texture fields must not be required for earlier formats.


## Unified world export and package diagnostics

1. In Blender, click **Preview Roblox World Export** with a world whose width, depth, origin and tile size align to the 4-stud Terrain grid. Confirm the number and world-space placement of every wireframe tile against the source map.
2. Deselect one or more tile checkboxes and export. Confirm package.json lists every expected tile and identifies the omitted tile names; StudioHandoff.json and ExportReport.json must mark the export PARTIAL. Re-export all tiles and confirm the status changes to PASS.
3. Change world dimensions, origin, tile size or the global environment setting after preview. The exporter must refuse the stale tile selection until the preview is rebuilt.
4. Remove or truncate a selected tile's Height.raw16, Colormap.raw24 or Biome.raw8; alter a Height.png IHDR dimension; or change the tile's Height.json origin. Run **Validate Existing Export Package**. Confirm each problem is reported with its tile/file identity and export is not marked valid.
5. Duplicate a tile's row/column identity, change a tile's dimensions or insert an unplanned tile entry. Confirm the audit detects duplicate or mismatched grid metadata rather than only counting manifest records.
6. Use a custom palette with a stock material RGB mismatch. Confirm material compatibility preflight rejects the package. Use a custom Expanded Terrain palette and verify the report warns that the destination place must have Expanded Terrain enabled.
7. Export a region with cave/environment/water switches disabled, then overlap it with a higher-priority region using the opposite switches. Confirm the highest-priority region controls intersecting tile/object export. Inspect the report's region_export_settings and each tile's region policy metadata.
8. Generate a river, waterfall, lake, lake island and runoff sheet, then use **Export Complete Roblox World Package**. Confirm the root handoff references Hydrology/MeshPackage.json, the binary files exist, feature kinds are recorded, and actual mesh bytes are included in the export estimate. Confirm the standalone **Export Hydrology Water Package** action still works.
9. Run the package audit with a malformed render LOD binary, missing RGBA texture, collision piece count mismatch and truncated collision binary in a test MeshChunks package. Confirm each condition is detected before Studio import.
10. Use **Import complete world from StudioHandoff.json**. Select the root handoff and every studio_import_files entry in one Studio multi-file picker operation. The plugin must reject a missing/duplicate alias, invalid or ERROR handoff, partial export, incomplete tile grid, failed continuity audit, invalid dependency or unsafe destination before any Terrain write. On a valid package, it imports the full tile grid, environment instances, hydrology package and optional MeshPart package in order, with one progress/cancel/Undo transaction.

## Persistent mesh asset publishing

1. Select a complete version-3 package and click **Publish/update persistent mesh assets** with a User creator and blank Creator ID. Confirm the plugin reports newly published mesh and image assets and writes one registry StringValue per render tier, color/normal/roughness/metalness map and collision piece under ReplicatedStorage/RBLXTerrainMeshAssets/<package>.
2. Save and reopen the place. Confirm the registry IDs remain. Place the same package and verify the importer loads registered mesh/image asset IDs. Confirm every render MeshPart receives a saved SurfaceAppearance with Color, Normal, Roughness and Metalness Content references; if one PBR map is missing, verify the plugin reports a color-only fallback rather than creating a partial appearance. Confirm camera-distance LOD transitions load the same maps on the client through the EditableImage fallback when the mixed-content asset-ID feature is not enabled, and release the images when the chunk streams out.
3. Re-export changed geometry with the same package/chunk identities and publish again. Confirm existing registry IDs are versioned rather than duplicated. Verify every registry entry updates its version marker.
4. Repeat with a Group creator and valid group ID where the Studio account has asset-create permission. Verify the returned assets have the intended creator/owner and are accessible to the experience owner.
5. Undo the local registry operation and verify the StringValue changes revert. Confirm the already-uploaded assets remain in the creator inventory; asset uploads are external side effects and are not undone with the place.
6. Test with asset-creation permission unavailable. The plugin must show the AssetService error, retain any previously registered IDs, avoid claiming that publishing completed, and remain usable for binary-only placement.

## Hydrology water mesh package

1. In Blender, create a small connected river network and at least one waterfall. Create a Lake region with an island and a below-water spillway; run **Generate Lake Outlet & River Network**. Optionally run the 2D runoff solver with **Generate Water Geometry** enabled.
2. Export using **Export Hydrology Water Package**. Confirm the directory contains `MeshPackage.json`, `README.txt` and the referenced `Water_*.meshbin` files.
3. In Studio, select `MeshPackage.json` and every referenced binary in the RBLX Terrain Studio companion. Use **Place mesh chunks**.
4. Inspect rivers, waterfall curtains, lake surface/shoreline, islands and runoff. Confirm the stream does not have visible gaps at reach junctions or mesh chunk boundaries.
5. Confirm river/lake/waterfall/runoff MeshParts use a translucent water-like material, do not collide with characters, and expose their water-kind, basin, stream-order and reach Attributes.
6. Confirm lake-island MeshParts use land material, remain collidable and are distinct from water surfaces.
7. Save, close and reopen the place. Confirm the water Models and Attributes persist, and that one Studio Undo removes a placed water package as a single import operation.
8. Verify the water package does not modify native voxel Terrain or the Terrain Editor sea-level water. It is a separate MeshPart package with single-tier rendering and no collision proxies.

## Hydrology and watershed results

1. Compare the Blender `RBLX_WatershedId` and `RBLX_StreamOrder` attributes with the generated watershed-divide overlay and river-guide curves.
2. Verify the selected tile mosaic is large enough to include the full catchment; changing the selected mosaic boundary should change terminal outlets and basin IDs.
3. Place the lake outlet mode at **Lowest Shoreline** and then **Near 3D Cursor**. Confirm the resulting route begins at the expected shoreline region and follows the selected basin downstream.
4. Test multiple channel-accumulation thresholds and minimum Strahler orders. Lower thresholds should add smaller headwaters; higher orders should retain the larger river hierarchy.
5. Inspect river-valley carving and waterfall curtains across reach confluences and steep elevation changes. Re-run after changing the terrain to confirm generated hydrology objects are replaced rather than duplicated.

## Performance acceptance

Test on the lowest target device class and record chunk count, active render MeshParts (one per chunk in asset-backed mode; three in visibility fallback mode), collision piece count, total triangles, EditableMesh creation failures, asset loading failures, memory use, collision fidelity and frame time. Compare the dynamic-LOD result with a single-tier package. A successful plugin build or Python test suite is not a substitute for these real Studio and client runtime checks.

## Surface-quality acceptance checks

1. Generate a small temperate terrain with the automatic geology profile. Confirm that forest, grassland, wet hollows, exposed ridges, shoreline lowlands and snowy elevations produce gradual two-material transitions rather than a single hard material boundary.
2. Switch Surface Season between Summer and Winter. Confirm that foliage coverage and snow response change while the same seed and world coordinates remain deterministic.
3. Change Surface Geology among Sedimentary, Igneous and Metamorphic. Confirm that exposed-rock material candidates respond and that the stored RBLX_GeologyId changes.
4. Split the mesh into Roblox chunks and export the mesh package. Inspect the base-color texture and PBR normal, roughness and metalness maps at shared chunk boundaries for matching transitions.
5. Paint a small manual patch, regenerate, and export native Terrain. Confirm that the painted patch is retained while untouched vertices continue to use the automatic surface field.
6. Open the native package in Studio and verify that every colormap value exactly matches the palette snapshot. Expanded Terrain must be enabled before using custom slots or MaterialVariants.
7. Test custom-mesh publishing in a published test experience with Mesh and Image API access enabled for the publishing owner. Verify asset ownership/permissions and SurfaceAppearance registration; local unit tests cannot validate Roblox-side permissions or publication.

## Mesh and image publishing permissions

1. In Studio, enable **File > Studio Settings > Advanced > Allow Local Plugins To Create Assets** for a locally installed RBLX Terrain plugin. For a Creator Store installation, use **Plugins > Manage Plugins** and grant its Asset Creation permission when Studio prompts.
2. Export and load a small mesh package. Publish its assets to a test user creator. Verify that the new Mesh/Image asset Content URIs resolve to IDs, and that the registry records each ID and version beneath ReplicatedStorage/RBLXTerrainMeshAssets.
3. Publish again using the same registry. Verify that existing Mesh and Image IDs receive new versions and the registry retains the same IDs while advancing LastPublishedVersion. Existing Mesh/Image updates currently use CreateAssetVersionAsync; new assets use CreatePlatformContentAsync.
4. Repeat with a test group creator. Supply the group ID and verify that the logged-in account has a group role that can create/edit assets. A permission denial must identify the creator/ownership issue and must not replace an unmarked registry entry.
5. Turn off local-plugin asset creation permission and verify that publishing fails without claiming success. Re-enable it and retry. For Creator Store plugins, verify the first permission prompt is handled by allowing access and clicking Publish/update again.
6. In a published test experience, separately enable **Allow Mesh / Image APIs** in Experience Settings > Security (or **Enable Mesh / Image APIs** in Creator Dashboard > Configure > Settings). Verify runtime EditableMesh/EditableImage creation with assets owned by or shared with the experience owner. Plugin asset-upload permission alone must not be treated as satisfying this runtime requirement.

## Large-world streaming and low-end client acceptance

Perform this on a published private test place using the lowest-spec supported client hardware. Studio's desktop viewport alone is not sufficient evidence because terrain and Workspace streaming are client behaviors.

1. Build and export a 3×3 tile test world with a narrow ridge, cliff lip, cave roof, waterfall channel and several tile-edge features. Include variants with 32-, 48-, 60-, 64- and 80-stud feature thickness/cover. Confirm `ExportReport.json` and `StudioHandoff.json` contain `streaming_integrity`, including per-feature thickness, voxel equivalents and warnings for features below 64 studs.
2. Enable Workspace instance streaming in the test place. Record the actual `StreamingMinRadius`, `StreamingTargetRadius` and `StreamOutBehavior` values. Start with Roblox's recommended/default radii; repeat with the actual production configuration. Do not use Persistent models to hide missing sector/terrain behavior.
3. Start at the center of the world, walk and teleport across every adjacent tile seam, and observe terrain, caves, waterfall channels, MeshPart collision and environment sector Models. Wait for streaming completion at each test point. Confirm the world has no permanent gaps, duplicated sectors, missing collision or objects at stale positions.
4. Move beyond the target radius so previous sectors and terrain stream out, then return. Confirm they reload at their original positions and with their attributes/LODs intact. Repeat with rapid direction reversals and multiple nearby players so atomic sector loads do not produce visible partial vegetation groups.
5. Compare thin-feature variants under the smallest production streaming radius. Features below 16 voxels (64 studs) are expected to be flagged by export diagnostics and may disappear on clients; do not waive the warning merely because the feature is visible in the editor. Increase thickness/cover or redesign the feature. Validate both the terrain surface and underlying cave/overhang collision after each stream-in.
6. Repeat at dense vegetation, forest, coastline and city/structure areas. Confirm the 256-stud environment sector Models stream as groups, SLIM LOD is acceptable at distance, custom per-asset LOD transitions do not pop, and no sector is made Persistent solely to conceal a stream-out defect.
7. Capture client **Performance Stats**, Developer Console **Memory** categories and MicroProfiler traces before load, at the busiest point, after stream-out and after revisiting. Record FPS/frame-time p50 and p95, client memory by category, number of loaded terrain tiles/sectors, stream-in latency, server memory, physics cost and any memory that fails to fall after streaming out.
8. Repeat with at least one integrated-GPU/low-memory PC and one mobile device when those are in the supported target range. Record device model, OS, RAM, graphics mode, network latency, player count and Studio/Roblox client build. Run three cold-start and three warm/revisit passes. Keep captures with the release acceptance report.

A result is **not accepted** merely because the exported file count or package bytes fit a planning estimate. Roblox terrain/instance memory, rendering cost and streaming behavior must be measured in the running client. Creator Hub specifically warns that thin terrain features under 16 voxels can disappear under some streaming configurations; the exporter therefore treats sub-64-stud cave roofs/overhangs as explicit warnings and the client acceptance above tests them against the production radii.
