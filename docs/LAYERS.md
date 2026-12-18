# Non-destructive procedural terrain layers

RBLX Terrain Studio evaluates an editable top-to-bottom procedural stack. Each layer is stored in the Blender scene, with independent enable state, opacity, blend mode, optional World Designer region mask and generator parameters. Generating terrain evaluates the stack from its Base Landmass and writes the result into the ordinary terrain mesh.

## Default stack

A new scene creates this example stack:

| Order | Layer | Category | What it evaluates |
|---:|---|---|---|
| 1 | Base Landmass | Base | Continental land coverage, macro relief, hills and surface detail. This layer is required and cannot be disabled, deleted or reordered. |
| 2 | Continental Mountains | Elevation | A separate deterministic mountain/ridge field with independent strength, frequency and seed offset. |
| 3 | Hydraulic Erosion | Erosion | Advected hydraulic droplets, sediment capacity, deposition, inertia and evaporation. |
| 4 | River Valleys | Erosion | Priority-drainage river carving using the configured threshold and strength. |
| 5 | Great Lake Basin | Water | Applies enabled World Designer Lake regions, flattening and target basin elevation. The layer also controls the generated lake water/island objects. |
| 6 | Regional Elevation Masks | Elevation | Applies non-lake World Designer region relief, including regional profiles, elevation offsets, noise, climate and biome assignments. |
| 7 | Thermal Erosion | Erosion | Conservatively redistributes material from steep slopes using talus and strength. |
| 8 | Biome Distribution | Biome | Calculates temperature, moisture, biome IDs and surface material classifications. |

The stack is editable; this order is only the initial arrangement. Moving stages changes evaluation order. For example, moving thermal erosion before regional elevation causes the erosion pass to act on the underlying field rather than the completed regional forms.

## Layer controls

Open **N → RBLX Terrain → Procedural Layer Stack**.

- **Enable / disable:** Toggle an individual layer without deleting its configuration. A disabled layer is skipped at generation.
- **Reorder:** Select a layer and use Move Up / Move Down. The Base Landmass remains first.
- **Duplicate:** Create an independent copy with a new layer identity and its own editable parameters.
- **Remove:** Delete a selected non-base layer from the stack.
- **Parameters:** Select **Use Global Settings** to use the existing terrain settings for that layer. Turn it off to reveal that layer's supported custom controls.
- **Opacity:** Blend the layer contribution from 0 to 1. A zero-opacity layer is skipped.
- **Blend Mode:** Choose Mix, Maximum, Minimum or Subtract. Mix interpolates the candidate signed elevation change; Maximum applies only positive changes, Minimum applies only negative changes, and Subtract removes the magnitude of the change.
- **Region Mask:** Choose No Mask, Include Regions or Exclude Regions. Enter one or more exact World Designer curve object names, separated by commas. The selected polygon boundaries are rasterized into a smooth world-space mask using each region's transition distance.

The Base Landmass is a required starting field. It cannot be duplicated, deleted, disabled, masked or moved below another layer. All other layers can be enabled, duplicated, reordered and removed.

## Layer-specific parameters

The global settings remain the default, preserving existing projects and familiar controls. Turn off **Use Global Settings** on a layer to edit its local parameters.

| Layer | Custom controls |
|---|---|
| Base Landmass | Land Coverage, Continent Scale, Continent Shape, Macro Relief, Hill Relief and Surface Detail. |
| Continental Mountains | Strength, Frequency and Seed Offset. |
| Hydraulic Erosion | Iterations, Rain, Sediment Capacity, Deposition, Droplet Inertia, Water Evaporation, Minimum Slope and Seed Offset. |
| River Valleys | Carving Strength and Drainage Threshold. |
| Great Lake Basin | Region boundaries and lake settings remain authored in World Designer; the layer controls whether those basin regions participate. |
| Regional Elevation Masks | Individual profiles, elevation offsets, noise, priorities and region geometry remain authored on World Designer boundary curves. |
| Thermal Erosion | Iterations, Talus Threshold and Thermal Strength. |
| Biome Distribution | Temperature Bias and Moisture Bias. |

## Version history

Use **Layer Version History** at the bottom of the sidebar:

1. Enter a unique version name.
2. Click **Save** to store the current layer definitions and the scene's terrain-generation parameters.
3. Change the stack, reorder layers or tune parameters.
4. Enter the saved name and click **Restore Saved Version**.
5. Click **Generate Terrain** to rebuild the mesh from the restored stack.

