# RBLX Terrain Studio — Roblox Studio companion

This is the Studio-side counterpart to the Blender extension. It imports one tile's raw export files and writes 4-stud Terrain voxels using `Terrain:WriteVoxelChannels`.

## Build with Rojo

Use Rojo 7.5 or newer so `.plugin.lua` files are emitted as Plugin-run-context scripts.

From this directory:

```bash
rojo build default.project.json --plugin RBLXTerrainStudio.rbxm
```

Rojo writes the plugin model into the local Roblox Studio plugins directory. Restart Studio or use Plugins > Manage Plugins to enable RBLX Terrain Studio.

## Import one tile

In Blender, choose a smaller tile size for direct voxel writes. The companion currently rejects imports above 30 million cells to protect Studio memory and responsiveness. For larger tiles, use Roblox's native Terrain Heightmap Importer instead.

Select all four files from the *same* exported tile folder:

- `Height.raw16`: top-down, unsigned big-endian 16-bit elevation.
- `Colormap.raw24`: top-down, exact RGB material keys.
- `Height.json`: tile size, origin, vertical range, sea level and axis mapping.
- `palette.json`: the RGB-to-material table and Expanded Terrain slot definitions.

Then click **Write voxel Terrain**. Writes are split into small regions; the panel reports progress and allows cancellation between writes. A cancellation does not roll back already-written regions; use Studio Undo to revert the import.

## Capabilities and limits

- Produces native Roblox Terrain voxels at 4-stud resolution.
- Applies surface material from the exact exported RGB key.
- Adds a rock subsurface and water liquid occupancy below the configured sea level.
- Optional procedural tunnel carving creates cavities in solid terrain. It is an early noise-based cave pass, not a cave graph or authorable spline system.
- Uses Expanded Terrain custom material indices when custom slots are present and enabled for the place.
- Maximum direct import is 30 million voxel cells. Use the native importer for full-size world tiles.
- It does not yet create arbitrary overhangs, cave entrances from Blender curves, layered biome painting by strata, vegetation instances, or mesh proxies automatically.

See the root `docs/ROBLOX_EXPORT.md` for the heightmap-first workflow.
