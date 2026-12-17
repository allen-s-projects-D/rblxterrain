# SPDX-License-Identifier: MIT
"""Non-destructive procedural terrain layer composition.

Layer definitions are plain serializable dictionaries so the evaluator can be
used outside Blender. Blender PropertyGroups and version history live in
layer_ops.py.
"""
import math


LAYER_TYPES = {
    "BASE_LANDMASS": {"label": "Base Landmass", "category": "BASE"},
    "CONTINENTAL_MOUNTAINS": {"label": "Continental Mountains", "category": "ELEVATION"},
    "HYDRAULIC_EROSION": {"label": "Hydraulic Erosion", "category": "EROSION"},
    "RIVER_VALLEYS": {"label": "River Valleys", "category": "EROSION"},
    "LAKE_BASIN": {"label": "Great Lake Basin", "category": "WATER"},
    "REGIONAL_ELEVATION": {"label": "Regional Elevation Masks", "category": "ELEVATION"},
    "THERMAL_EROSION": {"label": "Thermal Erosion", "category": "EROSION"},
    "BIOME_DISTRIBUTION": {"label": "Biome Distribution", "category": "BIOME"},
}

BLEND_MODES = {"MIX", "MAX", "MIN", "SUBTRACT"}
MASK_MODES = {"NONE", "INCLUDE", "EXCLUDE"}

DEFAULT_LAYER_STACK = (
    {"name": "Base Landmass", "kind": "BASE_LANDMASS", "enabled": True, "use_scene_settings": True},
    {"name": "Continental Mountains", "kind": "CONTINENTAL_MOUNTAINS", "enabled": True, "use_scene_settings": True},
    {"name": "Hydraulic Erosion", "kind": "HYDRAULIC_EROSION", "enabled": True, "use_scene_settings": True},
    {"name": "River Valleys", "kind": "RIVER_VALLEYS", "enabled": True, "use_scene_settings": True},
    {"name": "Great Lake Basin", "kind": "LAKE_BASIN", "enabled": True, "use_scene_settings": True},
    {"name": "Regional Elevation Masks", "kind": "REGIONAL_ELEVATION", "enabled": True, "use_scene_settings": True},
    {"name": "Thermal Erosion", "kind": "THERMAL_EROSION", "enabled": True, "use_scene_settings": True},
    {"name": "Biome Distribution", "kind": "BIOME_DISTRIBUTION", "enabled": True, "use_scene_settings": True},
)


def _finite(value, label):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("%s must be finite" % label)
    return result


def grid_shape(grid):
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in grid):
        raise ValueError("Terrain layers require a rectangular grid of at least 2 x 2")
    return rows, columns


def clone_grid(grid):
    """Copy a list or NumPy heightfield without changing its representation."""
    copier = getattr(grid, "copy", None)
    if callable(copier):
        return copier()
    return [list(row) for row in grid]


def validate_layer_stack(layers):
    """Validate layer identity, base ordering, blend and mask configuration."""
    if not layers:
        raise ValueError("The procedural layer stack is empty; add a Base Landmass layer")
    base_indices = [
        index for index, layer in enumerate(layers)
        if str(layer.get("kind", "")).upper() == "BASE_LANDMASS"
    ]
    if base_indices != [0]:
        raise ValueError("Exactly one enabled Base Landmass layer must remain at the top of the stack")
    if not bool(layers[0].get("enabled", True)):
        raise ValueError("The Base Landmass layer cannot be disabled")
    if _finite(layers[0].get("opacity", 1.0), "Base Landmass opacity") != 1.0:
        raise ValueError("The Base Landmass layer must have full opacity")
    if str(layers[0].get("blend_mode", "MIX")).upper() != "MIX":
        raise ValueError("The Base Landmass layer cannot use an elevation blend mode")
    if str(layers[0].get("mask_mode", "NONE")).upper() != "NONE":
        raise ValueError("The Base Landmass layer cannot be region-masked")
    seen = set()
    for index, layer in enumerate(layers):
        kind = str(layer.get("kind", "")).upper()
        if kind not in LAYER_TYPES:
            raise ValueError("Unknown terrain layer type at position %d: %s" % (index + 1, kind))
        identity = str(layer.get("layer_id", layer.get("id", ""))).strip()
        if not identity:
            raise ValueError("Every terrain layer must have a persistent identity")
        if identity in seen:
            raise ValueError("Terrain layer identities must be unique")
        seen.add(identity)
        opacity = _finite(layer.get("opacity", 1.0), "Layer opacity")
        if not 0.0 <= opacity <= 1.0:
            raise ValueError("Layer opacity must be between zero and one")
        blend = str(layer.get("blend_mode", "MIX")).upper()
        if blend not in BLEND_MODES:
            raise ValueError("Unsupported layer blend mode: " + blend)
        mask = str(layer.get("mask_mode", "NONE")).upper()
        if mask not in MASK_MODES:
            raise ValueError("Unsupported region mask mode: " + mask)
    return True


