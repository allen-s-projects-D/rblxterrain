# Legends of War terrain workflow

## World and region strategy

The master region is 36,864 × 36,864 studs. Do not generate it as one dense Blender mesh. Generate low-resolution previews first, then export the production world as 4-stud heightmap tiles. Use one seed and one world envelope for all tiles; set every tile's world-space center in the origin fields.

With the default 8,192-stud maximum tile setting, the 36,864-stud map is balanced into a 5 × 5 tile grid. Exporter tile dimensions are multiples of 4 studs and stay under 4096 pixels per image axis.

## Regional presets

Use the built-in Legends of War profiles as starting points, not as finished hand-authored geography:

- Snowy Mountains for the northwest alpine region.
- Highlands for rolling elevated uplands and mountain shoulders.
- River Valley for the starting region and central drainage basin.
- Western Plains for broad low-relief grasslands.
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
6. Place the 3D cursor at settlement/building locations and use the building-pad operator. Draw Bézier or Poly road/river curves, style them from the selected palette, conform them to terrain if needed, then apply the curve to cut/fill roads or carve river beds.
7. Use **Run Connected Erosion** on the selected tile mosaic to run hydraulic, D8 drainage and thermal passes across tile boundaries. Do not run erosion independently on adjoining tiles when continuous drainage is required.
8. Set the palette-driven Vertex Paint brush and paint biome materials. `RBLX_MaterialPaint` is preserved across regeneration and chunking.
9. Use mesh chunking and the Roblox preflight checker for the mesh route.
10. Export the tiled Roblox package. Import the L orientation fixture before production tiles.
11. Import large tiles through Roblox's native Terrain heightmap/colormap workflow. Use the Studio companion for smaller regions that need direct voxel channels, water or experimental cave carving.

## Erosion

Hydraulic erosion follows local downhill paths and deposits sediment where droplets stall. D8 flow accumulation carves a drainage network. Thermal erosion relaxes steep slopes. For production-sized tiles, these effects are simulated on a coarse field and the broad-form erosion delta is transferred to the final sample grid; this keeps expensive droplet and watershed work bounded. It is a visual terrain approximation, not a full fluid simulation.

## Performance

- Start with 129 or 257 samples for fast previews.
- Generate the full-region mesh only at a resolution appropriate to the sculpting task.
- Use 4-stud pixel sampling only for Roblox heightmap export.
- Prefer default 8,192-stud export tiles. Use smaller tiles for direct voxel companion imports.
- The direct Studio plugin stops before writing more than 30 million voxel cells in a tile.
