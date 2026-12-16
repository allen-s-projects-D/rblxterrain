# RBLX Terrain Studio

A procedural Blender terrain authoring and Roblox interchange extension for configurable, large-scale environments.

Primary target: Blender **5.3.1**. Supported baseline: Blender **4.5 LTS and newer**, with no upper version cap. The 3.6 line is intentionally unsupported because its LTS support ended in June 2025.

## Feature set

### Procedural terrain

- Deterministic, seeded fractal noise layers with domain warping.
- Large landmass shaping, coast shelves, island falloff and signed below-sea-level bathymetry.
- Directional mountain chains, ridges, broad shoulders, valley separation, hills, plateaus and terraces.
- Landform profiles for Snowy Mountains, Highlands, River Valley, Plains, Swamplands, Southern Coast and Volcanic Ranges.
- Climate profiles for Temperate, Alpine, Arid, Tropical and Volcanic terrain.
- Advected hydraulic droplets with inertia, water evaporation and sediment-capacity deposition; priority-flood depression routing with multiple-flow-direction drainage and conservative thermal relaxation.
- World-coordinate climate fields classify Grassland, Temperate Forest, Wetland, Desert, Tropical Forest, Alpine, Tundra, Volcanic and Coastal biomes from temperature, moisture, elevation and slope. A separate vertex-paint layer lets artists manually override biome IDs without overwriting material paint.
- Biome-driven surface materials and per-biome topsoil, subsoil, fractured-rock and bedrock strata.
- Deterministic connected cave networks with chambers and cliff-shelf overhang descriptors. Marked Blender 3D Curves can also define authored cave centerlines that clip and continue across tile boundaries; the Studio companion writes them as voxel occupancy.
- Biome- and slope-aware environmental scatter with deterministic collision-footprint exclusion, ecological age/growth cohorts, tree competition, canopy shade and tile-stable interaction halos.
- Roblox-native vegetation LOD settings and a Studio companion generator for 17 replaceable primitive starter Models; developer assets can replace them without changing placement manifests.
- NumPy-accelerated rectangular heightfield generation when NumPy is available; a pure-Python fallback is retained for portability.

### Non-destructive editing

- Generated meshes include elevation, base elevation, slope, biome ID, temperature, moisture, material-paint and biome-paint attributes.
- Sculpt offsets are stored relative to the unsculpted procedural base and reapplied on regeneration.
- Material paint and discrete biome overrides are stored separately, survive regeneration and are carried into mesh chunks.
- The material and biome paint layers can be painted using separate Blender Vertex Paint Mode brushes. Black/unpainted biome vertices retain automatic climate classification.
- Regeneration preservation requires the regular grid topology. Do not enable Dyntopo or remesh the generated source before regeneration; those operations change vertex topology.

### Roblox Terrain pipeline

- Production heightmaps use **one pixel per 4 × 4-stud Terrain voxel**.
- Tiles never exceed **4,096 × 4,096 pixels** at the engine boundary; environmental exports reserve a 20-pixel halo and cap each tile core at 4,056 pixels. Large regions are split into balanced tiles.
- Every tile includes a primary 16-bit grayscale PNG, an 8-bit grayscale compatibility fallback with identical elevation bounds, an exact RGB colormap PNG, raw height/material streams, an unsigned-byte `Biome.raw8` field, a `Geology.json` cave/overhang/strata sidecar, optional `Instances.json` environmental placements, JSON metadata, a palette snapshot and exact Studio selection instructions. The package root also contains `EnvironmentAssets.json` with the expected Roblox template keys.
- Height values use one fixed shared world range across tiles. No independent tile normalization.
- Erosion is built once over the world domain, and each tile uses a one-voxel halo for border slope evaluation; tile partitioning does not change exported height or automatic colormap samples.
- Sculpt, building-pad, road, river, deformation-brush and connected-erosion offsets are captured from `RBLX_BaseElevation` in world studs and applied to the regenerated export field, including edited chunk meshes. Export rejects incomplete edit layers, mismatched source settings and unapplied object transforms.
- An orientation fixture contains an L-shaped landmark to detect mirrored or rotated image mapping.
- The editable stock palette contains Roblox's documented standard material RGB keys. Additional Expanded Terrain material definitions use fixed slots 23–63; stock material slots 2–22 are not reassigned. The Studio companion can validate/configure empty custom slots before using the native Heightmap/Colormap importer.
- The Roblox Studio companion writes native 4-stud voxels with biome-dependent strata, water, connected cave tunnels, chambers and cliff overhangs. Adjacent export tiles receive deterministic shared-edge cave portals, and small export tiles retain cave and overhang generation. The importer streams bounded voxel-write blocks and retains compatibility with older packages.
- The companion also validates `Instances.json` and clones the referenced Models/BaseParts from `ServerStorage/RBLXTerrainAssets`, aligning their up axis to the sampled terrain normal. Environment placement is separately undoable and supports tile re-import.

