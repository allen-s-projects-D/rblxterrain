# World Designer

World Designer adds editable world-space regional layers to the procedural terrain workflow. It is designed for large maps composed of distinct geographic areas rather than one global terrain profile.

## Capabilities

- Editable closed Poly and Bezier boundary curves.
- Freehand region drawing in the 3D Viewport.
- Per-region terrain profile, climate, biome, feature type and noise configuration.
- Regional elevation offsets, ridge profile, localized hydraulic erosion and snow-coverage bias, with feathered transitions.
- Priority ordering for overlapping regions.
- Region feature modes for mountain ranges, lakes, swamps, forests, plateaus and coastlines.
- Region update and deletion through the ordered procedural layer stack, preserving separate manual sculpt offsets and paint.
- Region-specific biome and climate fields passed to the existing biome and environmental-scatter pipeline.
- Separate lake water-surface meshes for Blender inspection.

## First use

1. Set up the overall world dimensions, origin, world envelope, sea level, vertical range and seed in **World Dimensions**.
2. Generate the base terrain once using **Output & Roblox Export → Generate Terrain**.
3. Open **World Designer** in the RBLX Terrain sidebar.
4. Place the 3D cursor at the approximate center of a region.
5. Choose **Add Polygon Region**, **Add Bezier Region**, or **Draw Freehand Region**.
6. Edit the boundary curve in Blender Curve Edit Mode. Poly points can be moved individually. Bezier control points and handles can be adjusted to create smooth coastlines and irregular natural borders.
7. Select the region boundary in the Outliner or the World Designer region list. Configure its feature, profile, climate, biome, priority, elevation, transition and noise settings.
8. Click **Update Selected Region** to apply the regional settings to the existing terrain.

The default Polygon and Bezier buttons create an editable rectangular starting boundary centered on the 3D cursor. The freehand tool draws a closed Poly boundary on the horizontal plane at the cursor's Z coordinate. Use a top-down orthographic view for map-style drawing.

## Region settings

| Setting | Effect |
|---|---|
| Enabled | Include or exclude the region from generation and overlays. |
| Regional Feature | General Region, Mountain Range, Lake, Swamp, Forest, Plateau or Coastline. |
| Terrain Profile | Selects the regional relief character, such as Alpine Mountains, Highlands, River Basin, Wetlands or Coastal Lowlands. |
| Climate | Sets the regional temperature and moisture baseline. |
| Biome | Automatic classification or an explicit biome override. |
| Priority | Higher-priority regions replace lower-priority regional layers in overlapping areas. |
| Elevation Offset | Raises or lowers the regional elevation baseline in studs. |
| Transition Distance | World-space feather distance on each side of the region boundary. |
| Noise Amplitude / Frequency | Controls regional height variation. |
| Macro / Hill / Mountain Relief | Scales broad variation, rolling terrain and ridgeline contribution independently. |
| Ridge Frequency / Direction / Sharpness | Controls ridge spacing, orientation and crest profile. |
| Valley Definition | Controls the separation between ridge systems. |
| Regional Erosion Intensity | Runs a deterministic, bounded hydraulic erosion pass inside the region and blends it through the transition (0 disables it). |
| Snow Coverage Bias | Adds or suppresses automatic snow cover inside the region and its transition (-1 to +1). |
| Noise Seed Offset | Adds stable per-region variation while preserving shared samples across adjoining tiles. |
| Lake Water Level Offset / Lake Depth | Sets the lake surface relative to the configured world sea level and the target basin depth. |
| Plateau Elevation / Flatten Strength | Sets the plateau top relative to sea level and controls how strongly the terrain is graded toward it. |

### Feature modes

**Mountain Range** strengthens directional ridge systems. Choose the range direction, ridge frequency, sharpness, valley definition and mountain relief to create coherent ridgelines.

**Lake** creates a basin by blending the region toward the selected lake-bed elevation. The region also creates a separate water-surface mesh in Blender at the configured lake level. Lake boundaries should be simple, non-self-intersecting closed polygons or Bezier curves so the water surface can be triangulated.

**Swamp** selects wetland relief and the Wetland biome by default. You can override the climate and biome. Existing environment generation then uses the resulting biome and slope suitability when scattering wetland-compatible assets.

**Forest** selects Temperate Forest by default, or Tropical Forest when the regional climate is Tropical. Existing environmental generation uses the resulting biome classification for tree, vegetation and ground-cover suitability.

**Plateau** grades the region toward a configurable elevated surface. It is useful for elevated grasslands and other broad uplands.

**Coastline** selects the Coastal Lowlands profile and Coastal biome by default. Combine it with a lower transition distance for sharper shelves or a larger one for gradual coastal transitions.

