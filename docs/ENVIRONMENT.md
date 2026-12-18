# Environmental generation and Roblox asset manifests

Environmental scattering uses deterministic world-anchored placement, interaction-aware collision filtering and an offline ecological succession model. Blender exports placement and ecological metadata; the Studio companion resolves those records to developer-authored templates or generates replaceable parametric reference assets.

## Blender controls

In RBLX Terrain → Environmental Generation, enable Generate Environmental Instances and adjust:

| Setting | Purpose |
|---|---|
| Tree / Rock / Ground Vegetation Density | Candidate probability multiplier, then weighted by biome and slope. |
| Category Scatter Spacing | World-space candidate lattice spacing for that category. |
| Minimum / Maximum Instance Scale | Seeded uniform scale range before simulated growth. |
| Maximum Instances per Tile | Hard deterministic per-tile output budget from 1 to 50,000 placements. |
| Avoid Environment Collisions | Enables collision rejection for the environment placement pass. |
| Use Studio 3D Model-Bounds Collision | Defers collision decisions to Studio and tests the actual oriented bounding boxes of every LOD0 BasePart, including vertical height and overhang bounds. Disable it to use the deterministic offline 2D footprint filter. |
| Collision Clearance | Extra separation between estimated footprints or Studio 3D part bounds, depending on the selected mode. |
| Simulate Ecological Growth | Enables deterministic age, maturity, soil/moisture suitability, drought/fire disturbance, competition, shade, seed dispersal and survival calculations. |
| Ecological Age | Maximum age-cohort range in simulated years (0–300). |
| Enable Live Runtime Ecology | Optional. Installs a managed server Script for runtime plant growth, drought stress, bounded local fire spread and seedling generation. The default keeps the existing offline snapshot only. |
| Use Environment LOD | Off by default. When enabled, uses published custom client-side LOD assets for templates that provide all three LOD groups; other templates use native Model SLIM and MeshPart automatic fidelity. Custom chains must be published through the Studio companion before importing placements. Only the active tier remains resident. |
| Environment LOD Medium / Low Distance | Camera-distance thresholds for switching from LOD0 to LOD1 and LOD1 to LOD2. |
| Environment LOD Hysteresis | Distance buffer to prevent rapid tier flicker at thresholds. |

Density is not a percent of land area. Candidates must pass biome suitability, surface-slope and above-water checks. Category lattices are anchored to absolute world coordinates and modulated by broad deterministic cluster noise.

## Collision-aware placement

Every asset catalog entry has an estimated local X/Z footprint using half-width and half-depth values. When **Use Studio 3D Model-Bounds Collision** is disabled, the exporter scales these dimensions, rotates the oriented rectangle by candidate yaw, and uses a four-axis separating-axis test to keep deterministic priority winners. This remains a fast offline approximation.

When the setting is enabled (the default), the exporter defers collision decisions to Studio instead of discarding placements based on their 2D footprints. The companion builds oriented bounding boxes from each candidate template's actual LOD0 BaseParts and uses a 3D spatial hash plus a 15-axis separating-axis test. Vertical intersections and high/low overhangs participate in placement rejection. Set the BasePart attribute RBLXTerrainCollisionIgnore to true to omit a helper part from the bounds. All parts in a candidate model are considered, not only parts with CanCollide enabled.

The 3D test is a conservative box approximation: it does not intersect arbitrary mesh triangles, detect concave surface contact or reason about arbitrary physics constraints. Adjust model bounds and clearance using actual template geometry. The 3D pass runs in each imported tile operation; review adjacent tile seams with the runtime acceptance checks. Both modes retain world-anchored candidate generation and the 64-stud interaction halo for cross-tile deterministic context.

## Ecological growth snapshot

When enabled, each candidate receives a deterministic age cohort, local soil-nutrient factor and biome-derived water-availability estimate. Species-specific maturity curves estimate growth and biomass. Trees compete with nearby trees for growing space; surviving age- and health-adjusted canopies provide distance-weighted shade to ground and riparian vegetation. Species moisture preference, nutrient fit, seasonal drought stress, fire risk/tolerance, shade tolerance and competition affect growth, health, size and deterministic mortality. Seeded ignitions can spread through nearby trees, ground flora and riparian plants for up to four waves at a 16-stud radius per wave; the total fire footprint is bounded to the exporter's 64-stud interaction buffer and is stable across adjacent tile exports. Rocks remain static and do not undergo growth or mortality. Mature viable trees and surviving descendant cohorts may create up to four bounded generations of seeded offspring. Each seed lineage remains within the configured total distance of its original source tree. Before a generation can reproduce, its seedlings pass collision exclusion and an ecological survival snapshot that accounts for competition, moisture, nutrient stress and fire disturbance. Every generation is also passed through the final terrain-suitability, collision and per-tile budget stages. Cohort ages reflect the remaining portion of the offline simulation period.

