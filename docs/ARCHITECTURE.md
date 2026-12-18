# Architecture

RBLX Terrain Studio separates the procedural field, Blender authoring, Roblox package export, and Roblox Studio voxel writer.

## Blender extension

- `rblxterrain/noise.py`: deterministic value noise, fBm, ridged noise and domain warping.
- `rblxterrain/engine.py`: rectangular signed heightfields, continent masks, coherent mountain ranges, coastal shelves and bathymetry. NumPy generation is processed in row slabs to cap temporary memory; a pure-Python fallback is available.
- `rblxterrain/hydrology.py`: Priority-Flood depression routing, multiple-flow-direction runoff accumulation and widened drainage carving.
- `rblxterrain/overrides.py`: resampling of persistent sculpt and material-paint edit fields.
- `rblxterrain/layers.py`: validated ordered layer schemas, elevation blend modes, region-mask rasterization and Blender-independent layer evaluation.
- `rblxterrain/materials.py`: editable stock/custom material palette, exact RGB validation and Blender-linear/sRGB conversion.
- `rblxterrain/pbr.py`: deterministic palette-driven tangent-space normal, roughness and metalness map baking for mesh chunks.
- `rblxterrain/biomes.py`: world-coordinate temperature/moisture fields, deterministic nine-biome classification, palette mapping and Blender color conversion.
- `rblxterrain/strata.py`: validated per-biome topsoil, subsoil, fractured-rock and bedrock profiles.
- `rblxterrain/caves.py`: deterministic cave tunnel graphs, junction chambers and cliff-shelf overhang descriptors.
- rblxterrain/environment.py: world-anchored six-family ecosystem scatter; biome-transition species blending; moisture, water-proximity, vegetation, snow/glacier and geology suitability; spatial-hash footprint exclusion; age-cohort growth, canopy competition/shade, fire/seed dispersal and environment metadata.
- `rblxterrain/roblox_package.py`: 4-stud sample generation, balanced tiling, climate material maps, raw height/material/biome streams, geology and environment sidecars, metadata and Studio instructions.
- `rblxterrain/mesh_chunks.py`: crack-free regular-grid chunk planning and Roblox mesh preflight metrics.
- `rblxterrain/mesh_export.py`: versioned binary MeshPart payloads, endpoint-preserving render LOD grids and validated triangle/color streams.
- `rblxterrain/mesh_volume.py`: signed-distance terrain/cave/overhang collision volumes, marching-tetrahedra extraction and Roblox-safe mesh-piece splitting.
- `rblxterrain/export.py`: streaming, stdlib PNG and raw binary writers.
- `operators.py`, `preview_ops.py`, `shaping_ops.py`, `advanced_shaping_ops.py` and `ui.py`: Blender properties, generation, painting, environmental scatter controls, mesh splitting, preflight, Roblox export, stepped 4-stud preview, slope visualization, character scale reference and terrain editing.
- `rblxterrain/shaping.py`: Blender-independent multi-tile mosaics, building pads, constrained road-grade profiles with vertical-curve smoothing, river reach hydraulics and sediment transport, deformation brushes, slope recomputation and connected erosion.
- `rblxterrain/landforms.py`: Blender-independent, deterministic ridge, massif, valley, plateau, cliff, glacier, volcano and barrier elevation-delta generators.
- `landform_ops.py`: editable Blender landform guide curves, per-guide settings and replaceable point-attribute edit layers.
- `layer_ops.py`: persistent Blender layer PropertyGroups, stack editing operators and project-local JSON version snapshots stored as Text datablocks.
- `rblxterrain/presets.py`: versioned JSON preset schema, category-specific allowlists, validation, user-library storage and portable import/export.
- `preset_ops.py`: Blender preset capture/application, Asset Browser proxy generation, local asset catalog registration and preset management operators.
- `blender_compat.py`: the only location for Blender version checks and small API adapters.

