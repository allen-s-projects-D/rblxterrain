# SPDX-License-Identifier: MIT
"""Reference elevation import, geospatial reprojection and world resampling.

SRTM HGT and ESRI ASCII Grid retain lightweight built-in readers. GeoTIFF,
Cloud Optimized GeoTIFF, coordinate reprojection and multi-source mosaics use
the optional Rasterio/GDAL dependency. Rows returned by readers are
north-to-south; the Blender image adapter stores them bottom-to-top so image
pixel coordinates match world +Z.
"""
import math
import os
import re
import struct


def _validate_grid(values, mask, label):
    rows = len(values)
    columns = len(values[0]) if rows else 0
    if rows < 2 or columns < 2 or any(len(row) != columns for row in values):
        raise ValueError("%s must be a rectangular grid of at least 2 x 2" % label)
    if mask is not None and (
        len(mask) != rows or any(len(row) != columns for row in mask)
    ):
        raise ValueError("%s validity mask does not match its elevations" % label)
    try:
        import numpy as np
        array = np.asarray(values, dtype=np.float64)
        if array.shape != (rows, columns):
            raise ValueError("%s must be a rectangular elevation grid" % label)
        if mask is None:
            if not np.isfinite(array).all():
                raise ValueError("%s contains non-finite elevations" % label)
            valid = array
        else:
            mask_array = np.asarray(mask, dtype=np.float64)
            if (
                mask_array.shape != (rows, columns)
                or not np.isfinite(mask_array).all()
                or np.any(mask_array < 0.0) or np.any(mask_array > 1.0)
            ):
                raise ValueError("%s contains an invalid validity mask" % label)
            valid_mask = mask_array > 0.0
            if not valid_mask.any():
                raise ValueError("%s has no valid elevation samples" % label)
            if not np.isfinite(array[valid_mask]).all():
                raise ValueError("%s contains a non-finite valid elevation" % label)
            valid = array[valid_mask]
        return rows, columns, float(valid.min()), float(valid.max())
    except ImportError:
        minimum = float("inf")
        maximum = float("-inf")
        valid_count = 0
        for y, row in enumerate(values):
            for x, value in enumerate(row):
                valid = mask is None or float(mask[y][x]) > 0.0
                if mask is not None:
                    coverage = float(mask[y][x])
                    if not math.isfinite(coverage) or not 0.0 <= coverage <= 1.0:
                        raise ValueError("%s contains an invalid validity mask" % label)
                if valid:
                    numeric = float(value)
                    if not math.isfinite(numeric):
                        raise ValueError("%s contains a non-finite valid elevation" % label)
                    minimum = min(minimum, numeric)
                    maximum = max(maximum, numeric)
                    valid_count += 1
        if not valid_count:
            raise ValueError("%s has no valid elevation samples" % label)
        return rows, columns, minimum, maximum


def _sample_masked(values, mask, x, y):
    rows, columns = len(values), len(values[0])
    if x < 0.0 or y < 0.0 or x > columns - 1 or y > rows - 1:
        return 0.0, 0.0
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    x1, y1 = min(columns - 1, x0 + 1), min(rows - 1, y0 + 1)
    tx, ty = x - x0, y - y0
    weighted, coverage = 0.0, 0.0
    for ix, iy, weight in (
        (x0, y0, (1.0 - tx) * (1.0 - ty)),
        (x1, y0, tx * (1.0 - ty)),
        (x0, y1, (1.0 - tx) * ty),
        (x1, y1, tx * ty),
    ):
        valid = 1.0 if mask is None else max(0.0, min(1.0, float(mask[iy][ix])))
        contribution = weight * valid
        if contribution > 0.0:
            weighted += float(values[iy][ix]) * contribution
            coverage += contribution
    return (weighted / coverage, coverage) if coverage > 1e-12 else (0.0, 0.0)


def downsample_reference_grid(values, valid_mask=None, max_dimension=2048):
    """Downsample a DEM while preserving its full extent and valid-data mask."""
    rows, columns, _minimum, _maximum = _validate_grid(
        values, valid_mask, "Reference elevation"
    )
    limit = int(max_dimension)
    if limit < 3:
        raise ValueError("Reference image maximum dimension must be at least 3")
    if max(rows, columns) <= limit:
        copied_mask = (
            [[1.0] * columns for _ in range(rows)]
            if valid_mask is None else [
                [float(value) for value in row]
                for row in valid_mask
            ]
        )
        copied_values = [
            [
                float(values[y][x]) if copied_mask[y][x] > 0.0 else 0.0
                for x in range(columns)
            ]
            for y in range(rows)
        ]
        return copied_values, copied_mask
    scale = (max(rows, columns) - 1.0) / (limit - 1.0)
    out_rows = max(3, int(math.ceil((rows - 1) / scale)) + 1)
    out_columns = max(3, int(math.ceil((columns - 1) / scale)) + 1)
    try:
        import numpy as np
        source = np.asarray(values, dtype=np.float64)
        mask = (
            np.ones((rows, columns), dtype=np.float64)
            if valid_mask is None else np.asarray(valid_mask, dtype=np.float64)
        )
        source = np.where(mask > 0.0, source, 0.0)
        x = np.linspace(0.0, columns - 1.0, out_columns, dtype=np.float64)
        y = np.linspace(0.0, rows - 1.0, out_rows, dtype=np.float64)
        xx, yy = np.meshgrid(x, y)
        x0 = np.floor(xx).astype(np.int64)
        y0 = np.floor(yy).astype(np.int64)
        x1 = np.minimum(columns - 1, x0 + 1)
        y1 = np.minimum(rows - 1, y0 + 1)
        tx, ty = xx - x0, yy - y0
        weighted = np.zeros((out_rows, out_columns), dtype=np.float64)
        coverage = np.zeros_like(weighted)
        for ix, iy, weight in (
            (x0, y0, (1.0 - tx) * (1.0 - ty)),
            (x1, y0, tx * (1.0 - ty)),
            (x0, y1, (1.0 - tx) * ty),
            (x1, y1, tx * ty),
        ):
            contribution = weight * mask[iy, ix]
            weighted += source[iy, ix] * contribution
            coverage += contribution
        sampled = np.divide(
            weighted, coverage, out=np.zeros_like(weighted), where=coverage > 1e-12
        )
        return sampled.astype(np.float32), np.clip(coverage, 0.0, 1.0).astype(np.float32)
    except ImportError:
        sampled, sampled_mask = [], []
        for y in range(out_rows):
            source_y = y * (rows - 1) / float(out_rows - 1)
            value_row, mask_row = [], []
            for x in range(out_columns):
                source_x = x * (columns - 1) / float(out_columns - 1)
                value, coverage = _sample_masked(values, valid_mask, source_x, source_y)
                value_row.append(value)
                mask_row.append(coverage)
            sampled.append(value_row)
            sampled_mask.append(mask_row)
        return sampled, sampled_mask


