# Roblox export contract

## Units

The add-on uses Blender units as Roblox studs for generated mesh dimensions. Configure width, depth, and vertical range to the intended world-space extents. The generated mesh is a conventional Blender mesh and can be split or optimized before export.

## Heightmap

The PNG exporter writes a 16-bit grayscale PNG (unsigned big-endian samples). Black represents the lowest generated sample and white the highest. Values are normalized over the generated tile; the configured vertical range is therefore required when interpreting the heightmap.

The exporter writes a matching JSON sidecar containing sample dimensions, world width/depth, vertical scale, seed, and the actual maximum elevation in studs. Keep the PNG and JSON together. The exporter writes a heightfield, not Roblox's native voxel Terrain representation. Importing a heightmap into Roblox requires a compatible Studio import pipeline or a separate conversion step. No claim is made that PNG import alone creates voxel terrain.

## Large worlds

Roblox terrain and mesh performance depend on the target device and scene complexity. Do not treat a single 1025² grid as a recommended in-game asset. Generate at a lower preview resolution, split large regions into manageable tiles, and validate collision, rendering, and memory use in Roblox Studio.