The procedural engine does not require `bpy`. NumPy is used by the fast Blender path when available; the pure-Python generator remains available for standalone tests and portability.

## Edit preservation

Generated mesh vertices store the procedural baseline in `RBLX_BaseElevation`. The difference between the current vertex Z and that baseline is the sculpt delta. On regeneration, the procedural field is rebuilt, the stored delta is resampled and applied, and a new baseline is written.

Procedural generation itself runs through the ordered scene layer stack. Each layer handler starts from the accumulated field and returns a candidate heightfield; opacity, blend mode and an optional world-space World Designer region mask are applied before the next layer. The Base Landmass is required and must remain first. The default stack separates mountain relief from the base continent, hydraulic erosion, river carving, lake and non-lake regional shaping, thermal relaxation and biome classification. World Designer region updates trigger the full ordered evaluator so downstream layers are not bypassed.

The procedural stack is separate from mesh edits. After all procedural layers evaluate, the existing sculpt-delta field is reapplied. Material paint and manual biome overrides are likewise captured and restored independently. Named versions serialize the ordered layer properties plus generation controls to JSON in Blender Text datablocks, so snapshots persist inside the .blend project.
Terrain presets use a separate, versioned JSON schema stored in Blender's per-user configuration directory. They are portable between projects and machines. A local Asset Browser folder contains marked .blend proxy objects whose custom properties point back to JSON preset IDs; the JSON remains canonical. Preset application creates guides/boundaries or updates generation/export settings through the same operators and property groups already used by the authoring workflow.

Material painting is stored in the point-domain color attribute `RBLX_MaterialPaint`. It is captured before regeneration, resampled to the new grid and copied into mesh chunks. During export, the linear paint color is converted to sRGB bytes and quantized to the nearest configured palette key. NumPy and scalar conversion paths use the same sRGB-byte distance metric. Paint data with missing chunk coverage is rejected rather than silently filled with a default color. Dyntopo and remeshing change the regular grid topology and therefore are not supported by this preservation workflow.

## World coordinates

The configured world envelope is the shared scale for a continuous tiled world. The same seed and envelope must be used for every tile. Tile origins are world-space centers. The world minimum X/Z bounds must align to the 4-stud voxel grid. Procedural noise is evaluated using world coordinates, so samples that represent the same world coordinate are deterministic across separate generation calls. Export erosion is computed once over a shared coarse world field, then sampled consistently into all tiles. A one-cell halo around every tile produces identical edge gradients for automatic material classification.

Blender coordinates map to Roblox as follows:

| Blender | Roblox |
|---|---|
| X | X |
| Y | Z |
| Z | Y |

Heightmap rows are emitted north-to-south (positive Z to negative Z); columns run negative X to positive X.

## Site shaping

`advanced_shaping_ops.py` collects selected generated meshes into one world-space sample mosaic through `rblxterrain/shaping.py`. It requires a complete rectangular sample lattice with equal per-axis spacing and matching terrain-field signature, seed/world envelope/height/sea-level metadata. Interior overlaps, gaps and mosaics above 1.5 million samples are rejected; for multi-tile edits, older meshes must be regenerated with version 0.7.0 or newer to stamp the shared field signature; single-tile edits remain compatible with older generated meshes. Shared edge samples are averaged on input, edited once, then written back identically to every tile. Building pads, constrained road grading, river-channel excavation plus reach-scale water/sediment simulation, deformation brushes and connected erosion all use this shared grid; `RBLX_BaseElevation` is left unchanged so edits remain persistent offsets. The existing curve tools style and conform Bézier/Poly guides; applying a styled curve is a separate physical terrain operation.

Connected erosion normalizes the selected world elevations to the generated height range, runs advected hydraulic droplets, priority-flood/MFD drainage and conservative thermal relaxation once over the assembled mosaic, then converts the result back to world studs. This allows flow paths and thermal movement to cross tile boundaries instead of restarting at each mesh edge.