def read_srtm_hgt(
    filepath,
    *,
    vertical_units_to_studs=1.0,
    horizontal_units_to_studs=(1.0 / 0.28),
    default_cell_spacing_m=30.0,
    max_dimension=2048,
):
    """Read a big-endian signed 16-bit square SRTM HGT file.

    Standard 1201-sample tiles default to 90 m spacing and 3601-sample tiles
    to 30 m spacing. Other square dimensions use the caller-supplied spacing.
    HGT values are metres above sea level and -32768 is treated as NoData.
    """
    vertical_scale = float(vertical_units_to_studs)
    fallback_spacing = float(default_cell_spacing_m)
    if not math.isfinite(vertical_scale) or vertical_scale <= 0.0:
        raise ValueError("DEM vertical unit scale must be finite and positive")
    horizontal_scale = float(horizontal_units_to_studs)
    if not math.isfinite(horizontal_scale) or horizontal_scale <= 0.0:
        raise ValueError("DEM horizontal unit scale must be finite and positive")
    if not math.isfinite(fallback_spacing) or fallback_spacing <= 0.0:
        raise ValueError("SRTM fallback cell spacing must be finite and positive")
    with open(filepath, "rb") as stream:
        raw = stream.read()
    if len(raw) < 18 or len(raw) % 2:
        raise ValueError("SRTM HGT file has an invalid or truncated byte length")
    sample_count = len(raw) // 2
    side = math.isqrt(sample_count)
    if side * side != sample_count or side < 3:
        raise ValueError("SRTM HGT file must contain a square grid of signed 16-bit samples")
    if side == 1201:
        spacing_m = 90.0
    elif side == 3601:
        spacing_m = 30.0
    else:
        spacing_m = fallback_spacing

    values, mask = [], []
    row_bytes = side * 2
    for y in range(side):
        samples = struct.unpack_from(">%dh" % side, raw, y * row_bytes)
        value_row, mask_row = [], []
        for sample in samples:
            valid = sample != -32768
            value_row.append(float(sample) * vertical_scale if valid else 0.0)
            mask_row.append(1.0 if valid else 0.0)
        values.append(value_row)
        mask.append(mask_row)
    original_rows, original_columns = side, side
    values, mask = downsample_reference_grid(values, mask, max_dimension)
    _rows, _columns, minimum, maximum = _validate_grid(values, mask, "SRTM HGT")
    name = os.path.basename(filepath)
    tile = re.match(r"^([NS])(\d{2})([EW])(\d{3})\.HGT$", name, re.IGNORECASE)
    tile_name = None
    if tile:
        tile_name = "%s%s%s%s" % (
            tile.group(1).upper(), tile.group(2),
            tile.group(3).upper(), tile.group(4),
        )
    horizontal_spacing_studs = spacing_m * horizontal_scale
    return {
        "values": values,
        "valid_mask": mask,
        "minimum_elevation": minimum,
        "maximum_elevation": maximum,
        "rows": len(values),
        "columns": len(values[0]),
        "original_rows": original_rows,
        "original_columns": original_columns,
        "cell_spacing_studs": horizontal_spacing_studs,
        "source_format": "SRTM HGT",
        "source_tile": tile_name,
        "metadata": {"cell_spacing_metres": spacing_m},
    }


