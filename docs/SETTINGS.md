## Measurement style

**Measurement Style** in Quick Access controls the display and typed-input units for Blender distance fields. Available styles are Studs, Meters, Centimeters, Millimeters, Kilometers, Feet, Inches and Miles. Roblox's scale is **1 stud = 0.28 m**. Switching styles changes Blender's scene unit system and scale length; it does not rewrite stored scene values, mesh coordinates, procedural settings or Roblox exports. Internal terrain/world coordinates continue to use studs.

## World Designer regions

World Designer region settings are stored on editable Blender Poly/Bezier boundary curves and are configured in the RBLX Terrain sidebar. See [WORLD_DESIGNER.md](WORLD_DESIGNER.md) for the authoring workflow.

| Setting | Meaning |
|---|---|
| Regional Feature | General Region, Mountain Range, Lake, Swamp, Forest, Plateau or Coastline. |
| Terrain Profile | Regional relief family: Custom, Alpine Mountains, Elevated Highlands, River Basin, Grassland Plains, Wetlands, Coastal Lowlands or Volcanic Ranges. |
| Climate / Biome | Regional temperature/moisture baseline and automatic or explicit biome classification. |
| Priority | Higher values blend over lower-priority region layers where boundaries overlap. |
| Elevation Offset | Relative elevation adjustment in studs. |
| Transition Distance | Feather distance in world studs across the boundary. |
| Noise Amplitude / Frequency | Regional height variation and its spatial scale. |
| Macro / Hill / Mountain Relief | Independent regional relief multipliers. |
| Ridge Frequency / Direction / Sharpness | Regional ridge spacing, orientation and crest profile. |
| Valley Definition | Strength of valley separation in the regional ridgeline field. |
| Noise Seed Offset | Deterministic region-specific variation independent of tile partition. |
| Lake Water Level Offset | Separate Blender lake-surface height relative to world Sea Level Y. |
| Lake Depth | Target basin depth below the lake surface. |
| Feature Elevation | Plateau top elevation relative to world Sea Level Y. |
| Flatten Strength | How strongly a Lake or Plateau region approaches its target elevation. |

Region mask/noise sampling is world-coordinate anchored. Keep the same seed and world envelope on adjoining tiles. Higher-priority regions are applied after lower-priority regions. Manual biome painting takes precedence over regional biome layers.

Region updates require an unchunked generated terrain mesh. With the procedural layer stack present, updating or deleting a region reruns the ordered layer evaluator so downstream erosion, thermal and biome stages remain consistent. The generator captures and reapplies manual sculpt offsets, material paint and manual biome overrides separately.

Lake basin elevation and biome fields flow through the terrain exporter. Lake water surfaces, islands, rivers, waterfalls and runoff sheets are separate meshes exported with **Export Hydrology Water Package**; see [HYDROLOGY.md](HYDROLOGY.md).

## Procedural Layer Stack

The **Procedural Layer Stack** sidebar section controls the ordered procedural generation pipeline. See [LAYERS.md](LAYERS.md) for the complete workflow and [ARCHITECTURE.md](ARCHITECTURE.md) for implementation details.

| Control | Meaning |
|---|---|
| Enabled | Includes or skips the selected layer during terrain generation. Base Landmass is always enabled. |
| Layer Name | Editable layer label; it does not alter the generator implementation. |
| Opacity | Strength of the layer result from 0 (skipped) to 1 (full contribution). |
| Blend Mode | Mix interpolates the candidate layer's signed elevation change; Maximum applies positive changes, Minimum applies negative changes, and Subtract removes the magnitude of the change. |
| Use Global Settings | Reuses the existing global terrain settings for this stage. Turn off to show supported per-layer controls. |
| Region Mask | No Mask, Include Regions or Exclude Regions. The mask uses exact World Designer curve object names and their transition distances. |
| Move Up / Move Down | Changes procedural evaluation order. The Base Landmass stays at index 0. |
| Duplicate / Remove | Creates a new independent layer identity or removes a selected non-base layer. |
| Layer Version Name | Unique name for a saved layer-stack snapshot stored inside the Blender project. |
| Save / Restore Saved Version | Saves or restores the ordered layer definitions and terrain-generation controls. Run Generate Terrain after restoring. |

The default stack is a general-purpose starting point containing Base Landmass, Continental Mountains, Hydraulic Erosion, River Valleys, Lake Basins, Regional Elevation Masks, Thermal Erosion and Biome Distribution. The Base Landmass is required. Lake Basins applies explicitly authored World Designer Lake regions, including their water surfaces and islands; it does not add a predefined lake to a new scene. Regional Elevation Masks applies non-lake World Designer regions.

Manual sculpt deltas, manual material paint and artist biome overrides remain separate from the procedural layers. They are reapplied or preserved on compatible terrain regeneration. World Designer region changes run the ordered evaluator so stages after region shaping are not skipped.

# Settings reference

## Sidebar workspaces

