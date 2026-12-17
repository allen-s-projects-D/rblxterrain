# Advanced landform sculpting

RBLX Terrain Studio uses editable Blender curve guides to author large geographical features. A guide defines the feature path or closed footprint; its per-object properties define the relief. The terrain contribution is stored as a dedicated point attribute on each source tile, so updating the guide replaces its previous contribution rather than applying another copy.

## Create and edit a guide

1. Generate terrain and select the original, unchunked terrain mesh or meshes that cover the proposed feature.
2. Open **N → RBLX Terrain → Advanced Landform Sculpting** and choose **Add Landform Guide**.
3. Choose the generator type. The new guide is created at the 3D cursor in the **RBLX Landform Guides** collection.
4. Edit its curve in Blender Edit Mode to reposition the path, change its shape or resize its footprint. Open the same sidebar section to adjust the guide's dimensions and generator-specific settings.
5. Select the guide and every affected original terrain tile. The guide must be the active object. Run **Update Terrain from Guide**.
6. To revise the result, edit the same guide or its properties and run **Update Terrain from Guide** again. To undo only this generator's terrain contribution, select the guide and all previously affected tiles and choose **Remove Landform**.

The update stores a separate RBLX_LF_<guide-id> point attribute on each selected terrain tile. Each run calculates a new feature delta and applies only the difference from the previous delta. Removing a guide subtracts its stored layer, leaving unrelated sculpting and other landform-guide layers intact.

For a feature crossing tile boundaries, select all adjoining unchunked terrain meshes that form a complete connected rectangular mosaic. When updating or removing an already-applied guide, include every tile listed in that guide's applied-tile record. You can include additional adjacent tiles when extending the feature. The existing mosaic checks still enforce matching sample spacing, terrain-field metadata and the 1.5-million-sample shaping budget. Do not use Roblox mesh chunks as source terrain.

## Generators

| Generator | Guide shape | Result and primary controls |
|---|---|---|
| Ridge | Open spline | Continuous crest with broad shoulders and seeded branching spurs. Set Feature Width, Feature Height, Shoulder Width, Branching Spurs and Spur Length. |
| Mountain Massif | Closed polygon | One connected mountain group with seeded irregular peaks and merging shoulders. The spaces between peak centers form lower saddles. Set Peak Count, Feature Height, Feature Width and Edge Transition. |
| Valley | Open spline | Broad U-shaped valley floor with raised banks/shoulders. Set Feature Width, Cut / Depression Depth, Valley Bank Lift and Shoulder Width. |
| Plateau | Closed polygon | Grades terrain toward an absolute plateau elevation, feathering the footprint edge. Set Target Elevation in absolute world studs and Edge Transition; reshape the closed curve to change its footprint. |
| Cliff / Escarpment | Open spline | Produces a noisy, steep one-sided drop rather than a symmetric trench. Set Lower Side, Feature Width, Cut / Depression Depth, Cliff Face Width and Shoulder Width. |
| Glacier | Open spline | Builds an elevated ice-field accumulation zone at the head, overdeepens a broad glacial trough/cirque and raises moraine ridges. Set Feature Width, Cut / Depression Depth, Shoulder Width, Ice-field Height and Moraine Height. |
| Volcano | Closed polygon | Builds a radial cone, crater depression and rim, with deterministic lobed lava-flow fields flanking carved radial channels. Set Cone Height, Crater Radius, Crater Depth, Lava Channels and Lava Field Relief. Shape the closed guide to set the volcano footprint. |
| Barrier / Wall | Open spline | Raises a continuous ridge or wall along a path. Optional periodic passes create broken sections. Set Feature Height, Feature Width, Shoulder Width, Pass Spacing and Pass Width. |

All dimensional values are in world studs. Guide control points define geometry in Blender world X/Y; vertical relief is applied to terrain elevation. The generator uses the terrain's current sample spacing and does not rebuild the procedural noise or erosion baseline.

## Practical authoring guidance

- Start with a low-resolution preview and broad guides. Increase terrain mesh resolution only when the feature needs finer crest, cliff or moraine detail.
- Use a long spline for ridge chains, glacial valleys and barriers. Add/edit control points to steer around lakes, settlements or other protected terrain.
- Add branching spurs by increasing the ridge's spur count and length. The branches are generated deterministically from the terrain seed and guide settings.
- Use a closed polygon for massifs, plateaus and volcanoes. Its footprint is editable directly in Blender; increase the point count for irregular coastlines or mountain groups.
- Build a major mountain region from several guides rather than a single enormous massif. This makes individual ranges, shoulders and valleys easier to reposition.
- Use Valley guides alongside the Advanced Hydrology river network when a broad geographical valley should contain a narrower drainage channel.
- Apply a Glacier guide to terrain where an alpine basin should be overdeepened and bounded by moraines. The current output is terrain relief; it does not create a rendered ice material or a separate animated glacier object.
- Use multiple Barrier guides for long borders with different passes and gap patterns.

## Current geometry and export boundary

These are heightfield sculpting generators. They change the regular terrain mesh elevation field and therefore flow through the existing sculpt-delta capture and Roblox terrain/mesh export paths. They do not create arbitrary underground geometry, true vertical overhangs, or independently exported cliff/ice/lava assets. A cliff is represented as a steep surface transition; use the existing native voxel cave/overhang workflow when you need geometry that cannot be represented by one height per X/Z sample.

Volcanic lava fields are represented as raised, lobed terrain flows with adjacent radial grooves; they do not create a lava material, emissive surface or fluid simulation. The massif, volcano, ridge and barrier shapes are deterministic procedural approximations intended for authoring. They are not calibrated geological simulations. For finished geography, combine guide generators with World Designer regions, connected erosion, watershed/river tools, and manual Blender sculpting.

## Validation

The unit tests cover each generator, deterministic output, invalid guide data and delta application. The Blender smoke test checks guide creation, editing, repeated-update stability, cross-tile continuity and removal while preserving other terrain edits.

Run:

~~~bash
python -m unittest discover -s tests -p 'test_landforms.py' -v
blender --background --factory-startup --python tests/blender_smoke.py
~~~
