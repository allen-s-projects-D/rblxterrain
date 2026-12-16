# Terrain authoring workflow

## World and tile strategy

Do not generate a large world as one dense Blender mesh. Begin with low-resolution previews, then export production terrain as 4-stud heightmap tiles. Use one seed and one world envelope for all adjoining tiles, and set each tile's world-space center in the origin fields.

The default maximum tile dimension is 8,192 studs. The exporter balances tile dimensions to multiples of 4 studs and keeps every image below 4,096 pixels per axis. Choose a tile grid based on available memory and the complexity of the area being edited.

## Landform presets

Use the built-in landform profiles as starting points rather than finished hand-authored geography:

- Snowy Mountains for high alpine terrain and glacial relief.
- Highlands for rolling uplands and broad mountain shoulders.
- River Valley for lowland basins and connected drainage.
- Plains for broad low-relief grasslands.
- Swamplands for wet lowlands.
- Southern Coast for cliffs, beaches and coastal shelves.
- Volcanic Ranges for high-contrast volcanic landforms.

Use range direction to establish coherent connected mountain systems before changing fine detail. Keep the same seed when generating adjoining tiles.

## Recommended stages

1. Preview the overall region at 129 or 257 mesh samples. For a small area, create the exact 4-stud stepped preview and compare the scale dummy and slope overlay.
2. Establish continent shape, coast, great lake/valley basins and mountain-chain direction.
3. Generate focused region meshes at 513–1025 samples for hand sculpting.
4. Use the cursor-centered deformation brush or Blender sculpting to raise, lower, smooth and flatten local terrain. The generator stores sculpt deltas separately and reapplies them when the same region is regenerated.
5. For building pads, road cut/fill, river channels or erosion across tile edges, select every adjoining generated tile that should participate. The selected tiles must make one complete rectangular sample mosaic and must not be Roblox mesh chunks.
6. Place the 3D cursor at settlement/building locations and use the building-pad operator. Draw Bézier or Poly road/river curves, style them from the selected palette, conform them to terrain if needed, then apply the curve. Roads use a maximum longitudinal grade and vertical-curve length to fit a smooth cut/fill profile between both path endpoints. Rivers use the configured discharge and Manning roughness to route water through channel reaches while sediment is eroded, transported and deposited.
7. Use **Run Connected Erosion** on the selected tile mosaic to run advected hydraulic droplets, Priority-Flood/MFD drainage and conservative thermal passes across tile boundaries. Do not run erosion independently on adjoining tiles when continuous drainage is required.
8. Set the palette-driven Vertex Paint brush and paint surface material transitions. `RBLX_MaterialPaint` is preserved across regeneration and chunking. For categorical biome overrides, select a biome, activate the separate `RBLX_BiomePaint` brush and paint the regions; black/unpainted vertices retain automatic climate classification.
9. For hand-authored tunnels, create Blender 3D Curve objects along the intended tunnel centerlines, select them and click **Use Selected Curves as Cave Paths**. Set the cave radius before marking curves. These centerlines are clipped to export tiles with interpolated endpoints, preserving connections across seams. Use mesh chunking and the Roblox preflight checker for the mesh route.
10. Export the tiled Roblox package. Import the L orientation fixture before production tiles.
11. Set the Environmental Generation controls. Trees, rocks and vegetation use separate density and spacing values, biome/slope rules, seeded cluster noise and a per-tile instance budget. Keep densities restrained for Roblox performance.
12. Confirm the export package contains the required height, material, biome and geology files. When environmental generation is enabled, it also writes `Instances.json` per tile and a root `EnvironmentAssets.json` catalog.
13. Use Roblox's native Terrain heightmap/colormap workflow for surface-only terrain. For material strata, water, caves or overhangs, use the Studio companion and select all six terrain files (`Height.raw16`, `Colormap.raw24`, `Height.json`, `palette.json`, `Biome.raw8`, `Geology.json`) from the same tile folder. Direct voxel writes are streamed in bounded blocks and can process the full 4096 × 4096-pixel export tile.
14. For trees, rocks and vegetation, create `ServerStorage/RBLXTerrainAssets` in Studio using the catalog's exact keys. Select the six terrain files plus that tile's `Instances.json` and click **Place environment instances**. Place each adjacent tile using its matching manifest. See `docs/ENVIRONMENT.md`.