The RBLX Terrain sidebar is organized into five workspaces: **Create** for world dimensions, reference elevation and procedural generation; **Shape** for regions, layers, landforms, erosion, paths and caves; **Surface** for materials, biomes and environmental placement; **Export** for interactive analysis, previews and Roblox packages; and **Library** for reusable presets. The global search returns results from every workspace. A pinned **Quick Access** block stays above workspace navigation and exposes Generate / Regenerate Terrain, memory estimation, world width/depth/envelope, vertical range/sea level, resolution strategy/grid and seed. These high-frequency controls are not duplicated in the World Dimensions panel. Long settings groups use matching nested panels so optional controls do not crowd the initial view. The Export workspace contains **Interactive Analysis & Visualization** as a regular workspace panel, with nested panels for terrain overlays, contours/cross-sections, statistics and adaptive world preview; it is no longer a separate sidebar panel.


## Dimensions and coordinates

| Setting | Meaning |
|---|---|
| World Width / Depth | The full region or tile extent in Roblox studs. New scenes start at 2,048 × 2,048 studs. |
| World Envelope | Shared world span for noise coordinates. New scenes default to 2,048 studs; keep this identical for every tile in one continuous world. |
| Tile Origin X / Y | World-space center. Blender Y is Roblox Z. |
| Vertical Range | Elevation range above sea level, in studs. New scenes start at 512 studs. |
| Ocean Depth | Fraction of vertical range used to generate signed bathymetry below sea level. |
| Sea Level Y | Roblox world Y coordinate of the water surface. |
| Grid Resolution | New scenes start at 129 × 129 samples. Even values are rounded up to the next odd value. Production import tiles use exactly 4 studs per pixel, independent of this preview setting. |
| Maximum Export Tile | Maximum export tile width/depth in studs. Images are split to stay below 4096 × 4096 pixels; default is 8192 studs. |
| Random Seed | A random 31-bit seed is supplied for new scene settings. Click the refresh button beside Seed in Quick Access to replace it. Keep the chosen value the same for adjoining tiles or regions. |
| Measurement Style | Display length fields in studs, metric units or imperial units. Numeric geometry/settings remain stored in Roblox studs. |
| Auto Regenerate Terrain | When enabled, terrain-affecting scene settings, procedural layer values and World Designer region changes schedule a debounced rebuild after the first terrain mesh exists. |
| Auto Regenerate Delay | Quiet period after the most recent edit before rebuilding; default 0.8 seconds. |

Auto Regenerate uses the normal modal Generate Terrain operator. The existing memory guard and vertex limit still apply, and Esc cancels a running rebuild. Disabling Auto Regenerate cancels pending work. Changes to measurement display units do not regenerate terrain. Landform-guide application and sculpt/paint workflows continue to use their dedicated update tools.

## Landform profiles

**Region Profile** applies a regional multiplier for Custom, Snowy Mountains, Highlands, River Valley, Western Plains, Swamplands, Southern Coast and Volcanic Ranges.

**Climate Profile** selects the base climate for Temperate, Alpine, Arid, Tropical or Volcanic conditions. **Temperature Bias** and **Moisture Bias** shift the climate fields for warmer/colder or wetter/drier regional variants. The biome classifier also accounts for world-coordinate latitude, elevation and slope to assign Grassland, Temperate Forest, Wetland, Desert, Tropical Forest, Alpine, Tundra, Volcanic or Coastal cells.

Land Coverage and Continent Shape control the broad land mask. Continent Scale changes the size of landform variation. Coastal Shelf controls near-shore rise. Edge Falloff softens the configured world envelope.

## Terrain structure and mountain systems

- Macro Relief controls broad elevation variation.
- Hill Relief controls medium-scale rolling terrain.
- Surface Detail adds smaller-scale variation.
- Domain Warp bends noise fields to avoid repetitive blobs.
- Plateau Blend mixes in broad stepped elevations; Terrace Steps quantizes elevation.
- Mountain Height controls ridgeline contribution.
- Ridge Scale and Ridge Sharpness control ridge size and crest width.
- Range Direction rotates the dominant range system.
- Range Frequency changes ridge spacing.
- Valley Definition strengthens separation between mountain masses.

## Erosion and drainage

Hydraulic Droplets controls the advected-droplet count. Erosion Rain, Sediment Capacity, Deposition, Droplet Inertia, Water Evaporation and Minimum Droplet Slope control sediment pickup, transport and deposition. River Carving and Drainage Accumulation Threshold control Priority-Flood depression handling and multiple-flow-direction drainage. Thermal Passes, Talus Threshold and Thermal Strength conserve and redistribute material while relaxing steep slopes. On high-resolution Roblox exports, these operations run on a bounded coarse field and transfer their broad elevation delta.

## Material painting

Topsoil Depth and Subsoil Depth set the upper depth bands for each biome's topsoil and subsoil; fractured rock extends three subsoil depths below the topsoil, with bedrock beneath. The surface voxel continues to use the colormap material. These depth bands are applied by the Studio companion only.

Cave Networks controls the number of seeded tunnel networks per tile, and Cave Radius sets their base tunnel radius (automatically reduced when needed to fit a small tile). Overhang Density controls how frequently steep elevated faces receive a ledge descriptor; Overhang Length controls the shelf projection (also adapted to the tile footprint). The Studio companion writes tunnels, chambers and ledges as 3D voxel occupancy. Cave generation is supported on small valid tiles, and deterministic portal tunnels connect neighboring exports at shared tile edges. These features do not appear in native heightmap imports; direct voxel imports use bounded write blocks rather than a fixed total cell-count cap.