### Complete terrain shaping

- Building pads flatten a rectangular site around the 3D cursor with a configurable feathered cut/fill transition.
- Styled Bézier and Poly curves can be applied as physical road corridors or carved river channels. Roads grade a corridor to the sampled centerline profile with adjustable shoulders and crown; rivers cut a bed with configurable depth and banks.
- A cursor-centered deformation brush supports raise, lower, smooth and flatten modes with radius and falloff controls.
- Selected generated terrain meshes are mosaicked into one world-space heightfield before edits. Pads, roads, rivers, deformation and erosion therefore cross tile boundaries and write matching shared edge elevations back to each tile.
- Erosion can run as one connected hydraulic, priority-flood/MFD drainage and thermal pass across a selected multi-tile region. The procedural baseline remains unchanged, so edits continue to be preserved as sculpt offsets during regeneration.
- Curve guides remain editable Blender objects; applying their shaping to terrain is a separate operation.

### Preview and scale analysis

- A stepped surface proxy samples at exact 4-stud spacing for small regions, with separate sea-level water faces.
- A green/yellow/red slope overlay visualizes terrain gradients.
- A block-humanoid reference dummy measures 4.82 studs tall.

These are Blender inspection tools. The stepped preview is not native voxel Terrain; use the companion plugin or Studio importer for that.

### Mesh output

Regular terrain meshes split into bounded chunks and export actual Roblox MeshPart payloads. Version-2 packages default to one render mesh per chunk with Roblox Automatic render fidelity and optional engine SLIM/atomic streaming. Custom High/Medium/Low camera-distance LOD meshes remain an opt-in option with additional memory cost. Packages include per-vertex colors, world-aligned X/Z UV coordinates, optional preuploaded image textures and watertight signed-distance collision volumes with generated and authored cave paths. The collision exporter resamples the actual deformed mesh surface, so horizontal sculpt movement is supported while retaining the source grid topology. Sampling adapts as needed to keep each chunk's collision shell individually closed and within the single-MeshPart limits. When instance streaming is enabled, chunk models stream atomically and use Roblox SLIM for distant rendering. Version-1 packages remain importable. See docs/MESH_EXPORT.md.

## Installation

Build both Blender packages:

```bash
python scripts/build_extension.py
```

For Blender 4.5 LTS and newer, choose **Edit → Preferences → Get Extensions → Install from Disk** and select:

`dist/rblx_terrain_studio-0.12.0.zip`

The script also produces a manual add-on ZIP for environments that use the legacy add-on installer. It does **not** restore Blender 3.6 compatibility.

After installation, open the 3D Viewport, press **N**, and select **RBLX Terrain**.

## World and tile configuration

The default authoring dimensions are 8,192 × 8,192 studs. Change width, depth and world envelope to suit the project. Keep the same random seed and world envelope across adjacent tiles. Tile origins are world-space centers, and shared world-coordinate samples remain deterministic across generation calls.

The default Roblox export tile ceiling is 8,192 studs. The exporter balances tile sizes so every output fits the 4-stud pixel grid and stays below the 4,096-pixel image limit.

## Roblox export workflow

1. Generate the terrain and use Sculpt Mode / Vertex Paint as needed.
2. Choose the material palette and set its paint brush from the sidebar.
3. Use **Export Roblox Terrain Package**.
4. Import large heightmap/colormap tiles through **Terrain Editor → Create → Import**. Follow each tile's `Studio.txt` values exactly.
5. Import the 64×64 L fixture before the production world to verify axes in your Studio environment. Use `docs/STUDIO_VALIDATION.md` for the acceptance checklist. For manual cave paths, create a Blender 3D Curve, set its depth profile through control points, select it, and click Use Selected Curves as Cave Paths. For manual biomes, select a biome brush and paint the separate biome layer in Vertex Paint Mode.
6. Use the Studio companion whenever the export requires depth-based strata, water, cave networks, chambers or overhangs. Select the six terrain handoff files from the same tile folder. The companion processes large tiles in bounded voxel-write blocks; the native importer remains a surface-only alternative.
7. For environmental placement, use Generate missing starter assets in the Studio companion or supply custom Models/BaseParts using the keys in the package's EnvironmentAssets.json. Select the same six terrain files plus that tile's Instances.json, then click Place environment instances. Enable Workspace instance streaming to use Model SLIM LOD. See docs/ENVIRONMENT.md.

## Mesh chunk workflow