The climate and disturbance factors use seeded biome/species heuristics, not measured climate normals or a physically simulated soil-water balance. Fire uses a deterministic ignition pass followed by bounded four-wave neighborhood propagation; it is an offline snapshot, not a continuously evolving fire-front simulation with wind, fuel-moisture transport or combustion physics. Seed dispersal is a bounded multi-generation cohort approximation, not a reproductive-biology model. Each lineage is clipped to the configured source-tree radius (8–64 studs), keeping all generations inside the existing 64-stud interaction halo. This remains a static export snapshot rather than continuous regrowth.

## Vegetation LOD

Templates without authored custom LOD groups use Roblox Model.LevelOfDetail = SLIM and MeshPart RenderFidelity = Automatic. SLIM requires Workspace.StreamingEnabled in the experience; it generates distance-scaled composite representations for static Models. Roblox's generated SLIM representation does not provide physics, collision detection or raycasting. Do not use it as gameplay collision or a hitbox. Animated or runtime-mutated models should not use static SLIM. MeshPart automatic fidelity uses Roblox's native distance-based render detail.

Templates may provide three direct child Models named `RBLXTerrainLOD0`, `RBLXTerrainLOD1` and `RBLXTerrainLOD2`, plus an optional simplified direct child Model named `RBLXTerrainCollision`. The Studio companion's **Publish custom environment LOD assets** action publishes each child Model separately and stores the three asset IDs on the source template. This action is explicit; it does not silently upload assets during import. The assets must be published under an owner accessible to the experience. On clients, the generated controller requires Roblox's `LoadUnownedAsset` capability when loading assets not owned by the experience creator, and the experience's third-party asset-loading permissions must allow the assets. The Studio companion validates the chain. When **Use Environment LOD** is enabled, it installs a client-side camera-distance controller in the existing `StarterPlayerScripts` container. The placed clone contains only LOD0 and the optional collision proxy initially; the controller uses `AssetService:LoadAssetAsync` to load the requested render LOD Model, positions it, then destroys the previous render tier after the new tier is ready. The collision proxy remains invisible but retains its authored collision/touch/query flags. When no `RBLXTerrainCollision` Model exists, LOD0 is hidden and retained as the collision proxy; returning to LOD0 reuses it without another asset load. Failed or stale loads preserve the active tier and collision, and hysteresis prevents rapid threshold switching. Only one non-proxy render LOD group is resident per placement while the parent is streamed in. When custom LOD is disabled, only the highest-detail LOD0 group is retained in the placed clone; LOD1 and LOD2 are destroyed from that clone, while the original template in ServerStorage remains intact. In either mode, imported environment Models use `ModelStreamingMode.Atomic`, allowing the entire model to stream together when instance streaming is enabled. Incomplete custom chains are rejected before placement. Templates without a custom chain use Roblox Model SLIM and MeshPart Automatic fidelity. Review streaming and visual quality in a published/play-tested experience.

## Automatic starter asset generation

In the Studio companion, click Generate procedural environment assets. It creates parametric reference Model templates for all 39 catalog keys under ServerStorage/RBLXTerrainAssets: eight tree species, eight rock formations, twelve ground-cover types, four riparian types, four debris forms and three ice forms. Each model has a ground-contact pivot, material/color variation, anchored parts, a collision-radius attribute and three custom LOD groups. The operation is undoable.

The generator never overwrites any existing Model/BasePart, including reference models created by earlier versions. Older templates without the custom LOD groups continue to use the native SLIM/Automatic fallback. To regenerate a reference key with the current three-tier layout, explicitly rename or remove that key's prior generated template first. Generated reference assets are not artist-authored production art: replace their geometry with custom meshes, authored textures or a more detailed LOD chain when needed. Keep local +Y as up and the pivot at the ground contact point. Custom LOD templates must contain the three named child Models; each group must contain at least one BasePart.

## Package and asset contract

Each exported tile contains optional Instances.json with:

- Format version 2, tile name/origin/dimensions, catalog keys and world-space placement transforms.
- Collision radius, ecological age/growth/health/biomass/shade, soil nutrient, water availability, drought stress, fire-event and seedling flags, surface normal, scale, yaw, biome and category.
- Per-category output counts and collision/ecology/LOD configuration, seedling generation/survival counts, fire ignition/spread counts, spread radius/wave limit and rejection statistics.

The package root contains EnvironmentAssets.json, including each key's category, description, approximate collision radius and maturity/shade parameters. Templates are direct children of ServerStorage/RBLXTerrainAssets and must be Model or BasePart with Archivable enabled.

