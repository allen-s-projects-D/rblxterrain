# RBLX Terrain Studio — Roblox Studio companion

This is the Studio-side counterpart to the Blender extension. It imports one tile's raw export files and writes native 4-stud Terrain voxels through `Terrain:WriteVoxelChannels`.

## Build with Rojo

Use Rojo 7.5 or newer. From this directory:

```bash
rojo build default.project.json --plugin RBLXTerrainStudio.rbxm
```

Install the resulting plugin model in Roblox Studio's plugins folder, restart Studio, and enable RBLX Terrain Studio.

## Import a tile

Use a smaller tile size for direct voxel writes. The plugin rejects imports above 30 million cells. For the entire Legends of War world, use the native Terrain heightmap importer.

Select all four files from the *same* exported tile folder:

- `Height.raw16`: top-down, unsigned big-endian 16-bit height samples.
- `Colormap.raw24`: top-down, exact RGB palette keys.
- `Height.json`: tile sample count, world dimensions, origin, vertical range, sea level and axes.
- `palette.json`: exact RGB-to-material entries and optional Expanded Terrain slot definitions.

Then click **Write voxel Terrain**. The plugin caches each source pixel, builds bounded voxel write regions, and shows progress. Cancellation stops before the next write; already written regions remain in Terrain and should be reverted with Studio Undo.

## Capabilities

- Writes native 4-stud solid material and occupancy channels.
- Uses exact palette RGB keys to resolve surface materials.
- Adds a rock subsurface and liquid occupancy below sea level.
- Supports Expanded Terrain material slots 2–63 when enabled in the place.
- Experimental noise-based tunnel carving can create enclosed cavities in sufficiently thick land. This is not yet a hand-authored cave graph or overhang generator.
- 30 million voxel-cell safety cap per import.

The large-map workflow remains the native Terrain Editor heightmap/colormap importer. This plugin exists for smaller tiles that need direct voxel channels. See `docs/ROBLOX_EXPORT.md`.
