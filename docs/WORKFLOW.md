# General terrain authoring workflow

## World and region strategy

Do not generate a very large region as one dense Blender mesh. Generate low-resolution previews first, then export the production region as 4-stud heightmap tiles. Use one seed and one world envelope for all adjoining tiles; set each tile's world-space center in the origin fields. The exporter balances tile dimensions to multiples of 4 studs and keeps images below the 4096-pixel per-axis limit.

## World Designer workflow

1. Generate the overall base terrain once at preview resolution.
2. Use the **World Designer** sidebar to add a polygon, Bezier or freehand boundary. Freehand drawing uses the horizontal plane at the 3D cursor height.
3. Select each region boundary from the World Designer region list and set its regional feature, terrain profile, climate, biome, priority, elevation, transition and noise values.
4. Update a selected region to rebuild the ordered procedural layer stack with the changed boundary/parameters. This ensures downstream erosion and biome layers are reevaluated, while the separate manual sculpt and paint layers are preserved.
5. Use priority values to control overlapping features. Higher-priority regions blend over lower-priority relief and biome choices in their active cores.
6. Use Lake regions for basin shaping and the existing path/hydrology tools for connected rivers. The unified Roblox export packages supported lake, river, waterfall, runoff and island meshes alongside native terrain tiles, geology and optional environment manifests. The Studio companion's complete-world handoff imports selected terrain tiles, environment instances and included hydrology/custom-mesh packages in one ordered operation.

See [WORLD_DESIGNER.md](WORLD_DESIGNER.md) for feature details, settings and current export boundaries.

## Regional presets

Use the built-in region profiles as starting points, not as finished hand-authored geography:

- Alpine Mountains for high relief, snow cover and connected mountain chains.
- Elevated Highlands for rolling uplands and broad mountain shoulders.
- River Basin for lowland drainage networks and valley floors.
- Grassland Plains for broad low-relief terrain.
- Wetlands for saturated lowlands and soft surface variation.
- Coastal Lowlands for beaches, shelves and cliff-backed shorelines.
- Volcanic Terrain for rugged relief and pronounced ridgelines.

Use range direction to establish coherent connected mountain systems before changing fine detail. Keep the same seed when generating adjoining tiles.

## Reusable terrain presets

Open the **Library** workspace in the RBLX Terrain sidebar. Choose one of the eight preset categories, select a built-in or user preset and click **Apply Preset**. The **Create**, **Shape**, **Surface** and **Export** workspaces organize the remaining controls; search still covers every workspace.

- **Mountain Formations** create editable landform guide curves. Edit the guide and run **Update Terrain from Guide** after selecting every affected terrain tile.
- **River Configurations** apply channel, valley, discharge, sediment and water-generation settings; draw a river path or run the automatic river-network tools separately.
- **Lake Configurations** and **Regional Terrain** create editable World Designer polygon boundaries at the 3D cursor. Inspect the region settings, select the source terrain and use **Update Selected Region** or regenerate.
- **Biome Configurations** apply the climate profile and temperature/moisture offsets.
- **Environmental Asset Collections** choose the supported asset keys and scatter settings used by Roblox export. An empty key list retains the full built-in biome-to-asset mapping.
- **Cave Configurations** apply cave count, radius, overhang and subsurface strata settings.
- **Material Profiles** install a palette JSON in the user preset folder and switch the active terrain palette.

Expand **Save Current Settings as Preset** to store a user preset from the selected guide/region or relevant settings category. Under **Library Management**, **Export JSON** creates a shareable file and **Import JSON** validates a file and assigns it a new local ID. The schema accepts only known parameter names, numeric bounds, enums, palette structures and supported environment keys. Presets never execute embedded code. **Refresh Asset Browser** rebuilds the local Asset Browser directory from built-in and user presets. In the Asset Browser, drag a categorized RBLX Terrain preset proxy into the scene, then use **Apply Active Asset**. Proxies hold the JSON preset ID; they are not the underlying Roblox environment Models.

See [PRESETS.md](PRESETS.md) for storage locations, JSON structure, Asset Browser setup and sharing details.

## Recommended stages