## Place instances in Studio

1. Export with Generate Environmental Instances enabled.
2. In Studio, use Generate procedural environment assets for parametric reference templates, or provide your own direct-child Models/BaseParts named by EnvironmentAssets.json.
3. Select the six terrain files from one tile folder: Height.raw16, Colormap.raw24, Height.json, palette.json, Biome.raw8 and Geology.json. Also select that same folder's Instances.json.
4. Click Place environment instances. The companion validates the manifest and all referenced templates before modifying Workspace.
5. Review Workspace/RBLX_Environment/<tile name>. Each tile is a separate undoable operation. With custom LOD enabled, move the camera past the configured thresholds and verify local tier switching and hysteresis. With it disabled, verify each placed custom template keeps only LOD0 while its source template remains unchanged in ServerStorage. Imported Models use atomic streaming; verify the entire model streams in and out together when Workspace.StreamingEnabled is enabled. The controller requires the pre-existing StarterPlayer/StarterPlayerScripts container. Re-import replaces only a folder previously marked as plugin-generated.

The placement stage can run separately from voxel Terrain writing. The native Heightmap/Colormap importer does not read the instance manifest.


## Runtime ecology controller

Enable **Enable Live Runtime Ecology** in Blender when exporting a tile to include the optional runtime behavior flag in `Instances.json`. During Studio placement, the companion creates or updates the managed `ServerScriptService.RBLXTerrainLiveEcology` Script and tags eligible placed trees, ground vegetation and riparian plants. The controller runs on the server and updates health, growth, age and drought stress; it can process an explicit `RBLXTerrainFireEvent` and bounded spontaneous/local fire spread; and healthy mature trees can create bounded generations of seedlings. Seedling creation uses a downward raycast, a per-tile cap and the configured maximum distance from the original source tree.

The runtime model is intentionally lightweight and heuristic. It is not a calibrated growth, combustion or climate solver, and it does not implement continuous species competition, wind-driven fire fronts, or precise soil-water physics. `Workspace.RBLXTerrainClimateDryness` and `Workspace.RBLXTerrainFirePressure` are optional numeric attributes in the range 0–1; absent attributes default to zero. A server script or game system can update them to drive drought and fire pressure over time. Disable the Blender option to retain the existing deterministic offline snapshot without installing a runtime controller. The companion only replaces its own script marked `RBLXTerrainGenerated`; an unmarked same-name script is protected and causes a placement error.

Runtime ecology runs only when the place contains imported environment instances with the opt-in flag. It is not automatically installed by ordinary mesh or voxel import. Validate server performance, script permissions, model growth scaling and seedling counts in a published test experience before production use.

## Publishing custom environment LOD assets

When **Use Environment LOD** is enabled and templates provide all three `RBLXTerrainLOD0/1/2` groups, use the Studio companion's **Publish custom environment LOD assets** action before placing the tile. The action publishes each tier as an independent plain Model asset and stores the numeric IDs as `RBLXTerrainEnvironmentLODAsset0/1/2` attributes on the source templates. Publishing is explicit and uploads assets to the selected User or Group creator; undo only restores local template attributes and does not delete already uploaded inventory assets.

For a locally installed plugin, enable **Allow Local Plugins to Create Assets** under **File → Studio Settings → Advanced**. For a Creator Store installation, grant the plugin its **Asset Creation** permission under **Plugins → Manage Plugins**. The selected User or Group creator must also have upload permission. At runtime, enable **Allow Loading Third Party Assets** under **Experience Settings → Security** only when the published Models are not owned by or shared with the experience creator. The environment LOD LocalScript loads the next render tier, aligns it to the existing placement and destroys the old render tier only after a successful load. Failed loads preserve the visible tier and collision proxy. One render LOD plus the collision proxy remains resident for each placed Model; a dedicated `RBLXTerrainCollision` group is preferred, while hidden LOD0 is the fallback. `LoadAssetAsync` requires `LoadUnownedAsset` when the sandboxed script loads assets not owned/shared with the experience creator. The `StarterPlayerScripts` container must already exist.


## Remaining limitations

The 3D environment collision filter uses oriented BasePart bounding boxes, not exact triangle/physics queries; it can still conservatively reject non-intersecting shapes and does not resolve arbitrary concave surface contact. The offline 2D footprint mode remains available. Runtime ecology is optional and uses server-side heuristic rates, not calibrated biological or climate models. Custom LOD uses separately published Model assets and depends on experience ownership/third-party loading permissions. Reference templates remain replaceable parametric geometry rather than production art.
 
## Preset asset collections

