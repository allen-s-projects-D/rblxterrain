## Unreleased

- Cache normalized sidebar search metadata per Blender RNA schema and parse query terms once per draw to reduce repeated work while typing.
- Use the dedicated World Designer collection for search, generation and export region traversal instead of scanning every scene object.
- Replace per-sample pickle allocation in the pure-Python field digest fallback with a contiguous float64 buffer; benchmark digest time separately.
- Unified Interactive Analysis & Visualization with the Export workspace instead of registering it as a separate sidebar panel; standardized its nested control groups.
- Added pinned Quick Access controls for Generate / Regenerate Terrain, generation-memory estimation, and frequently used world setup values.

# Changelog

All notable user-facing changes to RBLX Terrain Studio are recorded here.

## 1.0.0 — Major release

### Sidebar and workflow redesign
- Reorganized the Blender sidebar into five focused workspaces: Create, Shape, Surface, Export and Library.
- Kept search global across workspaces; matching controls are shown directly instead of being hidden in collapsed setting groups.
- Split long settings panels into nested groups for world footprint, elevation, performance, erosion, materials, ecology, site shaping, mesh output and texture/PBR maps.
- Promoted Generate Terrain and memory estimation into the terrain-creation workflow; moved secondary tools and guidance into collapsible panels.
- Redesigned the preset library around a clear Apply action, a dedicated save section and a separate library-management section for JSON import/export, Asset Browser refresh and user-preset deletion.

### Fixes
- Fixed the preset-panel draw error caused by assigning `enabled` to a Blender operator-properties proxy instead of the UI layout row.
- Disabled preset deletion for built-in presets while leaving deletion available for user-owned presets.

### Compatibility and data
- Preset JSON schemas and the underlying terrain-generation/export formats are unchanged by the sidebar redesign.
- Retains the supported Blender 4.5 LTS, 5.2 and 5.3 release-test matrix and Roblox Studio companion build.

