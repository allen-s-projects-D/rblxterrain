# SPDX-License-Identifier: MIT
"""The only module that contains Blender-version checks and compatibility helpers."""
import bpy

MIN_SUPPORTED_VERSION = (4, 5, 0)
MAX_SUPPORTED_VERSION = None  # Deliberately open-ended.
BLENDER_VERSION = tuple(bpy.app.version)

def require_supported_version():
    if BLENDER_VERSION < MIN_SUPPORTED_VERSION:
        raise RuntimeError(
            "RBLX Terrain Studio requires Blender 4.5.0 or newer; detected %s.%s.%s"
            % BLENDER_VERSION[:3]
        )

def register_classes(classes):
    require_supported_version()
    registered = []
    try:
        for cls in classes:
            bpy.utils.register_class(cls)
            registered.append(cls)
    except Exception:
        for cls in reversed(registered):
            try:
                bpy.utils.unregister_class(cls)
            except RuntimeError:
                pass
        raise

def unregister_classes(classes):
    for cls in reversed(tuple(classes)):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass

def create_point_float_attribute(mesh, name, values):
    """Create a point-domain float attribute using the stable Blender mesh API."""
    existing = mesh.attributes.get(name)
    if existing is not None:
        mesh.attributes.remove(existing)
    attribute = mesh.attributes.new(name=name, type="FLOAT", domain="POINT")
    if len(values) != len(mesh.vertices):
        raise ValueError("%s must contain one value per mesh vertex" % name)
    attribute.data.foreach_set("value", values)
    return attribute

def copy_point_float_attribute(source_mesh, target_mesh, name, source_indices):
    source = source_mesh.attributes.get(name)
    if source is None or source.domain != "POINT" or source.data_type != "FLOAT":
        return None
    values = [source.data[index].value for index in source_indices]
    return create_point_float_attribute(target_mesh, name, values)


def create_point_color_attribute(mesh, name, rgba_values):
    """Create a point-domain linear RGBA color attribute, using bulk NumPy data when available."""
    existing = mesh.attributes.get(name)
    if existing is not None:
        mesh.attributes.remove(existing)
    try:
        import numpy as np
        values = np.asarray(rgba_values, dtype=np.float32)
        if values.size != len(mesh.vertices) * 4:
            raise ValueError("%s must contain one RGBA color per mesh vertex" % name)
        flat = np.ascontiguousarray(values.reshape(-1))
    except ImportError:
        if len(rgba_values) != len(mesh.vertices):
            raise ValueError("%s must contain one color per mesh vertex" % name)
        flat = []
        for color in rgba_values:
            if len(color) != 4:
                raise ValueError("%s values must be RGBA tuples" % name)
            flat.extend(float(channel) for channel in color)
    attribute = mesh.color_attributes.new(name=name, type="FLOAT_COLOR", domain="POINT")
    attribute.data.foreach_set("color", flat)
    return attribute

def copy_point_attribute(source_mesh, target_mesh, name, source_indices):
    """Copy supported point attributes (float or color) to a mesh chunk."""
    source = source_mesh.attributes.get(name)
    if source is None or source.domain != "POINT":
        return None
    if source.data_type == "FLOAT":
        return copy_point_float_attribute(source_mesh, target_mesh, name, source_indices)
    if source.data_type == "FLOAT_COLOR":
        values = [tuple(source.data[index].color) for index in source_indices]
        return create_point_color_attribute(target_mesh, name, values)
    return None