def read_esri_ascii_grid(
    filepath,
    *,
    horizontal_units_to_studs=1.0,
    vertical_units_to_studs=1.0,
    max_dimension=2048,
):
    """Read an ESRI ASCII Grid DEM with optional NoData values."""
    horizontal_scale = float(horizontal_units_to_studs)
    vertical_scale = float(vertical_units_to_studs)
    if (
        not math.isfinite(horizontal_scale) or horizontal_scale <= 0.0
        or not math.isfinite(vertical_scale) or vertical_scale <= 0.0
    ):
        raise ValueError("DEM horizontal and vertical unit scales must be finite and positive")

    required = {"ncols", "nrows", "cellsize"}
    header = {}
    data_lines = []
    with open(filepath, "r", encoding="utf-8-sig") as stream:
        for line in stream:
            tokens = line.strip().split()
            if not tokens:
                continue
            key = tokens[0].casefold()
            if key in {
                "ncols", "nrows", "xllcorner", "yllcorner",
                "xllcenter", "yllcenter", "cellsize", "nodata_value",
            } and len(tokens) >= 2:
                if key in header:
                    raise ValueError("ESRI ASCII Grid contains a duplicate %s header" % key)
                try:
                    header[key] = float(tokens[1])
                except ValueError:
                    raise ValueError("ESRI ASCII Grid has an invalid %s header value" % key)
            else:
                data_lines.append(line)
                break
        if not required.issubset(header):
            raise ValueError("ESRI ASCII Grid is missing ncols, nrows or cellsize")
        if not (("xllcorner" in header or "xllcenter" in header)
                and ("yllcorner" in header or "yllcenter" in header)):
            raise ValueError("ESRI ASCII Grid needs lower-left X and Y coordinates")
        ncols, nrows = int(header["ncols"]), int(header["nrows"])
        if (
            ncols < 3 or nrows < 3
            or header["ncols"] != ncols or header["nrows"] != nrows
            or ncols * nrows > 50000000
        ):
            raise ValueError("ESRI ASCII Grid dimensions are invalid or exceed the 50-million-cell import limit")
        cellsize = float(header["cellsize"])
        if not math.isfinite(cellsize) or cellsize <= 0.0:
            raise ValueError("ESRI ASCII Grid cellsize must be finite and positive")
        nodata = float(header.get("nodata_value", -9999.0))
        for key in ("xllcorner", "xllcenter", "yllcorner", "yllcenter"):
            if key in header and not math.isfinite(header[key]):
                raise ValueError("ESRI ASCII Grid has a non-finite %s header value" % key)
        if not math.isfinite(nodata):
            raise ValueError("ESRI ASCII Grid NoData value must be finite")
        tokens = data_lines
        for line in stream:
            tokens.append(line)
        numbers = []
        for line in tokens:
            for token in line.split():
                try:
                    numbers.append(float(token))
                except ValueError:
                    raise ValueError("ESRI ASCII Grid contains a non-numeric elevation sample")
                if len(numbers) > ncols * nrows:
                    raise ValueError("ESRI ASCII Grid contains more samples than its header declares")
        if len(numbers) != ncols * nrows:
            raise ValueError(
                "ESRI ASCII Grid sample count mismatch: expected %d, found %d"
                % (ncols * nrows, len(numbers))
            )

    values, mask = [], []
    for y in range(nrows):
        value_row, mask_row = [], []
        for x in range(ncols):
            value = numbers[y * ncols + x]
            valid = math.isfinite(value) and value != nodata
            value_row.append(value * vertical_scale if valid else 0.0)
            mask_row.append(1.0 if valid else 0.0)
        values.append(value_row)
        mask.append(mask_row)
    original_rows, original_columns = nrows, ncols
    values, mask = downsample_reference_grid(values, mask, max_dimension)
    _rows, _columns, minimum, maximum = _validate_grid(values, mask, "ESRI ASCII Grid")
    return {
        "values": values,
        "valid_mask": mask,
        "minimum_elevation": minimum,
        "maximum_elevation": maximum,
        "rows": len(values),
        "columns": len(values[0]),
        "original_rows": original_rows,
        "original_columns": original_columns,
        "cell_spacing_studs": cellsize * horizontal_scale,
        "source_format": "ESRI ASCII Grid",
        "source_tile": None,
        "metadata": {
            "cellsize": cellsize,
            "xllcorner": header.get("xllcorner"),
            "yllcorner": header.get("yllcorner"),
            "xllcenter": header.get("xllcenter"),
            "yllcenter": header.get("yllcenter"),
            "nodata_value": nodata,
        },
    }


