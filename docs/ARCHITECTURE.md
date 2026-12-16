# Architecture

RBLX Terrain Studio separates the procedural field, Blender authoring, Roblox package export, and Roblox Studio voxel writer.

## Blender extension

- `rblxterrain/noise.py`: deterministic value noise, fBm, ridged noise and domain warping.
- `rblxterrain/engine.py`: rectangular signed heightfields, continent masks, coherent mountain ranges, coastal shelves and bathymetry. NumPy generation is processed in row slabs to cap temporary memory; a pure-Python fallback is available.
- `rblxterrain/hydrology.py`: D8 steepest-descent flow accumulation and drainage carving.
- `rblxterrain/overrides.py`: resampling of persistent sculpt and material-paint edit fields.
- `rblxterrain/materials.py`: editable stock/custom material palette, exact RGB validation and Blender-linear/sRGB conversion.
- `rblxterrain/roblox_package.py`: 4-stud sample generation, balanced tiling, material maps, raw streams, JSON metadata and Studio instructions.
- `rblxterrain/mesh_chunks.py`: crack-free regular-grid chunk planning and Roblox mesh preflight metrics.
- `rblxterrain/export.py`: streaming, stdlib PNG and raw binary writers.
- `operators.py`, `preview_ops.py`, `shaping_ops.py` and `ui.py`: Blender properties, generation, painting, mesh splitting, preflight, Roblox export, stepped 4-stud preview, slope visualization and character scale reference.
- `blender_compat.py`: the only location for Blender version checks and small API adapters.

The procedural engine does not require `bpy`. NumPy is used by the fast Blender path when available; the pure-Python generator remains available for standalone tests and portability.

## Edit preservation

Generated mesh vertices store the procedural baseline in `RBLX_BaseElevation`. The difference between the current vertex Z and that baseline is the sculpt delta. On regeneration, the procedural field is rebuilt, the stored delta is resampled and applied, and a new baseline is written.

Material painting is stored in the point-domain color attribute `RBLX_MaterialPaint`. It is captured before regeneration, resampled to the new grid and copied into mesh chunks. During export, the linear paint color is converted to sRGB bytes and quantized to the nearest configured palette key. NumPy and scalar conversion paths use the same sRGB-byte distance metric. Paint data with missing chunk coverage is rejected rather than silently filled with a default color. Dyntopo and remeshing change the regular grid topology and therefore are not supported by this preservation workflow.

## World coordinates

The master Legends of War world envelope is 36,864 studs. The same seed and envelope must be used for every tile. Tile origins are world-space centers. The world minimum X/Z bounds must align to the 4-stud voxel grid. Procedural noise is evaluated using world coordinates, so samples that represent the same world coordinate are deterministic across separate generation calls. Export erosion is computed once over a shared coarse world field, then sampled consistently into all tiles. A one-cell halo around every tile produces identical edge gradients for automatic material classification.

Blender coordinates map to Roblox as follows:

| Blender | Roblox |
|---|---|
| X | X |
| Y | Z |
| Z | Y |

Heightmap rows are emitted north-to-south (positive Z to negative Z); columns run negative X to positive X.

## Site shaping

`shaping_ops.py` applies building-pad flattening directly to regular-grid mesh vertices, preserving the delta against `RBLX_BaseElevation` for later regeneration. It also styles existing Blender Bezier/Poly curves as road or river guides and conforms their control points to bilinearly sampled terrain height. These are editable curve guides and do not yet perform physical road cut/fill or channel carving.

## Preview and analysis

`preview_ops.py` builds a bounded stepped mesh proxy at exact 4-stud spacing for small areas. It adds slope visualization and a 4.82-stud block-humanoid scale marker. These are authoring aids only; the preview does not recreate all solid/liquid voxel channels and is not a native Terrain replacement.

## Roblox export paths

1. **Native Terrain Importer:** 16-bit height PNG plus exact-byte RGB colormap PNG, one 4-stud voxel per pixel, with an 8-bit height fallback using identical elevation bounds. Black/white heights use a fixed shared world range; every tile carries exact selection size and center instructions. Sculpt/pad deltas are sampled from Blender's regular-grid edit layer and applied before export. This is the recommended path for large world tiles.
2. **Studio companion plugin:** raw16 elevation and raw24 material streams are read directly and written with `Terrain:WriteVoxelChannels`. It is intended for smaller feature tiles, additional voxel channels, water and the early cave pass.
3. **Mesh chunks:** conventional meshes are split into regular patches under the configured triangle and side-length limits. Chunks reuse source border samples exactly.

## Version policy

The supported baseline is Blender 4.5 LTS and newer, with no maximum-version cap. Blender 3.6 and 4.2 are intentionally not supported. The extension package includes `blender_manifest.toml`; the source also retains `bl_info` for Blender's manual add-on installer. The 4.5, 5.2 and 5.3.1 compatibility matrix is defined in `.github/workflows/blender-compatibility.yml`.
