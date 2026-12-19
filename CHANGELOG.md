# Changelog

All notable user-facing changes to RBLX Terrain Studio are recorded here.

## 1.3.0 — Live regeneration and measurement units

### Terrain authoring
- Add opt-in, debounced Auto Regenerate Terrain for terrain-setting changes, procedural layer edits and World Designer region property/boundary changes.
- Retain the standard generation workflow's memory preflight, vertex safety limit and Escape cancellation when rebuilding automatically.
- Add a configurable quiet period so repeated edits settle into one terrain rebuild.

### Measurement units
- Add selectable display/input styles for Roblox studs, metric units and imperial units.
- Keep underlying terrain coordinates, authoring values and Roblox export dimensions in studs; display-unit changes do not rewrite geometry.

### Validation
- Add regression coverage for unit conversion, add-on registration, style switching, generation signatures and auto-regeneration callback wiring.
- Verify Blender 4.5.17, 5.2.5 and 5.3.0, and compile/build the Roblox Studio companion.

### Fixes
- Defer saved measurement-style synchronization until Blender scene data is available, preventing restricted-data access during startup and file loading.

## 1.2.0 — General defaults and workflow refinement

### Project setup
- Replace the inherited 36,864-stud default footprint, 257-sample grid, fixed seed 42 and 4 GiB memory budget with a 2,048-stud footprint, 129-sample grid, randomized seed and 512 MiB starter budget.
- Add a one-click random seed control beside the Seed field in Quick Access.
- Rename the default Great Lake Basin layer to the generic Lake Basins layer so new projects do not inherit project-specific geography.

### Quick Access
- Refine the Quick Access hierarchy and spacing while keeping frequent generation actions and world setup controls visible.

## 1.1.0 — Sidebar and performance update

### Sidebar and workflow
- Integrated Interactive Analysis & Visualization into the Export workspace and standardized its nested control groups.
- Added pinned Quick Access controls for Generate / Regenerate Terrain, generation-memory estimation and frequently used world setup values.
- Kept the common generation controls in one persistent location while retaining global search across all five workspaces.

### Search and large-scene performance
- Cache normalized sidebar search metadata per Blender RNA schema and parse query terms once per panel draw.
- Use the dedicated World Designer collection for region listing, generation signatures, export policies and region-bound stamping instead of repeatedly scanning every scene object.
- Manage generated lake surfaces and islands in a dedicated water collection, migrating existing tagged objects once before using collection-scoped synchronization and cleanup.
- Replace per-sample pickle allocation in the pure-Python heightfield digest with a contiguous float64 buffer and use the same canonical byte order as the NumPy path.
- Report heightfield digest timing separately in the performance benchmark.

### Regression coverage
- Verify search-index reuse and multi-term matching.
- Verify dedicated region and managed water collection membership.
- Verify NumPy and pure-Python digest parity and that changed samples produce a changed digest.

## 1.0.0 — Major release

### Sidebar and workflow redesign
- Reorganized the Blender sidebar into five focused workspaces: Create, Shape, Surface, Export and Library.
- Kept search global across workspaces; matching controls are shown directly instead of being hidden in collapsed setting groups.
- Split long settings panels into nested groups for world footprint, elevation, performance, erosion, materials, ecology, site shaping, mesh output and texture/PBR maps.
- Promoted Generate Terrain and memory estimation into the terrain-creation workflow; moved secondary tools and guidance into collapsible panels.
- Redesigned the preset library around a clear Apply action, a dedicated save section and a separate library-management section for JSON import/export, Asset Browser refresh and user-preset deletion.

### Fixes
- Fixed the preset-panel draw error caused by assigning enabled to a Blender operator-properties proxy instead of the UI layout row.
- Disabled preset deletion for built-in presets while leaving deletion available for user-owned presets.

### Compatibility and data
- Preset JSON schemas and the underlying terrain-generation/export formats are unchanged by the sidebar redesign.
- Retains the supported Blender 4.5 LTS, 5.2 and 5.3 release-test matrix and Roblox Studio companion build.