The Material Palette JSON points to the editable Roblox stock/custom palette. The Paint Material selector is populated from the active palette. Click **Use Selected Terrain Material**, then paint the `RBLX_MaterialPaint` vertex-color layer in Blender Vertex Paint Mode. The brush uses the selected palette material's sRGB key converted into Blender's linear working color.

During Roblox export, material-painted colors are quantized back to exact palette RGB keys. Keep the palette file with the tile package.

For the MeshPart route, click **Use PBR Paint Layer** to activate `RBLX_PBRPaint` in Vertex Paint Mode. Paint **R** for roughness, **G** for metalness and **B** for normal strength, each from 0 (minimum) to 1 (maximum). This layer begins with the palette-derived PBR values, is independent of albedo material paint, is copied into mesh chunks and preserves manual edits during compatible terrain regeneration. PBR paint affects exported MeshPart texture maps only; native Roblox Terrain continues to use its material palette.

## Preset asset collection

**Environmental Asset Keys** is populated when an Environmental Asset Collection preset is applied. It stores a comma-separated allowlist from the extension's supported asset catalog. Exported `Instances.json` contains only placements using those selected keys. Leave the field empty to use all built-in biome-to-asset mappings. The Studio companion still resolves actual Models/BaseParts from `ServerStorage/RBLXTerrainAssets`; a preset only chooses supported keys and placement parameters.

## Environmental generation

**Generate Environmental Instances** enables the per-tile `Instances.json` exporter and root `EnvironmentAssets.json` catalog.

| Setting | Default | Meaning |
|---|---:|---|
| Tree Density | 0.12 | Tree candidate probability multiplier before biome/slope weighting. |
| Environmental Asset Keys | Empty | Optional comma-separated supported asset-key allowlist. Empty uses all built-in biome choices. |
| Tree Scatter Spacing | 88 studs | World-anchored tree candidate cell size. |
| Rock Density | 0.055 | Rock candidate probability multiplier before biome/slope weighting. |
| Rock Scatter Spacing | 64 studs | World-anchored rock candidate cell size. |
| Ground Vegetation Density | 0.012 | Shrub/fern/reed/grass/plant-clump candidate probability multiplier. |
| Vegetation Scatter Spacing | 28 studs | World-anchored ground-cover candidate cell size. |
| Minimum / Maximum Instance Scale | 0.78 / 1.28 | Seeded uniform scale range for each placement. |
| Maximum Instances per Tile | 12,000 | Deterministic hard limit from 1 to 50,000 placements per tile. |
| Avoid Environment Collisions | On | Enables collision filtering during environment placement. |
| Use Studio 3D Model-Bounds Collision | On | Defers filtering to Studio and tests actual oriented bounds of all LOD0 BaseParts in 3D. Disable to use the deterministic offline X/Z footprint approximation. |
| Collision Clearance | 1 stud | Extra gap between estimated footprints or Studio 3D part bounds. |
| Simulate Ecological Growth | On | Applies age-cohort growth, competition, canopy shade, health and deterministic mortality. |
| Ecological Age | 30 years | Maximum age-cohort range for this deterministic snapshot (0–300 years). |
| Enable Live Runtime Ecology | Off | Installs a managed server-side controller during Studio placement. It updates plant growth/health and drought stress, runs bounded fire spread and bounded tree seed dispersal. Requires ServerScriptService script-source permissions and the place climate attributes described in ENVIRONMENT.md. |
| Use Roblox Model LOD | On | Sets Model SLIM and MeshPart automatic render fidelity in the Studio companion. |

Density controls are multipliers on a jittered candidate lattice rather than a percent of land area. Low-frequency noise clusters the candidates. Biome rules choose asset families; water and unsuitable slopes are excluded. The exporter evaluates an 80-stud world halo so neighboring tile partitions see the same interaction neighborhood. A saturated per-tile output budget can still make final selection depend on tile partition.

The Studio companion can generate 17 replaceable primitive starter Models for the catalog. Existing templates are preserved. Supply custom Models/BaseParts under ServerStorage/RBLXTerrainAssets when production art is available. See docs/ENVIRONMENT.md for collision-radius estimates, the ecological snapshot, native Roblox LOD requirements and the asset-generation contract.

## Site shaping, paths and deformation

For multi-tile edits, select every adjoining generated terrain mesh that the operation should affect. The selected tiles must form a complete rectangular world-space sample grid, use identical X/Z sample spacing, and share the same terrain-field signature, seed, world envelope, elevation range and sea level. For multi-tile edits, regenerate older meshes with RBLX Terrain Studio 0.7.0 or newer to add the field signature; single-tile shaping remains compatible with older generated meshes. Connected edit mosaics are limited to 1.5 million samples; reduce mesh resolution or edit a smaller connected group if the limit is reached. Do not select Roblox mesh chunks; regenerate the original tile meshes before editing if the source has been chunked. Shared sample rows are edited once and written back identically to both sides of each tile boundary.