def sample_reference_to_target(
    normalized_values,
    valid_mask,
    *,
    source_origin_x,
    source_origin_z,
    source_width_studs,
    source_depth_studs,
    target_rows,
    target_columns,
    target_origin_x,
    target_origin_z,
    target_width_studs,
    target_depth_studs,
    height_scale=1.0,
    offset_normalized=0.0,
):
    """Resample a south-to-north normalized reference image onto a world grid.

    The returned coverage is zero outside the DEM or across NoData areas and
    smoothly fades partially covered bilinear neighborhoods.
    """
    src_rows, src_columns, _minimum, _maximum = _validate_grid(
        normalized_values, valid_mask, "Reference image"
    )
    rows, columns = int(target_rows), int(target_columns)
    ox, oz = float(source_origin_x), float(source_origin_z)
    sw, sd = float(source_width_studs), float(source_depth_studs)
    tox, toz = float(target_origin_x), float(target_origin_z)
    tw, td = float(target_width_studs), float(target_depth_studs)
    scale, offset = float(height_scale), float(offset_normalized)
    values_to_check = (ox, oz, sw, sd, tox, toz, tw, td, scale, offset)
    if not all(math.isfinite(value) for value in values_to_check):
        raise ValueError("Reference placement and scale values must be finite")
    if min(sw, sd, tw, td) <= 0.0 or scale <= 0.0:
        raise ValueError("Reference and target extents and height scale must be positive")
    if rows < 2 or columns < 2:
        raise ValueError("Reference target grid must be at least 2 x 2")

    try:
        import numpy as np
        source = np.asarray(normalized_values, dtype=np.float64)
        mask = np.asarray(valid_mask, dtype=np.float64)
        if not np.isfinite(mask).all():
            raise ValueError("Reference validity mask contains non-finite samples")
        if np.any(mask < 0.0) or np.any(mask > 1.0):
            raise ValueError("Reference validity values must be between zero and one")
        valid_source = mask > 0.0
        if not np.isfinite(source[valid_source]).all():
            raise ValueError("Reference image contains a non-finite valid elevation sample")
        world_x = tox - tw * 0.5 + np.linspace(0.0, 1.0, columns) * tw
        world_z = toz - td * 0.5 + np.linspace(0.0, 1.0, rows) * td
        xx, zz = np.meshgrid(world_x, world_z)
        px = (xx - (ox - sw * 0.5)) / sw * (src_columns - 1)
        py = (zz - (oz - sd * 0.5)) / sd * (src_rows - 1)
        inside = (px >= 0.0) & (px <= src_columns - 1) & (py >= 0.0) & (py <= src_rows - 1)
        x0 = np.clip(np.floor(px).astype(np.int64), 0, src_columns - 1)
        y0 = np.clip(np.floor(py).astype(np.int64), 0, src_rows - 1)
        x1 = np.minimum(src_columns - 1, x0 + 1)
        y1 = np.minimum(src_rows - 1, y0 + 1)
        tx = np.clip(px - x0, 0.0, 1.0)
        ty = np.clip(py - y0, 0.0, 1.0)
        safe_source = np.where(mask > 0.0, source, 0.0)
        weighted = np.zeros((rows, columns), dtype=np.float64)
        coverage = np.zeros((rows, columns), dtype=np.float64)
        for ix, iy, weight in (
            (x0, y0, (1.0 - tx) * (1.0 - ty)),
            (x1, y0, tx * (1.0 - ty)),
            (x0, y1, (1.0 - tx) * ty),
            (x1, y1, tx * ty),
        ):
            contribution = weight * mask[iy, ix] * inside
            weighted += safe_source[iy, ix] * contribution
            coverage += contribution
        sampled = np.divide(
            weighted, coverage, out=np.zeros_like(weighted), where=coverage > 1e-12
        )
        sampled = (sampled - 0.5) * scale + 0.5 + offset
        sampled = np.where(coverage > 1e-12, sampled, 0.0)
        return sampled.astype(np.float32), np.clip(coverage, 0.0, 1.0).astype(np.float32)
    except ImportError:
        sampled, coverage = [], []
        for y in range(rows):
            world_z = toz - td * 0.5 + y * td / float(rows - 1)
            row, mask_row = [], []
            for x in range(columns):
                world_x = tox - tw * 0.5 + x * tw / float(columns - 1)
                px = (world_x - (ox - sw * 0.5)) / sw * (src_columns - 1)
                py = (world_z - (oz - sd * 0.5)) / sd * (src_rows - 1)
                value, valid = _sample_masked(normalized_values, valid_mask, px, py)
                row.append((value - 0.5) * scale + 0.5 + offset if valid > 0.0 else 0.0)
                mask_row.append(max(0.0, min(1.0, valid)))
            sampled.append(row)
            coverage.append(mask_row)
        return sampled, coverage


def blend_reference_heightfield(base_grid, reference_grid, coverage_grid, strength=1.0):
    """Blend a sampled reference field into the procedural heightfield."""
    rows, columns, _minimum, _maximum = _validate_grid(base_grid, None, "Procedural heightfield")
    if (
        len(reference_grid) != rows or len(coverage_grid) != rows
        or any(len(row) != columns for row in reference_grid)
        or any(len(row) != columns for row in coverage_grid)
    ):
        raise ValueError("Reference elevation and coverage must match the procedural grid")
    amount = float(strength)
    if not math.isfinite(amount) or not 0.0 <= amount <= 1.0:
        raise ValueError("Reference blend strength must be between zero and one")
    _validate_grid(reference_grid, None, "Reference elevation blend")
    _validate_grid(coverage_grid, None, "Reference coverage")
    try:
        import numpy as np
        base = np.asarray(base_grid, dtype=np.float64)
        reference = np.asarray(reference_grid, dtype=np.float64)
        coverage = np.asarray(coverage_grid, dtype=np.float64)
        if np.any(coverage < 0.0) or np.any(coverage > 1.0):
            raise ValueError("Reference coverage must be between zero and one")
        result = base + (reference - base) * (np.clip(coverage, 0.0, 1.0) * amount)
        if isinstance(base_grid, np.ndarray):
            return result.astype(base_grid.dtype, copy=False)
        return result.tolist()
    except ImportError:
        result = []
        for y in range(rows):
            row = []
            for x in range(columns):
                coverage = float(coverage_grid[y][x])
                if not 0.0 <= coverage <= 1.0:
                    raise ValueError("Reference coverage must be between zero and one")
                weight = amount * coverage
                row.append(
                    float(base_grid[y][x])
                    + (float(reference_grid[y][x]) - float(base_grid[y][x])) * weight
                )
            result.append(row)
        return result

