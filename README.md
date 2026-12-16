# RBLX Terrain Studio

A procedural Blender terrain authoring and Roblox interchange extension for **Legends of War**.

Primary target: Blender **5.3.1**. Supported baseline: Blender **4.5 LTS and newer**, with no upper version cap. The 3.6 line is intentionally unsupported because its LTS support ended in June 2025.

## Feature set

### Procedural terrain

- Deterministic, seeded fractal noise layers with domain warping.
- Large landmass shaping, coast shelves, island falloff and signed below-sea-level bathymetry.
- Directional mountain chains, ridges, broad shoulders, valley separation, hills, plateaus and terraces.
- Region profiles for Snowy Mountains, Highlands, River Valley, Western Plains, Swamplands, Southern Coast and Volcanic Ranges.
- Climate profiles for Temperate, Alpine, Arid, Tropical and Volcanic terrain.
- Advected hydraulic droplets with inertia, water evaporation and sediment-capacity deposition; priority-flood depression routing with multiple-flow-direction drainage and conservative thermal relaxation.
- World-coordinate climate fields classify Grassland, Temperate Forest, Wetland, Desert, Tropical Forest, Alpine, Tundra, Volcanic and Coastal biomes from temperature, moisture, elevation and slope.
- Biome-driven surface materials and per-biome topsoil, subsoil, fractured-rock and bedrock strata.
- Deterministic connected cave networks with chambers and cliff-shelf overhang descriptors; the Studio companion writes them as 3D voxel occupancy.
- Biome- and slope-aware environmental scatter with deterministic collision-footprint exclusion, ecological age/growth cohorts, tree competition, canopy shade and tile-stable interaction halos.
- Roblox-native vegetation LOD settings and a Studio companion generator for 17 replaceable primitive starter Models; developer assets can replace them without changing placement manifests.
- NumPy-accelerated rectangular heightfield generation when NumPy is available; a pure-Python fallback is retained for portability.

### Non-destructive editing

- Generated meshes include elevation, base elevation, slope, biome ID, temperature, moisture and material-paint attributes.
- Sculpt offsets are stored relative to the unsculpted procedural base and reapplied on regeneration.
- Material paint is stored separately, survives regeneration and is carried into mesh chunks.
- The material paint layer can be painted using Blender Vertex Paint Mode with a palette-driven brush.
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

Regular terrain meshes split into bounded chunks and export actual Roblox MeshPart payloads. Version-2 packages include High/Medium/Low render tiers with local camera-distance switching and hysteresis, watertight signed-distance collision volumes built from the heightfield plus generated cave/chamber/overhang descriptors, palette-derived vertex colors, and collision/render fidelity controls. The Studio companion can explicitly publish each LOD and collision mesh as persistent Roblox Mesh assets and store their IDs in the place. Version-1 packages remain importable. See docs/MESH_EXPORT.md.

## Installation

Build both Blender packages:

```bash
python scripts/build_extension.py
```

For Blender 4.5 LTS and newer, choose **Edit → Preferences → Get Extensions → Install from Disk** and select:

`dist/rblx_terrain_studio-0.11.0.zip`

The script also produces a manual add-on ZIP for environments that use the legacy add-on installer. It does **not** restore Blender 3.6 compatibility.

After installation, open the 3D Viewport, press **N**, and select **RBLX Terrain**.

## Legends of War starting configuration

The configured master region is 36,864 × 36,864 studs. Keep the same random seed and world envelope across all regions. Tile origins are world-space centers; tile boundaries sample the same world-coordinate noise field.

The default Roblox export tile ceiling is 8,192 studs. The exporter balances tile sizes so all outputs fit the 4-stud pixel grid and remain below Roblox's 4,096-pixel image limit.

## Roblox export workflow