The Terrain Presets & Asset Library can apply an **Environmental Asset Collection** preset. Its asset-key allowlist is written into the `Instances.json` generation metadata and limits candidate selection to those keys. Selection is applied before biome suitability, density, scale, collision and ecology filters, so a collection does not force unsuitable assets onto a biome or slope. Leave the scene's **Environmental Asset Keys** field empty to use the complete built-in biome mapping.

A preset collection uses logical keys from `rblxterrain/environment.py`, not arbitrary Roblox asset IDs. The companion continues to resolve those keys against the replaceable Models/BaseParts in `ServerStorage/RBLXTerrainAssets`. A custom production model can replace a supported key without changing the preset JSON.

## Surface vegetation and soil fields

The surface-quality solver exposes a continuous vegetation-coverage estimate, local topsoil depth, erosion exposure and water-influence index as terrain point attributes. These values are driven by biome, moisture, slope, curvature, seasonal snow and soil retention. They are available to Blender workflows and mesh tooling as a material/ground-cover signal; they do not replace the separate environmental-instance scatter density and ecology simulation controls.

 
## Runtime spatial grouping

The Studio companion places all six environment families—trees, rocks, ground vegetation, riparian plants, natural debris and ice formations—into 256-stud spatial-sector Models beneath each tile's environment folder. Sector Models use atomic streaming and SLIM LOD; individual asset templates can still provide the existing RBLXTerrainLOD0/1/2 custom LOD chain. Sector grouping improves stream-in/out coherence and distance simplification while keeping placements individually addressable. Roblox automatically batches identical MeshParts into a single draw call when their MeshContent and matching SurfaceAppearance (or TextureContent) are identical. Clone repeated placements from the same template and reuse the same mesh/image asset IDs; separate uploads or texture variants can prevent batching. This engine-side instancing reduces draw calls, but does not remove per-instance hierarchy, replication, physics or streaming costs. Test sector boundaries and rapid stream-out/stream-in on low-end clients before changing production streaming radii.

## Expanded ecosystem model

The asset catalog now contains 39 supported keys across six placement families:

| Family | Species and forms |
|---|---|
| Trees | Deciduous, pine, tropical, willow and deadwood trees, Japanese cedar, birch and maple |
| Geological formations | Boulder, basalt, scree, sandstone, granite, limestone, mossy rock and columnar basalt |
| Ground cover | Bushes, ferns, reeds, grass, cactus, tropical/alpine/volcanic cover, moss, wildflowers, bamboo and forest-floor clusters |
| Riparian | Reeds, cattails, sedge and willow shrubs |
| Natural debris | Fallen logs, stumps, branch piles and driftwood |
| Cryosphere | Ice boulders, ice spires and ice/firn scree |

Tree species have individual maturity and canopy-radius metadata. The ecology snapshot exports age-adjusted canopy cover and uses it to drive understory shade and survival. Forest species are blended from a 3×3 neighborhood of biome samples within a 24-stud radius, keeping species changes gradual across biome borders and consistent across adjacent tile exports.

The exporter samples existing surface-quality and biome fields for each placement: moisture, water proximity, snow cover, glacier-ice suitability, vegetation coverage and surface geology ID. These values are written as environmental_context in Instances.json and copied to generated Studio Model/BasePart attributes. Moisture contributes to ecological water availability and drought stress. Rock species blend the biome pool with a geology-specific sedimentary, igneous or metamorphic distribution. Riparian plants require water-proximity influence and moisture suitability. Ice formations require snow-cover or glacier-ice suitability. Debris uses biome and vegetation coverage; logs, stumps and driftwood carry a normalized decay snapshot. The simulation is deterministic and offline, not a continuously running living ecosystem.

Instances.json remains format version 2. Its generation.counts map includes tree, rock, vegetation, debris, riverbank and ice; generation.ecosystem_groups groups forest, riparian, geological, natural-debris and cryosphere content. Existing version-1/2 placement manifests remain accepted by the Studio companion.

The Studio starter-asset generator provides replaceable parametric reference templates for all 39 keys, with ground-contact pivots and three LOD groups. These are visual reference assets, not finished production art. Replace or refine them with authored meshes, textures, materials and tuned collision before release.

### Features that remain separate

- Roads and paths remain authored by the curve/site-shaping tools. Automatic road/river intersection detection and bridge or natural-crossing construction are not generated by this ecosystem scatter pass. Production bridges should be authored Models/MeshParts placed at explicit crossings.
- Caves, chambers and overhangs remain in the geology/voxel/custom-mesh pipeline. The ecosystem adds suitable surface rock formations, but does not automatically infer and dress every cave mouth with a dedicated entrance.
- Cliffs remain terrain relief, voxel overhangs or custom-mesh features. The new rock families produce local outcrops and columnar formations, not continuous cliff walls.
