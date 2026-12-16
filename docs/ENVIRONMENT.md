# Environmental generation and Roblox asset manifests

Milestone 4.1 expands surface scatter into a deterministic, interaction-aware environmental pipeline. Blender exports placement and ecological metadata; the Roblox Studio companion resolves those records to developer assets or generates a replaceable primitive starter library.

## Blender controls

In RBLX Terrain → Environmental Generation, enable Generate Environmental Instances and adjust:

| Setting | Purpose |
|---|---|
| Tree / Rock / Ground Vegetation Density | Candidate probability multiplier, then weighted by biome and slope. |
| Category Scatter Spacing | World-space candidate lattice spacing for that category. |
| Minimum / Maximum Instance Scale | Seeded uniform scale range before simulated growth. |
| Maximum Instances per Tile | Deterministic per-tile output budget, limited to 50,000; zero selects the maximum supported count. |
| Avoid Environment Collisions | Applies deterministic footprint exclusion before output. |
| Collision Clearance | Extra separation between estimated circular footprints. |
| Simulate Ecological Growth | Enables deterministic age, maturity, competition, shade and survival calculations. |
| Ecological Age | Maximum age-cohort range in simulated years (0–300). |
| Use Roblox Model LOD | Requests native Model SLIM and MeshPart automatic render fidelity when placing assets. |

Density is not a percent of land area. Candidates must pass biome suitability, surface-slope and above-water checks. Category lattices are anchored to absolute world coordinates and modulated by broad deterministic cluster noise.

## Collision-aware placement

Every asset catalog entry has an estimated horizontal collision radius. The exporter multiplies this by candidate scale, compares nearby footprints in a spatial hash, and keeps deterministic priority winners when circles overlap plus the configured clearance. The process runs in a 64-stud neighborhood around the tile, then clips accepted results to that tile's half-open bounds. The exporter samples an 80-stud halo (20 terrain pixels) so collision and ecology decisions near tile edges see the same neighbors when the same region is exported using different tile sizes.

Collision radii are conservative authoring estimates, not exact Roblox bounding-box or physics queries. Developers should adjust catalog radii to match custom asset footprints. The filter cannot detect overhang, vertical intersections, underground geometry or arbitrary model-part intersections; those are outside this 2D surface scatter model.

## Ecological growth snapshot

When enabled, each candidate receives a deterministic age cohort derived from the seed and its world cell. Species-specific maturity curves estimate growth and biomass. Trees compete with nearby trees for growing space; surviving canopies provide distance-weighted shade to ground vegetation. Shade tolerance, environmental suitability and competition affect health, size and deterministic mortality. Rocks are unaffected.

This is a reproducible ecological snapshot at a selected maximum age, not a continuously running live ecosystem or a calibrated biological forecast. It does not simulate climate history, soil nutrients, water tables, fire spread, seasonal cycles, reproduction, seed dispersal or species-specific field research. Change the seed, age or biome profile to produce a different stand.

## Vegetation LOD

The companion marks static environment Models with Model.LevelOfDetail = SLIM and MeshParts with RenderFidelity = Automatic. SLIM requires Workspace.StreamingEnabled in the experience; it generates distance-scaled composite representations for static Models. Roblox's generated SLIM representation does not provide physics, collision detection or raycasting. Do not use it as gameplay collision or a hitbox. Animated or runtime-mutated models should not use static SLIM. MeshPart automatic fidelity uses Roblox's native distance-based render detail.

The Blender package does not generate a custom LOD mesh chain or impostors. LOD creation, streaming behavior and final visual quality are handled by Roblox's engine and should be reviewed in a published/play-tested experience.

## Automatic starter asset generation

In the Studio companion, click Generate missing starter assets. It creates primitive Model templates for all 17 catalog keys under ServerStorage/RBLXTerrainAssets: five trees, four rocks and eight vegetation clumps. Each model has a ground-contact pivot, basic material/color variation, anchored parts and a collision-radius attribute. The operation is undoable.

The generator never overwrites a child that already uses the requested key, so custom Models/BaseParts are preserved. These are functional placeholders for layout and pipeline testing, not final production art. They do not include authored MeshParts, texture maps, SurfaceAppearance, custom silhouettes, optimized collision meshes or artist-authored LODs. Replace generated models with custom direct-child Models/BaseParts when those assets are ready. Keep local +Y as up and the pivot at the ground contact point.

## Package and asset contract

Each exported tile contains optional Instances.json with:

- Format version 2, tile name/origin/dimensions, catalog keys and world-space placement transforms.
- Collision radius, ecological age/growth/health/biomass/shade, surface normal, scale, yaw, biome and category.
- Per-category output counts and collision/ecology/LOD configuration and rejection statistics.

The package root contains EnvironmentAssets.json, including each key's category, description, approximate collision radius and maturity/shade parameters. Templates are direct children of ServerStorage/RBLXTerrainAssets and must be Model or BasePart with Archivable enabled.

## Place instances in Studio

1. Export with Generate Environmental Instances enabled.
2. In Studio, use Generate missing starter assets for temporary primitive assets, or provide your own direct-child Models/BaseParts named by EnvironmentAssets.json.
3. Select the six terrain files from one tile folder: Height.raw16, Colormap.raw24, Height.json, palette.json, Biome.raw8 and Geology.json. Also select that same folder's Instances.json.
4. Click Place environment instances. The companion validates the manifest and all referenced templates before modifying Workspace.
5. Review Workspace/RBLX_Environment/<tile name>. Each tile is a separate undoable operation. Re-import replaces only a folder previously marked as plugin-generated.

The placement stage can run separately from voxel Terrain writing. The native Heightmap/Colormap importer does not read the instance manifest.

## Remaining limitations

This is a surface-based, static-world workflow. Collision uses configurable estimated circular radii; ecology is an offline snapshot approximation; LOD depends on Roblox streaming and its SLIM service; starter geometry is deliberately primitive. It is not a real-time ecological simulation, a full 3D collision solver, an automatic mesh/texture authoring tool or a substitute for manual Studio acceptance testing. High instance counts can still exceed practical memory/render budgets after collision filtering; use grouped vegetation clumps, moderate densities and manageable tile sizes.
