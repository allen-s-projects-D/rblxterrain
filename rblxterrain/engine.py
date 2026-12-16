# SPDX-License-Identifier: MIT
"""Multi-scale terrain synthesis and erosion. Operates on row-major float grids."""
import math
from dataclasses import dataclass
from .noise import fbm, ridged, domain_warp

@dataclass
class TerrainConfig:
    width: float = 36864.0
    depth: float = 36864.0
    world_span: float = 36864.0
    origin_x: float = 0.0
    origin_y: float = 0.0
    sample_spacing: float = 0.0
    height: float = 900.0
    resolution: int = 257
    seed: int = 42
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
    sea_level: float = 0.0
    edge_falloff: float = 0.10
    biome: str = "TEMPERATE"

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

def _generate_heightfield_numpy(cfg, nx, ny, progress=None):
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
    batch_rows = max(8,min(64,262144//max(1,nx)))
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
        if progress:
            progress(row_end/float(ny),"Building landforms (%d/%d rows)" % (row_end,ny))
    return result

def _generate_heightfield_python(cfg, nx, ny, progress=None):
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
        if progress and j%max(1,ny//20)==0:
            progress(j/float(ny),"Building landforms")
    return grid

def generate_heightfield(cfg, progress=None):
    """Generate a deterministic float grid; NumPy is used when available."""
    resolution = cfg.resolution
    if isinstance(resolution,(tuple,list)):
        nx, ny = int(resolution[0]), int(resolution[1])
    else:
        nx = ny = int(resolution)
    nx, ny = max(2,min(4096,nx)), max(2,min(4096,ny))
    try:
        import numpy  # noqa: F401
        return _generate_heightfield_numpy(cfg,nx,ny,progress)
    except ImportError:
        return _generate_heightfield_python(cfg,nx,ny,progress)

def apply_hydraulic_erosion(grid, iterations=20, rain=0.035, capacity=3.0, deposition=0.3, seed=42):
    """Deterministic droplet erosion with bounded work and conservative sediment updates."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width < 3 or height < 3:
        return grid
    iterations = max(0, min(200000, int(iterations)))
    for drop in range(iterations):
        x = 1 + ((drop * 2654435761 + seed * 97) % (width-2))
        y = 1 + ((drop * 2246822519 + seed * 193) % (height-2))
        sediment = 0.0
        for step in range(min(36, max(width,height))):
            # Droplets stop at the world boundary. Without this guard, a
            # downhill step onto row/column zero could wrap Python negative
            # indices or step beyond the opposite edge on the next iteration.
            if x <= 0 or x >= width - 1 or y <= 0 or y >= height - 1:
                break
            h = grid[y][x]
            if h <= 0.0:
                break
            best = (x, y, h)
            for oy in (-1,0,1):
                for ox in (-1,0,1):
                    if ox == 0 and oy == 0: continue
                    nh = grid[y+oy][x+ox]
                    if nh < best[2]: best = (x+ox,y+oy,nh)
            nx, ny, low = best
            if nx == x and ny == y:
                # Deposit where the droplet stalls.
                grid[y][x] += sediment * deposition
                break
            slope = max(0.0001, h-low)
            erode = min(h*0.08, rain * (1.0 + slope) * capacity)
            grid[y][x] = max(0.0, h-erode)
            sediment += erode
            sediment *= 0.985
            x, y = nx, ny
    return grid

def apply_thermal_erosion(grid, iterations=8, talus=0.035, strength=0.18):
    """Relax slopes by moving material from steep cells to their lowest neighbor."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    for _ in range(max(0, min(100, int(iterations)))):
        delta = [[0.0]*width for _ in range(height)]
        for y in range(1,height-1):
            for x in range(1,width-1):
                h = grid[y][x]
                low_x, low_y, low = x, y, h
                for oy in (-1,0,1):
                    for ox in (-1,0,1):
                        nh=grid[y+oy][x+ox]
                        if nh < low: low_x,low_y,low=x+ox,y+oy,nh
                excess = h-low-talus
                if excess > 0:
                    move = excess*strength
                    delta[y][x] -= move
                    delta[low_y][low_x] += move
        for y in range(1,height-1):
            for x in range(1,width-1):
                grid[y][x] = grid[y][x]+delta[y][x]
    return grid
