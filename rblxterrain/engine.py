# SPDX-License-Identifier: MIT
"""Multi-scale terrain synthesis and erosion. Operates on row-major float grids."""
import math
import secrets
from dataclasses import dataclass, field
from .noise import fbm, ridged, domain_warp

@dataclass
class TerrainConfig:
    width: float = 2048.0
    depth: float = 2048.0
    world_span: float = 2048.0
    origin_x: float = 0.0
    origin_y: float = 0.0
    sample_spacing: float = 0.0
    height: float = 512.0
    resolution: int = 129
    seed: int = field(default_factory=lambda: secrets.randbelow(2_147_483_648))
    landmass: float = 0.48
    continent_scale: float = 1.25
    continent_power: float = 1.7
    warp_strength: float = 0.18
    warp_scale: float = 1.8
    macro_amplitude: float = 0.42
    hills_amplitude: float = 0.11
    detail_amplitude: float = 0.018
    mountain_amplitude: float = 0.68
    mountain_scale: float = 2.8
    mountain_ridge_width: float = 0.58
    range_angle: float = 28.0
    range_frequency: float = 2.4
    valley_strength: float = 0.32
    plateau_strength: float = 0.0
    terrace_steps: int = 0
    coastal_shelf: float = 0.12
    ocean_depth: float = 0.15
    erosion_iterations: int = 0
    erosion_rain: float = 0.035
    erosion_capacity: float = 3.0
    erosion_deposition: float = 0.3
    river_strength: float = 0.0
    river_threshold: float = 0.002
    thermal_iterations: int = 0
    thermal_talus: float = 0.035
    thermal_strength: float = 0.18
    scree_iterations: int = 2
    scree_talus_angle_degrees: float = 34.0
    scree_strength: float = 0.12
    reference_signature: str = ""
    reference_origin_x_studs: float = 0.0
    reference_origin_z_studs: float = 0.0
    reference_width_studs: float = 0.0
    reference_depth_studs: float = 0.0
    reference_min_elevation_studs: float = 0.0
    reference_max_elevation_studs: float = 0.0
    reference_blend_strength: float = 0.0
    reference_height_scale: float = 1.0
    reference_elevation_offset_studs: float = 0.0
    cryosphere_enabled: bool = False
    cryosphere_years: int = 12
    cryosphere_annual_precipitation_m: float = 1.4
    cryosphere_temperature_min_c: float = -25.0
    cryosphere_temperature_max_c: float = 25.0
    cryosphere_seasonal_amplitude_c: float = 9.0
    cryosphere_degree_day_factor_mm_c_day: float = 3.0
    cryosphere_firn_storage_mwe: float = 2.5
    cryosphere_ice_flow_scale: float = 1.0
    sea_level: float = 0.0
    edge_falloff: float = 0.10
    biome: str = "TEMPERATE"
    biome_temperature_offset: float = 0.0
    biome_moisture_offset: float = 0.0
    erosion_inertia: float = 0.32
    erosion_evaporation: float = 0.015
    erosion_min_slope: float = 0.01

def _smoothstep(a, b, x):
    if a == b:
        return 0.0
    t = max(0.0, min(1.0, (x-a)/(b-a)))
    return t*t*(3.0-2.0*t)

def _clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))

def _np_hash(ix, iy, seed, np):
    n = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + int(seed) * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n ^= n >> 16
    return n.astype(np.float64) / 2147483647.5 - 1.0

def _np_fade(t):
    return t*t*t*(t*(t*6.0-15.0)+10.0)

def _np_value_noise(x, y, seed, np):
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    tx, ty = _np_fade(x-x0), _np_fade(y-y0)
    a = _np_hash(x0, y0, seed, np)
    b = _np_hash(x0+1, y0, seed, np)
    c = _np_hash(x0, y0+1, seed, np)
    d = _np_hash(x0+1, y0+1, seed, np)
    ab = a + (b-a)*tx
    cd = c + (d-c)*tx
    return ab + (cd-ab)*ty