1. Preview the overall region at 129 or 257 mesh samples. For a small area, create the exact 4-stud stepped preview and compare the scale dummy and slope overlay.
2. Establish landmass shape, coastlines, lake and drainage basins, and mountain-chain direction.
3. Generate focused region meshes at 513–1025 samples for hand sculpting.
4. Use the cursor-centered deformation brush or Blender sculpting to raise, lower, smooth and flatten local terrain. The generator stores sculpt deltas separately and reapplies them when the same terrain source is regenerated.
5. For building pads, road cut/fill, river channels or erosion across tile edges, select every adjoining generated tile that should participate. The selected tiles must make one complete rectangular sample mosaic and must not be Roblox mesh chunks.
6. Place the 3D cursor at settlement/building locations and use the building-pad operator. Draw Bézier or Poly road/river curves, style them from the selected palette, conform them to terrain if needed, then apply the curve. Roads use a maximum longitudinal grade and vertical-curve length to fit a smooth cut/fill profile between both path endpoints. Rivers use the configured discharge and Manning roughness to route water through channel reaches while sediment is eroded, transported and deposited.
7. Use **Run Connected Erosion** on the selected connected tile mosaic to run advected hydraulic droplets, Priority-Flood/MFD drainage and conservative thermal passes across tile boundaries. Do not run erosion independently on adjoining tiles when continuous drainage is required.
8. Set the palette-driven Vertex Paint brush for exact native Terrain material keys, or **Use Free Albedo Brush** for arbitrary RGB base color. Use **Use PBR Paint Layer** to independently paint roughness, metalness and normal strength on `RBLX_PBRPaint`. Use the biome transition brush for soft-edged categorical biome overrides; material, PBR and biome paint layers are preserved across compatible regeneration and chunking.
9. Before chunking, edit the source terrain's active UV map in Blender's UV Editor. The active map and its face seams are copied into the chunks and exported with seam-split render vertices across all LOD tiers. Keep UVs within 0..1.
10. Optionally assign a base albedo image and up to two overlay image/mask pairs under Output & Roblox Export. Each overlay has an opacity slider; white mask values reveal the overlay and black values hide it. Overlays are composited in linear light. You can also assign tangent-normal, roughness and metalness images. Albedo images are converted from Blender linear color to sRGB. PBR and mask inputs must be data images set to Non-Color; normal maps must use tangent-space OpenGL/Roblox orientation. All maps are resampled to the same atlas dimensions. Missing image inputs continue to use generated paint/palette output.
11. Use mesh chunking and the Roblox preflight checker for the mesh route.
10. Export the tiled Roblox package. Import the L orientation fixture before production tiles.
11. Set the Environmental Generation controls. Trees, rocks, ground flora, natural debris, riparian plants and ice formations have independent density and spacing values. Placement is weighted by biome-transition blending, slope, moisture, water proximity, vegetation coverage, snow and glacier-ice suitability; age cohorts, canopy competition, shade and seed dispersal add variation. Keep densities restrained for Roblox performance.
12. Export the tiled Roblox package. The exporter writes `Instances.json` for each tile and a root `EnvironmentAssets.json` catalog when environmental generation is enabled.
13. For production imports, use the root StudioHandoff.json and every file in its studio_import_files list with Import complete world from StudioHandoff.json. The companion preflights dependencies, then imports native 4-stud Terrain, environment instances and included water/custom mesh packages. The legacy single-tile file selection remains available for isolated tile authoring and debugging.
14. Create or replace catalog Models/BaseParts under ServerStorage/RBLXTerrainAssets; the companion can generate 39 parametric reference templates without overwriting authored assets. For custom LOD, include the RBLXTerrainLOD0, RBLXTerrainLOD1 and RBLXTerrainLOD2 groups in each Model template. The complete-world Studio handoff places the associated Instances.json content with the terrain tiles. See docs/ENVIRONMENT.md.

## Non-destructive procedural layer workflow

Use **Procedural Layer Stack** to control the generation pipeline without turning your manual sculpt edits into procedural settings.

1. Open **N → RBLX Terrain → Procedural Layer Stack**. A new scene receives the example eight-layer stack, with Base Landmass fixed at the top.
2. Select a layer to edit its name, enabled state, opacity, blend mode, region mask and supported custom parameters.
3. Use the up/down controls to change evaluation order. Use Duplicate to create an independently configured copy, or Remove to delete a non-base layer.
4. Turn off **Use Global Settings** to expose the selected layer's local controls. Leave it enabled to reuse the existing terrain settings.
5. To constrain a layer, choose Include Regions or Exclude Regions and enter exact World Designer curve object names separated by commas. The selected boundaries are evaluated as smooth world-space masks.
6. Generate Terrain to evaluate the current stack. Disabled and zero-opacity layers are skipped; later layers receive the accumulated result of earlier layers.
7. Enter a unique name under **Layer Version History** and click Save to snapshot the stack and generation controls. Restore a saved name to load that snapshot, then Generate Terrain to rebuild the surface.

