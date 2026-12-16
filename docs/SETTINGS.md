# Settings reference

## World dimensions

| Setting | Meaning |
|---|---|
| World Width / Depth | Horizontal dimensions of this generated tile, in studs. |
| World Envelope | Full world span used to normalize procedural coordinates. Keep it identical across tiles. Use 36864 for the current Legends of War master map. |
| Tile Origin X / Y | World-space center of the tile. Adjacent tiles should be offset by one tile width/depth. |
| Vertical Range | Multiplier applied to generated height fractions, in studs. |
| Grid Resolution | Number of samples along each axis. Even values are rounded up to the next odd value. |
| Random Seed | Deterministic seed. Keep it identical across tiles for coherent terrain. |

## Landmass and climate

- **Legends of War Region** applies a regional shape multiplier: Custom, Snowy Mountains, Highlands, River Valley, Western Plains, Swamplands, Southern Coast, or Volcanic Ranges.
- **Climate Profile** adjusts macro, hill, detail, and mountain influence: Temperate, Alpine, Arid, Tropical, or Volcanic.
- **Land Coverage** and **Continent Shape** affect the broad land mask.
- **Continent Scale** changes the scale of large landform variation.
- **Coastal Shelf** controls how quickly terrain rises from the low coastal band.
- **Edge Falloff** softens the outer world envelope. For a tile workflow, keep the same envelope and origin scheme.

## Terrain structure

- **Macro Relief** controls broad elevation variation.
- **Hill Relief** controls medium-scale rolling terrain.
- **Surface Detail** adds smaller-scale variation.
- **Domain Warp** bends the underlying noise fields to reduce repetitive blobs.
- **Plateau Blend** mixes in stepped broad elevations.
- **Terrace Steps** quantizes elevation into discrete levels; zero disables it.

## Mountain systems

- **Mountain Height** controls the ridge contribution to elevation.
- **Ridge Scale** controls the size of ridge features.
- **Ridge Sharpness** changes broad ridges into narrower crests.
- **Range Direction** rotates the dominant ridge system.
- **Range Frequency** changes the number and spacing of range systems.
- **Valley Definition** breaks up ridges and strengthens separation between mountain masses.

## Erosion and drainage

- **Hydraulic Droplets** controls the number of downhill erosion droplets. This is computationally expensive; begin with a few hundred or thousand.
- **Erosion Rain**, **Sediment Capacity**, and **Deposition** control the droplet approximation.
- **River Carving** enables a D8 steepest-descent flow accumulation pass.
- **River Flow Threshold** controls how much accumulated runoff is needed before a channel is carved. Raise it to retain only major drainage lines.
- **Thermal Passes**, **Talus Threshold**, and **Thermal Strength** relax steep slopes and mountain shoulders.

## Output

Generated meshes carry RBLX_Elevation and RBLX_Slope point attributes for downstream material and biome work, plus custom properties for seed, scale, tile origin, and selected profiles.

The heightmap exporter writes a 16-bit grayscale PNG and a JSON sidecar. The sidecar records the tile dimensions, world envelope, origin, vertical scale, seed, and actual maximum elevation. Keep both files together.