Road design resamples the centerline by world station, smooths its target profile over a configurable vertical-curve length, preserves endpoint tie-ins and iteratively enforces a maximum longitudinal grade. River design first carves a cross-section, then uses a 1D reach solver. The solver routes water storage using Manning flow capacity in SI units, tracks sediment solid volume, and applies rate-limited bed erosion and deposition. Its water and sediment balances are exposed as curve custom properties.

Large landforms use editable guide curves. The Blender-independent generator evaluates additive elevation fields for each guide; the operator stores that contribution in a dedicated point attribute on each participating terrain tile. Updates apply the difference between the new and previous layer, and deletion removes only that layer. Ridge and barrier generators use open splines; massif, plateau and volcano generators use closed footprints. Connected tile selection and the existing 1.5-million-sample mosaic limit are retained.

## Preview and analysis

`preview_ops.py` builds a bounded stepped mesh proxy at exact 4-stud spacing for small areas. It adds slope visualization and a 4.82-stud block-humanoid scale marker. These are authoring aids only; the preview does not recreate all solid/liquid voxel channels and is not a native Terrain replacement.

## Roblox export paths

1. **Native Terrain Importer:** 16-bit height PNG plus exact-byte RGB colormap PNG, one 4-stud voxel per pixel, with an 8-bit height fallback using identical elevation bounds. Black/white heights use a fixed shared world range; every tile carries exact selection size and center instructions. Sculpt, pad, road, river, deformation and connected-erosion deltas are sampled from Blender's regular-grid edit layer and applied before export. This is the recommended path for large world tiles.
2. **Studio companion plugin:** raw16 elevation and raw24 material streams are read directly and written with `Terrain:WriteVoxelChannels`. It is intended for smaller feature tiles, additional voxel channels, water and the early cave pass.
3. **Mesh chunks:** conventional meshes are split into regular patches under the configured triangle and side-length limits. Chunks reuse source border samples exactly.
4. **Environment instances:** each tile exports `Instances.json` with world-space transforms and environmental context. The Studio companion resolves each `asset_key` against `ServerStorage/RBLXTerrainAssets` and places all six ecosystem families into spatial-sector Models, preserving per-placement biome/environment attributes.

## Advanced generation data flow

Blender generation evaluates temperature and moisture from absolute world coordinates plus seed, latitude, elevation and slope. Adjacent samples therefore receive the same climate values independent of tile layout. The nine biome IDs are stored as point attributes (`RBLX_BiomeId`, `RBLX_Temperature`, `RBLX_Moisture`) and the automatic material paint is derived from the classified biome; explicit vertex paint remains the surface override.

Roblox export writes `Biome.raw8` in the same north-to-south row order as the height/material streams. `Geology.json` contains deterministic 3D cave segments and chamber spheres, oriented overhang descriptors, a biome-ID lookup and per-biome depth profiles. The Studio companion buckets cave/ledge descriptors by 128-pixel spatial chunks before evaluating voxels, applies strata below the surface, carves graph geometry and adds ledge occupancy. These data are optional for legacy packages but must be loaded together.

Tile-local cave graphs are joined by deterministic shared-edge portals. Both sides derive the portal coordinate and vertical placement from the shared one-cell height halo, so tunnel segments and junction chambers meet across adjacent exports. Cave and overhang dimensions adapt to the tile footprint and remain enabled on small valid tiles. Heightmap and colormap imports remain surface-only; the Studio companion uses bounded voxel-write blocks for full 3D features.

Environmental candidates use category-specific lattices anchored at world coordinate zero, then receive deterministic jitter and low-frequency cluster weighting. Biome and slope suitability remove inappropriate placements. Export evaluates an 80-stud halo, applies deterministic yaw-aware footprint collision exclusion, blends species over neighboring biome samples, blends rock families with sedimentary/igneous/metamorphic surface geology, samples moisture/water/vegetation/snow/glacier fields, then calculates seeded age-cohort growth, moisture-driven water availability, canopy competition/shade, riparian suitability, debris decay and fire/seed dispersal before clipping placements to tile bounds. A deterministic priority-hash budget can reduce dense tiles.

