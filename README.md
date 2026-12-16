# RBLX Terrain Studio

A procedural terrain-generation Blender add-on built for Roblox world production and Legends of War.

## Status

Initial development release with a working procedural core, Blender sidebar, mesh generation, erosion and hydrology passes, and Roblox-oriented heightmap export. It is self-contained and does not depend on paid add-ons, external applications, NumPy, or network access.

## Included systems

- Fractal macro, mid-scale and fine surface noise with domain warping.
- Continent masks, coastal shelves, configurable edge falloff and land coverage.
- Directional ridged mountain systems, ridge sharpness, valley definition and plateau/terrace controls.
- Hydraulic droplet erosion, D8 flow accumulation with river carving, and thermal talus relaxation.
- Climate profiles plus Legends of War region profiles: Snowy Mountains, Highlands, River Valley, Western Plains, Swamplands, Southern Coast, and Volcanic Ranges.
- World-coordinate tiling: use the same seed and world envelope, then set each tile's world-space center to obtain matching shared-edge samples.
- Mesh vertex attributes for elevation and normalized slope.
- 16-bit grayscale PNG heightmaps with JSON sidecars containing Roblox stud dimensions, vertical scale, seed, and tile placement.

## Compatibility

- Blender 5.3.1 is the primary target.
- The add-on code is intentionally written against stable Blender APIs and avoids 5.x-only calls.
- The source package also supports legacy add-on installation in Blender 3.6+; the Extension manifest targets Blender 4.2+.

## Install

For Blender 4.2+ use **Edit → Preferences → Get Extensions → Install from Disk** and select the built ZIP from `dist/`.

For Blender 3.6–4.1 install the source folder as a legacy add-on (or install the legacy ZIP) from Preferences → Add-ons → Install.

## First use

1. Open the 3D Viewport and press N.
2. Open the **RBLX Terrain** tab.
3. Configure dimensions, resolution, seed, landform profile, mountain systems, erosion, and export settings.
4. Choose **Generate Terrain**.

Generation creates a mesh object with terrain metadata. The mesh is deliberately independent of any game-specific model hierarchy so it can be sculpted, split, decimated, or exported as needed.

## Roblox workflow

Roblox Terrain is voxel-based, while Blender terrain is a mesh. Use the 16-bit heightmap export for a predictable heightfield handoff into a Roblox import workflow. Set horizontal dimensions and vertical range to the intended Roblox stud dimensions. The add-on does not claim to directly create Roblox voxel Terrain; mesh and heightmap export are separate, explicit outputs.

## Development

The procedural engine is pure Python and can be tested outside Blender:

```bash
python -m unittest discover -s tests -v
python scripts/build_extension.py
blender --background --python tests/blender_smoke.py
```

The Blender integration is tested in Blender's own Python runtime. See `docs/ARCHITECTURE.md` and `docs/WORKFLOW.md`.

## License

MIT. See LICENSE.