def _np_fbm(x, y, seed, np, octaves=5, lacunarity=2.0, persistence=0.5):
    total = np.zeros_like(x, dtype=np.float64)
    norm, amp, freq = 0.0, 1.0, 1.0
    for octave in range(max(1, int(octaves))):
        total += _np_value_noise(x*freq, y*freq, seed+octave*1013, np)*amp
        norm += amp
        amp *= persistence
        freq *= lacunarity
    return total / max(norm, 1e-12)

def _np_ridged(x, y, seed, np, octaves=6, lacunarity=2.05, persistence=0.52):
    total = np.zeros_like(x, dtype=np.float64)
    norm, amp, freq = 0.0, 1.0, 1.0
    for octave in range(max(1, int(octaves))):
        signal = np.maximum(0.0, 1.0-np.abs(_np_value_noise(x*freq,y*freq,seed+octave*1597,np)))
        total += signal*signal*amp
        norm += amp
        amp *= persistence
        freq *= lacunarity
    return total / max(norm, 1e-12)

def _iter_generate_heightfield_numpy(cfg, nx, ny, batch_rows=None):
    """Generate in row slabs to cap peak working memory on large heightmaps."""
    import numpy as np
    if cfg.sample_spacing > 0:
        xv = cfg.origin_x-cfg.width*0.5+(np.arange(nx,dtype=np.float64)+0.5)*cfg.sample_spacing
        yv = cfg.origin_y-cfg.depth*0.5+(np.arange(ny,dtype=np.float64)+0.5)*cfg.sample_spacing
    else:
        xv = cfg.origin_x+(np.arange(nx,dtype=np.float64)/max(1,nx-1)-0.5)*cfg.width
        yv = cfg.origin_y+(np.arange(ny,dtype=np.float64)/max(1,ny-1)-0.5)*cfg.depth
    xrow = xv/max(1.0,cfg.world_span*0.5)
    angle = math.radians(cfg.range_angle)
    ca, sa = math.cos(angle), math.sin(angle)
    result = np.empty((ny,nx),dtype=np.float32)
    batch_rows = int(batch_rows or max(8,min(64,262144//max(1,nx))))
    for row_start in range(0,ny,batch_rows):
        row_end = min(ny,row_start+batch_rows)
        yrow = yv[row_start:row_end]/max(1.0,cfg.world_span*0.5)
        xx, yy = np.meshgrid(xrow,yrow)
        wx = xx + _np_fbm(xx*cfg.warp_scale+17.3,yy*cfg.warp_scale-9.1,cfg.seed+71,np,3)*cfg.warp_strength
        wy = yy + _np_fbm(xx*cfg.warp_scale-31.7,yy*cfg.warp_scale+23.9,cfg.seed+193,np,3)*cfg.warp_strength
        radial = np.sqrt((wx*0.92)**2+(wy*1.04)**2)
        continent_noise = _np_fbm(wx*cfg.continent_scale+8,wy*cfg.continent_scale-4,cfg.seed+3,np,5)
        land = np.clip((cfg.landmass+continent_noise*0.22-radial*0.62+0.38)*cfg.continent_power,0.0,1.0)
        macro = _np_fbm(wx*1.7,wy*1.7,cfg.seed+11,np,5)*cfg.macro_amplitude
        hills = _np_fbm(wx*7.0,wy*7.0,cfg.seed+23,np,5)*cfg.hills_amplitude
        detail = _np_fbm(wx*28.0,wy*28.0,cfg.seed+37,np,4)*cfg.detail_amplitude
        rx = (wx*ca+wy*sa)*cfg.range_frequency
        ry = (-wx*sa+wy*ca)*cfg.range_frequency
        ridge_field = _np_ridged(rx*cfg.mountain_scale,ry*cfg.mountain_scale,cfg.seed+47,np,6)
        ridge_mask = np.clip((_np_fbm(rx*1.4,ry*1.4,cfg.seed+59,np,4)-0.12)/(0.78-0.12),0.0,1.0)
        ridge_mask = ridge_mask*ridge_mask*(3.0-2.0*ridge_mask)
        ridge = np.power(np.maximum(ridge_field,0.0),max(0.25,cfg.mountain_ridge_width))*ridge_mask
        valley = np.abs(_np_fbm(rx*1.2+9,ry*1.2-6,cfg.seed+67,np,4))
        mountain = ridge*cfg.mountain_amplitude*np.clip(1.0-valley*cfg.valley_strength,0.0,1.0)
        base = (0.42+macro+hills+detail+mountain)*land
        shelf_t = np.clip(land/max(0.02,cfg.coastal_shelf),0.0,1.0)
        shelf = shelf_t*shelf_t*(3.0-2.0*shelf_t)
        edge = np.clip((1.0-np.maximum(np.abs(xx),np.abs(yy)))/max(0.01,cfg.edge_falloff),0.0,1.0)
        h = (base*(0.35+0.65*shelf)-(1.0-land)*cfg.ocean_depth)*edge+cfg.sea_level
        if cfg.plateau_strength:
            plateau = np.round(h*5.0)/5.0
            h = h*(1.0-cfg.plateau_strength)+plateau*cfg.plateau_strength
        if cfg.terrace_steps > 1:
            h = np.round(h*cfg.terrace_steps)/float(cfg.terrace_steps)
        result[row_start:row_end,:] = h
        yield {"stage": "heightfield", "progress": row_end/float(ny), "message": "Building landforms (%d/%d rows)" % (row_end, ny)}
    return result

def _iter_generate_heightfield_python(cfg, nx, ny, batch_rows=8):
    grid = [[0.0]*nx for _ in range(ny)]
    angle = math.radians(cfg.range_angle)
    ca, sa = math.cos(angle), math.sin(angle)
    for j in range(ny):
        if cfg.sample_spacing > 0:
            world_y = cfg.origin_y-cfg.depth*0.5+(j+0.5)*cfg.sample_spacing
        else:
            world_y = cfg.origin_y+(j/max(1,ny-1)-0.5)*cfg.depth
        y = world_y/max(1.0,cfg.world_span*0.5)
        for i in range(nx):
            if cfg.sample_spacing > 0:
                world_x = cfg.origin_x-cfg.width*0.5+(i+0.5)*cfg.sample_spacing
            else:
                world_x = cfg.origin_x+(i/max(1,nx-1)-0.5)*cfg.width
            x = world_x/max(1.0,cfg.world_span*0.5)
            wx, wy = domain_warp(x,y,cfg.seed,cfg.warp_strength,cfg.warp_scale)
            radial = math.sqrt((wx*0.92)**2+(wy*1.04)**2)
            continent_noise = fbm(wx*cfg.continent_scale+8,wy*cfg.continent_scale-4,cfg.seed+3,5)
            land = _clamp((cfg.landmass+continent_noise*0.22-radial*0.62+0.38)*cfg.continent_power)
            macro = fbm(wx*1.7,wy*1.7,cfg.seed+11,5)*cfg.macro_amplitude
            hills = fbm(wx*7.0,wy*7.0,cfg.seed+23,5)*cfg.hills_amplitude
            detail = fbm(wx*28.0,wy*28.0,cfg.seed+37,4)*cfg.detail_amplitude
            rx=(wx*ca+wy*sa)*cfg.range_frequency
            ry=(-wx*sa+wy*ca)*cfg.range_frequency
            ridge_field=ridged(rx*cfg.mountain_scale,ry*cfg.mountain_scale,cfg.seed+47,6)
            ridge_mask=_smoothstep(0.12,0.78,fbm(rx*1.4,ry*1.4,cfg.seed+59,4))
            ridge=(ridge_field**max(0.25,cfg.mountain_ridge_width))*ridge_mask
            valley=abs(fbm(rx*1.2+9,ry*1.2-6,cfg.seed+67,4))
            mountain=ridge*cfg.mountain_amplitude*_clamp(1.0-valley*cfg.valley_strength)
            base=(0.42+macro+hills+detail+mountain)*land
            shelf=_smoothstep(0.0,max(0.02,cfg.coastal_shelf),land)
            edge=min(1.0,max(0.0,(1.0-max(abs(x),abs(y)))/max(0.01,cfg.edge_falloff)))
            h=(base*(0.35+0.65*shelf)-(1.0-land)*cfg.ocean_depth)*edge+cfg.sea_level
            if cfg.plateau_strength:
                plateau=round(h*5.0)/5.0
                h=h*(1.0-cfg.plateau_strength)+plateau*cfg.plateau_strength
            if cfg.terrace_steps > 1:
                h=round(h*cfg.terrace_steps)/float(cfg.terrace_steps)
            grid[j][i]=h
        if (j + 1) % max(1, int(batch_rows)) == 0 or j == ny - 1:
            yield {"stage": "heightfield", "progress": (j + 1)/float(ny), "message": "Building landforms (%d/%d rows)" % (j + 1, ny)}
    return grid

def generate_heightfield_steps(cfg, batch_rows=None):
    """Yield bounded progress events and return a completed deterministic grid.

    The generator has no Blender dependency. A Blender modal operator can
    advance it a few times per timer event and process cancellation between
    row batches without touching Blender data from another thread.
    """
    resolution = cfg.resolution
    if isinstance(resolution, (tuple, list)):
        nx, ny = int(resolution[0]), int(resolution[1])
    else:
        nx = ny = int(resolution)
    nx, ny = max(2, min(4096, nx)), max(2, min(4096, ny))
    try:
        import numpy  # noqa: F401
        return (yield from _iter_generate_heightfield_numpy(
            cfg, nx, ny, batch_rows=batch_rows
        ))
    except ImportError:
        return (yield from _iter_generate_heightfield_python(
            cfg, nx, ny, batch_rows=batch_rows or 8
        ))


def generate_heightfield(cfg, progress=None):
    """Generate a deterministic float grid; NumPy is used when available.

    The synchronous API remains compatible with scripts and unit tests. UI
    operators should use generate_heightfield_steps() for cancellable work.
    """
    steps = generate_heightfield_steps(cfg)
    while True:
        try:
            update = next(steps)
        except StopIteration as completed:
            return completed.value
        if progress is not None:
            progress(float(update["progress"]), str(update["message"]))

def apply_continental_mountains(
    grid, cfg, strength=1.0, frequency=1.0, seed_offset=0,
):
    """Add a deterministic world-anchored continental ridge system to a heightfield.

    This is the separable mountain layer used by the procedural layer stack.
    The base generator can therefore retain its continent, macro and hill
    components while mountain relief can be independently enabled, tuned,
    masked, blended and reordered.
    """
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in grid):
        raise ValueError("Continental mountain shaping needs a rectangular grid of at least 2 x 2")
    strength = float(strength)
    frequency = float(frequency)
    if not math.isfinite(strength) or not math.isfinite(frequency):
        raise ValueError("Mountain layer strength and frequency must be finite")
    if strength < 0.0 or not 0.05 <= frequency <= 16.0:
        raise ValueError("Mountain layer strength must be non-negative and frequency must be between 0.05 and 16")
    base_seed = int(cfg.seed)
    ridge_seed = base_seed + int(seed_offset)
    result = None
    try:
        import numpy as np
        result = np.array(grid, dtype=np.float32, copy=True)
        if not np.isfinite(result).all():
            raise ValueError("Mountain layer input contains non-finite elevations")
        if strength == 0.0 or float(cfg.mountain_amplitude) == 0.0:
            return result
        angle = math.radians(float(cfg.range_angle))
        ca, sa = math.cos(angle), math.sin(angle)
        batch_rows = max(8, min(64, 262144 // max(1, columns)))
        if float(cfg.sample_spacing) > 0.0:
            xv = float(cfg.origin_x) - float(cfg.width) * 0.5 + (
                np.arange(columns, dtype=np.float64) + 0.5
            ) * float(cfg.sample_spacing)
            yv = float(cfg.origin_y) - float(cfg.depth) * 0.5 + (
                np.arange(rows, dtype=np.float64) + 0.5
            ) * float(cfg.sample_spacing)
        else:
            xv = float(cfg.origin_x) + (
                np.arange(columns, dtype=np.float64) / max(1, columns - 1) - 0.5
            ) * float(cfg.width)
            yv = float(cfg.origin_y) + (
                np.arange(rows, dtype=np.float64) / max(1, rows - 1) - 0.5
            ) * float(cfg.depth)
        xrow = xv / max(1.0, float(cfg.world_span) * 0.5)
        for row_start in range(0, rows, batch_rows):
            row_end = min(rows, row_start + batch_rows)
            yrow = yv[row_start:row_end] / max(1.0, float(cfg.world_span) * 0.5)
            xx, yy = np.meshgrid(xrow, yrow)
            wx = xx + _np_fbm(
                xx * cfg.warp_scale + 17.3, yy * cfg.warp_scale - 9.1,
                base_seed + 71, np, 3,
            ) * cfg.warp_strength
            wy = yy + _np_fbm(
                xx * cfg.warp_scale - 31.7, yy * cfg.warp_scale + 23.9,
                base_seed + 193, np, 3,
            ) * cfg.warp_strength
            radial = np.sqrt((wx * 0.92) ** 2 + (wy * 1.04) ** 2)
            continent_noise = _np_fbm(
                wx * cfg.continent_scale + 8, wy * cfg.continent_scale - 4,
                base_seed + 3, np, 5,
            )
            land = np.clip(
                (cfg.landmass + continent_noise * 0.22 - radial * 0.62 + 0.38)
                * cfg.continent_power,
                0.0, 1.0,
            )
            rx = (wx * ca + wy * sa) * cfg.range_frequency * frequency
            ry = (-wx * sa + wy * ca) * cfg.range_frequency * frequency
            ridge_field = _np_ridged(
                rx * cfg.mountain_scale,
                ry * cfg.mountain_scale,
                ridge_seed + 47, np, 6,
            )
            ridge_mask = np.clip(
                (_np_fbm(rx * 1.4, ry * 1.4, ridge_seed + 59, np, 4) - 0.12)
                / (0.78 - 0.12),
                0.0, 1.0,
            )
            ridge_mask = ridge_mask * ridge_mask * (3.0 - 2.0 * ridge_mask)
            ridge = np.power(
                np.maximum(ridge_field, 0.0),
                max(0.25, float(cfg.mountain_ridge_width)),
            ) * ridge_mask
            valley = np.abs(_np_fbm(
                rx * 1.2 + 9, ry * 1.2 - 6, ridge_seed + 67, np, 4,
            ))
            mountain = (
                ridge * float(cfg.mountain_amplitude) * strength
                * np.clip(1.0 - valley * cfg.valley_strength, 0.0, 1.0)
                * land
            )
            result[row_start:row_end, :] += mountain.astype(np.float32, copy=False)
        if not np.isfinite(result).all():
            raise ValueError("Mountain layer produced non-finite elevations")
        return result
    except ImportError:
        result = [[float(value) for value in row] for row in grid]
        if any(not math.isfinite(value) for row in result for value in row):
            raise ValueError("Mountain layer input contains non-finite elevations")
        if strength == 0.0 or float(cfg.mountain_amplitude) == 0.0:
            return result
        angle = math.radians(float(cfg.range_angle))
        ca, sa = math.cos(angle), math.sin(angle)
        for z in range(rows):
            if float(cfg.sample_spacing) > 0.0:
                world_y = float(cfg.origin_y) - float(cfg.depth) * 0.5 + (
                    z + 0.5
                ) * float(cfg.sample_spacing)
            else:
                world_y = float(cfg.origin_y) + (
                    z / max(1, rows - 1) - 0.5
                ) * float(cfg.depth)
            y = world_y / max(1.0, float(cfg.world_span) * 0.5)
            for x in range(columns):
                if float(cfg.sample_spacing) > 0.0:
                    world_x = float(cfg.origin_x) - float(cfg.width) * 0.5 + (
                        x + 0.5
                    ) * float(cfg.sample_spacing)
                else:
                    world_x = float(cfg.origin_x) + (
                        x / max(1, columns - 1) - 0.5
                    ) * float(cfg.width)
                nx = world_x / max(1.0, float(cfg.world_span) * 0.5)
                wx, wy = domain_warp(
                    nx, y, base_seed, cfg.warp_strength, cfg.warp_scale
                )
                radial = math.sqrt((wx * 0.92) ** 2 + (wy * 1.04) ** 2)
                continent_noise = fbm(
                    wx * cfg.continent_scale + 8,
                    wy * cfg.continent_scale - 4, base_seed + 3, 5,
                )
                land = _clamp(
                    (cfg.landmass + continent_noise * 0.22 - radial * 0.62 + 0.38)
                    * cfg.continent_power
                )
                rx = (wx * ca + wy * sa) * cfg.range_frequency * frequency
                ry = (-wx * sa + wy * ca) * cfg.range_frequency * frequency
                ridge_field = ridged(
                    rx * cfg.mountain_scale,
                    ry * cfg.mountain_scale, ridge_seed + 47, 6,
                )
                ridge_mask = _smoothstep(
                    0.12, 0.78, fbm(rx * 1.4, ry * 1.4, ridge_seed + 59, 4)
                )
                ridge = ridge_field ** max(0.25, float(cfg.mountain_ridge_width)) * ridge_mask
                valley = abs(fbm(rx * 1.2 + 9, ry * 1.2 - 6, ridge_seed + 67, 4))
                mountain = (
                    ridge * float(cfg.mountain_amplitude) * strength
                    * _clamp(1.0 - valley * cfg.valley_strength) * land
                )
                result[z][x] += mountain
        if any(not math.isfinite(value) for row in result for value in row):
            raise ValueError("Mountain layer produced non-finite elevations")
        return result


def _sample_height_bilinear(grid, x, y):
    """Bilinearly sample a row-major heightfield at floating grid coordinates."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    x = max(0.0, min(width - 1.0, float(x)))
    y = max(0.0, min(height - 1.0, float(y)))
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    x1, y1 = min(width - 1, x0 + 1), min(height - 1, y0 + 1)
    tx, ty = x - x0, y - y0
    top = float(grid[y0][x0]) * (1.0 - tx) + float(grid[y0][x1]) * tx
    bottom = float(grid[y1][x0]) * (1.0 - tx) + float(grid[y1][x1]) * tx
    return top * (1.0 - ty) + bottom * ty


def _deposit_bilinear(grid, x, y, amount):
    """Distribute sediment to the four samples surrounding a droplet."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    x1, y1 = min(width - 1, x0 + 1), min(height - 1, y0 + 1)
    tx, ty = x - x0, y - y0
    grid[y0][x0] += amount * (1.0 - tx) * (1.0 - ty)
    grid[y0][x1] += amount * tx * (1.0 - ty)
    grid[y1][x0] += amount * (1.0 - tx) * ty
    grid[y1][x1] += amount * tx * ty


def _erode_bilinear(grid, x, y, amount):
    """Remove terrain proportionally from the same four bilinear samples."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    x1, y1 = min(width - 1, x0 + 1), min(height - 1, y0 + 1)
    tx, ty = x - x0, y - y0
    weights = (
        ((y0, x0), (1.0 - tx) * (1.0 - ty)),
        ((y0, x1), tx * (1.0 - ty)),
        ((y1, x0), (1.0 - tx) * ty),
        ((y1, x1), tx * ty),
    )
    remaining = max(0.0, float(amount))
    removed_total = 0.0
    for (row, column), weight in weights:
        requested = remaining * weight
        available = max(0.0, float(grid[row][column]))
        removed = min(available, requested)
        grid[row][column] = float(grid[row][column]) - removed
        removed_total += removed
    return removed_total


def iter_hydraulic_erosion(
    grid,
    iterations=20,
    rain=0.035,
    capacity=3.0,
    deposition=0.3,
    seed=42,
    inertia=0.32,
    evaporation=0.015,
    min_slope=0.01,
    batch_drops=2048,
):
    """Run deterministic advected-droplet hydraulic erosion.

    Droplets use bilinear height sampling, inertia, water evaporation and a
    sediment-capacity model. Sediment is deposited on deceleration or at the
    end of a path. Work and all movement are bounded to the supplied tile.
    """
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 3 or height < 3:
        return grid
    if any(len(row) != width for row in grid):
        raise ValueError("Hydraulic erosion requires a rectangular heightfield")
    iterations = max(0, min(200000, int(iterations)))
    if iterations == 0:
        return grid
    inertia = max(0.0, min(0.95, float(inertia)))
    evaporation = max(0.0, min(0.95, float(evaporation)))
    rain = max(0.00001, min(0.2, float(rain)))
    capacity = max(0.01, min(10.0, float(capacity)))
    deposition = max(0.0, min(1.0, float(deposition)))
    min_slope = max(0.000001, min(0.25, float(min_slope)))
    max_steps = min(64, max(width, height))
    for drop in range(iterations):
        # A low-discrepancy integer hash gives deterministic, well-distributed
        # starting positions without importing random or allocating point lists.
        x = 1.0 + ((drop * 2654435761 + seed * 97) % ((width - 2) * 1009)) / 1009.0
        y = 1.0 + ((drop * 2246822519 + seed * 193) % ((height - 2) * 1013)) / 1013.0
        x = min(width - 1.001, x)
        y = min(height - 1.001, y)
        direction_x = 0.0
        direction_y = 0.0
        sediment = 0.0
        water = 1.0
        for _ in range(max_steps):
            if x < 1.0 or x >= width - 2.0 or y < 1.0 or y >= height - 2.0:
                break
            old_height = _sample_height_bilinear(grid, x, y)
            grad_x = (
                _sample_height_bilinear(grid, x + 1.0, y)
                - _sample_height_bilinear(grid, x - 1.0, y)
            ) * 0.5
            grad_y = (
                _sample_height_bilinear(grid, x, y + 1.0)
                - _sample_height_bilinear(grid, x, y - 1.0)
            ) * 0.5
            direction_x = direction_x * inertia - grad_x * (1.0 - inertia)
            direction_y = direction_y * inertia - grad_y * (1.0 - inertia)
            magnitude = math.sqrt(direction_x * direction_x + direction_y * direction_y)
            if magnitude < 1e-9:
                if sediment > 0:
                    _deposit_bilinear(grid, x, y, sediment)
                break
            direction_x /= magnitude
            direction_y /= magnitude
            next_x = x + direction_x
            next_y = y + direction_y
            if next_x < 1.0 or next_x >= width - 2.0 or next_y < 1.0 or next_y >= height - 2.0:
                if sediment > 0:
                    _deposit_bilinear(grid, x, y, sediment)
                break
            next_height = _sample_height_bilinear(grid, next_x, next_y)
            delta_height = next_height - old_height
            slope = max(min_slope, -delta_height)
            if delta_height > 0.0 or magnitude < 1e-8:
                amount = min(sediment, max(sediment * deposition, sediment * 0.5))
                _deposit_bilinear(grid, x, y, amount)
                sediment -= amount
                if sediment > 0:
                    _deposit_bilinear(grid, x, y, sediment)
                break
            sediment_capacity = max(slope, min_slope) * magnitude * water * capacity
            if sediment > sediment_capacity:
                amount = (sediment - sediment_capacity) * deposition
                _deposit_bilinear(grid, x, y, amount)
                sediment -= amount
            else:
                amount = min(
                    (sediment_capacity - sediment) * 0.25,
                    max(0.0, old_height) * 0.08,
                    rain * (1.0 + slope) * water,
                )
                if amount > 0.0:
                    removed = _erode_bilinear(grid, x, y, amount)
                    sediment += removed
            x, y = next_x, next_y
            water *= 1.0 - evaporation
            if water < 0.01:
                if sediment > 0:
                    _deposit_bilinear(grid, x, y, sediment)
                break
        else:
            if sediment > 0:
                _deposit_bilinear(grid, x, y, sediment)
        if (drop + 1) % max(1, int(batch_drops)) == 0 or drop == iterations - 1:
            yield {
                "stage": "erosion",
                "progress": (drop + 1) / float(iterations),
                "message": "Hydraulic erosion droplets (%d/%d)" % (drop + 1, iterations),
            }
    return grid




def apply_hydraulic_erosion(
    grid, iterations=20, rain=0.035, capacity=3.0, deposition=0.3,
    seed=42, inertia=0.32, evaporation=0.015, min_slope=0.01,
    progress=None,
):
    """Synchronous compatibility wrapper around the cancellable droplet iterator."""
    steps = iter_hydraulic_erosion(
        grid, iterations, rain, capacity, deposition, seed,
        inertia, evaporation, min_slope,
    )
    while True:
        try:
            update = next(steps)
        except StopIteration as completed:
            return completed.value
        if progress is not None:
            progress(float(update["progress"]), str(update["message"]))

def iter_thermal_erosion(grid, iterations=8, talus=0.035, strength=0.18, batch_rows=16):
    """Yield bounded progress while conservatively relaxing steep slopes."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 2 or height < 2:
        return grid
    if any(len(row) != width for row in grid):
        raise ValueError("Thermal erosion requires a rectangular heightfield")
    iterations = max(0, min(100, int(iterations)))
    talus = max(0.0, min(0.5, float(talus)))
    strength = max(0.0, min(1.0, float(strength)))
    offsets = (
        (-1, -1, math.sqrt(2.0)), (0, -1, 1.0), (1, -1, math.sqrt(2.0)),
        (-1, 0, 1.0), (1, 0, 1.0),
        (-1, 1, math.sqrt(2.0)), (0, 1, 1.0), (1, 1, math.sqrt(2.0)),
    )
    batch_rows = max(1, int(batch_rows))
    for iteration in range(iterations):
        delta = [[0.0] * width for _ in range(height)]
        for y in range(height):
            for x in range(width):
                source = float(grid[y][x])
                lower = []
                total_excess = 0.0
                for ox, oy, distance in offsets:
                    nx, ny = x + ox, y + oy
                    if nx < 0 or nx >= width or ny < 0 or ny >= height:
                        continue
                    difference = source - float(grid[ny][nx])
                    excess = difference / distance - talus
                    if excess > 0.0:
                        lower.append((ny, nx, excess))
                        total_excess += excess
                if total_excess <= 0.0:
                    continue
                lowest_neighbor = min(
                    float(grid[y + oy][x + ox])
                    for ox, oy, _distance in offsets
                    if 0 <= x + ox < width and 0 <= y + oy < height
                )
                available_height = max(0.0, source - lowest_neighbor)
                moved = min(total_excess * strength, total_excess * 0.5, available_height)
                if moved <= 0.0:
                    continue
                delta[y][x] -= moved
                for ny, nx, excess in lower:
                    delta[ny][nx] += moved * (excess / total_excess)
            if (y + 1) % batch_rows == 0 or y == height - 1:
                yield {
                    "stage": "thermal",
                    "progress": (iteration + 0.5 * (y + 1) / float(height)) / max(1, iterations),
                    "message": "Thermal erosion pass %d/%d (%d/%d rows)" % (iteration + 1, iterations, y + 1, height),
                }
        # Apply a completed pass to the candidate field. Cancellation can leave
        # only this temporary candidate partially updated; the live terrain is
        # not modified until the generation transaction commits.
        for y in range(height):
            for x in range(width):
                grid[y][x] = float(grid[y][x]) + delta[y][x]
            if (y + 1) % batch_rows == 0 or y == height - 1:
                yield {
                    "stage": "thermal",
                    "progress": (iteration + 0.5 + 0.5 * (y + 1) / float(height)) / max(1, iterations),
                    "message": "Applying thermal pass %d/%d (%d/%d rows)" % (iteration + 1, iterations, y + 1, height),
                }
    return grid


def apply_thermal_erosion(grid, iterations=8, talus=0.035, strength=0.18, progress=None):
    """Synchronous compatibility wrapper around the cancellable thermal iterator."""
    steps = iter_thermal_erosion(grid, iterations, talus, strength)
    while True:
        try:
            update = next(steps)
        except StopIteration as completed:
            return completed.value
        if progress is not None:
            progress(float(update["progress"]), str(update["message"]))