The version-2 environment manifest carries six category counts/groups, collision radii, age/growth/health/biomass/shade/canopy/decay fields, biome-blend and environmental-context samples, surface normals, yaw, scale, biome and asset keys. The Studio companion supports version 1 and 2, validates referenced keys, places static Models/BaseParts as one undoable tile operation, applies native Model SLIM and MeshPart automatic render fidelity when enabled, and can generate missing primitive starter assets without replacing existing custom templates. SLIM requires instance streaming and its distant composite has no physics or raycasting.

## Version policy

The supported baseline is Blender 4.5 LTS and newer, with no maximum-version cap. Blender 3.6 and 4.2 are intentionally not supported. The extension package includes `blender_manifest.toml`; the source also retains `bl_info` for Blender's manual add-on installer. The 4.5, 5.2 and 5.3.1 compatibility matrix is defined in `.github/workflows/blender-compatibility.yml`.


## Roblox mesh packages

The mesh exporter reads post-sculpt Blender chunk meshes, validates regular-grid topology and writes version-3 .meshbin packages. Render variants use endpoint-preserving grid decimation at High/Medium/Low tiers. When all three persistent render meshes and any albedo atlas are registered, Studio creates only LOD0 initially and attaches a client LocalScript that loads requested asset tiers on demand by chunk bounding-sphere distance, applying configurable transitions and hysteresis. If the complete registry is unavailable, Studio creates only LOD0 with `RenderFidelity.Automatic` and does not instantiate unused render tiers. Optional PBR map assets do not block asset-backed geometry LOD. Version-1 packages remain supported with package-wide tier selection.

Collision is generated independently from the render meshes. A sampled signed-distance volume closes the heightfield with top, bottom and side boundaries, subtracts generated cave tunnels/chambers, and unions generated cliff shelves. The marching-tetrahedra surface is split into multiple MeshPart payloads under vertex/triangle limits. The volume uses the edited vertical heightfield but requires regular X/Z sample positions; arbitrary underground mesh edits are not inferred. Roblox still approximates each MeshPart collider according to CollisionFidelity, so collision seams and cave passages require Studio runtime acceptance. Separately tagged Blender mesh objects (`rblxterrain_collision_source=true`) can add authored watertight collision volumes for freeform cave and overhang geometry. They are exported as independent collision pieces after manifold validation; self-intersections are not detected and sources must fit within one chunk.

The Studio companion optionally publishes every render/collision payload as a reusable Roblox Mesh asset through the current AssetService asset-creation APIs. It stores the resulting IDs and version metadata in a marked ReplicatedStorage registry, reuses registered IDs for placement, and falls back to package binaries when appropriate. Publishing is an explicit operation; it requires a locally loaded Studio plugin and currently supported asset-publishing capabilities/permissions. Already-uploaded inventory assets are not reverted by Studio Undo. Studio placement is batched, cancellable and recorded as one undoable package operation.


## Performance and cooperative generation

`rblxterrain/engine.py` exposes `generate_heightfield_steps()`, `iter_hydraulic_erosion()` and `iter_thermal_erosion()` as Blender-independent generators. The interactive generation operator consumes their progress events from a modal timer, so the UI can process cancellation and status updates between bounded row/droplet batches. Synchronous compatibility wrappers remain for tests, scripts and export operations. `rblxterrain/workers.py` adds opt-in isolated processes for base heightfield generation, hydraulic erosion and combined thermal/scree redistribution. Inside Blender it launches a background Blender executable to avoid Python spawn re-importing Blender's `_bpy` module; the worker entry script imports no `bpy` APIs, serializes the TerrainConfig for base generation or a temporary numeric grid payload plus stage parameters for erosion, streams progress and terminates on modal cancellation. Standalone Python callers use `multiprocessing.spawn`. The default remains in-process cooperative generation, and later pipeline stages remain on the Blender main process.

