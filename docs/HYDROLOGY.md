# Advanced Hydrology & Water Systems

This guide describes the connected watershed, stream-network, lake-outlet, waterfall, runoff-surface, coastal-shaping and Roblox water-mesh workflows.

## Scope and model

The system connects the existing Priority-Flood/MFD drainage and 2D rainfall-runoff solvers to explicit D8 receiver routes and generated Blender geometry.

- **D8 routing** assigns one deterministic downstream receiver per sample. Paths terminate at the edge of the selected world mosaic.
- **MFD accumulation** distributes contributing area over all lower neighboring samples. It is useful for broad drainage visualization and sediment/runoff analysis.
- **Strahler stream order** classifies connected stream hierarchy. Tributary confluences raise order when two or more upstream branches share the highest order.
- **Watershed IDs** group cells by the boundary outlet they drain through.
- **River carving** uses the extracted channel centerlines to lower a channel bed and grade a wider, shallower valley. Width/depth scale with stream order.

The routing calculations use a filled scratch surface. Watershed analysis does not fill or otherwise change the source terrain. River-network generation and coastal shaping are explicit terrain-editing operations and write their changes back to the selected mesh mosaic.

This is deterministic authoring hydrology, not a calibrated geographic watershed forecast or a full Navier–Stokes fluid solver. Results depend on the selected terrain extent, sample spacing, terrain elevations and the configured thresholds.

## Select the correct terrain

Before running a watershed, river, lake-outlet or coastal operation, select all adjoining generated terrain tiles that make up the complete area of interest. They must be regular-grid source meshes, not Roblox mesh chunks. Selected tiles must share seed, world envelope, elevation scale and sea level, and must form one gap-free rectangular sample mosaic.

Running on a small subset of a larger catchment treats that selected subset's outer boundary as the drainage outlet. For a lake outlet, include the entire downstream route and enough terrain beyond the intended outlet.

## Analyze watersheds

Run **Analyze Watersheds** from **Roads, Rivers & Site Shaping**. The tool writes four point attributes to the selected source terrain meshes:

| Attribute | Meaning |
|---|---|
| `RBLX_FlowAccumulation` | D8 contributing sample count, including the current sample. |
| `RBLX_MFDFlowAccumulation` | Multiple-flow-direction contributing area. |
| `RBLX_StreamOrder` | Strahler stream order. |
| `RBLX_WatershedId` | ID of the boundary outlet that receives the sample. |

The **RBLX Hydrology Analysis** collection contains line segments marking differences between adjacent watershed IDs. These divides are a visual diagnostic overlay and can be deleted/recreated by running Analyze Watersheds again.

## Automatic river network

The channel threshold chooses samples with at least the configured D8 contributing area. The minimum-order control filters out stream orders below the configured level.

| Setting | Effect |
|---|---|
| Channel Accumulation Threshold | Minimum contributing area, in terrain samples, for a channel. Lower values include more headwaters and smaller streams. |
| Minimum Stream Order | Minimum Strahler order included in the network. |
| Main Channel Width / Depth | Base channel dimensions. |
| River Valley Width / Depth | Width and depth of the broader valley shoulder. |
| Base River Water Depth | Water depth above each carved channel bed before flow scaling. |
| Flow Depth Scale | Additional water depth based on relative contributing area. |
| Waterfall Drop Threshold | Minimum modeled water-surface elevation change for a waterfall curtain. |
| Generate Water Geometry | Creates separate river and waterfall meshes in addition to guide curves and terrain carving. |

Run **Generate Automatic River Network** to:
1. Analyze the selected heightfield.
2. Extract connected channel reaches split at headwaters, confluences and downstream outlets.
3. Assign each reach its basin ID, stream order and contributing-area metadata.
4. Carve channel beds and broader valleys.
5. Write the modified terrain elevations back to the selected tiles.
6. Create editable river guide curves.
7. When enabled, generate closed river-water volumes and waterfall curtains.

Higher-order reaches are wider and deeper than small headwater streams. A higher channel threshold or minimum stream order yields a sparser network; a lower threshold yields a denser network. Use the minimum order to keep only the larger tributaries/main rivers after the accumulation threshold has been chosen.

## Lake outlets and lake-to-river generation

World Designer Lake regions have the following additional controls:

| Lake setting | Effect |
|---|---|
| Generate Downstream Outlet | Enables the lake-to-river operation. |
| Outlet Placement: Lowest Shoreline | Selects the lowest viable outside shoreline sample below the lake's configured water level. |
| Outlet Placement: Near 3D Cursor | Selects the viable shoreline sample nearest the 3D cursor. |
| Shoreline Inset | Moves the water-surface edge into the lake boundary, leaving a visible shore band. |
| Lake Islands | Creates 0–16 deterministic island meshes within the lake boundary. |
| Lake Island Radius / Height | Sets the size and relief of generated islands. |

