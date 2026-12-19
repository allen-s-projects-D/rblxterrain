# RBLX Terrain Studio

A procedural Blender terrain authoring and interchange extension for configurable world-building workflows.

RBLX Terrain Studio 1.3 builds on the task-oriented sidebar with safer general-purpose starting settings, randomized scene seeds, debounced automatic terrain regeneration and selectable measurement units. Its five workspaces are **Create** for world setup and procedural generation, **Shape** for regions and terrain editing, **Surface** for materials and environmental placement, **Export** for analysis, previews and Roblox packages, and **Library** for reusable presets. The Export workspace contains Interactive Analysis & Visualization, while pinned Quick Access keeps Generate / Regenerate Terrain, memory estimation and frequently used world setup values visible above workspace navigation. Global search remains available across all workspaces.


Primary target: Blender **5.3.1**. Supported baseline: Blender **4.5 LTS and newer**, with no upper version cap. The 3.6 line is intentionally unsupported because its LTS support ended in June 2025.

New scene settings start with a modest **2,048 × 2,048-stud** footprint, a **129 × 129** authoring grid, a **512 MiB** generation-memory guard and a randomly selected seed. Use the refresh button beside Seed in Quick Access to choose another seed. These are editable starting values, not world-size or resolution limits.

## Live regeneration and measurement units

Enable **Auto Regenerate Terrain** in Quick Access to rebuild an existing terrain after terrain settings, procedural layer values or World Designer region properties/boundaries change. Edits are debounced (0.8 seconds by default) so a drag or a series of related changes produces one rebuild after editing pauses. It is off by default; generate the first terrain manually, then enable it. Automatic rebuilds use the same modal generator, memory preflight, 1.1-million-vertex cap and Esc cancellation as manual generation. High-resolution worlds can take time to rebuild, so disable Auto Regenerate while making broad batches of changes.

**Measurement Style** switches distance fields between Roblox studs, meters, centimeters, millimeters, kilometers, feet, inches and miles. Roblox defines one stud as 0.28 meters. The selector changes Blender's scene display/input scale only; terrain data, saved coordinates and Roblox exports remain in studs. Sculpted meshes and authored guide workflows retain their existing explicit update actions.

## Feature set

### Procedural terrain

- Deterministic, seeded fractal noise layers with domain warping.
- Large landmass shaping, coast shelves, island falloff and signed below-sea-level bathymetry.
- Directional mountain chains, ridges, broad shoulders, valley separation, hills, plateaus and terraces.
- Region profiles for alpine mountains, elevated highlands, river basins, grassland plains, wetlands, coastal lowlands and volcanic terrain.
- Climate profiles for Temperate, Alpine, Arid, Tropical and Volcanic terrain.
- Advected hydraulic droplets with inertia, water evaporation and sediment-capacity deposition; priority-flood depression routing with multiple-flow-direction drainage and conservative thermal relaxation.
- Optional physical-unit talus/scree redistribution follows the Thermal Erosion layer. The separate scree-fan tool creates independent debris fan meshes with down-fan grain-size sorting and deposit-depth attributes.
- SRTM HGT, ESRI ASCII Grid, GeoTIFF and Cloud Optimized GeoTIFF DEMs can be imported as packed reference images. Multi-file sources are reprojected into a shared projected CRS and mosaicked before blending into the base landmass.
- Surface morphology computes physical slope, downhill aspect, signed curvature, convexity and concavity. Seasonal cryosphere simulation models snowfall, degree-day melt, firn compaction and shallow-ice flow, then adds physical snow and ice thickness to the generated terrain surface.
- World-coordinate climate fields classify Grassland, Temperate Forest, Wetland, Desert, Tropical Forest, Alpine, Tundra, Volcanic and Coastal biomes from temperature, moisture, elevation and slope.
- Biome-driven surface materials and per-biome topsoil, subsoil, fractured-rock and bedrock strata.
- Continuous two-material surface composition driven by elevation/snowline, physical slope and aspect, curvature, moisture/water influence, geological profile, soil retention, erosion exposure, vegetation coverage and season. Mesh surfaces use linear-color and PBR blends; native Terrain uses world-coordinate-stable dithering between exact Roblox palette keys.
- Deterministic connected cave networks with chambers and cliff-shelf overhang descriptors; the Studio companion writes them as 3D voxel occupancy.
- World-anchored ecosystem scatter across tree species, ground flora, geology formations, riparian plants, natural debris and cryosphere features. Placement blends biome transitions and uses moisture, water-proximity, vegetation-cover, snow and glacier-ice fields; age cohorts, canopy competition, shade, fire and seed dispersal remain deterministic across tile halos.
- Roblox-native environment LOD settings and a Studio companion generator for 39 replaceable parametric reference Models across six ecosystem families; authored developer assets can replace them without changing placement manifests.
- NumPy-accelerated rectangular heightfield generation when NumPy is available; a pure-Python fallback is retained for portability.

