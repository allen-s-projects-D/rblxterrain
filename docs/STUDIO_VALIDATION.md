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

## Sculpt, pads, materials and biome paint

1. On the small test mesh, sculpt a recognizable raised/indented landmark and create a building pad.
2. Export the Roblox package. Confirm `package.json` reports `sculpted_elevation_applied: true`.
3. Import the tiles and verify both edited shapes are present at the matching world coordinates.
4. Paint a small asymmetric pattern using several palette materials. Verify each material matches its exact documented RGB key. Use a custom palette to check that an unknown or duplicate RGB key is rejected rather than silently changed.
5. Choose at least three Biome Paint brush types, activate `RBLX_BiomePaint` and paint distinct test regions with one unpainted black/automatic region. Regenerate and chunk the mesh; verify the paint layer survives. Export split and single-tile packages and confirm matching `Biome.raw8` bytes and corresponding surface material keys. Confirm biome paint does not overwrite existing `RBLX_MaterialPaint` strokes.
6. If the mesh has been chunked, sculpt across a chunk boundary and repeat the export check. The seam and sculpt continuity must remain intact.

## Authored cave paths

1. Create a 3D Blender Curve that crosses an export tile boundary, select it and click **Use Selected Curves as Cave Paths**. Use a radius between 4 and 64 studs.
2. Export the two adjoining tiles. Confirm the generated `Geology.json` files each contain the same authored network with interpolated endpoints that meet exactly at the shared boundary.
3. Import both tiles using the companion voxel path. Inspect the tunnel entrance, tunnel continuity, radius and clearance from the surface. Repeat with a path fully contained in one tile and a curve that misses a tile entirely.
4. Mark a cyclic curve and a multi-spline curve. Confirm each spline is represented without a spurious connecting segment. Verify malformed/non-finite points and more than 96 combined cave segments are rejected before export.

## Companion voxel importer and read-back

1. Select `Height.raw16`, `Colormap.raw24`, `Height.json`, `palette.json`, `Biome.raw8` and `Geology.json` from the same tile folder. The companion streams bounded write blocks and supports the full 4096 × 4096-pixel tile size. Legacy exports may still use the original four files.
2. Use a tile with at least 3 × 3 pixels, then click **Write voxel Terrain**. The progress status should finish with **Read-back verified 5/5 unique samples**. Smaller tiles may contain fewer unique corner/center positions.
3. Confirm the four corners and center report no occupancy or material mismatch. Inspect surface shape, per-biome topsoil/subsoil/bedrock bands, sea-level liquid, cave tunnels/chambers and overhang shelves in the 3D viewport. Verify that caves remain enclosed and do not intersect the surface unintentionally.
4. Undo the import and verify that the Terrain returns to its previous state.
5. For a palette with additional custom materials, load the four tile package files in the companion and click **Prepare custom slots for native heightmap import**. Verify each free fixed slot from 23–63 is configured and the stock slots are only checked, not changed. Repeat with the same palette; it must verify without changing any slot. Then deliberately change one custom slot's tint or base material and verify preparation fails without partial slot changes. Built-in slots 2–22 must remain unchanged.
6. Cancel during a larger small-tile import. Verify the status indicates a partial write and that one Studio Undo restores the pre-import state.

## Environmental instance placement

1. Export a tile with environmental generation enabled and verify version-2 Instances.json, EnvironmentAssets.json, stable placement IDs, collision metadata, ecological attributes and per-category counts.
2. In the companion, click Generate missing starter assets. Verify all 17 catalog keys appear under ServerStorage/RBLXTerrainAssets; click again and verify existing models are skipped rather than replaced. Undo and verify generated models are removed. For a custom-asset pass, add a Model/BasePart with one exact key and confirm the generator preserves it.
3. Select the six terrain files plus `Instances.json` from the same tile folder. Verify the plugin accepts matching tile metadata and reports the placement count.
4. Remove one required template and retry. The importer must report the missing key before creating or deleting any Workspace tile folder.
5. Click Place environment instances. Confirm the requested models appear under Workspace/RBLX_Environment/<tile name>, with pivots at the surface, up axes aligned to slope and varied yaw/scale. Confirm cloned parts are anchored, scripts are absent and ecological age/growth/health/shade attributes are present.
6. With Workspace.StreamingEnabled enabled in the place, inspect Models with LevelOfDetail = SLIM during a published playtest. Use Roblox's SLIM debug visualization to confirm static foliage/rocks transition at distance. Do not rely on distant SLIM composites for collision/raycasting. Check MeshPart RenderFidelity is Automatic.
7. Export a dense test tile with collision exclusion enabled. Compare nearest neighbor footprint gaps against exported collision_radius_studs plus clearance. Verify neighboring tiles remain consistent when export tile size changes.
6. Import two adjacent tiles and check their shared edge. There should be no duplicate placement IDs or misplaced instances at the seam. Re-export with a different tile partition and compare the combined manifest IDs/transforms when the per-tile budget is not saturated.
7. Undo and confirm the entire tile placement is removed. Cancel a larger placement partway through and verify one Studio Undo removes all partial clones. Re-import a tile and confirm only the previous plugin-generated tile folder is replaced; an unmarked same-name folder must be protected.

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

