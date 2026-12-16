# Terrain workflow for Legends of War

## Suggested regional workflow

Generate separate terrain regions rather than forcing an entire enormous world into one dense mesh. Keep the same seed and world envelope for every tile, and set each tile origin to its world-space center. The procedural engine samples noise in shared world coordinates, so adjoining tile borders produce identical height samples. For the Japan campaign region, generate the main landmass at low-to-medium preview resolution, establish the large mountain-chain direction first, then increase resolution and erosion only after the macro silhouette is approved.

Useful starting points:
- World envelope: 36864 studs for the current Legends of War master region.
- World tile: 4096–8192 studs per side.
- Tile origin: world-space center of each tile; neighboring 4096-stud tiles are offset by 4096 studs.
- Preview: 129 or 257 samples.
- Final region: 513 samples; use 1025 only for smaller, focused regions.
- Seed: 42 as the known baseline seed.
- Mountain range direction: align the angle to the intended NW–SE or NE–SW chain.
- Hydraulic droplets: start at 0; add a few thousand for local channel erosion, then inspect.
- River carving: keep the default low strength for broad drainage networks; raise the flow threshold to retain only major rivers.
- Thermal passes: 2–8 for shoulder relaxation and talus.

## Large-scale landforms

1. Set land coverage and continent scale to establish the coastline and broad mass.
2. Set macro relief and domain warp to avoid circular or rectangular-looking noise blobs.
3. Set mountain range direction and frequency to create connected ranges.
4. Increase ridge scale for finer secondary ridges; adjust ridge sharpness for broader or narrower crests.
5. Use valley definition to create separation between mountain systems.
6. Adjust coastal shelf and edge falloff before spending time on fine detail.

## Erosion

Hydraulic erosion is a deterministic droplet approximation, not a physically complete watershed solver; it follows local downhill paths and deposits sediment where droplets stall. The optional D8 pass separately computes steepest-descent flow accumulation and carves a drainage network. Thermal erosion relaxes slopes using a talus threshold. These passes are configurable because high iteration counts can be expensive in pure Python.

## Roblox export

The mesh output is a Blender mesh, not a Roblox voxel Terrain object. Export the 16-bit heightmap when preparing a heightfield import. Use the configured width/depth/height as the target stud dimensions in the downstream import step. Validate terrain resolution and memory budget in Roblox Studio before splitting or importing large regions.