1. Generate the terrain and use Sculpt Mode / Vertex Paint as needed.
2. Choose the material palette and set its paint brush from the sidebar.
3. Use **Export Roblox Terrain Package**.
4. Import large heightmap/colormap tiles through **Terrain Editor → Create → Import**. Follow each tile's `Studio.txt` values exactly.
5. Import the 64×64 L fixture before the production world to verify axes in your Studio environment. Use `docs/STUDIO_VALIDATION.md` for the acceptance checklist.
6. Use the Studio companion whenever the export requires depth-based strata, water, cave networks, chambers or overhangs. Select the six terrain handoff files from the same tile folder. The companion processes large tiles in bounded voxel-write blocks; the native importer remains a surface-only alternative.
7. For environmental placement, use Generate missing starter assets in the Studio companion or supply custom Models/BaseParts using the keys in the package's EnvironmentAssets.json. Select the same six terrain files plus that tile's Instances.json, then click Place environment instances. Enable Workspace instance streaming to use Model SLIM LOD. See docs/ENVIRONMENT.md.

## Mesh chunk workflow

1. Generate the terrain and click Create Roblox Mesh Chunks.
2. Configure camera-distance LOD thresholds, volumetric collision voxel size/depth, collision fidelity, render fidelity and shadows. Export the Roblox Mesh Package.
3. Keep MeshPackage.json and every referenced .meshbin file together.
4. In the Studio companion, select the manifest and all referenced binaries, then click Place mesh chunks with dynamic LOD. The plugin adds a LocalScript to StarterPlayerScripts and creates all three render variants per chunk.
5. For persistent reuse, click Publish/update persistent mesh assets. Set the asset name prefix and User/Group creator details. Roblox asset IDs and versions are registered under ReplicatedStorage/RBLXTerrainMeshAssets; save the place to keep the registry.

The mesh path uses EditableMesh construction and CreateMeshPartAsync. Asset publishing is a separate explicit operation and depends on a locally loaded Studio plugin plus Roblox asset-creation API availability and permissions; partial uploads are not undone by Studio Undo. Version-2 collision meshes are closed volume geometry with generated cave and overhang descriptors, but Roblox still approximates MeshPart physics collision. Hidden render LOD tiers remain in the DataModel and consume memory even when not visible. Version-1 packages remain importable with the legacy package-wide tier selector. See docs/MESH_EXPORT.md.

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

This is an active development project, not complete Gaea parity. Biome and cave generation are deterministic procedural approximations rather than climate simulation or hand-authored geological modeling. Cave and overhang generation is supported on every valid export tile; feature radii and extents adapt to the tile dimensions. Cave networks use stable shared-edge portals, allowing tunnels to continue across adjacent exported tiles when those tiles are imported with the companion plugin. The heightmap/colormap importer is surface-only; the Studio companion writes bounded voxel blocks rather than allocating a world-sized voxel volume. Multi-tile shaping requires selecting the complete rectangular group of adjoining, unchunked generated meshes; all selected tiles must have been generated with RBLX Terrain Studio 0.7.0 or newer and share a world sample spacing, terrain-field signature, seed, world envelope, elevation range and sea level. The connected edit mosaic is capped at 1.5 million samples; reduce mesh resolution or edit a smaller connected tile group when that limit is exceeded. Gaps, rotated/scaled meshes, chunk meshes and incompatible tile grids are rejected rather than bridged. Road profiles now preserve both route tie-ins, smooth vertical transitions over a configurable curve length and enforce a maximum longitudinal grade; routes are rejected when their endpoint elevations cannot meet that grade. This is terrain-authoring design, not a stamped civil-engineering road design or compliance certification. River shaping now routes a configured discharge through a series of channel reaches using Manning flow capacity, conserves water volume between reach storage and the downstream outlet, and transports sediment with channel-bed erosion and deposition. The river solver is a 1D reach approximation, not a full 2D free-surface or grain-size CFD model, and it does not create a separate visible water surface. Environmental scatter now includes deterministic circular-footprint collision exclusion, an age-cohort ecological snapshot with tree competition and canopy shade, and Roblox-native Model SLIM / MeshPart automatic render fidelity. The Studio companion can generate replaceable primitive starter Models for all 17 catalog keys without overwriting custom assets. These are approximations: collision uses estimated 2D radii rather than exact 3D model intersections; ecology is not a continuously running climate/soil simulation; SLIM requires instance streaming and its distant composite is not physical; starter geometry is not production-quality art. Dense worlds can still exceed practical instance budgets. Other future work includes manually authored cave graph editing, explicit biome transition painting and custom multi-tier mesh/texture generation.

## License

MIT. See `LICENSE`.
