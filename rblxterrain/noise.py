# SPDX-License-Identifier: MIT
"""Deterministic lattice noise primitives; no third-party dependencies."""
import math
from functools import lru_cache

@lru_cache(maxsize=262144)
def _hash(ix, iy, seed):
    n = (int(ix) * 374761393 + int(iy) * 668265263 + int(seed) * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n ^= n >> 16
    return (n / 2147483647.5) - 1.0

def _fade(t):
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)

def value_noise(x, y, seed):
    x0, y0 = math.floor(x), math.floor(y)
    tx, ty = _fade(x - x0), _fade(y - y0)
    a = _hash(x0, y0, seed)
    b = _hash(x0 + 1, y0, seed)
    c = _hash(x0, y0 + 1, seed)
    d = _hash(x0 + 1, y0 + 1, seed)
    ab = a + (b - a) * tx
    cd = c + (d - c) * tx
    return ab + (cd - ab) * ty

def fbm(x, y, seed, octaves=5, lacunarity=2.0, persistence=0.5):
    total = norm = 0.0
    amp, freq = 1.0, 1.0
    for octave in range(max(1, int(octaves))):
        total += value_noise(x * freq, y * freq, seed + octave * 1013) * amp
        norm += amp
        amp *= persistence
        freq *= lacunarity
    return total / max(norm, 1e-12)

def ridged(x, y, seed, octaves=5, lacunarity=2.05, persistence=0.52, offset=1.0):
    total = norm = 0.0
    amp, freq = 1.0, 1.0
    for octave in range(max(1, int(octaves))):
        n = 1.0 - abs(value_noise(x * freq, y * freq, seed + octave * 1597))
        n = max(0.0, n - (offset - 1.0))
        signal = n * n
        total += signal * amp
        norm += amp
        amp *= persistence
        freq *= lacunarity
    return total / max(norm, 1e-12)

def domain_warp(x, y, seed, strength, scale):
    if strength == 0.0:
        return x, y
    wx = fbm(x * scale + 17.3, y * scale - 9.1, seed + 71, 3)
    wy = fbm(x * scale - 31.7, y * scale + 23.9, seed + 193, 3)
    return x + wx * strength, y + wy * strength


def noise_cache_info():
    """Return bounded lattice-hash cache statistics for profiling."""
    return _hash.cache_info()


def clear_noise_cache():
    """Clear deterministic lattice-hash values when memory needs to be reclaimed."""
    _hash.cache_clear()