Versions are JSON snapshots stored as Blender Text datablocks inside the Blender project. They are saved with the project file and do not depend on a separate external file. Version names are unique within a project; save another name to create another snapshot. Restoring a snapshot restores layer settings and the saved generation settings, but does not automatically regenerate the terrain.

## Sculpt and paint separation

The procedural stack does not absorb manual sculpting. Generation first evaluates the procedural layers, then reapplies the stored mesh-edit offset. The offset remains measured relative to the generated layer result, so changing, disabling or reordering procedural layers does not turn the user's sculpt edits into a procedural layer.

Manual material paint and manual biome overrides also remain separate edit data and are preserved by compatible regeneration. The layer stack does not replace or erase those authoring layers.

Guide-based large landforms, connected road/river shaping, building pads and the deformation brush continue to write their own reversible or persistent sculpt offsets. They remain separate from the procedural generation stack; their contributions are preserved by the existing sculpt-delta workflow.

## World Designer and lake interactions

The Lake Basin layer controls whether lake-type World Designer regions contribute basin shaping and whether the corresponding generated Blender lake water and island objects exist. Its Include/Exclude region mask also gates those lake water and island previews, so a masked-out basin does not leave a visible water object behind. Regional Elevation Masks applies the non-lake World Designer region stack. The region names used in layer masks are the Blender curve object names, not their display labels.

Changing a World Designer region while the procedural stack exists triggers ordered stack regeneration, ensuring that layers evaluated after regional shaping are also reapplied. The operation still preserves the separate manual sculpt offsets and paint data.

## Validation

Run the core layer tests:

~~~bash
python -m unittest discover -s tests -p 'test_layers.py' -v
~~~

Run the complete unit suite and Blender authoring smoke test:

~~~bash
python -m unittest discover -s tests -v
blender --background --factory-startup --python tests/blender_smoke.py
~~~

The Blender smoke test exercises enable/disable, duplicate, reorder, remove, save/restore, sculpt preservation and lake water visibility. Studio companion compilation/package checks are unchanged; actual rendering and terrain import still require the existing manual Studio acceptance tests.

## Geological surface refinement and reference elevation

The **Thermal Erosion** layer can apply the global talus/scree stage after its existing thermal relaxation pass. **Enable Talus & Scree** controls the stage; **Scree Passes**, **Talus Angle** and **Scree Transport Strength** control the number and amount of downslope redistribution. The angle is evaluated using actual world-space sample spacing and vertical range, not normalized image-space slope. The stage operates on a temporary candidate field before the generation transaction commits. Its outer sample ring is intentionally fixed to preserve matching tile edges; redistribution occurs in the interior.

Reference terrain is introduced at the **Base Landmass** stage. Use **Reference Elevation → Import Reference DEM** to read an SRTM `.hgt` or ESRI ASCII Grid `.asc` file. Place its center in world X/Z coordinates, set horizontal/vertical source-unit conversion, then choose the reference blend, relief scale and elevation offset. The DEM's source bounds are retained, so the same reference can be sampled consistently when regenerating adjacent world tiles that share the same world-coordinate envelope. The imported image is packed into the .blend project.

The reference is blended before the remaining procedural layers. Mountain, regional, hydraulic, river and thermal layers can therefore reshape the imported geography. A blend strength of zero disables the reference without deleting its image or placement metadata. Source checksum, world placement and blend parameters participate in the field signature.

Compatible regeneration continues to preserve the separate manual sculpt delta, vertex material paint and biome overrides. Reference elevation is a procedural base input, not a destructive sculpt operation.



## Generated cryosphere and debris features

Seasonal snowpack and glacier simulation runs after the biome climate fields are available and before the generation transaction commits. It is a generation-stage physical process, not an independently reordered layer: monthly temperature/precipitation partitions snowfall, positive-degree-day melt removes snow and ice, persistent firn compacts into glacier ice, and conservative shallow-ice flux redistributes ice. Resulting snow and ice thickness are added to the generated mesh, with depth, water-equivalent and glacier-thickness point attributes retained. The simulation settings are part of the generation configuration signature.

Scree fans are separate generated mesh objects created by **Generate Editable Scree Fans**. They are deliberately kept outside the destructive terrain-layer pipeline so each fan can be sculpted, moved, duplicated, material-assigned or deleted independently. Re-running the operator replaces the generated fan collection; move or duplicate authored variants out of that collection first.