def _automatic_projected_crs(datasets, source_crs_values):
    """Choose a local projected CRS when a mosaic spans geographic sources."""
    from rasterio.warp import transform_bounds
    geographic = []
    for dataset, source_crs in zip(datasets, source_crs_values):
        geographic.append(transform_bounds(
            source_crs, "EPSG:4326", *dataset.bounds, densify_pts=21
        ))
    west = min(item[0] for item in geographic)
    south = min(item[1] for item in geographic)
    east = max(item[2] for item in geographic)
    north = max(item[3] for item in geographic)
    longitude = (west + east) * 0.5
    latitude = (south + north) * 0.5
    if not -180.0 <= longitude <= 180.0 or not -90.0 <= latitude <= 90.0:
        raise ValueError("Raster bounds could not be converted to valid longitude/latitude")
    if latitude >= 84.0:
        return "EPSG:3413"
    if latitude <= -80.0:
        return "EPSG:3031"
    zone = max(1, min(60, int(math.floor((longitude + 180.0) / 6.0)) + 1))
    return "EPSG:%d" % ((32600 if latitude >= 0.0 else 32700) + zone)


def _scaled_first_merge_method(scales, offsets):
    """Build a Rasterio merge callback that applies each source band's physical
    scale/offset while preserving the existing first-valid-source precedence.
    """
    import numpy as np

    scales = tuple(float(value) for value in scales)
    offsets = tuple(float(value) for value in offsets)
    if not scales or len(scales) != len(offsets):
        raise ValueError("Raster band scale and offset lists must have matching entries")
    if not all(math.isfinite(value) for value in scales + offsets):
        raise ValueError("Raster band scale/offset metadata must be finite")

    def copy_scaled_first(merged_data, new_data, merged_mask, new_mask,
                          index=0, **_kwargs):
        source_index = int(index)
        if source_index < 0 or source_index >= len(scales):
            raise ValueError("Raster merge returned an invalid source index")
        copy_mask = np.empty_like(merged_mask, dtype=bool)
        np.logical_not(new_mask, out=copy_mask)
        np.logical_and(merged_mask, copy_mask, out=copy_mask)
        scaled_data = new_data * scales[source_index] + offsets[source_index]
        np.copyto(merged_data, scaled_data, where=copy_mask, casting="unsafe")

    return copy_scaled_first


def _has_vertical_axis(crs):
    """Return True for a 3D CRS whose final axis represents height."""
    axes = getattr(crs, "axis_info", ()) or ()
    return len(axes) >= 3 and any(
        str(getattr(axis, "direction", "")).casefold() in ("up", "down")
        for axis in axes[2:]
    )


def _vertical_crs_components(source_crs):
    """Return a source's 2D horizontal CRS and any embedded vertical CRS."""
    try:
        from pyproj import CRS
    except ImportError as exc:
        raise RuntimeError(
            "Geospatial CRS inspection and vertical datum conversion require pyproj. "
            "Install requirements-geospatial.txt into Blender's bundled Python environment."
        ) from exc

    parsed = CRS.from_wkt(source_crs.to_wkt()) if hasattr(source_crs, "to_wkt") else CRS.from_user_input(source_crs)
    embedded_vertical = None
    if parsed.is_compound:
        components = parsed.sub_crs_list
        horizontal = next(
            (component for component in components
             if component.is_projected or component.is_geographic),
            None,
        )
        embedded_vertical = next(
            (component for component in components if component.is_vertical),
            None,
        )
        if horizontal is None:
            raise ValueError("Compound source CRS has no projected or geographic horizontal component")
    else:
        horizontal = parsed.to_2d() if _has_vertical_axis(parsed) else parsed
    return horizontal, embedded_vertical, parsed


