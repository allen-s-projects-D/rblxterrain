# Roblox export contract

## Heightmap sampling and dimensions

Production heightmaps use one pixel per 4 × 4-stud Roblox Terrain voxel. Each tile is therefore exactly:

`pixel_width = width_studs / 4`

`pixel_height = depth_studs / 4`

No exported image may exceed 4096 × 4096 pixels. Larger maps are split into balanced tiles; tile boundaries and origins are aligned to the 4-stud grid. The default maximum tile setting is 8192 studs, resulting in no more than 2048 pixels along either axis before balanced splitting.

The height PNG is an unsigned, big-endian, 16-bit grayscale PNG. The material PNG is an 8-bit RGB PNG written from exact palette bytes. Neither file is passed through Blender's image/color-management pipeline. No smoothing, resampling or antialiasing is applied to material keys.

## Shared elevation mapping

Every tile uses the same fixed world-height range. The PNG is not normalized independently to each tile's observed minimum and maximum. The accompanying `Height.json` records sample count, exact stud dimensions, 4-stud spacing, tile origin, world envelope, minimum/maximum import elevation, sea level, actual observed elevations, seed and axis mapping.

Each tile also contains `Studio.txt`, which states the Terrain Editor selection size and position. Use those values exactly. Keep the PNG dimensions unchanged.

## Material keys

`data/roblox_material_palette.json` is editable. It starts with the documented stock Terrain material RGB keys and classification thresholds. The exported colormap contains only colors defined by the active palette. Blender paint colors are converted from linear color to sRGB and quantized to the nearest configured key before export.

Expanded Terrain custom material definitions use slot indices 2–63. Indices 0 and 1 remain reserved for Air and Water. Custom entries declare the RGB key, slot index, base material and optional material variant. Keep the palette JSON with each exported tile; the exporter stores a snapshot in the tile folder.

## Orientation test

The package includes a 64 × 64 L-shaped raised landmark. Import this fixture first. It should appear in the southwest corner, with its long stroke toward negative X (west) and its foot toward negative Z (south). This detects mirroring or 90-degree rotation before the full world is imported.

## Import paths

### Roblox Terrain Editor

Use `Height.png` and `Colormap.png` with Terrain Editor → Create → Import. Enter the selection size and position from that tile's `Studio.txt`. This is the recommended path for large tiles and native Terrain workflows.

### RBLX Terrain Studio companion plugin

For direct voxel writes, select `Height.raw16`, `Colormap.raw24`, `Height.json` and `palette.json` from the same tile folder. The companion writes 4-stud voxel channels, selects surface material, fills a rock subsurface, and writes liquid occupancy below sea level. Optional noise-based cave carving is experimental. Direct writes are limited to 30 million cells per tile; use Studio's native heightmap importer for larger regions.

## Mesh route

Heightmaps represent one surface height at each X/Z coordinate. They cannot represent caves or overhangs. Use mesh chunks or the Studio companion's experimental carve pass for those features. Mesh chunk planning keeps each regular-grid patch below 20,000 triangles and no horizontal side above 2,048 studs. Mesh export preflight checks dimensions, triangle count, one material slot, object scale and rotation, and palette names.

The direct voxel companion source and build instructions are in `roblox-studio-plugin/`.
