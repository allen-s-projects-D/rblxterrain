# Terrain Presets and Asset Library

RBLX Terrain Studio presets are portable, schema-versioned JSON documents. They store parameters and, for guide-based features, editable control-point geometry. Presets apply to the same World Designer, Landform, hydrology, biome, cave, environmental and material systems used by the rest of the add-on.

## Preset categories

| Category | Contents | Apply behavior |
|---|---|---|
| Mountain Formations | Ridge, massif, valley, plateau, cliff, glacier, volcano and barrier parameters plus guide geometry | Creates an editable Landform Guide. Select affected terrain tiles and run **Update Terrain from Guide** when ready to apply it. |
| River Configurations | Discharge, roughness, simulation, sediment, channel and valley settings | Updates the current river and hydrology controls. Create a path or extract an automatic river network separately. |
| Lake Configurations | Lake basin, water level, inset, outlet, island and region parameters plus boundary polygon | Creates a World Designer Lake boundary. Regenerate terrain or use **Update Selected Region** to rebuild the selected region. |
| Regional Terrain | World Designer profile, climate, biome, elevation, relief, priority, transition and polygon | Creates an editable World Designer boundary at the 3D cursor. |
| Biome Configurations | Climate profile and temperature/moisture offsets | Updates the global biome/climate controls. |
| Environmental Asset Collections | A set of supported environment asset keys plus density, spacing and scale settings | Updates the environmental settings and writes an asset-key allowlist used by export. |
| Cave Configurations | Tunnel count/radius, overhang density/length and subsurface strata depths | Updates the geology and strata settings used by the Roblox exporter. |
| Material Profiles | A validated Roblox material palette, RGB keys, custom slots, rules and optional PBR values | Writes a local palette JSON and selects it as the current material palette. |

The built-in catalog currently provides 27 example presets across all eight categories.

## Using the sidebar

Open **N → RBLX Terrain** and choose the **Library** workspace. The sidebar also provides **Create**, **Shape**, **Surface** and **Export** workspaces; search remains global across all five.

1. Choose a category and select a built-in or user preset.
2. Click **Apply Preset** to apply its parameters or create its guide/boundary. Built-in presets are protected; delete is enabled only for user presets.
3. For a mountain guide or World Designer boundary, inspect the created curve and adjust its position/shape before updating terrain.
4. Use **Save Current as JSON Preset** to capture the active guide/region or the settings represented by the selected category.
5. Use **Export Selected Preset JSON** to create a portable file, or **Import Preset JSON** to add a shared preset to the local user library.
6. **Refresh Asset Browser** regenerates the local Asset Browser library from the built-in and user JSON presets.

A user preset can be deleted from the sidebar. Built-in presets are protected; editing a built-in preset means saving it under a new user name.

## User library storage

The add-on uses Blender's per-user configuration directory:

- Linux: ~/.config/blender/<version>/config/rblx_terrain_studio/
- Windows: %APPDATA%/Blender Foundation/Blender/<version>/config/rblx_terrain_studio/
- macOS: ~/Library/Application Support/Blender/<version>/config/rblx_terrain_studio/

The folder contains:

~~~text
rblx_terrain_studio/
├── presets/
│   ├── MOUNTAIN_FORMATION/
│   ├── RIVER_CONFIGURATION/
│   ├── LAKE_CONFIGURATION/
│   ├── REGIONAL_TERRAIN/
│   ├── BIOME_CONFIGURATION/
│   ├── ENVIRONMENT_COLLECTION/
│   ├── CAVE_CONFIGURATION/
│   └── MATERIAL_PROFILE/
├── material_profiles/
└── asset_library/
    ├── blender_assets.cats.txt
    └── rblx_preset_*.blend
~~~

The per-user library is not stored in a project .blend file and is not automatically synced between machines. Export the JSON files you need and share them using source control, a file share or another distribution method. Keep JSON presets alongside the material palette they reference when exchanging material profiles.

## JSON schema and safety

Each preset has a format identifier, schema version, stable ID, category, display metadata and a category-specific payload. Numeric fields are checked for finite values and supported bounds; enums and asset keys must match the add-on's allowlists. Geometry is limited to 4096 finite control points. Material palettes pass through the existing Roblox palette validator.

Unknown payload fields, unsupported schema versions, invalid geometry, unrecognized environmental keys and malformed palette structures are rejected. Presets are data only: importing JSON never evaluates embedded Python, executes commands, loads scripts or deserializes arbitrary Blender datablocks. Imported presets are assigned a new local ID so a shared file cannot overwrite an existing preset by identity.

The built-in catalog is data/terrain_presets.json; the portable schema and user-library functions are in rblxterrain/presets.py.

## Blender Asset Browser integration

The **Refresh Asset Browser** action creates one marked .blend object proxy per preset, writes the catalog hierarchy to blender_assets.cats.txt, and registers the folder as the **RBLX Terrain Presets** local Asset Library. The proxy object's custom property retains its JSON preset ID.

In Blender's Asset Browser, choose the **RBLX Terrain Presets** library and browse the **RBLX Terrain** catalogs. Drag a preset proxy into the scene, select it, then click **Apply Active Asset Browser Item**. The proxy is an authoring handle and preview, not a production mountain mesh, water surface, Roblox Model or terrain deformation. The JSON definition remains the canonical preset.

The local Asset Browser directory is compatible with the supported Blender 4.5 LTS, 5.2 and 5.3 builds. Asset library preferences are per-user; refresh rebuilds the generated proxy files and ensures the local library registration exists.

### Blender 5.3 remote asset-library extensions

Blender 5.3 also adds Python API support for extension-defined remote asset libraries (AssetLibrary creation with remote URL and extension ID). A hosted library is distributed as a separate Blender extension of type asset-library, with a remote catalog and downloadable assets; it is not the same package type as this add-on. RBLX Terrain Studio remains an add-on extension so it can keep its terrain operators, PropertyGroups and UI. A hosted community catalog can be published separately later without changing the local JSON and Asset Browser workflow.

See the [Blender 5.3 Python API release notes](https://developer.blender.org/docs/release_notes/5.3/python_api/) and the [Blender Asset Library extension manual](https://docs.blender.org/manual/en/5.3/advanced/extensions/asset_libraries.html).

## Environmental collections and Roblox assets

Environmental collection presets contain supported logical keys such as tree_pine, rock_scree and vegetation_fern. The key allowlist filters real candidate selection in build_environment_manifest; it is recorded in the generated Instances.json metadata. Empty **Environmental Asset Keys** restores the full built-in biome-to-asset mapping.

These collections do not contain Roblox inventory assets or production art. The Studio companion resolves logical keys against user-supplied Models/BaseParts under ServerStorage/RBLXTerrainAssets. Replaceable models, meshes and textures remain owned and supplied by the developer.

## Compatibility and limitations

Preset JSON is versioned independently from the .blend file and the procedural layer-stack version snapshots. Region and mountain presets store guide geometry and settings, not a baked heightfield; applying the preset creates authoring objects and does not silently regenerate the selected terrain. River presets configure the simulation; they do not include a river path. Material presets include the palette data, but a custom Roblox material still needs a supported base material and any associated Studio-side template.

The local Asset Browser library currently writes one proxy object per preset. It is intended for discoverability and reuse, not as a remote publishing service or a replacement for the Studio companion's environmental asset registry.