### Reference-driven terrain and geological analysis

Use **Reference Elevation → Import Reference DEM** to import SRTM HGT, ESRI ASCII Grid, GeoTIFF or Cloud Optimized GeoTIFF data. Select multiple files to reproject them into a common projected CRS and mosaic their coverage with NoData handling. Sources without an embedded CRS require an explicit Source CRS; Target CRS can be left blank for shared-projection reuse or automatic local UTM/polar stereographic selection. The image stores source checksums, horizontal/vertical CRS metadata, projected bounds, coverage mask and unit conversions. GeoTIFF/COG band scale and offset metadata are applied automatically. Optional PROJ-based vertical datum conversion accepts an embedded or explicitly assigned source vertical CRS and a target vertical CRS; it rejects ballpark conversions and reports missing geoid grids rather than silently mixing datums.

GeoTIFF/COG, CRS inspection, reprojection and mosaicking require optional Rasterio/GDAL and pyproj support in Blender's Python. Install with `python -m pip install -r requirements-geospatial.txt` using Blender's bundled interpreter. Vertical datum conversion also requires the PROJ grid files for the selected coordinate operation. See [docs/SETTINGS.md](docs/SETTINGS.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Seasonal cryosphere generation accumulates precipitation as snow according to temperature, runs positive-degree-day melt, compacts persistent firn into glacier ice and advects ice downslope with a conservative shallow-ice flow approximation. Physical snow depth and ice thickness displace the visible terrain surface and are retained as point attributes. The model is a deterministic degree-day/shallow-ice terrain approximation, not a calibrated climate prediction or a full 3D Stokes solver.

**Generate Editable Scree Fans** creates separate fan mesh objects from steep local source slopes. Each object can be sculpted or moved independently and stores grain size, discrete grain class, deposit thickness and distance-to-toe attributes. Grain size tapers from coarse material at the apex to fine material at the fan toe; the geometry is a deterministic sorting approximation rather than a granular particle simulation.

### Non-destructive editing

- Generated meshes include elevation, base elevation, normalized and physical slope, aspect, curvature, physical snow-depth/water-equivalent/glacier-thickness, snow/ice suitability, biome ID, temperature, moisture and material-paint attributes.
- Sculpt offsets are stored relative to the unsculpted procedural base and reapplied on regeneration.
- An editable procedural layer stack separates base landmass, continental mountains, hydraulic erosion, river valleys, lake basins, regional elevation, thermal erosion and biome distribution. Layers support enable/disable, reordering, duplication, opacity/blending, World Designer region masks and saved project-local versions. Manual sculpt offsets remain a separate overlay. See [docs/LAYERS.md](docs/LAYERS.md).
- The World Designer adds editable polygon, Bezier and freehand region boundaries with independent terrain profiles, climate, biome, elevation offsets, transition distances, noise settings, priority blending and ordered-stack regeneration. See [docs/WORLD_DESIGNER.md](docs/WORLD_DESIGNER.md).
- Material paint and categorical biome-transition overrides are stored separately, survive regeneration and are carried into mesh chunks and tile exports.
- Base-color painting supports exact Roblox palette keys and a free RGB albedo brush. MeshPart packages support a base albedo image plus seven masked overlays, independent tangent-normal/roughness/metalness maps with up to three ordered masked overlays each, and file-backed UDIM atlas packing.
- The active Blender UV map is preserved during chunk creation and exported with per-corner seam splitting for all render LODs. File-backed UDIM tile sets share a packed, bounded atlas with UV remapping; all assigned authoring maps must use the same UDIM tile layout.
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
- Eight large landform generators use editable guide curves for branching ridges, mountain massifs, valleys, plateaus, escarpments, glacial troughs/cirques/moraines, volcanoes and barriers. Guide updates replace their own stored elevation layer and can be reversed independently. See [docs/LANDFORMS.md](docs/LANDFORMS.md).
- Automatic watershed analysis calculates Priority-Flood/MFD flow accumulation, D8 receiver routes, basin IDs, basin divides and Strahler stream order.
- Automatic river networks extract headwaters, tributaries and major reaches; channel width, depth and valley scale grow with stream order.
- Lake spillways can be routed automatically from the lowest viable shoreline point or from the sample nearest the 3D cursor, then connected into their downstream watershed network.
- River reaches produce closed water volumes, sharp drops produce waterfall curtains, and the 2D runoff solver can produce overland-water surface sheets.
- Coastal shaping creates beaches, tidal shelves, cliff lips and deterministic offshore islands using world-anchored island placement.
- Water geometry exports as a Roblox Studio-compatible MeshPackage.json with bounded meshbin chunks, water appearance metadata and separate collision behavior for water and islands.
- Selected generated terrain meshes are mosaicked into one world-space heightfield before edits. Pads, roads, rivers, deformation and erosion therefore cross tile boundaries and write matching shared edge elevations back to each tile.
- Erosion can run as one connected hydraulic, priority-flood/MFD drainage and thermal pass across a selected multi-tile region. The procedural baseline remains unchanged, so edits continue to be preserved as sculpt offsets during regeneration.
- Curve guides remain editable Blender objects; applying their shaping to terrain is a separate operation.

### Interactive terrain analysis

Open **Export → Interactive Analysis & Visualization** to display diagnostic copies of generated terrain without modifying the authoring mesh. Analysis controls are grouped into the same nested panel style as the rest of the workspace:

- Elevation and slope heatmaps, with slope expressed as an angle from 0–90 degrees.
- Log-scaled MFD flow accumulation and color-coded watershed basins with boundary lines. Run **Analyze Watersheds** first to populate those fields.
- Biome colors that respect regional/manual biome overrides, and the current Roblox material-paint overlay.
- Water-depth visualization sampled from existing lake/river meshes plus sea-level bathymetry. This is a static geometry snapshot, not a live fluid simulation.
- Marching-squares contour lines at a configurable vertical interval.
- Elevation cross-sections sampled along a selected Poly/Bezier curve. The profile includes separate topsoil, subsoil and fractured-rock depth guides based on export settings; these are stratigraphy boundaries, not reconstructed caves or arbitrary underground meshes.
- Terrain statistics for minimum/maximum elevation, average slope, mesh resolution and density, estimated 4-stud export sample count and estimated raster payload.

The raster payload estimate uses uncompressed height/color/biome image and raw-stream sizes. PNG compression and optional geology/environment sidecars are not predicted. Analysis overlays are disposable diagnostic objects stored separately from the source terrain. **Clear Analysis Visuals** removes generated overlays, contours and cross-sections.

### Terrain presets and Asset Browser library

RBLX Terrain Studio includes a schema-validated JSON preset library for mountain formations, river and lake configurations, regional terrain, biome/climate profiles, environmental asset collections, cave configurations and Roblox material profiles. The library includes built-in starting presets and stores user presets in Blender's per-user configuration directory. Import and export individual `.json` files to share them.

Open the **Library** workspace to apply a preset to the existing authoring systems. Mountain formations create editable landform guides; lake and regional presets create editable World Designer boundaries; river, biome and cave presets update their corresponding settings; material profiles install a local palette JSON; environmental collections constrain the exported asset keys to the selected supported set. Use **Save Current Settings as Preset** to capture the current guide or settings. Built-in presets are protected; only user presets can be deleted.

**Refresh Asset Browser** writes reusable, marked `.blend` proxy assets with preset IDs and categorized Asset Browser metadata, then registers the local folder as a Blender Asset Library. Drag an asset proxy into the scene and use **Apply Active Asset**, or choose the matching JSON preset from the Library workspace. Proxies are handles to preset definitions, not finished Roblox models.

Environmental asset collections select among the extension's supported placement keys. Production Models, meshes and textures remain replaceable user-provided templates in `ServerStorage/RBLXTerrainAssets`; the preset library does not bundle Roblox inventory assets. See [docs/PRESETS.md](docs/PRESETS.md).
 
### Preview and scale analysis

- A stepped surface proxy samples at exact 4-stud spacing for small regions, with separate sea-level water faces.
- A green/yellow/red slope overlay visualizes terrain gradients.
- A block-humanoid reference dummy measures 4.82 studs tall.

These are Blender inspection tools. The stepped preview is not native voxel Terrain; use the companion plugin or Studio importer for that. The 2D surface-hydrology tool simulates rainfall-runoff and sediment exchange across selected adjacent tiles and can generate a visible overland-water sheet.

### Mesh output

Regular terrain meshes split into bounded chunks and export actual Roblox MeshPart payloads. Version-3 packages include High/Medium/Low render tiers with local camera-distance switching and hysteresis, asset-backed on-demand tier loading, individually watertight signed-distance collision volumes plus tagged artist-authored watertight collision meshes, artist-preserved UVs with seam-split vertices, packed UDIM-capable RGBA atlases, and layered tangent-space normal, roughness and metalness maps. Custom palettes can define PBR roughness, metalness and micro-normal strength. The Studio companion can explicitly publish persistent Roblox Mesh assets and store their IDs in the place. Version-1 packages remain importable. The `RBLX_PBRPaint` vertex-color layer lets artists independently paint roughness, metalness and normal strength while retaining palette-derived defaults. See docs/MESH_EXPORT.md.

## Installation

Build both Blender packages:

```bash
python scripts/build_extension.py
```

For Blender 4.5 LTS and newer, choose **Edit → Preferences → Get Extensions → Install from Disk** and select:

`dist/rblx_terrain_studio-1.3.0.zip`

The script also produces a manual add-on ZIP for environments that use the legacy add-on installer. It does **not** restore Blender 3.6 compatibility.

After installation, open the 3D Viewport, press **N**, and select **RBLX Terrain**.

## World Designer

Generate the base terrain once, then use the **World Designer** sidebar section to add editable Poly, Bezier or freehand region boundaries. Regions can define mountain ranges, lakes, swamps, forests, plateaus and coastlines, each with its own relief, climate, biome, priority, elevation offset, blend distance and noise settings. Update or remove a selected region; the ordered layer stack is reevaluated and the separate sculpt and paint edits are preserved. See [docs/WORLD_DESIGNER.md](docs/WORLD_DESIGNER.md) for the complete workflow and current export limitations.

## Non-destructive Terrain Layer System

Open **N → RBLX Terrain → Procedural Layer Stack** to edit the ordered terrain-generation pipeline. The general-purpose stack separates Base Landmass, Continental Mountains, Hydraulic Erosion, River Valleys, Lake Basins, Regional Elevation Masks, Thermal Erosion and Biome Distribution. Toggle layers, reorder them, duplicate or remove non-base layers, tune layer-specific parameters, set opacity/blend modes, and include or exclude named World Designer regions. Save and restore named versions inside the Blender project. The required Base Landmass remains locked at the top.

Procedural generation runs first; manual sculpt offsets, painted materials and artist biome overrides remain separate and are reapplied/preserved on regeneration. See [docs/LAYERS.md](docs/LAYERS.md) for the stack model, controls and version-history workflow.

## Advanced Hydrology & Water Systems

Use **Roads, Rivers & Site Shaping** to analyze watersheds, inspect basin divides and flow accumulation, extract stream networks, and carve connected channels and valleys. Stream order controls tributary-to-main-river widths and valley scale. Lake regions support configurable shoreline inset, island meshes, lowest-point or cursor-positioned spillways, and downstream river generation. The 2D runoff solver can create an overland-water surface; steep river drops create waterfall volumes. Coastal shaping adds beaches, tidal flats, cliff lips and deterministic offshore islands.

Use **Export Hydrology Water Package** to write a standard MeshPackage.json and bounded meshbin water/island chunks. The existing RBLX Terrain Studio importer places these as MeshParts and reads per-chunk material, transparency, collision and drainage metadata. See [docs/HYDROLOGY.md](docs/HYDROLOGY.md) for the complete workflow and limits.

## Advanced Landform Sculpting

Use **Advanced Landform Sculpting** to create editable Blender curve guides for large-scale terrain features. The eight generators build continuous branching ridges, connected mountain massifs, broad valleys, elevated plateaus, steep escarpments, glacial ice-field accumulation, troughs/cirques/moraines, volcanic cones/craters/lobed lava fields and channels, and barriers with optional passes. Edit the guide geometry or its per-guide dimensions, then run **Update Terrain from Guide**. Each guide stores its own elevation-delta layer, so repeated updates do not accumulate and **Remove Landform** reverses only that guide's contribution. See [docs/LANDFORMS.md](docs/LANDFORMS.md) for tile-selection requirements, generator controls and limitations.

## World setup

Choose dimensions and a world envelope appropriate to the project. For tiled generation, keep the random seed and world envelope identical across adjoining tiles. Tile origins are world-space centers, and shared boundaries sample the same world-coordinate noise field.

The default Roblox export tile ceiling is 8,192 studs. The exporter balances tile sizes so all outputs fit the 4-stud pixel grid and remain below Roblox's 4,096-pixel image limit.

## Roblox export workflow

1. Generate the terrain, paint optional biome transitions and use Sculpt Mode / Vertex Paint as needed.
2. Choose the material palette and set its paint brush from the sidebar.
3. Use **Export Roblox Terrain Package**.
4. Import large heightmap/colormap tiles through **Terrain Editor → Create → Import**. Follow each tile's `Studio.txt` values exactly.
5. Import the 64×64 L fixture before the production world to verify axes in your Studio environment. Use `docs/STUDIO_VALIDATION.md` for the acceptance checklist.
6. For a complete world import, click **Export Complete Roblox World Package**, run **Validate Existing Export Package**, then use the Studio companion's **Import complete world from StudioHandoff.json** action. Select the root handoff and every studio_import_files dependency in one multi-file picker operation. The plugin preflights the full tile grid, seam report, terrain payloads, environment templates and optional hydrology/MeshPart packages, then imports the world in one undoable transaction.
7. Supply authored environment Models/BaseParts under **ServerStorage/RBLXTerrainAssets** using the keys in EnvironmentAssets.json, or generate parametric reference templates in the plugin. The complete-world import places environment instances automatically; optional custom LOD templates can provide RBLXTerrainLOD0/1/2 groups. See docs/ENVIRONMENT.md and docs/ROBLOX_EXPORT.md.

## Mesh chunk workflow

1. Generate the terrain and click Create Roblox Mesh Chunks.
2. Configure camera-distance LOD thresholds, volumetric collision voxel size/depth, collision fidelity, render fidelity and shadows. Export the Roblox Mesh Package.
3. Keep MeshPackage.json, every referenced .meshbin file and all referenced color/PBR .rgba sidecars together.
4. In the Studio companion, select the manifest, all referenced mesh binaries and color/PBR RGBA sidecars, then click Place mesh chunks with dynamic LOD. When all three render meshes and any albedo atlas are published and registered, the plugin installs a marked LocalScript and loads only the active tier per chunk. Without the complete registry, it places only LOD0 with Roblox RenderFidelity.Automatic rather than retaining three tiers.
5. For persistent reuse, click Publish/update persistent mesh assets. Set the asset name prefix and User/Group creator details. Roblox asset IDs and versions are registered under ReplicatedStorage/RBLXTerrainMeshAssets; save the place to keep the registry.

The mesh path uses EditableMesh construction and CreateMeshPartAsync. Asset publishing is a separate explicit operation and depends on a locally loaded Studio plugin plus Roblox asset-creation API availability and permissions; partial uploads are not undone by Studio Undo. Version-3 render meshes contain normalized UVs, an albedo atlas and aligned palette-driven PBR maps. All color/PBR image assets must be published and registered before SurfaceAppearance is applied; incomplete PBR image registries fall back to color-only rendering without disabling asset-backed geometry LOD. Collision meshes are partitioned into individually closed volume pieces and use generated or manually authored cave descriptors, but Roblox still approximates MeshPart physics collision. Published and registered render assets can be loaded on demand so inactive tiers are not retained; packages without the complete render-mesh/albedo registry use a single LOD0 mesh with Roblox RenderFidelity.Automatic. Version-1 packages remain importable with the legacy package-wide tier selector. See docs/MESH_EXPORT.md.

## Build the Studio companion

The companion source is in `roblox-studio-plugin/`. With Rojo 7.5+ installed:

```bash
cd roblox-studio-plugin
rojo build default.project.json --plugin RBLXTerrainStudio.rbxm
```

GitHub Actions also compiles the Luau source and builds the plugin model with pinned Luau and Rojo releases. This validates source syntax and package structure; it does not simulate the Roblox Studio runtime or replace the manual acceptance checklist.

See its README for single-tile compatibility, complete-world manifest import, replacement safety and large-world scan preflight.

## Automated releases

Push a semantic-version tag matching `blender_manifest.toml` (for example, `v1.2.3`) to run the automated release workflow. It runs the Blender 4.5/5.2/5.3 compatibility checks, builds the Extension and legacy ZIPs, compiles the Luau companion, builds the `.rbxm` plugin model, generates SHA-256 checksums, and publishes the assets with generated GitHub release notes. See [docs/RELEASING.md](docs/RELEASING.md) for the release procedure.

## Tests

Run the core/export/chunk/edit-layer and environmental scatter suite (including deterministic tile-partition checks):

```bash
python -m unittest discover -s tests -v
```

Run Blender registration, mesh generation, sculpt preservation and paint preservation inside Blender:

```bash
blender --background --factory-startup --python tests/blender_smoke.py
```

A GitHub Actions matrix tests the current published stable patch releases for Blender 4.5 LTS, 5.2 LTS and 5.3 (currently 4.5.17, 5.2.5 and 5.3.0). The jobs download Blender archives and matching SHA-256 manifests from the official stable release host, verify the archive checksum, then run the Blender runtime smoke test. A successful Python-only suite does not replace the Blender runtime matrix or a manual Roblox Studio import. The `Roblox Studio companion` workflow separately compiles the Luau plugin and builds the `.rbxm` package. `docs/STUDIO_VALIDATION.md` records the real-Studio acceptance checks.

## Remaining constraints

The geometry and package pipeline is implemented, but several behaviors remain platform- or art-dependent:

- Roblox cooks each MeshPart using approximate collision fidelity; closed mesh boundaries do not guarantee exact triangle-level physics. The export path exposes Tunable collision precision so you can choose a coarse-to-precise engine-generated shape per collision proxy. Collision export supports vertically single-valued surfaces, generated geology and manually authored cave descriptors. Folded or uncovered X/Z projections are rejected; arbitrary freeform underground surfaces should use the native voxel workflow.
- Three-tier custom mesh LOD is opt-in. Asset-backed tier loading requires all three render tiers (and the texture atlas, when present) to be published and registered as persistent assets. Without that registry, the importer places only LOD0 and uses Roblox RenderFidelity.Automatic; it does not retain the unused LOD1/2 meshes. Chunk models use atomic instance streaming so their render and collision set streams together when the experience enables Workspace.StreamingEnabled.
- Mesh asset publishing depends on Roblox Studio's current API capability and permissions. External asset uploads cannot be reverted with Studio Undo.
- Environmental placement still uses deterministic offline ecology approximations and replaceable parametric reference templates. Fire now propagates across a bounded four-wave local footprint, and seed dispersal supports up to four bounded generations. Climate stress, reproduction and succession remain offline approximations, not a continuously running ecosystem. The starter models are reference geometry; release-quality production art and specialized animations remain artist-supplied.
- Roblox automatically batches identical MeshParts into GPU draw calls when they share the same MeshContent and matching SurfaceAppearance or TextureContent. Keep repeated environment placements cloned from shared templates and reuse the same mesh/image asset IDs; distinct uploads or per-instance texture/SurfaceAppearance variants prevent that batching. This reduces render draw calls but does not remove per-instance hierarchy, replication, streaming or collision costs.
- Mesh exports support a palette/free-painted albedo field, a base albedo image plus seven masked overlays, authored tangent-normal/roughness/metalness maps with up to three masked overlays each, file-backed UDIM atlas packing, and artist UV maps with face-corner seam splitting. The `RBLX_PBRPaint` layer independently paints roughness, metalness and normal strength. Source UDIM tiles are packed into one bounded RGBA8 atlas per chunk with face-corner UV remapping; all assigned material maps must share the same tile layout.
- GitHub tests can validate Python logic, Luau syntax and package construction, but only a real Blender/Roblox Studio session can verify physics cooking, client streaming, mesh asset permissions and large-world performance.

The native voxel workflow remains the supported route for non-heightfield caves, overhangs and multi-valued underground geometry. Roblox native Terrain uses fixed 4×4×4-stud voxels; use the MeshPart route when you need sub-voxel surface detail. Roblox MeshPart collision modes, including PreciseConvexDecomposition and Tunable, remain engine-generated approximations rather than exact triangle collision. See `docs/STUDIO_VALIDATION.md` for the runtime acceptance cases.


## Large-world performance

Terrain generation is cancellable in the interactive Blender UI and reports progress while building heightfields, running erosion, assembling mesh rows and writing attributes. **Esc** cancels before commit and retains the previously generated terrain. World Designer's **Update Region Locally (Fast)** recalculates elevation and surface fields only in the changed region plus a two-sample analysis halo; use the ordered full-stack update after changing global procedural layers.

A bounded content-addressed cache reuses the base landmass/reference blend, mountain shaping, erosion, river, thermal/scree and biome/surface fields when their upstream grid and settings match. It shares the 48 MiB / three-entry process-wide LRU cap with drainage analysis. Generation records process RSS and elapsed time, then gradually calibrates the memory estimate from observed growth. **Preview & Analysis** offers Overview (128), Balanced (256) and Detail (512) LOD presets with adaptive curvature sampling; these are inspection meshes and never change authoring resolution.

Roblox export runs tile-by-tile, supports Escape between completed tiles and writes an atomic **ExportCheckpoint.json**. Re-running the same export in the same directory resumes only when its terrain, region, material and export signature matches. The checkpoint is retained until final hydrology, seam, streaming-thickness and package audits complete.

For a reproducible workstation benchmark, run:

```bash
python scripts/benchmark_performance.py --resolution 257 --width 8192 --depth 8192 --erosion-iterations 32 --output low-end-257.json
python scripts/benchmark_performance.py --resolution 385 --width 8192 --depth 8192 --erosion-iterations 64 --output low-end-385.json
```

Run these commands on the lowest-spec authoring PC you intend to support, and keep their JSON output with release testing. The benchmark records machine details, stage timings and observed process memory. Roblox client memory and rendering must still be measured in the running client with Performance Stats, Developer Console and MicroProfiler; export package size is not a memory measurement. Environment placements are grouped into 256-stud atomic streaming sectors with SLIM LOD. Repeated cloned MeshParts can be automatically batched by Roblox when MeshContent and textures/SurfaceAppearance match, although each placement remains an Instance and keeps its own streaming/physics/hierarchy cost. Export reports warn about cave roofs and overhangs thinner than 64 studs (16 native Terrain voxels), which may disappear for streamed clients. See [docs/PERFORMANCE.md](docs/PERFORMANCE.md) and [docs/STUDIO_VALIDATION.md](docs/STUDIO_VALIDATION.md) for the benchmark methodology and low-end streaming acceptance matrix.

## License

MIT. See `LICENSE`.
