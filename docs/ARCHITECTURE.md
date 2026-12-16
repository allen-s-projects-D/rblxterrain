# Architecture

RBLX Terrain Studio is split into a Blender-facing layer and a deterministic procedural core.

- `rblxterrain/noise.py`: deterministic lattice value noise, fBm, ridged multifractal noise, and domain warping.
- `rblxterrain/engine.py`: landmass masks, macro relief, coherent directional ridge systems, valley shaping, coastal shelves, hydraulic droplet erosion, and thermal talus relaxation.
- `rblxterrain/hydrology.py`: D8 steepest-descent flow accumulation and drainage-network carving.
- `rblxterrain/export.py`: standards-compliant 16-bit grayscale PNG encoding using only Python's standard library.
- `operators.py`: Blender property group, mesh generation, elevation/slope vertex attributes, metadata, and heightmap export.
- `ui.py`: Viewport sidebar panel.

The core does not import `bpy`, so algorithm tests can run with ordinary Python. The add-on does not use NumPy or external dependencies.

## Coordinate and scale model

The horizontal grid spans the configured width and depth in Blender units. Noise is sampled in world coordinates using the configured world envelope and tile origin. Adjacent tiles with the same seed and envelope share identical boundary samples. The generated height fraction is multiplied by the configured vertical range. When the target is Roblox, treat those values as studs. The exported heightmap stores normalized elevation in unsigned 16-bit grayscale; retain the configured vertical range as import metadata.

## Compatibility

The root `__init__.py` retains `bl_info` for legacy installation (Blender 3.6+). The extension manifest targets Blender 4.2+, where Blender's Extensions system is available. The implementation intentionally uses stable APIs shared by both paths.