1. In Blender, create Roblox Mesh Chunks and export a version-2 package with all three render tiers and volumetric collision enabled. Confirm the manifest declares binary version 2, 23-byte vertex records, the UV projection/repeat size, optional image asset ID, LOD thresholds, hysteresis, volume resolution/depth and one closed collision payload per chunk.
2. For malformed-package checks, verify the companion rejects a missing payload, changed byte length, unsupported magic/version, non-finite position/UV, out-of-range triangle index, duplicate file reference, invalid texture asset ID/repeat size, invalid LOD thresholds and collision piece-count mismatch before it modifies Workspace. Also import a version-1 package to confirm its 15-byte vertex records remain supported.
3. Import a default single-tier package first. Confirm the importer creates exactly one render MeshPart per chunk, uses RenderFidelity.Automatic, and does not create a custom LOD controller. With Workspace.StreamingEnabled enabled, verify chunk models are Atomic and use SLIM. Then enable custom three-tier export, repeat the import, and confirm three custom render meshes plus a client LOD controller are created only for that mode. Use the default 600-stud medium threshold, 1,600-stud low threshold and 100-stud hysteresis.
4. Verify each chunk has RenderLOD0, RenderLOD1 and RenderLOD2. Confirm StarterPlayerScripts (the standard, non-creatable container under StarterPlayer) contains the marked RBLXTerrainMeshLODController LocalScript and each new chunk model has the LOD collection tag plus center/radius/threshold attributes. Confirm a pre-existing unmarked controller with the same name is protected.
5. In custom three-tier mode, move the camera through both thresholds. Confirm a chunk switches High → Medium → Low and back again, and that switching is local to each client. Test quick camera movement around the thresholds to confirm hysteresis prevents flicker. Repeat with chunks streamed in/out and with multiple chunks visible. For single-tier mode, confirm native RenderFidelity/SLIM changes distant rendering without creating additional custom render MeshParts.
6. Verify only the active render tier is visible per client in custom mode, and that render parts have CanCollide/CanTouch disabled. With Workspace.StreamingEnabled, confirm the chunk Model has ModelStreamingMode = Atomic and LevelOfDetail = SLIM. Stream the chunk out and back in; confirm all custom LOD variants leave and return together. Record client memory while loaded and while streamed out; atomic streaming reduces off-area memory. In default single-tier mode, verify only one render part is created per chunk.
7. Enable collision visualization. Verify each terrain chunk has exactly one collision MeshPart and every undirected edge in its source mesh is shared by exactly two oppositely wound faces. Check the closed volume has top, bottom and side boundaries. Walk and raycast across chunk seams and inspect cave entrances, authored/generated tunnel segments, chambers and generated cliff shelves. Ensure visible render parts remain non-collidable and the invisible collision part is anchored and collidable.
8. Exercise narrow and wide cave passages at the selected voxel resolution. Check that entrances remain connected to the surface, that tunnel voids are not accidentally filled, and that cave branches do not create unsupported thin collision slivers. Verify overhang surfaces have collision where expected.
9. Export a maximum-size chunk at the default 16-stud voxel size and 256-stud bottom depth. Confirm the exporter adapts collision sampling when required (maximum 128 studs), the per-chunk field budget does not exceed 1.5 million grid points, and every closed collision payload remains within 19,998 triangles, 30,000 vertices and the 2 MB binary limit. Verify a small custom test cap causes adaptive resampling rather than open pieces. When the limits still cannot be met, confirm export fails with a useful smaller-chunk/reduced-depth message.
10. Test Box, Hull, Default and PreciseConvexDecomposition collision fidelity on the chosen target platform. These are Roblox physics approximations; record gaps between rendered cave/ledge surfaces and actual collision behavior rather than assuming triangle-exact contact.
11. Move several grid vertices horizontally while preserving the quad topology. Export collision and verify the BVH-resampled collision follows the deformed upper surface. Also test a vertical hole/folded surface and confirm the exporter rejects it rather than making a mismatched volume.
12. Set a preuploaded image asset ID and non-default repeat size. Confirm imported render tiers use the image, UVs remain world-aligned over adjacent chunks/tiles, and blank texture ID retains vertex-color-only rendering. An inaccessible image asset must not be reported as successfully textured.
13. Cancel during a multi-chunk import and verify one Studio Undo removes all partial MeshParts and the generated controller/collection changes. Confirm an unmarked same-name Workspace package folder or StarterPlayer script is never replaced.
12. Import a legacy version-1 package and confirm its package-wide LOD selector and single surface proxy still work. Version-2 dynamic LOD/volume behavior must not be required for the legacy format.

## Persistent mesh asset publishing

1. Select a complete version-2 package and click **Publish/update persistent mesh assets** with a User creator and blank Creator ID. Confirm the plugin reports newly published assets and writes one registry StringValue per render tier and collision piece under ReplicatedStorage/RBLXTerrainMeshAssets/<package>.
2. Save and reopen the place. Confirm the registry IDs remain. Place the same package and verify the importer loads registered asset IDs, with binary fallback only for missing/unreadable registry entries.
3. Re-export changed geometry with the same package/chunk identities and publish again. Confirm existing registry IDs are versioned rather than duplicated. Verify every registry entry updates its version marker.
4. Repeat with a Group creator and valid group ID where the Studio account has asset-create permission. Verify the returned assets have the intended creator/owner and are accessible to the experience owner.
5. Undo the local registry operation and verify the StringValue changes revert. Confirm the already-uploaded assets remain in the creator inventory; asset uploads are external side effects and are not undone with the place.
6. Test with asset-publishing beta/permission support unavailable. The plugin must show the AssetService error, retain any previously registered IDs, avoid claiming that publishing completed, and remain usable for binary-only placement.

## Performance acceptance

Test on the lowest target device class and record chunk count, number of render MeshParts (three per LOD-enabled chunk), collision piece count, total triangles, EditableMesh creation failures, asset loading failures, memory use, collision fidelity and frame time. Compare the dynamic-LOD result with a single-tier package. A successful plugin build or Python test suite is not a substitute for these real Studio and client runtime checks.