Feature modes provide terrain shaping and regional classification. They do not automatically create production art assets such as trees, reeds, waterfalls, cliffs or buildings.

## Overlaps and transitions

Regions are processed from lowest to highest priority. A higher-priority region overlays the lower-priority region's elevation contribution in its active core. The boundary blends smoothly between the surrounding terrain and the region's target terrain using the transition distance.

Region biome overrides follow the same priority order in the active region core. Manually painted biome overrides retain precedence over regional biome values.

The region mask and procedural noise use absolute world coordinates. With the same seed, world envelope, region boundaries and settings, adjoining authoring tiles evaluate matching regional values on shared world coordinates.

## Editing one region

Select a region and choose the update mode after changing its boundary or properties.

**Update Selected Region** uses the normal ordered procedural-layer workflow. When the terrain has a procedural layer stack, it reevaluates the stack and downstream erosion/biome stages, then reapplies saved sculpt offsets and manual paint.

**Update Region Locally (Fast)** skips the global procedural stack. It uses the stored world-base heightfield, reapplies enabled regional overlays in priority order and updates only the selected region's previous/current bounds plus transition. Use it for rapid local iteration when unrelated global layers do not need to be recalculated. It is not a substitute for a full-stack rebuild after changing a global layer.

Both operations:
- Reuses the terrain's stored RBLX_WorldBaseElevation.
- Reapplies all enabled regions in priority order so overlapping regions remain correct.
- Rewrites terrain vertex elevations only inside the union of that region's previous and current bounds, including the transition feather.
- Preserves the difference between the current surface and its previous regional base as a sculpt offset.
- Refreshes slope, biome, climate and generated material fields so the edited region and its overlap transitions remain consistent.
- Preserves manually painted material colors where they differ from the previous automatic material colors.

The fast local operation does not regenerate the original procedural heightfield or global erosion. Regional overlays, regional erosion, climate, snow and biome/material fields are recomputed from stored authoring data. Mesh elevation vertices outside the changed region window remain untouched; regional attribute and paint calculations can still read the full regular-grid field to preserve overlap and transition consistency.

Use **Delete Selected Region** to remove a region. The previous region bounds are restored from the stored world base and all remaining regions are reapplied. Existing sculpt offsets are preserved.

Region updates require an unchunked regular-grid terrain generated with World Designer support. The standard region update and deletion rerun the ordered layer evaluator when a procedural stack is present so downstream erosion and biome stages remain consistent. The fast local update explicitly bypasses that stack. Manual sculpt deltas, material paint and manual biome overrides are captured and reapplied separately. If the terrain has already been split into Roblox mesh chunks, regenerate the unchunked source mesh before updating regions.

## Regeneration and export

A normal **Generate Terrain** operation applies every enabled region after the global procedural terrain and configured erosion passes. It also stores:
- RBLX_WorldBaseElevation: original procedural/erosion source elevation.
- RBLX_BaseElevation: current regional base elevation before sculpt edits.
- RBLX_BiomeOverride and RBLX_BiomeOverrideStrength: combined regional and manual biome overrides.
- RBLX_ManualBiomeOverride and its strength attribute: artist-painted biome overrides kept independently from region layers.
- RBLX_AutomaticMaterialPaint: generated material colors used to distinguish later manual vertex painting.

The existing Roblox heightmap and mesh export paths capture the regional elevation changes from RBLX_WorldBaseElevation, including after mesh chunking.

### Water and Roblox export boundary

Lake basin elevation and biome data continue through the terrain export. Lake water volumes, islands, river volumes, waterfalls and 2D runoff sheets are separate meshes. Use **Export Hydrology Water Package** to write them as a standard MeshPackage.json with bounded .meshbin payloads for the RBLX Terrain Studio Mesh Chunk importer. The native voxel Terrain package and its global ocean path remain unchanged.

World Designer provides regional lake and coastal authoring. Use the connected workflows in [HYDROLOGY.md](HYDROLOGY.md) to analyze drainage basins, generate tributaries/main rivers, carve valleys, create waterfalls, connect lake outlets and shape beaches/tidal flats/cliffs/offshore islands.

## Validation

Run the regional engine tests:

~~~bash
python -m unittest discover -s tests -p 'test_regions.py' -v
~~~

Run the complete Python suite:

~~~bash
python -m unittest discover -s tests -v
~~~

The Blender compatibility workflow runs tests/blender_smoke.py to verify Blender registration, polygon/Bezier authoring, regional generation, ordered-stack update/deletion, water-surface creation and existing terrain/edit/export workflows.