- Place the 3D cursor at the center of a proposed building site, set **Building Pad Width**, **Building Pad Depth** and **Pad Transition**, then choose **Flatten Building Pad**. The operation grades a rectangular pad to the sampled center elevation with a smooth surrounding transition. It preserves the difference from RBLX_BaseElevation as a sculpt delta.
- Draw an editable Blender Bézier or Poly curve, select it, choose Road or River, set its width and use **Style Road / River Curve**. Use **Conform Curve to Terrain** to snap the editable guide to the terrain surface.
- Choose **Apply Road / River to Terrain** to make the curve physical. Roads use **Maximum Road Grade (%)** to cap longitudinal slope and **Vertical Curve Length** to smooth grade transitions while preserving both endpoint elevations; **Road Shoulder** and **Road Crown** shape the cross-section. If the endpoint elevations alone exceed the grade limit, the operation stops and asks for a route or grade adjustment.
- Rivers first cut a recessed cross-section using **River Channel Depth** and **River Bank Width**, then simulate flow through channel reaches. **River Discharge** and **Manning Roughness** control the hydraulic capacity; **Time Step** and **Simulation Steps** bound the run; **Sediment Capacity**, **Bed Erosion** and **Sediment Deposition** control sediment transport and bed changes. Water and sediment input/output/storage totals are saved as custom properties on the curve for review.
- The road profile is an authoring grade solution, not a stamped civil-engineering design. River flow is a 1D reach approximation, not a 2D fluid/particle simulation or visible water object. The curve remains editable and the terrain edit is stored separately from its procedural baseline.
- Place the 3D cursor at the brush center, choose **Brush Mode**, set **Brush Radius**, **Brush Strength** and **Brush Falloff**, then choose **Apply Terrain Deformation Brush**. Modes are Raise, Lower, Smooth and Flatten. Flatten uses the elevation under the cursor; Smooth blends toward a local weighted average.
- Set the hydraulic, Priority-Flood/MFD drainage and thermal controls in **Erosion**, select all adjoining tiles, and choose **Run Connected Erosion**. Each enabled pass runs over one assembled terrain mosaic, allowing drainage and material transfer to cross selected tile seams. Inertia, evaporation and minimum slope are shared with single-tile generation and export; all erosion controls are normalized to the generated elevation range.

## Advanced landform guide settings

The **Advanced Landform Sculpting** sidebar section creates editable guide curves. A guide stores its own settings and a separate terrain delta layer; update the guide after changing its path or dimensions.

| Setting | Default | Meaning |
|---|---:|---|
| Landform Type | Ridge | Selects Ridge, Mountain Massif, Valley, Plateau, Cliff / Escarpment, Glacier, Volcano or Barrier / Wall. |
| Feature Width | 320 studs | Primary ridge/channel width for line generators; influences massif peak scale. The closed guide footprint defines area-feature boundaries. |
| Feature Height / Target Elevation | 96 studs | Elevation added by raised forms; for a plateau, the target is an absolute world-space elevation in studs. |
| Cut / Depression Depth | 48 studs | Valley, cliff or glacial excavation depth; also controls volcano lava-channel relief. |
| Valley Bank Lift | 12 studs | Direct vertical height of the raised shoulders flanking a generated valley. |
| Shoulder Width | 96 studs | Width of surrounding mountain/valley shoulder transitions. |
| Edge Transition | 48 studs | Feather distance around supported area-generator footprints. |
| Peak Count | 5 | Number of seeded peak centers in a mountain massif (1–24). |
| Branching Spurs | 4 | Number of generated ridge spurs (0–32). |
| Spur Length | 120 studs | Length of generated ridge branches. |
| Lower Side | Right | Selects which side of an open cliff guide receives the main drop. |
| Cliff Face Width | 8 studs | Width of the noisy escarpment transition. |
| Crater Radius | 0.24 | Volcano crater radius as a fraction of the guide footprint radius. |
| Crater Depth | 42 studs | Volcano crater depression below the cone surface. |
| Moraine Height | 18 studs | Height of the glacial moraine ridges. |
| Ice-field Height | 72 studs | Raised accumulation-zone relief near the glacier guide head. |
| Pass Spacing | 0 studs | Barrier gap interval; zero creates a continuous barrier. |
| Pass Width | 24 studs | Width of generated barrier passes/gaps. |
| Lava Channels | 5 | Number of deterministic radial volcanic flow lobes and adjacent channels (0–16). |
| Lava Field Relief | 12 studs | Height of the lobed terrain flow fields flanking each volcanic channel. |
| Seed Offset | 0 | Per-guide deterministic variation added to the terrain seed. |

Open splines are used by ridge, valley, cliff, glacier and barrier generators. Massif, plateau and volcano use closed polygon curves. Guide control points are editable in Blender; for area generators, the closed curve defines the footprint. The guide's stored feature layer can be updated or removed independently of other landform guides and manual edits. Select all previously affected tiles when doing either operation.

## Advanced hydrology and water settings

These controls appear in **Roads, Rivers & Site Shaping** and the Lake feature settings in World Designer. Full authoring instructions are in [HYDROLOGY.md](HYDROLOGY.md).

