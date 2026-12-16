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
    erosion_iterations: int = 0
    erosion_rain: float = 0.035
    erosion_capacity: float = 3.0
    erosion_deposition: float = 0.3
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

def generate_heightfield(cfg, progress=None):
    n = max(17, min(1025, int(cfg.resolution)))
    if n % 2 == 0:
        n += 1
    grid = [[0.0] * n for _ in range(n)]
    angle = math.radians(cfg.range_angle)
    ca, sa = math.cos(angle), math.sin(angle)
    for j in range(n):
        world_y = cfg.origin_y + (j / (n-1) - 0.5) * cfg.depth
        y = world_y / max(1.0, cfg.world_span * 0.5)
        row = grid[j]
        for i in range(n):
            world_x = cfg.origin_x + (i / (n-1) - 0.5) * cfg.width
            x = world_x / max(1.0, cfg.world_span * 0.5)
            wx, wy = domain_warp(x, y, cfg.seed, cfg.warp_strength, cfg.warp_scale)
            radial = math.sqrt((wx*0.92)**2 + (wy*1.04)**2)
            continent_noise = fbm(wx*cfg.continent_scale+8, wy*cfg.continent_scale-4, cfg.seed+3, 5)
            land = _clamp((cfg.landmass + continent_noise*0.22 - radial*0.62 + 0.38) * cfg.continent_power)
            macro = fbm(wx*1.7, wy*1.7, cfg.seed+11, 5) * cfg.macro_amplitude
            hills = fbm(wx*7.0, wy*7.0, cfg.seed+23, 5) * cfg.hills_amplitude
            detail = fbm(wx*28.0, wy*28.0, cfg.seed+37, 4) * cfg.detail_amplitude
            # Directional ridges form coherent mountain chains instead of isolated spikes.
            rx = (wx*ca + wy*sa) * cfg.range_frequency
            ry = (-wx*sa + wy*ca) * cfg.range_frequency
            ridge_field = ridged(rx*cfg.mountain_scale, ry*cfg.mountain_scale, cfg.seed+47, 6)
            ridge_mask = _smoothstep(0.12, 0.78, fbm(rx*1.4, ry*1.4, cfg.seed+59, 4))
            ridge = (ridge_field ** max(0.25, cfg.mountain_ridge_width)) * ridge_mask
            valley = abs(fbm(rx*1.2+9, ry*1.2-6, cfg.seed+67, 4))
            mountain = ridge * cfg.mountain_amplitude * _clamp(1.0 - valley*cfg.valley_strength)
            base = (0.42 + macro + hills + detail + mountain) * land
            # Broad, softened shelf near the coastline; edge falloff avoids a square tile boundary.
            shelf = _smoothstep(0.0, max(0.02, cfg.coastal_shelf), land)
            edge = min(1.0, max(0.0, (1.0-max(abs(x),abs(y))) / max(0.01,cfg.edge_falloff)))
            h = (base * (0.35 + 0.65*shelf) + cfg.sea_level) * _smoothstep(0.0,1.0,edge)
            if cfg.plateau_strength:
                plateau = round(h*5.0)/5.0
                h = h*(1.0-cfg.plateau_strength)+plateau*cfg.plateau_strength
            if cfg.terrace_steps > 1:
                h = round(h*cfg.terrace_steps)/float(cfg.terrace_steps)
            row[i] = max(0.0, h)
        if progress and j % max(1,n//20) == 0:
            progress(j / float(n), "Building landforms")
    return grid

def apply_hydraulic_erosion(grid, iterations=20, rain=0.035, capacity=3.0, deposition=0.3, seed=42):
    """Deterministic droplet erosion with bounded work and conservative sediment updates."""
    n = len(grid)
    if n < 3:
        return grid
    iterations = max(0, min(200000, int(iterations)))
    for drop in range(iterations):
        x = 1 + ((drop * 2654435761 + seed * 97) % (n-2))
        y = 1 + ((drop * 2246822519 + seed * 193) % (n-2))
        sediment = 0.0
        for step in range(min(36, n)):
            h = grid[y][x]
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
    n = len(grid)
    for _ in range(max(0, min(100, int(iterations)))):
        delta = [[0.0]*n for _ in range(n)]
        for y in range(1,n-1):
            for x in range(1,n-1):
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
        for y in range(1,n-1):
            for x in range(1,n-1):
                grid[y][x] = max(0.0,grid[y][x]+delta[y][x])
    return grid