To connect a lake:
1. Create and configure a Lake region. Set its level and depth so that it has a shoreline outlet below the water surface.
2. Set the 3D cursor near the preferred outlet when using **Near 3D Cursor**.
3. Select the lake boundary curve.
4. Select the connected terrain mosaic containing the lake and downstream drainage area.
5. Run **Generate Lake Outlet & River Network**.

The tool searches a small sample-width band outside the lake polygon for a below-water terrain sample. It traces that cell's D8 route to the mosaic boundary, then extracts the full connected network within that basin. The lake edge is joined to the upstream end of the river-water volume.

The operation fails with a useful message when no suitable below-water shoreline sample touches the selected mosaic. Lower the local outlet terrain, raise the lake water level, or include the shoreline and downstream route in the selected tiles. A natural outlet is not forced through terrain that is higher than the lake water level.

Lake surfaces are closed water volumes with an inset shoreline and basin floor. Island meshes are separate land objects. Refresh lake shorelines/islands after editing their boundary or settings.

## 2D rainfall runoff and overland water

**Run 2D Surface Hydrology** simulates rainfall, infiltration, four-neighbor runoff and sediment exchange over the selected tile mosaic. The solver returns water depth and free-surface elevation fields when **Generate Water Geometry** is enabled.

The operation creates a separate connected overland-water mesh where adjacent samples exceed **Minimum Runoff Water Depth**. This represents the simulation's water snapshot. It is not a live fluid simulation and it does not replace the native water volume written by the existing terrain voxel importer.

## Coastal systems

**Shape Coastal Systems** operates on the selected connected terrain mosaic. The coastal controls are:

| Setting | Effect |
|---|---|
| Beach Width / Rise | Width of the graded land-side beach and its rise above sea level. |
| Tidal Flat Width / Depth | Shapes a shallow submerged shelf near the shoreline. |
| Coastal Cliff Band / Lip | Adds a narrow elevated band inland of the beach. |
| Offshore Island Spacing | Spacing of the deterministic world-anchored candidate lattice. |
| Offshore Island Radius / Relief | Size and peak relief of shallow offshore islets. |
| Generate Offshore Islands | Enables/disables offshore island shaping. |
| Treat Selected World Edge as Coast | Treats the selected mosaic's outer boundary as a shoreline. Leave this off for inland catchment analysis tiles. |

Offshore islands are shaped into the terrain bathymetry. Their lattice is anchored to absolute world coordinates and the terrain seed so adjacent tiles can generate matching portions of an island.

## Water geometry and Roblox export

River, waterfall, lake and runoff geometry remains separate from terrain geometry. Run **Export Hydrology Water Package** to build a standard **RBLX Terrain Studio Mesh Chunk Package**:

- `MeshPackage.json` contains chunk origins, world bounds, stream/basin metadata and water appearance metadata.
- `Water_*.meshbin` contains bounded mesh payloads.
- `README.txt` contains the Studio import steps.

The exporter triangulates surfaces, spatially partitions long water geometry, splits large triangles and limits chunks to Roblox Studio's supported per-chunk size. Water chunks use non-collidable transparent material settings. Lake-island meshes are exported as solid land chunks with collision enabled.

In Roblox Studio:
1. Open the RBLX Terrain Studio companion.
2. Select `MeshPackage.json` and every water mesh file it references.
3. Use **Place mesh chunks**.

The companion applies the chunk's water material/transparency settings and creates Attributes for water kind, basin ID, stream order, reach ID, source lake and waterfall drop. The water package uses single-tier MeshParts; LOD and collision proxies are disabled. Water is an authoring snapshot, not a physics-based fluid system. Lake, river and waterfall MeshParts are placed separately from the native voxel terrain package.

## Validation

Run the targeted tests:

~~~bash
python -m unittest discover -s tests -p 'test_hydrology_systems.py' -v
~~~

Run all Python tests:

~~~bash
python -m unittest discover -s tests -v
~~~

The Blender compatibility matrix runs the Blender smoke test, including watershed attributes, automatic river generation, lake-volume/island creation, coastal shaping and the water-package export. The Roblox Studio companion workflow compiles the modified Luau importer and builds the plugin model.

## Interactive drainage visualization

After **Analyze Watersheds**, select **Flow Accumulation** or **Watershed Basins** in the Interactive Analysis & Visualization panel. The flow overlay uses log-scaled MFD contributing area (falling back to D8 if the MFD attribute is absent). The watershed overlay colors the basin ID assigned to each sample and draws a line wherever adjacent samples drain to different boundary outlets. These views visualize the existing deterministic Priority-Flood/D8/MFD analysis; they do not add a separate hydrology simulation or alter the analyzed terrain.