| Setting | Default | Meaning |
|---|---:|---|
| Channel Accumulation Threshold | 48 samples | Minimum D8 contributing samples for a river channel. |
| Minimum Stream Order | 1 | Excludes smaller Strahler stream orders from generated channels. |
| Main Channel Width / Depth | 16 / 6 studs | Base dimensions for river carving and generated water volumes. |
| River Valley Width / Depth | 128 / 12 studs | Broader, shallower terrain shaping around river reaches. |
| Base River Water Depth | 1.5 studs | Starting water depth above the carved channel bed. |
| Flow Depth Scale | 2.5 studs | Adds depth according to relative contributing area. |
| Waterfall Drop Threshold | 8 studs | Minimum drop in modeled water-surface height before a waterfall curtain is created. |
| Generate Water Geometry | On | Creates runoff, river and waterfall meshes separately from terrain. |
| Minimum Runoff Water Depth | 0.002 m | Filters very shallow samples from 2D runoff water sheets. |
| Beach Width / Rise | 48 / 2 studs | Land-side beach transition. |
| Tidal Flat Width / Depth | 36 / 1.25 studs | Shallow submerged shelf at the coastline. |
| Coastal Cliff Band / Lip | 24 / 18 studs | Narrow raised cliff band inland of the beach. |
| Offshore Island Spacing | 900 studs | World-anchored spacing for island candidate placement. |
| Offshore Island Radius / Relief | 72 / 28 studs | Radius and relief of shallow offshore islets. |
| Generate Offshore Islands | On | Enables coastal island shaping. |
| Treat Selected World Edge as Coast | Off | Treats the selected tile mosaic perimeter as a shoreline; only use for an intentionally open coastal edge. |

### World Designer Lake settings

| Setting | Default | Meaning |
|---|---:|---|
| Lake Water Level Offset | 0 studs | Lake water level relative to the terrain sea level. |
| Lake Depth | 32 studs | Target basin depth below the lake surface. |
| Generate Downstream Outlet | On | Allows Lake-to-River generation. |
| Outlet Placement | Lowest Shoreline | Uses the lowest viable shoreline sample, or choose Near 3D Cursor for a preferred outlet. |
| Shoreline Inset | 0 studs | Moves the water edge inward, exposing a shore band. |
| Lake Islands | 0 | Number of generated island meshes, from 0 to 16. |
| Lake Island Radius / Height | 18 / 12 studs | Generated island footprint and relief. |

**Analyze Watersheds** writes D8 and MFD flow accumulation, Strahler order and basin IDs as mesh point attributes. **Generate Automatic River Network** creates connected stream/tributary/main-river reaches and carves channels/valleys. **Export Hydrology Water Package** writes Studio-compatible MeshPackage.json and bounded .meshbin water chunks. See [HYDROLOGY.md](HYDROLOGY.md).

## Preview and scale analysis

- **Create 4-Stud Terrain Preview** builds a stepped local surface at one cell per 4 × 4 studs. It is limited to 16,384 cells; shrink the working region and change its world origin for larger projects.
- **Toggle Steep-Slope Overlay** displays green-to-red slope analysis using the generated `RBLX_Slope` attribute.
- **Create Character Scale Dummy** places a 4.82-stud block humanoid at the center of the generated terrain.

## Mesh and Roblox output

Generated meshes carry `RBLX_Elevation`, `RBLX_BaseElevation`, `RBLX_Slope`, `RBLX_BiomeId`, `RBLX_Temperature`, `RBLX_Moisture` and `RBLX_MaterialPaint` point attributes, plus custom properties for seed, scale, tile origin and profiles.

**Create Roblox Mesh Chunks** splits regular grid meshes into patches under 20,000 triangles and 2,048 studs per horizontal side. **Validate Roblox Export** checks triangle count, dimensions, unapplied transform, material slot count, palette names and paint attribute format.

**Export Roblox Terrain Package** creates 16-bit heightmap PNGs, exact-byte RGB colormaps, raw streams for the Studio companion, tile metadata, palette snapshots, Studio position/size instructions and an orientation test.


## Mesh export and optimization

The active UV map is copied from the source into every chunk. Face-corner UV seams are preserved by splitting render vertices during export, including on all LOD tiers. Ordinary image UVs must be finite and within 0..1. File-backed UDIM maps can use coordinates outside 0..1; the exporter packs their tiles into a bounded atlas and remaps the UVs.

Assign an optional **Authored Albedo Image** as the base layer, then add **Albedo Overlay 2–8** images (seven overlays maximum). Each overlay can use a grayscale **Mask** (white reveals, black hides) and an independent **Opacity** control. These layers are composited in linear light before being written to the chunk atlas. You can also assign **Authored Tangent Normal**, **Roughness** and **Metalness** images; each PBR map accepts up to three ordered masked overlays with independent opacity. Normal overlays blend as vectors and are renormalized after each layer; roughness/metalness overlay the red-channel scalar values. PBR and mask images are data textures and should use Non-Color; normal maps must use Roblox OpenGL tangent-space convention. All images are resampled to the same chunk atlas dimensions. Missing inputs use generated paint/palette maps. For UDIM, save all source tiles as external files with a <UDIM> filename token and use the same tile-number set for every assigned image and mask. Each tile is resized to fit a single atlas of at most 256 pixels per side. **Use Free Albedo Brush** paints arbitrary RGB into the mesh albedo layer; native Terrain still maps its output to the exact Roblox material palette.

