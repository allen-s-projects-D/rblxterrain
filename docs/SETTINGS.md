# Settings reference

## Dimensions and coordinates

| Setting | Meaning |
|---|---|
| World Width / Depth | The full region or tile extent in Roblox studs. |
| World Envelope | Shared world span for noise coordinates. Keep this identical for every tile; 36,864 is the Legends of War world. |
| Tile Origin X / Y | World-space center. Blender Y is Roblox Z. |
| Vertical Range | Elevation range above sea level, in studs. |
| Ocean Depth | Fraction of vertical range used to generate signed bathymetry below sea level. |
| Sea Level Y | Roblox world Y coordinate of the water surface. |
| Grid Resolution | Preview or sculpt mesh samples; even values are rounded up to the next odd value. Production import tiles use exactly 4 studs per pixel, independent of this preview setting. |
| Maximum Export Tile | Maximum export tile width/depth in studs. Images are split to stay below 4096 × 4096 pixels; default is 8192 studs. |
| Random Seed | Deterministic seed. Use the same value for adjoining regions. |

## Landform profiles

**Legends of War Region** applies a regional multiplier for Custom, Snowy Mountains, Highlands, River Valley, Western Plains, Swamplands, Southern Coast and Volcanic Ranges.

**Climate Profile** adjusts terrain response for Temperate, Alpine, Arid, Tropical or Volcanic conditions.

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

Hydraulic Droplets controls the local droplet erosion count. Erosion Rain, Sediment Capacity and Deposition shape its response. River Carving and River Flow Threshold control the D8 drainage pass. Thermal Passes, Talus Threshold and Thermal Strength relax steep slopes. On high-resolution Roblox exports, these operations run on a bounded coarse field and transfer their broad elevation delta.

## Material painting

The Material Palette JSON points to the editable Roblox stock/custom palette. The Paint Material selector is populated from the active palette. Click **Use Selected Terrain Material**, then paint the `RBLX_MaterialPaint` vertex-color layer in Blender Vertex Paint Mode. The brush uses the selected palette material's sRGB key converted into Blender's linear working color.

During Roblox export, painted colors are quantized back to exact palette RGB keys. Keep the palette file with the tile package.

## Site shaping and curve guides

- Place the 3D cursor at the center of a proposed building site, set **Building Pad Width**, **Building Pad Depth** and **Pad Transition**, then choose **Flatten Building Pad**. The operation blends surrounding vertices toward the sampled center elevation and preserves the difference from RBLX_BaseElevation as a sculpt delta.
- Draw an editable Blender Bézier or Poly curve, select it, choose Road or River, set its width and use **Style Road / River Curve**.
- Choose **Conform Curve to Terrain** to move the curve's control points and Bézier handles onto the generated surface. Curves use the configured surface offset and remain editable Blender objects. This creates guides/surface ribbons; it does not yet carve a physical trench or perform road cut-and-fill.

## Preview and scale analysis

- **Create 4-Stud Terrain Preview** builds a stepped local surface at one cell per 4 × 4 studs. It is limited to 16,384 cells; shrink the working region and change its world origin for larger projects.
- **Toggle Steep-Slope Overlay** displays green-to-red slope analysis using the generated `RBLX_Slope` attribute.
- **Create Character Scale Dummy** places a 4.82-stud block humanoid at the center of the generated terrain.

## Mesh and Roblox output

Generated meshes carry `RBLX_Elevation`, `RBLX_BaseElevation`, `RBLX_Slope` and `RBLX_MaterialPaint` point attributes, plus custom properties for seed, scale, tile origin and profiles.

**Create Roblox Mesh Chunks** splits regular grid meshes into patches under 20,000 triangles and 2,048 studs per horizontal side. **Validate Roblox Export** checks triangle count, dimensions, unapplied transform, material slot count, palette names and paint attribute format.

**Export Roblox Terrain Package** creates 16-bit heightmap PNGs, exact-byte RGB colormaps, raw streams for the Studio companion, tile metadata, palette snapshots, Studio position/size instructions and an orientation test.
