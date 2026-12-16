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


## Mesh chunk package import and optimization

1. In Blender, generate terrain, create Roblox Mesh Chunks, and export with three-tier LOD and collision enabled. Keep MeshPackage.json and all referenced .meshbin files together.
2. In Studio, enable Allow Mesh & Image APIs for the test place if EditableMesh generation is blocked, install the companion and select the manifest plus all referenced binary files.
3. Confirm the companion reports the correct chunk count and rejects a missing file, changed byte length, unsupported magic/version, NaN vertex, out-of-range triangle index and mismatched manifest count before it creates Workspace objects.
4. Import with LOD0, LOD1 and LOD2 in separate test passes. Compare silhouettes at chunk edges and confirm the last row/column remains present when grid dimensions are not divisible by the LOD stride.
5. Import with collision enabled. Toggle Studio collision visualization; the visible render part should have collision/touch disabled, and the separate invisible CollisionProxy should use the chosen Box/Hull/Default/PreciseConvexDecomposition fidelity. Confirm raycasts use the simplified proxy when present.
6. Confirm the render fidelity and CastShadow settings, per-chunk SLIM setting when Workspace.StreamingEnabled is true, and the fallback to Disabled when streaming is off.
7. Cancel during a multi-chunk import and verify one Studio Undo removes all partial MeshParts and restores any replaced generated package. Confirm an unmarked same-name folder is never removed.
8. Test the package on the lowest target device class and record chunk count, total mesh triangles, collision fidelity, EditableMesh creation failures, memory use and frame time. A successful plugin build is not a substitute for this runtime/performance acceptance.