| Setting | Default | Meaning |
|---|---:|---|
| Export three mesh LOD tiers | Off | Opt-in. Writes full, half-resolution and quarter-resolution render meshes only when enabled. Registered persistent render assets (and the albedo atlas when present) allow one active tier to be loaded on demand; without the complete registry, only LOD0 is placed with Roblox `RenderFidelity.Automatic`. |
| LOD High → Medium Distance | 600 studs | Bounding-sphere distance at which the client switches from full to half-resolution, with hysteresis applied. |
| LOD Medium → Low Distance | 1,600 studs | Bounding-sphere distance at which the client switches from half to quarter-resolution. Must exceed the High → Medium distance. |
| LOD Distance Hysteresis | 100 studs | Adds/removes a dead band around each threshold to prevent rapid tier toggling. |
| Export watertight volumetric collision | On | Builds a closed solid collision volume from the chunk heightfield and generated cave/chamber/overhang descriptors. |
| Collision Volume Voxel Size | 16 studs | Minimum signed-distance extraction interval. The exporter adapts upward to source mesh spacing (up to 128 studs) to avoid oversampling; the effective per-chunk interval is in MeshPackage.json. |
| Collision Volume Bottom Depth | 256 studs | Extends the collision solid below the lowest surface sample. Reduce it or increase voxel size if the signed field exceeds its 1.5-million-point per-chunk limit. |
| Collision Fidelity | Default | Box, Hull, Default, PreciseConvexDecomposition and Tunable. Tunable provides an adjustable precision/performance tradeoff. All options use engine-generated approximate collision rather than exact triangle collision. |
| Tunable Collision Precision | 0.78 | Used only with Collision Fidelity = Tunable. 0 favors lower-cost coarser collision; 1 favors higher-precision collision at greater compute/memory cost. |
| Render Fidelity | Performance | Roblox MeshPart render detail setting. Automatic adds engine-managed distance-based fidelity. |
| Terrain Meshes Cast Shadows | On | Controls shadow casting on visible render MeshParts. Collision pieces never cast shadows. |

Create chunks before exporting. Three-tier render LOD is opt-in. When enabled, complete persistent render-mesh/albedo registration allows the generated LocalScript to load one active tier per chunk; without those assets, the importer places only LOD0 with Roblox's native Automatic render fidelity instead of retaining all three tiers. PBR image registration is optional and missing maps fall back to the albedo atlas. Imported chunk Models use atomic instance streaming so render geometry and collision proxies stream together when Workspace.StreamingEnabled is enabled. Single-tier packages use Roblox's native SLIM distant representation when supported. Version 1 packages remain importable with the legacy package-wide tier selector; newer registered asset packages use camera-distance transitions and multi-piece collision volumes.

The Studio companion can explicitly publish every LOD and collision payload as Roblox Mesh assets. It stores the resulting asset IDs under ReplicatedStorage/RBLXTerrainMeshAssets; save the place to retain that registry. Asset publishing is a separate action from placement and requires Studio asset-publishing API availability and permissions. See docs/MESH_EXPORT.md.


## Performance and adaptive generation

| Setting | Meaning |
|---|---|
| Resolution Strategy | Manual, Large World Preview (~256 studs), World Authoring (~64 studs), or High Detail (~16 studs). New scenes use Manual with a 129 × 129 grid. Adaptive modes calculate an odd square sample count from the larger world dimension and respect the 1.1-million-vertex safety cap. |
| Grid Resolution | Explicit sample count used only when Resolution Strategy is Manual. New scenes default to 129 samples per axis. Even values are rounded up to the next odd value. |
| Generation RAM Limit (MiB) | Refuses generation when the conservative peak-memory estimate exceeds the configured budget. New scenes default to 512 MiB; increase this limit only when the target system can support larger authoring meshes. |
| Use Isolated Generation Worker | Off | Runs base-heightfield generation, hydraulic erosion and combined thermal/scree redistribution in separate background Blender processes and returns numeric grids to the foreground instance. Blender data blocks are still created on the main thread; continental/river/region shaping and mesh construction remain in-process. Enable for large worlds and benchmark small previews because startup/serialization costs can outweigh the benefit. Esc terminates the worker. |
| Estimate Generation Memory | Reports the effective sample count, selected strategy and estimated peak RAM before generation. |

The estimate is a planning bound, not an exact reading of Blender's allocator or GPU memory. It includes heightfield/scratch arrays, mesh data, attributes and temporary construction buffers. NumPy and pure-Python fallback paths use different conservative assumptions.

The interactive Generate Terrain operator reports progress and handles Esc between row, erosion and mesh batches. The previously generated terrain remains in place until the staged replacement is complete. The synchronous engine functions remain usable from scripts and tests.

