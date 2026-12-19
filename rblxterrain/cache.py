# SPDX-License-Identifier: MIT
"""Small bounded cache for deterministic world-space analysis fields."""
from array import array as numeric_array
from collections import OrderedDict
import hashlib
import pickle
import sys

_MAX_CACHE_BYTES = 48 * 1024 * 1024
_MAX_CACHE_ENTRIES = 3
_CACHE = OrderedDict()
_CACHE_BYTES = 0
_HITS = 0
_MISSES = 0


def grid_digest(grid):
    """Hash a rectangular numeric grid without retaining a duplicate field."""
    try:
        import numpy as np
        array = np.ascontiguousarray(grid, dtype=np.dtype(">f8"))
        rows, columns = array.shape
        payload = array.tobytes(order="C")
    except (ImportError, TypeError, ValueError):
        rows = len(grid)
        columns = len(grid[0]) if rows else 0
        values = numeric_array("d")
        for row in grid:
            values.extend(float(value) for value in row)
        # Normalize byte order so cache signatures match the NumPy path.
        if sys.byteorder != "big":
            values.byteswap()
        payload = values.tobytes()
    digest = hashlib.sha256()
    digest.update(("%d:%d:" % (rows, columns)).encode("ascii"))
    digest.update(payload)
    return digest.hexdigest()


def _grid_sample_count(grid):
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    return rows * columns


def get_cached(namespace, grid):
    """Return a detached cached result, or None when no entry is available."""
    global _HITS, _MISSES
    # Drainage outputs contain multiple nested numeric grids. Avoid hashing and
    # caching large inputs whose expected result footprint cannot fit the cap.
    if _grid_sample_count(grid) * 128 > _MAX_CACHE_BYTES:
        _MISSES += 1
        return None
    key = (str(namespace), grid_digest(grid))
    entry = _CACHE.get(key)
    if entry is None:
        _MISSES += 1
        return None
    _CACHE.move_to_end(key)
    _HITS += 1
    return pickle.loads(entry)


def _estimated_object_bytes(value):
    """Conservatively estimate a nested numeric result without serializing it."""
    seen = set()
    pending = [value]
    total = 0
    while pending:
        item = pending.pop()
        identity = id(item)
        if identity in seen:
            continue
        seen.add(identity)
        total += sys.getsizeof(item)
        if isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, (tuple, list, set, frozenset)):
            pending.extend(item)
    return total


def store_cached(namespace, grid, value):
    """Store a detached result subject to a strict process-wide byte budget."""
    global _CACHE_BYTES
    if _grid_sample_count(grid) * 128 > _MAX_CACHE_BYTES:
        return False
    key = (str(namespace), grid_digest(grid))
    if _estimated_object_bytes(value) > _MAX_CACHE_BYTES:
        return False
    payload = pickle.dumps(value, protocol=4)
    if len(payload) > _MAX_CACHE_BYTES:
        return False
    previous = _CACHE.pop(key, None)
    if previous is not None:
        _CACHE_BYTES -= len(previous)
    while _CACHE and (
        len(_CACHE) >= _MAX_CACHE_ENTRIES
        or _CACHE_BYTES + len(payload) > _MAX_CACHE_BYTES
    ):
        _old_key, old_payload = _CACHE.popitem(last=False)
        _CACHE_BYTES -= len(old_payload)
    _CACHE[key] = payload
    _CACHE_BYTES += len(payload)
    return True


def get_or_compute(namespace, grid, compute):
    """Load a cached value or compute/store it; returned data is detached."""
    cached = get_cached(namespace, grid)
    if cached is not None:
        return cached
    result = compute()
    store_cached(namespace, grid, result)
    return result



def get_cached_key(namespace, key):
    """Read an explicit dependency signature from the same bounded LRU."""
    global _HITS, _MISSES
    entry_key = (str(namespace), "key:" + str(key))
    payload = _CACHE.get(entry_key)
    if payload is None:
        _MISSES += 1
        return None
    _CACHE.move_to_end(entry_key)
    _HITS += 1
    return pickle.loads(payload)


def store_cached_key(namespace, key, value):
    """Store an explicitly keyed field while respecting the shared cache budget."""
    global _CACHE_BYTES
    if _estimated_object_bytes(value) > _MAX_CACHE_BYTES:
        return False
    payload = pickle.dumps(value, protocol=4)
    if len(payload) > _MAX_CACHE_BYTES:
        return False
    entry_key = (str(namespace), "key:" + str(key))
    previous = _CACHE.pop(entry_key, None)
    if previous is not None:
        _CACHE_BYTES -= len(previous)
    while _CACHE and (
        len(_CACHE) >= _MAX_CACHE_ENTRIES
        or _CACHE_BYTES + len(payload) > _MAX_CACHE_BYTES
    ):
        _old_key, old_payload = _CACHE.popitem(last=False)
        _CACHE_BYTES -= len(old_payload)
    _CACHE[entry_key] = payload
    _CACHE_BYTES += len(payload)
    return True



def clear_cache():
    """Clear all cached analysis data."""
    global _CACHE_BYTES, _HITS, _MISSES
    _CACHE.clear()
    _CACHE_BYTES = 0
    _HITS = 0
    _MISSES = 0


def cache_info():
    return {
        "entries": len(_CACHE),
        "bytes": _CACHE_BYTES,
        "max_bytes": _MAX_CACHE_BYTES,
        "hits": _HITS,
        "misses": _MISSES,
    }
