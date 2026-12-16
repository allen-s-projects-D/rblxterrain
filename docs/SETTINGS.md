# Settings reference

## Dimensions and coordinates

| Setting | Meaning |
|---|---|
| World Width / Depth | The full region or tile extent in Roblox studs. |
| World Envelope | Shared world span for noise coordinates. Keep this identical for every tile in one connected world. |
| Tile Origin X / Y | World-space center. Blender Y is Roblox Z. |
| Vertical Range | Elevation range above sea level, in studs. |
| Ocean Depth | Fraction of vertical range used to generate signed bathymetry below sea level. |
| Sea Level Y | Roblox world Y coordinate of the water surface. |
| Grid Resolution | Preview or sculpt mesh samples; even values are rounded up to the next odd value. Production import tiles use exactly 4 studs per pixel, independent of this preview setting. |
| Maximum Export Tile | Maximum export tile width/depth in studs. Images are split to stay below 4096 × 4096 pixels; default is 8192 studs. |
| Random Seed | Deterministic seed. Use the same value for adjoining regions. |

## Landform profiles

**Landform Profile** applies a regional multiplier for Custom, Snowy Mountains, Highlands, River Valley, Plains, Swamplands, Southern Coast and Volcanic Ranges.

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

Cave Networks controls the number of seeded tunnel networks per tile, and Cave Radius sets their base tunnel radius (automatically reduced when needed to fit a small tile). For authored paths, create Blender 3D Curve objects, select them and click **Use Selected Curves as Cave Paths**. The Authored Cave Radius setting controls the tunnel radius for those paths. Curves are sampled into centerline segments and clipped to each tile with interpolated boundary endpoints. This supports authored tunnel paths but is not a node-graph editor for branching chambers or arbitrary underground sculpting. Overhang Density controls how frequently steep elevated faces receive a ledge descriptor; Overhang Length controls the shelf projection (also adapted to the tile footprint). The Studio companion writes tunnels, chambers and ledges as 3D voxel occupancy. Cave generation is supported on small valid tiles, and deterministic portal tunnels connect neighboring exports at shared tile edges. These features do not appear in native heightmap imports; direct voxel imports use bounded write blocks rather than a fixed total cell-count cap.

The Material Palette JSON points to the editable Roblox stock/custom palette. The Paint Material selector is populated from the active palette. Click **Use Selected Terrain Material**, then paint the `RBLX_MaterialPaint` vertex-color layer in Blender Vertex Paint Mode. The brush uses the selected palette material's sRGB key converted into Blender's linear working color.

Biome painting uses the separate `RBLX_BiomePaint` layer. Select a biome in the Biome Paint control, click **Use Selected Biome Paint**, then paint in Vertex Paint Mode. The discrete brush colors map to the nine classified biome IDs; black/unpainted vertices retain automatic climate classification. The layer is preserved across regeneration and mesh chunking. It changes the exported biome IDs and associated surface material rules without overwriting `RBLX_MaterialPaint`. This is categorical painting, not a continuous weighted blend between biomes.

During Roblox export, material colors are quantized back to exact palette RGB keys, and biome IDs are written to `Biome.raw8`. Keep the palette file with the tile package.

## Environmental generation

**Generate Environmental Instances** enables the per-tile `Instances.json` exporter and root `EnvironmentAssets.json` catalog.

| Setting | Default | Meaning |
|---|---:|---|
| Tree Density | 0.12 | Tree candidate probability multiplier before biome/slope weighting. |
| Tree Scatter Spacing | 88 studs | World-anchored tree candidate cell size. |
| Rock Density | 0.055 | Rock candidate probability multiplier before biome/slope weighting. |
| Rock Scatter Spacing | 64 studs | World-anchored rock candidate cell size. |
| Ground Vegetation Density | 0.012 | Shrub/fern/reed/grass/plant-clump candidate probability multiplier. |
| Vegetation Scatter Spacing | 28 studs | World-anchored ground-cover candidate cell size. |
| Minimum / Maximum Instance Scale | 0.78 / 1.28 | Seeded uniform scale range for each placement. |
| Maximum Instances per Tile | 12,000 | Deterministic output budget, capped at 50,000. A value of zero selects the maximum. |
| Avoid Environment Collisions | On | Removes nearby candidates whose estimated circular footprints overlap. |
| Collision Clearance | 1 stud | Extra gap between estimated asset footprints. |
| Simulate Ecological Growth | On | Applies age-cohort growth, competition, canopy shade, health and deterministic mortality. |
| Ecological Age | 30 years | Maximum age-cohort range for this deterministic snapshot (0–300 years). |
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