`rblxterrain/performance.py` centralizes adaptive authoring resolution, conservative RAM estimates and adjacent tile edge diagnostics. `rblxterrain/cache.py` holds a three-entry, 48-MiB serialized cache for Priority-Flood/MFD drainage outputs. `rblxterrain/noise.py` bounds scalar lattice-hash reuse to 262,144 LRU entries. Cached analysis data are keyed by source grid content and returned as detached values.

Blender data-block construction, object updates and final terrain replacement stay on the main thread. The default modal scheduler cooperatively slices pure calculations; the optional workers move only the base heightfield, hydraulic erosion and thermal/scree numerical stages into isolated background Blender processes, then return each result to the foreground Blender process before any data-block changes. The generated mesh is staged separately; the prior terrain and its mesh-chunk collection are retained until the new mesh and attributes are ready to commit.

World Designer retains its localized update contract: changed-region bounds and the feather are used for mesh writes, while the ordered region stack is recomputed to preserve overlaps and downstream layer behavior. Multi-tile shaping now attaches automatic shared-edge diagnostics to the assembled mosaic before any edits are scattered back.

## Geological surface analysis and reference elevation

`rblxterrain/geology.py` provides world-scale surface morphology from the generated heightfield. It calculates physical slope in degrees, downhill compass aspect, signed mean curvature and bounded convexity/concavity indices. The curvature convention is positive for hollows and negative for ridges. These fields are stored as mesh point attributes (`RBLX_SlopeDegrees`, `RBLX_AspectDegrees`, `RBLX_CurvatureIndex`) and feed the climate/material classifier: north-facing slopes are slightly cooler, concave landforms retain more moisture, convex crests are drier, exposed convex ridges favor rock, and wet concave hollows favor mud.

`simulate_snow_glacier` adds a deterministic monthly mass-balance model. It partitions precipitation by temperature, accumulates snow water equivalent, applies positive-degree-day melt, compacts persistent firn into ice, and advects ice down the combined bed/ice surface with a conservative shallow-ice flux. The resulting snow depth and ice thickness are added to the output mesh surface. Point attributes include `RBLX_SnowDepthMeters`, `RBLX_SnowWaterEquivalentMeters`, `RBLX_GlacierThicknessMeters`, normalized cover fields and the original suitability fields. Snowfall, meltwater, stored water equivalent and mass-balance residual are stored on the terrain object. This is a degree-day/shallow-ice approximation rather than a calibrated climate model or full three-dimensional Stokes solver.

Thermal Erosion can optionally follow its existing relaxation pass with conservative talus/scree redistribution. The separate **Generate Editable Scree Fans** operation identifies local maxima in steep source slopes and creates one mesh object per fan. Each object carries `RBLX_GrainSizeMm`, `RBLX_GrainClass`, `RBLX_DepositThicknessStuds` and `RBLX_FanDistanceRatio` point attributes. Grain size decreases logarithmically from coarse material at the apex to fine sediment at the toe; each fan can be sculpted, moved, assigned materials or processed independently. This is a deterministic geometric sorting approximation, not a grain-scale discrete-element simulation.

`rblxterrain/reference.py` retains lightweight SRTM HGT and ESRI ASCII Grid readers and adds an optional Rasterio/GDAL-backed reader for GeoTIFF/COG and multi-source projects. The geospatial reader assigns or reads source CRS metadata, transforms each source into a projected destination CRS, merges source coverage with a deterministic first-source-wins overlap rule, masks NoData and resamples the mosaic into the configured world envelope. The Blender **Import Reference DEM** operator packs the normalized elevation and validity mask into a project image. The image's world center and horizontal footprint are stored as metadata. During generation, source elevations are preserved in converted studs and mapped relative to Sea Level Y and the configured vertical range. The physical minimum/maximum are included in the generation signature; Reference Relief Scale compresses or expands the source range around its midpoint, and Reference Elevation Offset shifts the full DEM vertically. The reference is blended into the Base Landmass result before mountain, river and erosion layers, so later procedural shaping remains available. The source checksum and placement/blend settings are part of the terrain field signature.