## Road grades and river flow

Road Maximum Road Grade caps the longitudinal grade between sampled stations. Vertical Curve Length controls how far the design profile blends terrain elevations around grade changes. Both route endpoint elevations are retained as tie-ins; the road operator refuses a route whose endpoint-to-endpoint elevation difference is infeasible at the selected grade.

River discharge is specified in cubic meters per second. The reach solver converts Roblox studs to meters (0.28 m per stud), routes stored water downstream using Manning channel capacity and the configured roughness, then moves sediment according to a slope-dependent transport capacity. Bed erosion and deposition are rate-limited in meters per hour. The operator stores water and sediment totals on the curve object as rblxterrain_river_* properties for inspection.

The river model is a deterministic 1D reach approximation. It accounts for reach water storage, outlet flow, sediment transport, channel-bed erosion and deposition; it is not a full 2D free-surface model and does not generate visible water geometry.

## Erosion

Hydraulic erosion advances seeded droplets with inertia, bilinear terrain sampling, sediment-capacity pickup/deposition and water evaporation. Priority-Flood routes closed depressions and multiple-flow-direction accumulation spreads runoff into connected drainage networks. Thermal erosion simultaneously redistributes material to lower neighboring samples and conserves heightfield mass. For production-sized tiles, these effects are simulated on a coarse field and the broad-form erosion delta is transferred to the final sample grid; this keeps expensive droplet and watershed work bounded. It is a visual terrain approximation, not a full fluid simulation.

## Performance

- Start with 129 or 257 samples for fast previews.
- Generate the full-region mesh only at a resolution appropriate to the sculpting task.
- Use 4-stud pixel sampling only for Roblox heightmap export.
- Prefer default 8,192-stud export tiles. Use smaller tiles for direct voxel companion imports.
- The companion bounds each Terrain API write and only decodes the active XY tile block; the full tile is not expanded into a world-sized voxel array.
- Import environment manifests one tile at a time. The default 12,000-instance tile budget is a guardrail, not a guarantee that a very dense map will be performant. Use grouped vegetation-clump assets rather than one part per blade.


## Roblox MeshPart route

For a custom MeshPart world rather than native Terrain, generate terrain mesh chunks and sculpt their vertices. Horizontal vertex movement is supported by resampling the actual upper surface for collision; the source must retain regular grid topology and a continuous vertically sampleable surface. Configure camera-distance LOD thresholds and volumetric collision resolution/depth. Set an optional preuploaded Roblox image asset ID and texture repeat size to apply world-aligned UV textures, then export the mesh package. In Studio, select MeshPackage.json and every referenced .meshbin file and click Place mesh chunks with dynamic LOD. The companion installs a client controller that switches render tiers by camera distance and hysteresis. Collision is one individually closed volume per chunk with generated and authored curve-based cave paths, chambers and generated overhang solids. Enable Workspace.StreamingEnabled to use atomic chunk streaming and engine SLIM; all three custom render variants remain present while a chunk is streamed in.

To create reusable inventory assets, select the same package and click Publish/update persistent mesh assets before or after placement. The plugin writes created asset IDs and version updates to ReplicatedStorage/RBLXTerrainMeshAssets; save the place to retain the mapping. Publishing is an explicit upload action and may require a locally loaded Studio plugin plus the applicable Studio asset-publishing feature and permissions. Keep the native Terrain workflow when you need Roblox voxel behavior or arbitrary underground geometry beyond the curve-defined tunnel and upper-surface collision representation. Full details and limits are in docs/MESH_EXPORT.md.
