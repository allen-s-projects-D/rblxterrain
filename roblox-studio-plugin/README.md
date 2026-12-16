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

For a native Heightmap/Colormap import that uses custom materials, first click **Prepare custom slots for native heightmap import**. This validates the stock palette colors against the current place and configures only empty additional slots from 23–63. Existing slots must match the declared base material, variant and tint. The operation is undoable; if any conflict is found, it stops before applying slot changes.

For direct voxel import, click **Write voxel Terrain**. The plugin caches each source pixel, builds bounded voxel write regions, and shows progress. Cancellation stops before the next write. The importer wraps all Terrain writes in a ChangeHistoryService recording: a complete or partially completed import is one undoable action, while a failure before any voxel write cancels the recording. Use one Studio Undo to revert a partial import. After a complete write, the plugin reads back the unique corner and center positions and checks voxel occupancy plus the expected stock material or custom material slot. It reports completion only when every sampled position passes.

## Capabilities

- Writes native 4-stud solid material and occupancy channels.
- Uses exact palette RGB keys to resolve surface materials.
- Adds a rock subsurface and liquid occupancy below sea level.
- Supports 21 stock terrain slots (2–22) and fixed additional custom slots (23–63) when Expanded Terrain is enabled in the place. Built-in slots are resolved and preserved; occupied custom slots must match the exported palette exactly.
- Experimental noise-based tunnel carving can create enclosed cavities in sufficiently thick land. This is not yet a hand-authored cave graph or overhang generator.
- Reads back the unique four tile corners and center after a completed import, checking solid occupancy, surface material/material index and water occupancy where applicable.
- 30 million voxel-cell safety cap per import.
- Rejects malformed raw lengths, invalid sample counts, non-4-stud spacing, unknown RGB keys and conflicting custom material slot configurations.

GitHub Actions compiles the Luau source and builds the plugin model with Rojo on each push and pull request. This is a syntax/package check, not a substitute for a real Studio import and undo test.

The large-map workflow remains the native Terrain Editor heightmap/colormap importer. This plugin exists for smaller tiles that need direct voxel channels. See `docs/ROBLOX_EXPORT.md`.