HGT, ESRI ASCII Grid, GeoTIFF and Cloud Optimized GeoTIFF elevations are converted with explicit horizontal and vertical unit multipliers. A projected source CRS is retained when all sources share it; otherwise the importer chooses a local UTM or polar-stereographic CRS unless Target CRS is explicitly set. Sources without embedded CRS must be assigned a correct Source CRS. Up to 128 files can be selected together. Each source band's finite scale and offset metadata is applied before the first-source-wins mosaic. Optional PROJ-based vertical datum conversion accepts embedded vertical CRS metadata or an explicit Source Vertical CRS and converts each source to Target Vertical CRS before horizontal reprojection/mosaicking. Ballpark transformations are rejected; unavailable geoid grids are reported so they can be installed rather than silently approximated. Without a Target Vertical CRS, mixed or incomplete source vertical-datum metadata is rejected. Rasterio/GDAL and pyproj are optional dependencies for geospatial operations.

These models are deterministic procedural approximations whose parameters should be calibrated to local field data for scientific use. Existing guide-based mountain/glacier landforms, hydraulic/thermal erosion, watershed routing, 2D water/sediment simulation and coastal shaping remain available as complementary authoring systems.

## Surface composition pipeline

rblxterrain/surfaces.py evaluates automatic surface quality after biome and climate classification. It combines elevation-driven climate/snow, physical slope and aspect, curvature, moisture, water influence, vegetation coverage, soil retention, erosion exposure and an automatic or selected geological profile. Season changes snow and foliage response. Deterministic noise is evaluated from absolute world X/Z, so overlapping tile samples remain consistent.

The compact output is a primary palette material ID, a secondary palette material ID, a blend factor, a native-export dither ID and scalar quality fields. Blender mesh vertex colors are blended in linear color space. The free albedo brush and authored albedo image can override that generated color field for MeshPart export. Mesh PBR baking uses the same pair and weight for defaults, with independent PBR point-paint and optional authored normal/roughness/metalness images taking precedence. The active UV map is propagated into chunks; per-corner UV seams are represented by duplicated render vertices in each LOD mesh. Existing discrete classification functions remain available as compatibility helpers.

Native Terrain cannot store arbitrary material-color mixtures. Its export path converts the blend into a world-coordinate-stable choice between the two exact palette RGB keys at the native 4-stud material sample spacing. A separate manual-paint mask lets hand-painted vertices override this automatic field without quantizing untouched blended vertices.

Water influence is represented as an index unless a caller supplies a direct distance field. This avoids a costly, potentially tile-inconsistent global distance transform in large exports.

## Full-world authoring preview

`preview_ops.py` builds a decimated inspection mesh from the generated regular-grid terrain, sampling stored point attributes without modifying the source. Color modes cover final material paint, biome IDs, elevation, slope, watershed flow accumulation or inferred water proximity, and geological exposure IDs. Separate wire overlays show export tile boundaries and optional marching-squares elevation contours. Existing hydrology objects remain visible in the scene. The geology overlay generates low-resolution cave and overhang descriptors from the terrain surface; it does not provide an underground voxel cutaway. The preview is an authoring proxy, not an exact copy of Roblox's discrete native Terrain export.

World Designer region controls include local hydraulic erosion and snow-cover bias. The fast update operator uses the stored world-base field and reapplies enabled regions in priority order only within the edited bounds and transition; it deliberately bypasses the global procedural stack. The standard update retains full-stack reevaluation when needed.
