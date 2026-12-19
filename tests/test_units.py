# SPDX-License-Identifier: MIT
import unittest

from rblxterrain.units import (
    ROBLOX_STUD_METERS,
    meters_to_studs,
    studs_to_meters,
    unit_settings_for_style,
)


class MeasurementUnitTests(unittest.TestCase):
    def test_roblox_stud_scale_round_trips(self):
        self.assertEqual(ROBLOX_STUD_METERS, 0.28)
        self.assertAlmostEqual(studs_to_meters(1.0), 0.28)
        self.assertAlmostEqual(meters_to_studs(0.28), 1.0)
        self.assertAlmostEqual(meters_to_studs(studs_to_meters(1234.5)), 1234.5)

    def test_metric_styles_share_roblox_scene_scale(self):
        for style, unit in (
            ("METERS", "METERS"),
            ("CENTIMETERS", "CENTIMETERS"),
            ("MILLIMETERS", "MILLIMETERS"),
            ("KILOMETERS", "KILOMETERS"),
        ):
            with self.subTest(style=style):
                config = unit_settings_for_style(style)
                self.assertEqual(config["system"], "METRIC")
                self.assertEqual(config["length_unit"], unit)
                self.assertEqual(config["scale_length"], ROBLOX_STUD_METERS)

    def test_imperial_styles_share_roblox_scene_scale(self):
        for style, unit in (
            ("FEET", "FEET"),
            ("INCHES", "INCHES"),
            ("MILES", "MILES"),
        ):
            with self.subTest(style=style):
                config = unit_settings_for_style(style)
                self.assertEqual(config["system"], "IMPERIAL")
                self.assertEqual(config["length_unit"], unit)
                self.assertEqual(config["scale_length"], ROBLOX_STUD_METERS)

    def test_studs_style_is_unscaled(self):
        self.assertEqual(
            unit_settings_for_style("STUDS"),
            {
                "system": "NONE",
                "length_unit": "ADAPTIVE",
                "scale_length": 1.0,
            },
        )

    def test_style_configuration_is_copied_and_invalid_styles_fail(self):
        first = unit_settings_for_style("METERS")
        first["scale_length"] = 99.0
        self.assertEqual(unit_settings_for_style("METERS")["scale_length"], 0.28)
        with self.assertRaises(ValueError):
            unit_settings_for_style("LIGHTYEARS")


if __name__ == "__main__":
    unittest.main()
