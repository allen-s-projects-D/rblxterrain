# SPDX-License-Identifier: MIT
"""Display-unit preferences for Roblox-space authoring.

The scene stores geometry and generation parameters in Roblox studs. Blender's
unit scale is used only to display and parse unit-aware distance properties.
"""
ROBLOX_STUD_METERS = 0.28

_MEASUREMENT_STYLES = {
    "STUDS": {"system": "NONE", "length_unit": "ADAPTIVE", "scale_length": 1.0},
    "METERS": {"system": "METRIC", "length_unit": "METERS", "scale_length": ROBLOX_STUD_METERS},
    "CENTIMETERS": {"system": "METRIC", "length_unit": "CENTIMETERS", "scale_length": ROBLOX_STUD_METERS},
    "MILLIMETERS": {"system": "METRIC", "length_unit": "MILLIMETERS", "scale_length": ROBLOX_STUD_METERS},
    "KILOMETERS": {"system": "METRIC", "length_unit": "KILOMETERS", "scale_length": ROBLOX_STUD_METERS},
    "FEET": {"system": "IMPERIAL", "length_unit": "FEET", "scale_length": ROBLOX_STUD_METERS},
    "INCHES": {"system": "IMPERIAL", "length_unit": "INCHES", "scale_length": ROBLOX_STUD_METERS},
    "MILES": {"system": "IMPERIAL", "length_unit": "MILES", "scale_length": ROBLOX_STUD_METERS},
}

MEASUREMENT_STYLE_ITEMS = (
    ("STUDS", "Studs", "Display distances as raw Roblox studs"),
    ("METERS", "Meters", "Metric display in meters; 1 stud = 0.28 m"),
    ("CENTIMETERS", "Centimeters", "Metric display in centimeters"),
    ("MILLIMETERS", "Millimeters", "Metric display in millimeters"),
    ("KILOMETERS", "Kilometers", "Metric display in kilometers"),
    ("FEET", "Feet", "Imperial display in feet"),
    ("INCHES", "Inches", "Imperial display in inches"),
    ("MILES", "Miles", "Imperial display in miles"),
)


def unit_settings_for_style(style):
    """Return a fresh Blender UnitSettings configuration for a display style."""
    try:
        return dict(_MEASUREMENT_STYLES[str(style)])
    except KeyError as exc:
        raise ValueError("Unsupported terrain measurement style: %s" % style) from exc


def studs_to_meters(value):
    """Convert Roblox studs to meters without changing the stored source value."""
    return float(value) * ROBLOX_STUD_METERS


def meters_to_studs(value):
    """Convert meters to Roblox studs without changing the stored source value."""
    return float(value) / ROBLOX_STUD_METERS