The Base Landmass is required and cannot be disabled, removed, duplicated or moved. The other seven layer types can be reordered and independently enabled. Default stages separate the continent, mountain ridges, hydraulic erosion, river carving, lake basins, other regional elevation, thermal erosion and biome classification.

Manual sculpting remains separate. Terrain generation applies the procedural stack first, then reapplies the stored sculpt delta. Manual material paint and biome overrides are also preserved independently. A change to the procedural stack therefore does not convert or discard those manual edits.

Layer versions are stored as JSON in Blender Text datablocks and saved with the .blend project. Version names must be unique within that project. See [LAYERS.md](LAYERS.md) for the complete stack, blend/mask semantics and parameter reference.

## Advanced landform guide workflow

Use **Advanced Landform Sculpting** for geographical features too large or structured for the cursor-centered brush.

1. Select the original unchunked terrain tile or complete connected tile mosaic that should receive the feature.
2. Choose **Add Landform Guide**, then select Ridge, Mountain Massif, Valley, Plateau, Cliff / Escarpment, Glacier, Volcano or Barrier / Wall.
3. Move or edit the generated curve in Blender Edit Mode. Open its guide settings in the RBLX Terrain sidebar to set height, width, depth, shoulders, transitions and generator-specific controls.
4. Make the guide the active object and select every affected terrain tile. Run **Update Terrain from Guide**.
5. To modify a feature, edit the same guide or its properties and update it again. To remove only that feature's contribution, select the guide and every tile in its applied-tile record and run **Remove Landform**.

Ridge, valley, cliff, glacier and barrier guides use open splines. Massif, plateau and volcano guides use closed polygon curves. Massifs generate seeded peaks and connecting shoulders; glaciers shape an ice-field accumulation zone, trough, cirque and moraine ridges; volcanoes form a cratered cone, lobed raised lava-flow fields and radial channels. Ridge spurs and barrier passes are generated from the guide settings.

Each guide stores a separate elevation-delta point attribute on each participating tile. Repeated updates replace that guide's previous layer rather than stacking the same deformation. Deleting a guide subtracts only its stored contribution, preserving manual sculpting and other guide features. Select all previously affected tiles for updates and removal; select additional adjoining tiles when expanding a feature. The connected tile mosaic must still pass the existing sample-spacing, field-signature and sample-budget checks.

These generators edit a heightfield. Cliffs are steep surface transitions, not true overhangs; glacier and lava results are terrain relief rather than rendered ice or lava assets. Use the voxel cave/overhang workflow for non-heightfield geometry. Full generator settings and limits are in [LANDFORMS.md](LANDFORMS.md).

## Road grades and river flow

Road Maximum Road Grade caps the longitudinal grade between sampled stations. Vertical Curve Length controls how far the design profile blends terrain elevations around grade changes. Both route endpoint elevations are retained as tie-ins; the road operator refuses a route whose endpoint-to-endpoint elevation difference is infeasible at the selected grade.

River discharge is specified in cubic meters per second. The reach solver converts Roblox studs to meters (0.28 m per stud), routes stored water downstream using Manning channel capacity and the configured roughness, then moves sediment according to a slope-dependent transport capacity. Bed erosion and deposition are rate-limited in meters per hour. The operator stores water and sediment totals on the curve object as rblxterrain_river_* properties for inspection.

The river model is a deterministic 1D reach approximation. It accounts for reach water storage, outlet flow, sediment transport, channel-bed erosion and deposition; it is not a full 2D free-surface model and does not generate visible water geometry.


## 2D rainfall runoff and sediment simulation

For connected overland drainage rather than a hand-authored channel, select adjacent unchunked terrain tiles and use **Run 2D Surface Hydrology**. The solver applies rainfall, soil infiltration and four-neighbour surface flow using a wide-channel Manning approximation. It transports sediment according to local flow and a capacity factor, then erodes or deposits the bed at configured rates. Open boundaries discharge to a fixed exterior stage; closed boundaries retain water for basin studies.

The operation writes changed elevations back to the selected tile mosaic and reports rainfall input, infiltration, boundary discharge, storage, eroded/deposited/exported sediment and water/sediment balance errors. It is bounded to a maximum of four million cell-steps per run. When **Generate Water Geometry** is enabled, the solver also creates a visible overland-water surface mesh using the returned depth and surface-elevation grids. This is an authoring-scale shallow surface-flow snapshot, not a full Navier–Stokes solver or a calibrated watershed prediction.