## Preview and scale analysis

- **Create 4-Stud Terrain Preview** builds a stepped local surface at one cell per 4 × 4 studs. It is limited to 16,384 cells; shrink the working region and change its world origin for larger projects.
- **Toggle Steep-Slope Overlay** displays green-to-red slope analysis using the generated `RBLX_Slope` attribute.
- **Create Character Scale Dummy** places a 4.82-stud block humanoid at the center of the generated terrain.

## Mesh and Roblox output

Generated meshes carry `RBLX_Elevation`, `RBLX_BaseElevation`, `RBLX_Slope`, `RBLX_BiomeId`, `RBLX_Temperature`, `RBLX_Moisture` and `RBLX_MaterialPaint` point attributes, plus custom properties for seed, scale, tile origin and profiles.

**Create Roblox Mesh Chunks** splits regular grid meshes into patches under 20,000 triangles and 2,048 studs per horizontal side. **Validate Roblox Export** checks triangle count, dimensions, unapplied transform, material slot count, palette names and paint attribute format.

**Export Roblox Terrain Package** creates 16-bit heightmap PNGs, exact-byte RGB colormaps, raw streams for the Studio companion, tile metadata, palette snapshots, Studio position/size instructions and an orientation test.


## Mesh export and optimization

| Setting | Default | Meaning |
|---|---:|---|
| Export three mesh LOD tiers | On | Writes full, half-resolution and quarter-resolution render meshes for every chunk. Studio switches tiers locally using camera distance. |
| LOD High → Medium Distance | 600 studs | Bounding-sphere distance at which the client switches from full to half-resolution, with hysteresis applied. |
| LOD Medium → Low Distance | 1,600 studs | Bounding-sphere distance at which the client switches from half to quarter-resolution. Must exceed the High → Medium distance. |
| LOD Distance Hysteresis | 100 studs | Adds/removes a dead band around each threshold to prevent rapid tier toggling. |
| Export watertight volumetric collision | On | Builds one individually closed collision solid per chunk from the sampled upper surface plus generated/authored cave and generated overhang descriptors. Horizontal sculpt movement is resampled through a BVH. |
| Collision Volume Voxel Size | 16 studs | Minimum signed-distance extraction interval. The exporter adapts upward to source mesh spacing (up to 128 studs) to avoid oversampling; the effective per-chunk interval is in MeshPackage.json. |
| Collision Volume Bottom Depth | 256 studs | Extends the collision solid below the lowest surface sample. Reduce it or allow coarser adaptive sampling if the signed field exceeds its 1.5-million-point per-chunk limit. |
| Collision Fidelity | Default | Roblox MeshPart physics approximation: Box, Hull, Default or PreciseConvexDecomposition. These modes are not exact triangle collision. |
| Render Fidelity | Performance | Roblox MeshPart render detail setting. Automatic adds engine-managed distance-based fidelity. |
| Terrain Meshes Cast Shadows | On | Controls shadow casting on visible render MeshParts. Collision pieces never cast shadows. |
| Texture Image Asset ID | Blank | Optional preuploaded Roblox image asset ID applied to every render tier. The image must already exist and be usable by the experience. |
| Texture Repeat Size | 64 studs | World-aligned X/Z UV scale. Adjacent chunks keep a continuous texture phase. |

Create chunks before exporting. Studio places every exported render tier, then a generated LocalScript switches the visible tier per chunk at runtime. When `Workspace.StreamingEnabled` is enabled, chunk models use atomic instance streaming and engine-managed SLIM distant rendering. All custom render tiers remain present in the DataModel while a chunk is streamed in; only full chunk streaming removes those instances from the client. Version 1 packages remain importable with the legacy package-wide tier selector. Version 2 packages use camera-distance transitions and one individually closed collision mesh per chunk.

The Studio companion can explicitly publish every LOD and collision payload as Roblox Mesh assets. It stores the resulting asset IDs under ReplicatedStorage/RBLXTerrainMeshAssets; save the place to retain that registry. Asset publishing is a separate action from placement and requires Studio asset-publishing API availability and permissions. See docs/MESH_EXPORT.md.