**Create Adaptive World Preview** creates a separate decimated world proxy without changing the source mesh. In **Preview & Analysis**, select 64–512 samples per axis and choose Export Materials, Biomes, Elevation, Slope, Hydrology or Geology. Optional overlays show the balanced export tile boundaries and elevation contours. Hydrology view colors stored flow accumulation (or inferred water proximity); existing river, lake and waterfall objects remain visible in the Blender scene. Geology view colors the stored lithology classification and can add low-resolution generated cave paths, chambers and overhang descriptors. These descriptors are planning overlays, not a literal underground voxel cutaway. **Create Character Scale Dummy** places an approximately 5-stud reference at the center of the generated world. The preview is an authoring proxy, not a pixel-perfect Roblox Terrain or MeshPart export.

Noise lattice hashes and drainage analysis fields use bounded process-local caches. Connected multi-tile mosaic assembly reports mismatched shared-edge elevations before connected edits are written back. See [PERFORMANCE.md](PERFORMANCE.md) for cache limits, the tile boundary report and implementation details.


## Roblox world export controls

| Control | Meaning |
|---|---|
| Preview Roblox World Export | Builds the full balanced 4-stud tile grid, viewport wireframe footprints, tile selection list and pre-export size/memory estimate. |
| Export Tile Selection | Per-tile inclusion checkbox. The All / None / Invert actions apply to the current preview grid. |
| Include Caves & Overhangs | Master switch for cave, chamber and overhang data in Geology.json. Region-specific export switches can disable these features for selected tiles. |
| Include Water & Waterfalls | Master switch for water geometry packaging. Region-specific Export Water Features policy can exclude associated objects. |
| Export Caves & Overhangs (region) | Includes or omits cave/overhang geology sidecars for tiles overlapping the region. |
| Export Environment (region) | Includes or omits Instances.json generation for tiles overlapping the region. |
| Export Water Features (region) | Includes or omits associated hydrology meshes. Unassigned water objects use a conservative world-bounds overlap against regions. |
| Validate Existing Export Package | Audits an existing terrain package, tile payloads, hydrology meshes and any in-root MeshChunks package, then refreshes the report and handoff files. |

Region export policies are resolved at tile/object granularity. If multiple regions overlap, the highest priority wins; ties are resolved by region name. Polygon bounding boxes are used conservatively for tile/object overlap. Export-only settings do not affect the generated terrain field signature.

The export estimate reports uncompressed payload and peak active-tile working-memory estimates; PNG compression and water mesh geometry remain variable. The final report includes actual water binary payload sizes after those meshes have been written.

## Geological surface analysis, cryosphere and reference elevation

| Setting | Meaning |
|---|---|
| Enable Talus & Scree | Optional conservative downslope material redistribution after thermal relaxation in the Thermal Erosion layer. Disabled by default to preserve existing regional and manually authored generation results. |
| Scree Passes | Number of deterministic redistribution passes. Zero disables the operation. |
| Talus Angle (degrees) | Physical angle of repose used to identify slopes that can shed material. |
| Scree Transport Strength | Fractional transport strength per pass; the algorithm conserves heightfield material volume within the world boundary and leaves the outer sample ring unchanged for tile continuity. |
| Simulate Snowpack & Glacier Ice | Enables the monthly seasonal mass-balance simulation and adds the final snow/ice thickness to the generated terrain surface. |
| Simulation Years | Number of annual climate cycles to evaluate (1–100). |
| Annual Precipitation | Baseline annual precipitation in metres, scaled by the moisture field and partitioned into rain/snow by monthly temperature. |
| Climate Minimum / Maximum | Map normalized biome temperature to a local climate temperature range in °C. |
| Seasonal Temperature Swing | Sinusoidal winter/summer temperature amplitude in °C. |
| Snow Melt Factor | Positive-degree-day snow/ice melt coefficient in mm per °C per day. |
| Firn Compaction Threshold | Snow-water-equivalent depth above which persistent snow compacts into glacier ice. |
| Glacier Flow Scale | Multiplier for the conservative shallow-ice flux that moves ice down the bed/ice surface gradient. Zero disables flow while retaining accumulation and melt. |
| Fan Source Slope | Minimum local slope in degrees for a scree-fan apex candidate. |
| Maximum Debris Fans | Upper bound on the number of separate fan objects generated. |
| Fan Length / Width | Plan-view dimensions in world studs for each debris fan. Candidates too near the tile edge to fit a complete fan are skipped. |
| Maximum Deposit Depth | Deposit thickness at the fan apex, fading toward the toe and lateral edges. |
| Apex Grain Size / Toe Grain Size | Grain-size range in millimetres. A logarithmic transition sorts coarse clasts near the source and fine sediment toward the toe. |
| Reference Elevation | Packed Blender image containing a normalized DEM and its NoData mask. Created with **Import Reference DEM**. |
| Source Vertical CRS | Optional vertical datum to assign to sources without embedded vertical CRS metadata. |
| Target Vertical CRS | Optional output height datum. PROJ uses a non-ballpark coordinate operation; install required grid files when the importer reports them. |
| Reference Blend | Mix weight from procedural base landmass to imported elevation, multiplied by each sample's reference coverage. |
| Reference Relief Scale | Scales the source DEM's converted elevation range around its physical midpoint before it is blended. |
| Reference Elevation Offset | Raises or lowers the reference field in world studs relative to Sea Level Y. |
| Horizontal Units to Studs | Unit conversion used to position the DEM's source footprint in world coordinates. The default is metres to Roblox studs (approximately 1 / 0.28). |
| Vertical Units to Studs | Converts source elevations to studs; the converted absolute altitude range is preserved relative to Sea Level Y. |
| Other HGT Cell Spacing | Fallback sample spacing for HGT dimensions other than the standard 1201- or 3601-sample tiles. |
| World Center X / Z | Center of the imported DEM footprint in the Blender world coordinate plane. |