## Advanced watersheds, rivers and water surfaces

Select the adjoining unchunked terrain tiles that form the complete drainage region before running a watershed or river-network operation. The tools assemble one world-space mosaic and write shared results back to the source tiles.

### Analyze watersheds

1. Select the connected terrain tiles to analyze.
2. Run **Analyze Watersheds** in **Roads, Rivers & Site Shaping**.
3. Inspect the generated attributes on the terrain mesh:
   - RBLX_FlowAccumulation: D8 contributing sample count.
   - RBLX_MFDFlowAccumulation: multiple-flow-direction contributing area.
   - RBLX_StreamOrder: Strahler stream order.
   - RBLX_WatershedId: boundary-outlet catchment ID.
4. Inspect the **RBLX Hydrology Analysis** collection for the watershed-divide line overlay.

Priority-Flood fills are used only to build routing surfaces; the terrain is not raised during watershed analysis. The input terrain is retained. Each D8 cell routes to one lower neighbor and terminates at a world-edge outlet. MFD flow distributes accumulation across downhill neighbors for broad contributing-area visualization.

### Generate river networks and valleys

1. Choose **Channel Accumulation Threshold** and **Minimum Stream Order**. Lower thresholds include smaller streams and headwaters; increasing the order removes the smallest tributaries.
2. Configure main channel width/depth and river-valley width/depth.
3. Run **Generate Automatic River Network**.
4. The generator creates editable polyline river guides split at confluences, with stream-order and basin metadata. It carves channel beds and wider, shallower valleys; higher-order reaches scale wider and deeper.
5. If **Generate Water Geometry** is enabled, the generator creates closed river-water volumes and waterfall curtains where the modeled water surface drops more than **Waterfall Drop Threshold**.

The stream network is extracted from D8 receiver routing. Flow accumulation and river widths are derived deterministically from the same world-space terrain sample grid.

### Lake-to-river generation

1. Create a **Lake** feature from World Designer and set its water level, basin depth and shoreline inset.
2. Set **Lake Islands** to a value from 0 to 16 and configure island radius/height where needed. Refresh the lake surface after changing shoreline or island settings.
3. Enable **Generate Downstream Outlet** and choose **Lowest Shoreline** or **Near 3D Cursor** as the outlet placement mode.
4. Select the lake boundary curve in the World Designer region list.
5. Select the terrain tiles containing the lake and its downstream catchment, then run **Generate Lake Outlet & River Network**.
6. The tool finds a below-water shoreline sample, traces its D8 downstream route to the world edge, extracts the connected watershed network and carves its channel/valley system. The lake water edge is joined to the first river reach.

The spillway must intersect the selected tile mosaic and have terrain below the configured lake level. Lower the lake outlet terrain, increase the lake level or select a larger connected tile mosaic when no viable spill point is found.

### Coastal systems

1. Select the connected terrain tile mosaic that contains the shoreline.
2. Configure beach width/rise, tidal-flat width/depth and cliff-band width/lip height.
3. Configure offshore island spacing, radius, relief and seed.
4. Run **Shape Coastal Systems**.
5. Enable **Treat Selected World Edge as Coast** only when the outer boundary of the selected tile mosaic is intentionally an open coastline. Leave it disabled for inland analysis tiles.

The island placement lattice uses absolute world coordinates and the terrain seed so adjacent tile runs can resolve the same offshore-island candidates.

### Export and place water geometry in Roblox

1. Generate river/waterfall geometry, lake surfaces or overland runoff sheets.
2. Run **Export Hydrology Water Package** and choose an output folder.
3. The exporter writes a standard RBLX Terrain Studio Mesh Chunk Package: MeshPackage.json plus one or more bounded Water_*.meshbin payloads. Each chunk stays below the Studio horizontal bounds, vertex, triangle and binary-size limits.
4. In Roblox Studio, open **RBLX Terrain Studio**, select MeshPackage.json and every referenced Water_*.meshbin file, then use **Place mesh chunks**.
5. Water MeshParts use a translucent material, carry water-kind/basin/stream metadata as Attributes, and are non-collidable. Lake islands are exported as separate collidable land meshes.

The water package is separate from the heightmap/voxel Terrain package. It does not change the existing native 4-stud Terrain import. Water geometry is a static authoring/export snapshot; the Studio companion does not simulate real-time fluid physics. Mesh LOD and collision proxies are intentionally disabled for this water package.

## Erosion