def blend_heightfields(base_grid, candidate_grid, opacity=1.0, blend_mode="MIX", mask_grid=None):
    """Blend a candidate procedural result into the accumulated elevation field.

    MIX interpolates the candidate layer's signed elevation delta. MAX and MIN only
    move toward the candidate where it raises or lowers the accumulated field.
    SUBTRACT removes the absolute candidate delta. A spatial mask multiplies
    layer opacity sample-by-sample.
    """
    rows, columns = grid_shape(base_grid)
    if len(candidate_grid) != rows or any(len(row) != columns for row in candidate_grid):
        raise ValueError("Layer candidate must match the accumulated terrain dimensions")
    opacity = _finite(opacity, "Layer opacity")
    if not 0.0 <= opacity <= 1.0:
        raise ValueError("Layer opacity must be between zero and one")
    mode = str(blend_mode).upper()
    if mode not in BLEND_MODES:
        raise ValueError("Unsupported layer blend mode: " + mode)
    if mask_grid is not None and (
        len(mask_grid) != rows or any(len(row) != columns for row in mask_grid)
    ):
        raise ValueError("Layer region mask must match terrain dimensions")

    try:
        import numpy as np
        base = np.asarray(base_grid, dtype=np.float64)
        candidate = np.asarray(candidate_grid, dtype=np.float64)
        if not np.isfinite(base).all() or not np.isfinite(candidate).all():
            raise ValueError("Layer elevation fields contain non-finite samples")
        weight = np.full((rows, columns), opacity, dtype=np.float64)
        if mask_grid is not None:
            mask = np.asarray(mask_grid, dtype=np.float64)
            if not np.isfinite(mask).all() or np.any(mask < 0.0) or np.any(mask > 1.0):
                raise ValueError("Layer mask values must be finite and between zero and one")
            weight *= mask
        delta = candidate - base
        if mode == "MIX":
            output = base + delta * weight
        elif mode == "MAX":
            output = base + np.maximum(delta, 0.0) * weight
        elif mode == "MIN":
            output = base + np.minimum(delta, 0.0) * weight
        else:
            output = base - np.abs(delta) * weight
        if not np.isfinite(output).all():
            raise ValueError("Layer blending produced non-finite elevation samples")
        if isinstance(base_grid, np.ndarray):
            return output.astype(base_grid.dtype, copy=False)
        return output.tolist()
    except ImportError:
        output = [[0.0] * columns for _ in range(rows)]
        for z in range(rows):
            for x in range(columns):
                base = _finite(base_grid[z][x], "Base elevation")
                candidate = _finite(candidate_grid[z][x], "Layer elevation")
                mask = 1.0 if mask_grid is None else _finite(mask_grid[z][x], "Layer mask")
                if not 0.0 <= mask <= 1.0:
                    raise ValueError("Layer mask values must be between zero and one")
                weight = opacity * mask
                delta = candidate - base
                if mode == "MIX":
                    value = base + delta * weight
                elif mode == "MAX":
                    value = base + max(0.0, delta) * weight
                elif mode == "MIN":
                    value = base + min(0.0, delta) * weight
                else:
                    value = base - abs(delta) * weight
                output[z][x] = _finite(value, "Blended elevation")
        return output