The importer supports signed 16-bit SRTM `.hgt`, ESRI ASCII Grid `.asc`, GeoTIFF and Cloud Optimized GeoTIFF. HGT and ASC keep their lightweight built-in readers for single-file imports; GeoTIFF/COG and multi-file geospatial reprojection use optional Rasterio/GDAL and pyproj. Install them into Blender's Python with `python -m pip install -r requirements-geospatial.txt`, using Blender's bundled interpreter. The file browser accepts multiple selections; the importer reprojects all sources into one projected target CRS and mosaics them with a deterministic **first input wins** overlap rule. Leave Target CRS empty to reuse a common projected source CRS or automatically choose local UTM/polar stereographic when appropriate. Sources without embedded horizontal CRS must be assigned a correct Source CRS explicitly. The image retains projected and vertical CRS metadata, source list, bounds, checksums, unit scales and per-axis sample spacing. NoData samples remain masked. To convert height datums, set Target Vertical CRS; sources without embedded vertical CRS also need Source Vertical CRS. The reader refuses ballpark transformations and reports unavailable PROJ grid files. COG files can be read from a local file or GDAL virtual URL such as `/vsicurl/`.

The DEM is placed at the selected Blender world center; projected easting/northing coordinates are used for accurate reprojection and mosaicking, then the final footprint is represented locally to avoid large Blender object coordinates. Its projected bounds and physical elevation min/max are retained in the generation signature. Reference Relief Scale compresses or expands the DEM elevation range around its midpoint; Reference Elevation Offset shifts the full source vertically. The source is blended into Base Landmass before later mountain, erosion and region layers. Reference images remain packed in the .blend project. A mosaic is capped at 128 source files and downsampled to at most 2048 samples along its longest side by default.

Generated meshes retain morphology attributes including slope, aspect and curvature. When **Simulate Snowpack & Glacier Ice** is enabled, the generation stage runs monthly snowfall partitioning, positive-degree-day melt, firn compaction, and conservative shallow-ice flow over the configured number of years. The simulated snow depth and glacier ice thickness are converted to studs and added to the actual terrain surface. Mesh attributes include `RBLX_SnowDepthMeters`, `RBLX_SnowWaterEquivalentMeters`, `RBLX_GlacierThicknessMeters`, plus normalized cover fields and the previous suitability estimates. The mass-balance totals are stored on the terrain object for validation. This is a deterministic degree-day and shallow-ice approximation; it is not a calibrated climate model or full three-dimensional Stokes solver.

The **Generate Editable Scree Fans** operation identifies steep source areas and creates a separate mesh object per fan. Each fan has an editable surface and point attributes `RBLX_GrainSizeMm`, `RBLX_GrainClass`, `RBLX_DepositThicknessStuds` and `RBLX_FanDistanceRatio`. Grain size decreases along the fan from coarse boulders at the apex to fine sediment at the toe. The geometry is an authoring approximation, not a granular discrete-element simulation.

## Automatic surface quality

The Materials, Biomes & Strata section includes automatic surface-composition controls:

- **Surface Season** adjusts seasonal foliage coverage and snow cover.
- **Surface Geology** selects automatic, sedimentary, igneous or metamorphic exposure.
- **Surface Spatial Variation** controls deterministic world-space mottling. Adjacent tiles evaluate the same noise at shared world positions.
- **Surface Material Blending** controls the continuous transition between the two strongest material candidates.
- **Water Influence Distance** controls the falloff used by inferred shoreline and wetness influence.
- **Topsoil Depth** is both a strata setting and the maximum local topsoil depth used by the surface-quality estimate.

Automatic composition uses elevation and climate/snow fields, physical slope and aspect, signed curvature, moisture, inferred water proximity, geological profile, soil retention, erosion exposure, vegetation coverage and season. The solver stores two palette material IDs and a blend factor rather than allocating a full material-weight layer for every palette entry.

Generated meshes expose the point attributes RBLX_SurfacePrimaryMaterialId, RBLX_SurfaceSecondaryMaterialId, RBLX_SurfaceBlend, RBLX_VegetationCoverage, RBLX_SoilDepthStuds, RBLX_ErosionExposure, RBLX_WaterProximity and RBLX_GeologyId. Manual vertex paint is preserved on changed vertices; untouched vertices are refreshed from the automatic blend during regeneration.

Water proximity is currently an inferred continuous index derived from height above the waterline, moisture and local concavity. The solver accepts a direct world-stud distance field for integrations that have a complete river/lake distance raster; the default generation/export path does not compute an exact shortest distance to every separate water body.