1. Generate the terrain and click Create Roblox Mesh Chunks.
2. Keep custom three-tier LOD disabled for the lowest render-instance count, or enable it and configure camera-distance thresholds. Configure collision voxel size/depth, collision/render fidelity and shadows. Optionally set a preuploaded texture image asset ID and repeat size. Export the Roblox Mesh Package.
3. Keep MeshPackage.json and every referenced .meshbin file together.
4. In the Studio companion, select the manifest and all referenced binaries, then click Place mesh chunks. Custom three-tier packages also install a LocalScript in StarterPlayerScripts; single-tier packages use native RenderFidelity and Model SLIM.
5. For persistent reuse, click Publish/update persistent mesh assets. Set the asset name prefix and User/Group creator details. Roblox asset IDs and versions are registered under ReplicatedStorage/RBLXTerrainMeshAssets; save the place to keep the registry.

The mesh path uses EditableMesh construction and CreateMeshPartAsync. Asset publishing remains an explicit operation that requires Roblox Studio asset-create/update permissions; successful external uploads are not undone by Studio Undo. UV coordinates are generated automatically, while custom image files must be uploaded to Roblox first and referenced by their image asset ID. Version-2 collision meshes are individually closed signed-distance volumes, but Roblox still cooks MeshPart physics using approximate collision fidelity rather than exact triangle contact. Chunk models use atomic instance streaming and engine SLIM when Workspace.StreamingEnabled is enabled. The default single-tier package contains one render mesh per chunk. Only the optional custom three-tier mode keeps all three variants present while a chunk is streamed in; with streaming disabled, all chunk instances remain loaded. Version-1 packages remain importable with the legacy package-wide tier selector. See docs/MESH_EXPORT.md.

## Build the Studio companion

The companion source is in `roblox-studio-plugin/`. With Rojo 7.5+ installed:

```bash
cd roblox-studio-plugin
rojo build default.project.json --plugin RBLXTerrainStudio.rbxm
```

GitHub Actions also compiles the Luau source and builds the plugin model with pinned Luau and Rojo releases. This validates source syntax and package structure; it does not simulate the Roblox Studio runtime or replace the manual acceptance checklist.

See its README for import steps and the direct voxel import limit.

## Tests

Run the core/export/chunk/edit-layer and environmental scatter suite (including deterministic tile-partition checks):

```bash
python -m unittest discover -s tests -v
```

Run Blender registration, mesh generation, sculpt preservation and paint preservation inside Blender:

```bash
blender --background --factory-startup --python tests/blender_smoke.py
```

A GitHub Actions matrix is configured for Blender 4.5 LTS, 5.2 LTS and 5.3.1. A previous runner startup failure prevented test steps from executing, so compatibility must be verified by a successful matrix run before treating it as certified. A successful Python-only suite does not replace the Blender runtime matrix or a manual Roblox Studio import. The `Roblox Studio companion` workflow separately compiles the Luau plugin and builds the `.rbxm` package. `docs/STUDIO_VALIDATION.md` records the real-Studio acceptance checks.

## Known limitations

This is an active development tool, not complete Gaea parity. Biome classification and generated cave systems remain deterministic procedural approximations rather than a climate simulation or full geological authoring system. Manual cave paths are supported through marked Blender 3D Curves, but there is no dedicated node-graph/chamber editor; arbitrary underground cavities sculpted directly into a mesh are not reconstructed by the signed-distance heightfield collision workflow. Biome painting supports discrete categorical overrides rather than continuous blended biome weights. The heightmap/colormap importer is surface-only; full-depth features use bounded voxel writes in the Studio companion. Multi-tile shaping requires a complete rectangular set of adjoining, unchunked meshes generated with compatible field signatures and shared world settings; the connected edit mosaic is capped at 1.5 million samples. Collision resampling supports horizontal vertex displacement, but it still requires a continuous, vertically sampleable upper surface and the source grid topology. Roblox MeshPart physics remains an engine approximation, not exact triangle collision. UVs and image assignment are supported, but image artwork must be authored separately, uploaded to Roblox, and supplied as an image asset ID. Asset publishing requires account permissions and external uploads are not undone by Studio Undo. Chunk models stream atomically and use engine SLIM only when Workspace.StreamingEnabled is enabled; the default single-tier mode keeps one render mesh per resident chunk, while custom three-tier mode keeps all three variants. Road profiles enforce a maximum longitudinal grade but are not certified civil-engineering designs. River shaping now uses a two-dimensional depth-averaged shallow-water grid with eight-neighbour Manning fluxes, an explicit upstream source, downstream discharge, lateral floodplain spill, and coupled sediment erosion/deposition. It is a stable terrain-authoring approximation, not a full wave-resolving CFD solver. Environmental ecology is an offline age-cohort snapshot, not a continuously running climate/soil simulation, and starter environmental models are primitive templates rather than production art.

## License

MIT. See `LICENSE`.