Hydraulic erosion advances seeded droplets with inertia, bilinear terrain sampling, sediment-capacity pickup/deposition and water evaporation. Priority-Flood routes closed depressions and multiple-flow-direction accumulation spreads runoff into connected drainage networks. Thermal erosion simultaneously redistributes material to lower neighboring samples and conserves heightfield mass. For production-sized tiles, these effects are simulated on a coarse field and the broad-form erosion delta is transferred to the final sample grid; this keeps expensive droplet and watershed work bounded. It is a visual terrain approximation, not a full fluid simulation.

## Performance

- Start with the new-scene defaults (2,048-stud footprint and 129 samples per axis) or another 129-sample preview.
- Generate the full-region mesh only at a resolution appropriate to the sculpting task.
- Use 4-stud pixel sampling only for Roblox heightmap export.
- Prefer default 8,192-stud export tiles. Use smaller tiles for direct voxel companion imports.
- The companion bounds each Terrain API write and only decodes the active XY tile block; the full tile is not expanded into a world-sized voxel array.
- Import environment manifests one tile at a time. The default 12,000-instance tile budget is a guardrail, not a guarantee that a very dense map will be performant. Use grouped vegetation-clump assets rather than one part per blade.


## Roblox MeshPart route

For a custom MeshPart world rather than native Terrain, generate the terrain mesh and click Create Roblox Mesh Chunks. Sculpt the generated chunk objects, configure camera-distance LOD thresholds and volumetric collision resolution/depth, then click Export Roblox Mesh Package. In Studio, select MeshPackage.json, every referenced .meshbin file and every referenced .rgba texture sidecar, then click Place mesh chunks with dynamic LOD. When all three render meshes and the color texture are published and registered, the client loads only the active tier and destroys the previous tier after a successful transition. Without that registry, the importer creates only LOD0 with Roblox `RenderFidelity.Automatic` rather than retaining all three meshes. PBR image assets are optional for geometry LOD; missing PBR maps use color-atlas-only appearance. Collision is a separate watertight volume with generated and manually authored cave entrances, tunnel/chamber voids and overhang solids.

To create reusable inventory assets, select the same package and click Publish/update persistent mesh assets before or after placement. The plugin publishes render meshes, collision meshes and texture images, then writes their asset IDs and version updates to ReplicatedStorage/RBLXTerrainMeshAssets; save the place to retain the mapping. Publishing is an explicit upload action and may require a locally loaded Studio plugin plus the applicable Studio asset-publishing feature and permissions. Keep the native Terrain workflow when you need Roblox voxel behavior or manually authored caves not represented by the mesh package's generated geology descriptors. Full details and limits are in docs/MESH_EXPORT.md.



## Unified Roblox world export

1. Open **Output & Roblox Export** and click **Preview Roblox World Export**. Inspect the wireframe tile grid and the tile count, coverage, estimated package size and peak active-tile working memory.
2. Include all tiles for a complete world, or use the per-tile checkboxes and All / None / Invert controls for an intentional partial export. A partial export is marked in the handoff manifest and must not be mistaken for a complete world.
3. For each World Designer region, configure **Export Caves & Overhangs**, **Export Environment** and **Export Water Features**. When regions overlap, the highest-priority intersecting region determines the tile-level cave/environment policy. This is deliberately conservative at polygon bounding-box boundaries.
4. Click **Export Complete Roblox World Package**. The operation writes the native Terrain tile files, geology/cave sidecars, optional environment instances and any eligible hydrology mesh package under the selected export root. It runs a package audit and writes ExportReport.json, ExportReport.txt and StudioHandoff.json.
5. Inspect the report for missing/mismatched tiles, material warnings, file-integrity errors, mesh LOD/texture/collision diagnostics and estimated payload/memory. Fix errors before importing.
6. In Studio, use Import complete world from StudioHandoff.json and select the root manifest plus every listed staged dependency. The companion imports the complete tile grid, environment placements, hydrology and optional custom meshes with progress, cancellation and one ChangeHistory Undo recording. This is a local Studio operation, not a remote/cloud transaction.

**Validate Existing Export Package** can re-audit the configured output directory after files have been copied or modified. It updates the report and handoff status without regenerating terrain.

## Large-world generation workflow