def build_region_mask_grid(
    rows, columns, regions, *, width, depth, origin_x=0.0, origin_y=0.0,
    mask_mode="NONE", mask_regions="",
):
    """Rasterize named World Designer polygons as a smooth include/exclude mask."""
    mode = str(mask_mode).upper()
    if mode not in MASK_MODES:
        raise ValueError("Unsupported region mask mode: " + mode)
    if mode == "NONE":
        return None
    from .regions import region_weight, signed_distance_to_polygon, validate_polygon

    names = {
        item.strip().casefold()
        for item in str(mask_regions or "").split(",")
        if item.strip()
    }
    if not names:
        raise ValueError("Choose at least one region name for an Include/Exclude layer mask")
    available = {
        str(region.get("name", "")).casefold(): region
        for region in (regions or ())
        if region.get("polygon")
    }
    missing = names - set(available)
    if missing:
        raise ValueError(
            "Layer mask references missing World Designer region(s): %s"
            % ", ".join(sorted(missing))
        )
    if int(rows) < 2 or int(columns) < 2:
        raise ValueError("Layer mask grids must be at least 2 x 2")
    selected = [
        (
            available[name],
            validate_polygon(available[name]["polygon"]),
            max(0.0, _finite(available[name].get("transition_distance", 0.0), "Region transition distance")),
        )
        for name in sorted(names)
    ]
    rows, columns = int(rows), int(columns)
    width, depth = _finite(width, "World width"), _finite(depth, "World depth")
    origin_x = _finite(origin_x, "World origin X")
    origin_y = _finite(origin_y, "World origin Y")
    if min(width, depth) <= 0:
        raise ValueError("Layer mask world dimensions must be positive")

    try:
        import numpy as np
        x_values = origin_x - width * 0.5 + (
            np.arange(columns, dtype=np.float64) / float(columns - 1)
        ) * width
        y_values = origin_y - depth * 0.5 + (
            np.arange(rows, dtype=np.float64) / float(rows - 1)
        ) * depth
        combined = np.zeros((rows, columns), dtype=np.float32)
        batch_rows = max(8, min(64, 262144 // max(1, columns)))
        for region, polygon, transition in selected:
            for row_start in range(0, rows, batch_rows):
                row_end = min(rows, row_start + batch_rows)
                yy = y_values[row_start:row_end, None]
                xx = x_values[None, :]
                inside = np.zeros((row_end - row_start, columns), dtype=bool)
                minimum_sq = np.full(
                    (row_end - row_start, columns), np.inf, dtype=np.float64
                )
                for index, (x1, y1) in enumerate(polygon):
                    x2, y2 = polygon[(index + 1) % len(polygon)]
                    dx, dy = x2 - x1, y2 - y1
                    length_sq = dx * dx + dy * dy
                    if length_sq > 1.0e-12:
                        amount = np.clip(
                            ((xx - x1) * dx + (yy - y1) * dy) / length_sq,
                            0.0, 1.0,
                        )
                        nearest_x = x1 + amount * dx
                        nearest_y = y1 + amount * dy
                        distance_sq = (xx - nearest_x) ** 2 + (yy - nearest_y) ** 2
                        np.minimum(minimum_sq, distance_sq, out=minimum_sq)
                    crossing_rows = (y1 > yy) != (y2 > yy)
                    if abs(dy) > 1.0e-12:
                        crossing_x = x1 + (yy - y1) * dx / dy
                        inside ^= crossing_rows & (xx < crossing_x)
                signed_distance = np.sqrt(minimum_sq)
                signed_distance = np.where(inside, signed_distance, -signed_distance)
                if transition <= 1.0e-9:
                    weights = (signed_distance >= 0.0).astype(np.float32)
                else:
                    amount = np.clip(
                        (signed_distance + transition) / (2.0 * transition),
                        0.0, 1.0,
                    )
                    weights = (amount * amount * (3.0 - 2.0 * amount)).astype(np.float32)
                np.maximum(
                    combined[row_start:row_end], weights,
                    out=combined[row_start:row_end],
                )
        result = 1.0 - combined if mode == "EXCLUDE" else combined
        return result.astype(np.float32, copy=False)
    except ImportError:
        dx, dy = width / (columns - 1), depth / (rows - 1)
        result = [[0.0] * columns for _ in range(rows)]
        for z in range(rows):
            world_y = origin_y - depth * 0.5 + z * dy
            for x in range(columns):
                world_x = origin_x - width * 0.5 + x * dx
                amount = 0.0
                for region, polygon, transition in selected:
                    distance = signed_distance_to_polygon(
                        world_x, world_y, polygon
                    )
                    amount = max(
                        amount,
                        region_weight(
                            distance,
                            transition,
                        ),
                    )
                result[z][x] = 1.0 - amount if mode == "EXCLUDE" else amount
        return result


def evaluate_layer_stack(layers, handlers, *, mask_builder=None):
    """Run enabled layers in order using handlers that return candidate heightfields.

    The first Base Landmass handler creates the initial absolute field. Every
    subsequent handler receives the current accumulated field and returns a
    candidate field of the same shape. The configured opacity, blend mode and
    region mask are then applied.
    """
    validate_layer_stack(layers)
    current = None
    applied = []
    for index, source in enumerate(layers):
        layer = dict(source)
        kind = str(layer["kind"]).upper()
        if not bool(layer.get("enabled", True)) or float(layer.get("opacity", 1.0)) <= 0.0:
            continue
        handler = handlers.get(kind)
        if handler is None:
            raise ValueError("No terrain evaluator is registered for layer type " + kind)
        candidate = handler(current, layer)
        if candidate is None:
            raise ValueError("Terrain layer %s returned no elevation field" % layer.get("name", kind))
        grid_shape(candidate)
        if current is None:
            current = candidate
            applied.append(layer.get("layer_id", kind))
            continue
        mask = mask_builder(layer) if mask_builder is not None else None
        current = blend_heightfields(
            current, candidate,
            opacity=layer.get("opacity", 1.0),
            blend_mode=layer.get("blend_mode", "MIX"),
            mask_grid=mask,
        )
        applied.append(layer.get("layer_id", kind))
    if current is None:
        raise ValueError("The procedural layer stack did not generate a terrain field")
    return current, tuple(applied)


def evaluate_layer_stack_steps(layers, handlers, *, mask_builder=None):
    """Evaluate layers cooperatively, yielding progress between bounded stages.

    A handler may return a normal heightfield or a generator whose return value
    is the heightfield. The latter allows the base terrain to yield row batches
    to a Blender modal operator while retaining a pure-Python engine boundary.
    """
    validate_layer_stack(layers)
    current = None
    applied = []
    active_layers = [
        dict(source) for source in layers
        if bool(source.get("enabled", True))
        and float(source.get("opacity", 1.0)) > 0.0
    ]
    total = max(1, len(active_layers))
    for index, layer in enumerate(active_layers):
        kind = str(layer["kind"]).upper()
        handler = handlers.get(kind)
        if handler is None:
            raise ValueError("No terrain evaluator is registered for layer type " + kind)
        candidate = handler(current, layer)
        if candidate is None:
            raise ValueError("Terrain layer %s returned no elevation field" % layer.get("name", kind))
        if hasattr(candidate, "__next__"):
            candidate_steps = candidate
            nested_progress_max = 0.0
            while True:
                try:
                    update = next(candidate_steps)
                except StopIteration as completed:
                    candidate = completed.value
                    break
                if isinstance(update, dict) and str(update.get("stage", "")) == "heightfield":
                    yield update
                elif isinstance(update, dict):
                    nested_progress = max(0.0, min(1.0, float(update.get("progress", 0.0))))
                    nested_progress_max = max(nested_progress_max, nested_progress)
                    translated = dict(update)
                    translated["stage"] = "layer"
                    translated["progress"] = (index + nested_progress_max) / float(total)
                    yield translated
                else:
                    yield update
        grid_shape(candidate)
        if current is None:
            current = candidate
        else:
            mask = mask_builder(layer) if mask_builder is not None else None
            current = blend_heightfields(
                current, candidate,
                opacity=layer.get("opacity", 1.0),
                blend_mode=layer.get("blend_mode", "MIX"),
                mask_grid=mask,
            )
        applied.append(layer.get("layer_id", kind))
        yield {
            "stage": "layer",
            "progress": (index + 1) / float(total),
            "message": "Completed %s" % layer.get("name", kind.replace("_", " ").title()),
        }
    if current is None:
        raise ValueError("The procedural layer stack did not generate a terrain field")
    return current, tuple(applied)