def _build_vertical_datum_transformer(source_crs, source_vertical_crs, target_vertical_crs):
    """Create a strict PROJ transformation that changes height datum only.

    The source horizontal CRS is retained on both sides of the compound CRS.
    Horizontal reprojection is still performed separately by Rasterio's VRT.
    """
    horizontal, embedded_vertical, parsed_source = _vertical_crs_components(source_crs)
    if not target_vertical_crs:
        if source_vertical_crs:
            raise ValueError("Set Target Vertical CRS when Source Vertical CRS is specified")
        return horizontal, embedded_vertical, None, None

    try:
        from pyproj import CRS
        from pyproj.crs import CompoundCRS
        from pyproj.transformer import TransformerGroup
        import warnings

        target_vertical = CRS.from_user_input(target_vertical_crs)
        if not target_vertical.is_vertical:
            raise ValueError("Target Vertical CRS must identify a vertical datum (for example EPSG:5703 or EPSG:5773)")
        explicit_source_vertical = (
            CRS.from_user_input(source_vertical_crs)
            if source_vertical_crs else None
        )
        if explicit_source_vertical is not None and not explicit_source_vertical.is_vertical:
            raise ValueError("Source Vertical CRS must identify a vertical datum (for example EPSG:5703 or EPSG:5773)")

        if parsed_source.is_compound or _has_vertical_axis(parsed_source):
            if explicit_source_vertical is not None and embedded_vertical is not None:
                if not explicit_source_vertical.equals(embedded_vertical):
                    raise ValueError(
                        "The raster's embedded vertical CRS conflicts with the supplied Source Vertical CRS"
                    )
            source_compound = parsed_source
            source_vertical = embedded_vertical or parsed_source
        else:
            source_vertical = explicit_source_vertical
            if source_vertical is None:
                raise ValueError(
                    "A target vertical datum was selected, but the raster has no embedded vertical CRS. "
                    "Set Source Vertical CRS explicitly."
                )
            source_compound = CompoundCRS(
                "%s + %s" % (horizontal.name, source_vertical.name),
                components=[horizontal, source_vertical],
            )

        target_compound = CompoundCRS(
            "%s + %s" % (horizontal.name, target_vertical.name),
            components=[horizontal, target_vertical],
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            group = TransformerGroup(
                source_compound, target_compound,
                always_xy=True, allow_ballpark=False,
            )
        if not group.transformers or not group.best_available:
            missing = sorted({
                str(grid.short_name)
                for operation in group.unavailable_operations
                for grid in operation.grids
                if not grid.available
            })
            suffix = (
                " Missing PROJ grid(s): %s. Install the listed grid files or enable an available PROJ network/grid source."
                % ", ".join(missing)
                if missing else
                " No non-ballpark coordinate operation is available for this source/target pair."
            )
            raise ValueError(
                "The requested vertical datum transformation is unavailable." + suffix
            )
        transformer = group.transformers[0]
        return horizontal, source_vertical, transformer, {
            "source_vertical_crs": source_vertical.to_string(),
            "target_vertical_crs": target_vertical.to_string(),
            "operation": transformer.description,
            "operation_accuracy_m": (
                float(transformer.accuracy)
                if transformer.accuracy is not None and transformer.accuracy >= 0
                else None
            ),
        }
    except ImportError as exc:
        raise RuntimeError(
            "Vertical datum conversion requires pyproj >= 3.6. Install requirements-geospatial.txt "
            "into Blender's Python environment."
        ) from exc
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Could not construct vertical datum transformation: %s" % exc) from exc


def _write_vertical_transformed_raster(
    dataset, memory_file, horizontal_crs, transformer,
    scale, offset, numpy_module, rasterio_module,
):
    """Apply band scale/offset and a vertical datum operation in bounded windows."""
    height, width = int(dataset.height), int(dataset.width)
    transform = dataset.transform
    target = memory_file.open(
        driver="GTiff", width=width, height=height, count=1,
        dtype="float32", crs=horizontal_crs.to_wkt(),
        transform=transform, nodata=float("nan"),
    )
    block_rows = 256
    for row_start in range(0, height, block_rows):
        row_stop = min(height, row_start + block_rows)
        window = rasterio_module.windows.Window(
            0, row_start, width, row_stop - row_start
        )
        masked = dataset.read(1, window=window, masked=True)
        values = numpy_module.asarray(
            masked.filled(numpy_module.nan), dtype=numpy_module.float64
        )
        valid = (
            numpy_module.isfinite(values)
            & ~numpy_module.ma.getmaskarray(masked)
        )
        values[valid] = values[valid] * float(scale) + float(offset)
        if valid.any():
            rows = numpy_module.arange(row_start, row_stop, dtype=numpy_module.float64)[:, None]
            columns = numpy_module.arange(width, dtype=numpy_module.float64)[None, :]
            x = (
                float(transform.c)
                + (columns + 0.5) * float(transform.a)
                + (rows + 0.5) * float(transform.b)
            )
            y = (
                float(transform.f)
                + (columns + 0.5) * float(transform.d)
                + (rows + 0.5) * float(transform.e)
            )
            try:
                _, _, converted = transformer.transform(
                    numpy_module.broadcast_to(x, values.shape)[valid],
                    numpy_module.broadcast_to(y, values.shape)[valid],
                    values[valid],
                    errcheck=True,
                )
            except Exception as exc:
                target.close()
                raise ValueError(
                    "Vertical datum conversion failed for %s. Check source coverage, target datum, "
                    "and installed PROJ geoid grids: %s"
                    % (os.path.basename(dataset.name or "DEM"), exc)
                ) from exc
            converted = numpy_module.asarray(converted, dtype=numpy_module.float64)
            if not numpy_module.isfinite(converted).all():
                target.close()
                raise ValueError(
                    "Vertical datum conversion produced non-finite elevations; the selected grid "
                    "may not cover the source raster."
                )
            values[valid] = converted
        values[~valid] = numpy_module.nan
        target.write(values.astype(numpy_module.float32), 1, window=window)
    return target


def read_geospatial_dem_sources(
    filepaths,
    *,
    source_crs=None,
    target_crs=None,
    source_vertical_crs=None,
    target_vertical_crs=None,
    horizontal_units_to_studs=(1.0 / 0.28),
    vertical_units_to_studs=(1.0 / 0.28),
    max_dimension=2048,
):
    """Read, reproject and mosaic georeferenced raster elevation sources.

    GeoTIFF and Cloud Optimized GeoTIFF use GDAL/rasterio. HGT sources retain
    their standard geographic georeferencing. Sources without embedded CRS
    (commonly ESRI ASCII Grid) must be assigned source_crs by the caller.
    Output is north-to-south and locally centered in the Blender world.
    """
    paths = [os.fspath(path) for path in filepaths if os.fspath(path)]
    if not paths:
        raise ValueError("Select at least one DEM source")
    if len(paths) > 128:
        raise ValueError("A DEM mosaic is limited to 128 source files")
    horizontal_scale = float(horizontal_units_to_studs)
    vertical_scale = float(vertical_units_to_studs)
    limit = int(max_dimension)
    if (
        not math.isfinite(horizontal_scale) or horizontal_scale <= 0.0
        or not math.isfinite(vertical_scale) or vertical_scale <= 0.0
    ):
        raise ValueError("DEM horizontal and vertical unit scales must be finite and positive")
    if limit < 3 or limit > 8192:
        raise ValueError("DEM mosaic maximum dimension must be from 3 to 8192")
    try:
        import numpy as np
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.merge import merge
        from rasterio.vrt import WarpedVRT
        from rasterio.crs import CRS
        from rasterio.warp import transform_bounds
    except ImportError as exc:
        raise RuntimeError(
            "GeoTIFF/COG, reprojection and multi-file mosaics require rasterio. "
            "Install rasterio into Blender's Python; single-file HGT/ASC import remains available."
        ) from exc

    datasets = []
    warp_datasets = []
    virtual_datasets = []
    vertical_memory_files = []
    try:
        source_crs_values = []
        source_band_scales = []
        source_band_offsets = []
        source_vertical_values = []
        vertical_operations = []
        fingerprints = []
        for path in paths:
            open_path = path
            if path.lower().startswith(("https://", "http://")):
                open_path = "/vsicurl/" + path
            dataset = rasterio.open(open_path)
            datasets.append(dataset)
            ext = os.path.splitext(path.split("?", 1)[0])[1].casefold()
            assigned_crs = dataset.crs
            if assigned_crs is None and ext == ".hgt":
                assigned_crs = CRS.from_string("EPSG:4326")
            if assigned_crs is None and source_crs:
                try:
                    assigned_crs = CRS.from_user_input(source_crs)
                except Exception as exc:
                    raise ValueError("Source CRS is invalid: %s" % exc)
            if assigned_crs is None:
                raise ValueError(
                    "%s has no embedded CRS. Set Source CRS (for example EPSG:32615)."
                    % os.path.basename(path)
                )
            if dataset.count < 1:
                raise ValueError("%s contains no elevation band" % os.path.basename(path))
            horizontal_pyproj_crs, embedded_vertical, parsed_source_crs = (
                _vertical_crs_components(assigned_crs)
            )
            horizontal_rasterio_crs = CRS.from_wkt(horizontal_pyproj_crs.to_wkt())
            scale_values = dataset.scales
            offset_values = dataset.offsets
            band_scale = float(
                scale_values[0] if scale_values and scale_values[0] is not None else 1.0
            )
            band_offset = float(
                offset_values[0] if offset_values and offset_values[0] is not None else 0.0
            )
            if not math.isfinite(band_scale) or not math.isfinite(band_offset):
                raise ValueError(
                    "%s has non-finite elevation band scale/offset metadata."
                    % os.path.basename(path)
                )
            transformer = None
            vertical_info = None
            if target_vertical_crs:
                _, source_vertical, transformer, vertical_info = (
                    _build_vertical_datum_transformer(
                        assigned_crs, source_vertical_crs, target_vertical_crs
                    )
                )
                vertical_memory = None
                from rasterio.io import MemoryFile
                vertical_memory = MemoryFile()
                vertical_memory_files.append(vertical_memory)
                transformed_dataset = _write_vertical_transformed_raster(
                    dataset, vertical_memory, horizontal_pyproj_crs,
                    transformer, band_scale, band_offset, np, rasterio,
                )
                warp_datasets.append(transformed_dataset)
                # Scale/offset is already applied before the 3D coordinate operation.
                source_band_scales.append(1.0)
                source_band_offsets.append(0.0)
                source_vertical_values.append(vertical_info["source_vertical_crs"])
                vertical_operations.append(vertical_info)
            else:
                warp_datasets.append(dataset)
                source_band_scales.append(band_scale)
                source_band_offsets.append(band_offset)
                source_vertical_values.append(
                    embedded_vertical.to_string() if embedded_vertical is not None
                    else ("ELLIPSOIDAL" if _has_vertical_axis(parsed_source_crs) else None)
                )
                vertical_operations.append(None)
            source_crs_values.append(horizontal_rasterio_crs)
            try:
                checksum = dataset.checksum(1)
            except Exception:
                checksum = None
            nodata = dataset.nodata
            if nodata is not None and not math.isfinite(float(nodata)):
                nodata = None
            fingerprints.append({
                "path": path,
                "checksum": checksum,
                "crs": assigned_crs.to_string(),
                "horizontal_crs": horizontal_pyproj_crs.to_string(),
                "vertical_crs": (
                    vertical_info["source_vertical_crs"]
                    if vertical_info else
                    (embedded_vertical.to_string() if embedded_vertical is not None else None)
                ),
                "bounds": [float(value) for value in dataset.bounds],
                "width": int(dataset.width),
                "height": int(dataset.height),
                "nodata": nodata,
                "band_scale": band_scale,
                "band_offset": band_offset,
            })

        if not target_vertical_crs:
            known_verticals = {value for value in source_vertical_values if value}
            if len(known_verticals) > 1 or (
                known_verticals and any(value is None for value in source_vertical_values)
            ):
                raise ValueError(
                    "DEM sources use different or incomplete vertical datum metadata. "
                    "Set a Target Vertical CRS and provide Source Vertical CRS for sources "
                    "without an embedded vertical component."
                )

        if target_crs:
            try:
                destination_crs = CRS.from_user_input(target_crs)
            except Exception as exc:
                raise ValueError("Target CRS is invalid: %s" % exc)
        elif all(
            source_crs_values[0] == item and item.is_projected
            for item in source_crs_values
        ):
            destination_crs = source_crs_values[0]
        else:
            destination_crs = CRS.from_user_input(
                _automatic_projected_crs(datasets, source_crs_values)
            )
        if not destination_crs.is_projected:
            raise ValueError(
                "Target CRS must be projected, not longitude/latitude. "
                "Leave it blank for automatic local UTM selection or enter a projected EPSG code."
            )

        transformed_bounds = [
            transform_bounds(
                source_crs, destination_crs, *dataset.bounds, densify_pts=21
            )
            for dataset, source_crs in zip(datasets, source_crs_values)
        ]
        left = min(item[0] for item in transformed_bounds)
        bottom = min(item[1] for item in transformed_bounds)
        right = max(item[2] for item in transformed_bounds)
        top = max(item[3] for item in transformed_bounds)
        width_units, height_units = right - left, top - bottom
        if (
            not all(math.isfinite(value) for value in (left, bottom, right, top))
            or width_units <= 0.0 or height_units <= 0.0
        ):
            raise ValueError("DEM sources have invalid or empty projected bounds")

        for dataset, source_crs in zip(warp_datasets, source_crs_values):
            virtual_datasets.append(WarpedVRT(
                dataset, src_crs=source_crs, crs=destination_crs,
                resampling=Resampling.bilinear,
            ))
        native_resolution_x = min(
            abs(float(vrt.transform.a)) for vrt in virtual_datasets
        )
        native_resolution_y = min(
            abs(float(vrt.transform.e)) for vrt in virtual_datasets
        )
        if (
            not math.isfinite(native_resolution_x)
            or not math.isfinite(native_resolution_y)
            or native_resolution_x <= 0.0
            or native_resolution_y <= 0.0
        ):
            raise ValueError("Could not determine a valid projected DEM resolution")
        # Preserve projected X/Y pixel scales independently. Geographic
        # rasters naturally have anisotropic ground spacing after projection,
        # and forcing square pixels can collapse a small raster below 3 rows.
        output_resolution_x = max(
            native_resolution_x, width_units / float(limit - 1)
        )
        output_resolution_y = max(
            native_resolution_y, height_units / float(limit - 1)
        )
        mosaic, transform = merge(
            virtual_datasets,
            bounds=(left, bottom, right, top),
            res=(output_resolution_x, output_resolution_y),
            nodata=float("nan"),
            dtype="float32",
            method=_scaled_first_merge_method(
                source_band_scales, source_band_offsets
            ),
            resampling=Resampling.bilinear,
            masked=True,
        )
        if mosaic.ndim != 3 or mosaic.shape[0] < 1:
            raise ValueError("Raster mosaic did not produce an elevation band")
        raster_band = mosaic[0]
        band = np.asarray(raster_band.filled(np.nan), dtype=np.float64)
        valid = np.isfinite(band) & ~np.ma.getmaskarray(raster_band)
        if band.ndim != 2 or min(band.shape) < 2:
            raise ValueError(
                "Projected DEM mosaic is smaller than 2 x 2 samples (%s)"
                % (tuple(band.shape),)
            )
        if not valid.any():
            raise ValueError(
                "Projected DEM mosaic contains no valid elevation samples (%s)"
                % (tuple(band.shape),)
            )
        band *= vertical_scale
        band[~valid] = 0.0
        minimum = float(band[valid].min())
        maximum = float(band[valid].max())
        values, mask = downsample_reference_grid(
            band, valid.astype(np.float32), max_dimension=limit
        )
        rows, columns = len(values), len(values[0])
        # Keep the projected source-grid sample spacing, not the spacing
        # after reference-grid downsampling. The importer uses the original
        # dimensions with this spacing to reconstruct the footprint.
        cell_x_studs = abs(float(transform.a)) * horizontal_scale
        cell_y_studs = abs(float(transform.e)) * horizontal_scale
        if not all(math.isfinite(value) and value > 0.0 for value in (cell_x_studs, cell_y_studs)):
            raise ValueError("Projected DEM has invalid world sample spacing")
        return {
            "values": values,
            "valid_mask": mask,
            "minimum_elevation": minimum,
            "maximum_elevation": maximum,
            "rows": rows,
            "columns": columns,
            "original_rows": int(mosaic.shape[1]),
            "original_columns": int(mosaic.shape[2]),
            "cell_spacing_studs": (cell_x_studs + cell_y_studs) * 0.5,
            "cell_spacing_x_studs": cell_x_studs,
            "cell_spacing_y_studs": cell_y_studs,
            "source_format": "GeoTIFF/COG" if len(paths) == 1 else "Geospatial DEM mosaic",
            "source_tile": None,
            "metadata": {
                "target_crs": destination_crs.to_string(),
                "target_crs_wkt": destination_crs.to_wkt(),
                "bounds_projected": [left, bottom, right, top],
                "projected_resolution_x": output_resolution_x,
                "projected_resolution_y": output_resolution_y,
                "cell_spacing_x_projected": abs(float(transform.a)),
                "cell_spacing_y_projected": abs(float(transform.e)),
                "vertical_units_to_studs": vertical_scale,
                "horizontal_units_to_studs": horizontal_scale,
                "source_vertical_crs": source_vertical_crs or "embedded per source",
                "target_vertical_crs": target_vertical_crs or "unchanged source datum",
                "vertical_datum_operations": vertical_operations,
                "vertical_datums_without_conversion": (
                    sorted({value for value in source_vertical_values if value})
                    if not target_vertical_crs else []
                ),
                "mosaic_overlap_rule": "first source wins in input order",
                "sources": fingerprints,
            },
        }
    finally:
        for dataset in virtual_datasets:
            dataset.close()
        for dataset in warp_datasets:
            if dataset not in datasets:
                try:
                    dataset.close()
                except Exception:
                    pass
        for dataset in datasets:
            dataset.close()
        for memory_file in vertical_memory_files:
            memory_file.close()
