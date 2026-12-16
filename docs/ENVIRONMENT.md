# Environmental generation and Roblox asset manifests

Milestone 4 adds deterministic surface scatter for trees, rocks and ground vegetation. Blender creates placements; the Roblox Studio companion resolves each placement to a user-supplied Model or BasePart template. The add-on does not invent or bundle licensed game assets.

## Blender controls

In **RBLX Terrain → Environmental Generation**, enable **Generate Environmental Instances** and adjust the following controls before exporting:

| Setting | Purpose |
|---|---|
| Tree Density | Probability multiplier for tree candidates, weighted by biome and slope. |
| Tree Scatter Spacing | World-space lattice spacing for tree candidates. |
| Rock Density | Probability multiplier for rock candidates, weighted toward exposed, steep and alpine/volcanic terrain. |
| Rock Scatter Spacing | World-space lattice spacing for rock candidates. |
| Ground Vegetation Density | Probability multiplier for shrubs, ferns, reeds, grass/flower clumps and dryland plants. |
| Vegetation Scatter Spacing | World-space lattice spacing for ground-cover clusters. |
| Minimum / Maximum Instance Scale | Seeded uniform scale range. |
| Maximum Instances per Tile | Deterministic per-tile placement budget; set to zero to disable the budget. |

Density is a scatter probability multiplier, not a percentage of land area. A candidate must also pass biome suitability, surface-slope and above-water checks. The world-anchored candidate lattices are jittered and modulated by broad deterministic cluster noise to avoid a regular grid appearance. Each category has its own spacing and seed salt.

The scatter is anchored to absolute world coordinates. Candidate IDs, positions, asset choices, scale and yaw are the same when the same world is exported using different tile sizes. Candidate positions are assigned to exactly one tile using half-open tile bounds. The exporter samples from a one-cell height/slope/biome halo, so surface height and normal evaluation at seams are consistent.

## Export files

The package root contains:

- `EnvironmentAssets.json`: catalog of every supported template key, description and required Studio folder.
- `package.json`: records whether environment generation is enabled and links the catalog and per-tile manifests.

Each tile contains an optional `Instances.json` with:

- Tile name, origin and dimensions, cross-checked against `Height.json`.
- Asset library folder and the asset keys actually referenced by that tile.
- Seed, density/spacing controls, scale range, cluster scale and pre-budget candidate count.
- Per-category placement counts.
- Stable placement ID, category, asset key, Roblox world position, surface normal, yaw, scale, biome ID/name and sampled slope.

The JSON coordinates are in Roblox world studs: X east, Y up and Z north. Blender Y maps to Roblox Z; the exporter has already converted the terrain coordinate convention before writing the manifest.

## Supply the Roblox templates

Create a Folder named `RBLXTerrainAssets` directly under **ServerStorage** in the Roblox place. Add a direct child for each asset key listed in the package's `EnvironmentAssets.json`. Each child must be a `Model` or `BasePart`; do not nest the key inside an additional category folder.

The catalog currently defines these keys:

| Category | Keys |
|---|---|
| Trees | `tree_deciduous`, `tree_pine`, `tree_tropical`, `tree_willow`, `tree_dead` |
| Rocks | `rock_boulder`, `rock_basalt`, `rock_scree`, `rock_sandstone` |
| Ground vegetation | `vegetation_bush`, `vegetation_fern`, `vegetation_reeds`, `vegetation_grass`, `vegetation_cactus`, `vegetation_tropical`, `vegetation_alpine`, `vegetation_volcanic` |

A key is required only when the selected tile's manifest references it. All referenced templates are checked before any instances are placed. Missing or unsupported templates stop the operation before it modifies Workspace.

Enable `Archivable` on every template and design its pivot at the base contact point (the ground origin). The companion scales Models with `Model:ScaleTo`, scales BaseParts uniformly, and positions both template types with `PivotTo` so a BasePart's `PivotOffset` can place its bottom on the ground. The template's local up axis must be +Y and its front must be -Z; the companion aligns +Y to the sampled terrain normal, then applies seeded yaw. All cloned BaseParts are anchored. Script, LocalScript and ModuleScript descendants are removed so imported environmental props remain static editor assets. MeshParts, unions and ordinary Parts are supported when contained in a Model or used as a BasePart template.

## Place instances in Studio

1. Export the terrain package with environment generation enabled.
2. Create/populate `ServerStorage/RBLXTerrainAssets` using the exact asset keys from `EnvironmentAssets.json`.
3. Install and open the RBLX Terrain Studio companion plugin.
4. Select the six terrain files from one tile folder: `Height.raw16`, `Colormap.raw24`, `Height.json`, `palette.json`, `Biome.raw8` and `Geology.json`. Also select that same folder's `Instances.json`.
5. Use **Write voxel Terrain** for the 3D terrain path when required. Then use **Place environment instances** to clone the tile's props into `Workspace/RBLX_Environment/<tile name>`.
6. Import adjacent tile manifests using their matching tile files. World-anchored IDs and bounds prevent duplicate placements at seams.

The instance stage can also run independently of voxel terrain writes after the seven files are selected; it does not require the terrain import button to have run. The native Heightmap/Colormap importer does not read instance manifests.

Placement is one undoable Studio recording. Use **Cancel current import** to stop after the current batch; one Studio Undo reverts a partial placement. Re-importing a tile replaces only its previous plugin-generated tile folder. A same-named folder not marked as plugin-generated is never deleted. Any manual edits made inside a generated tile folder are lost when that tile is re-imported.

## Current scope

This is surface-based scatter, not a full vegetation simulation. Density uses deterministic candidate lattices and a cluster-noise field; it does not simulate ecological succession, growth, wind, roots, collisions or species competition. Slope and biome suitability are heuristic filters. It does not create the tree/rock meshes, textures or LODs; those come from the supplied Roblox templates. Dense vegetation should use grouped/clump templates rather than one Roblox instance per blade or leaf.

The default per-tile budget is 12,000. If it is reached, the exporter retains candidates by deterministic priority hash. The result remains repeatable for that tile and settings, but changing the tile layout can change which candidates survive a saturated per-tile budget. Set the budget to zero for uncapped output only when the target Studio place can handle the resulting instance count. Keep individual export tiles manageable and import environmental tiles in separate Studio undoable operations.