1. Choose **Large World Preview**, **World Authoring** or **High Detail** under World Dimensions → Resolution Strategy. Manual mode continues to use Grid Resolution.
2. Run **Estimate Generation Memory**. Adjust the Generation RAM Limit or choose a coarser strategy when the conservative estimate is above the available memory budget.
3. Generate terrain. The interactive modal operator reports row, erosion and mesh progress; press **Esc** to cancel before the replacement mesh is committed.
4. Use **Preview & Analysis → Create Adaptive World Preview** to create a full-world, decimated inspection surface. Select export-material, biome, elevation, slope, hydrology or geology colors and set the preview sample limit (64–512 per axis). Enable export-tile boundaries and elevation contours as needed. The preview is a separate proxy and does not change the source mesh or exactly reproduce the native 4-stud voxel result.
5. For hydrology, the preview visualizes stored flow accumulation or inferred water proximity while existing river, lake and waterfall meshes remain in the scene. For geology, it shows lithology and optional low-resolution cave/chamber/overhang descriptors; it does not cut open the landscape to show true underground voxel geometry.
6. Use **Create Character Scale Dummy** to place the approximately 5-stud humanoid reference on the terrain. Use the existing 4-stud voxel preview for small regions where stepped height cells are specifically required.
7. In World Designer, edit a mountain or other region and use **Update Region Locally (Fast)** to re-evaluate the region and feathered transition without running unrelated global procedural layers. Use **Update Selected Region** when a changed global layer or downstream full-world stage must be recalculated.
8. When shaping or eroding connected terrain tiles, inspect any shared-edge warning. Regenerate neighboring tiles with matching world settings or repair the boundary before production handoff.

Adaptive authoring resolution does not change Roblox export sampling: heightmap export remains one pixel per 4 × 4-stud Terrain voxel. See [PERFORMANCE.md](PERFORMANCE.md) for how progress, caches, memory guards, local region updates and seam diagnostics work.

## Geological generation additions

The generation workflow supports HGT, ESRI ASCII Grid, GeoTIFF and Cloud Optimized GeoTIFF reference elevations. Multi-source imports are reprojected into a projected CRS and mosaicked with NoData handling. GeoTIFF/COG and reprojection/mosaic operations require the optional `rasterio` dependency in Blender's Python; see `requirements-geospatial.txt`.

When enabled, cryosphere generation simulates seasonal snowfall, degree-day melt, firn compaction and conservative shallow-ice flow, then displaces the terrain surface by the resulting snow and ice thickness. The separate **Generate Editable Scree Fans** tool produces standalone fan meshes with point attributes for grain-size sorting and deposit thickness. See [ARCHITECTURE.md](ARCHITECTURE.md), [LAYERS.md](LAYERS.md) and [SETTINGS.md](SETTINGS.md) for algorithms and controls.



## Reference-driven terrain generation

1. Set the target world width/depth, world center and vertical range.
2. Use **Reference Elevation → Import Reference DEM** to load SRTM `.hgt`, ESRI ASCII Grid `.asc`, GeoTIFF or COG sources.
3. Set the DEM world center and horizontal/vertical unit conversion. For metre-based data, the default conversion is approximately 3.571 studs per metre. Converted source altitudes are retained in studs relative to Sea Level Y.
4. For a source without horizontal CRS metadata, set Source CRS. To transform height datums, set Source Vertical CRS when the source has no embedded vertical CRS, then set Target Vertical CRS. Install any PROJ geoid grids reported by the importer. Set **Reference Blend**, **Reference Relief Scale** and **Reference Elevation Offset**. A blend of 1.0 fully follows valid DEM samples; lower values retain more of the generated base landmass. Relief Scale compresses or expands the physical DEM range around its midpoint; Offset moves the full DEM vertically. Set the world's vertical range to accommodate the imported elevations.
5. Keep subsequent mountain, regional, hydraulic, river and thermal layers enabled to add or refine forms above the reference geography.
6. Generate the terrain and inspect slope, aspect, curvature, snow and material attributes before final sculpt and Roblox export.

For one HGT or ASCII source, select the file normally. For GeoTIFF/COG or a mosaic, select one or more files in the file browser. Set Source CRS for any source without embedded CRS when using reprojection or mosaicking (for example unreferenced ASCII grids); a single legacy HGT/ASC can still be loaded with manual world placement. Leave Target CRS blank unless you need a specific projected CRS. For metre-based projected sources the default horizontal and vertical conversion is 3.571 studs per metre. When elevations use different datums, select a Target Vertical CRS and assign Source Vertical CRS for any source without embedded vertical metadata. The reader requires an available non-ballpark PROJ operation and stops with the missing grid-file names when required grids are unavailable. All sources are transformed into the requested horizontal and vertical CRS before mosaic and downsampling.
