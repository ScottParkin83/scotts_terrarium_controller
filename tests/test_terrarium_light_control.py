"""Tests for scheduled grow-light and RGB light cycles."""

import importlib.util
from datetime import time
from pathlib import Path
import sys
import unittest

CONTROL_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "terrarium_controller"
    / "light_control.py"
)
CONTROL_SPEC = importlib.util.spec_from_file_location(
    "terrarium_light_control_test", CONTROL_PATH
)
assert CONTROL_SPEC is not None and CONTROL_SPEC.loader is not None
CONTROL_MODULE = importlib.util.module_from_spec(CONTROL_SPEC)
sys.modules[CONTROL_SPEC.name] = CONTROL_MODULE
CONTROL_SPEC.loader.exec_module(CONTROL_MODULE)
light_cycle_values = CONTROL_MODULE.light_cycle_values


class LightControlTests(unittest.TestCase):
    def values_at(self, hour: int, minute: int):
        return light_cycle_values(
            time(hour, minute),
            time(6),
            time(20),
            30,
            100,
            100,
            5,
        )

    def test_dawn_ramps_grow_light_and_rgb_from_moonlight(self) -> None:
        self.assertEqual(self.values_at(6, 0), (0, 5, (0, 102, 255), "dawn"))
        self.assertEqual(self.values_at(6, 15), (50, 52, (128, 126, 168), "dawn"))

    def test_daytime_color_moves_from_sunrise_through_daylight_to_sunset(self) -> None:
        self.assertEqual(
            self.values_at(9, 45),
            (100, 100, (255, 192, 145), "day"),
        )
        self.assertEqual(
            self.values_at(13, 0),
            (100, 100, (255, 235, 210), "day"),
        )
        self.assertEqual(
            self.values_at(16, 15),
            (100, 100, (255, 170, 128), "day"),
        )

    def test_dusk_ramps_back_to_night_moonlight(self) -> None:
        self.assertEqual(
            self.values_at(19, 45),
            (50, 52, (128, 104, 150), "dusk"),
        )
        self.assertEqual(
            self.values_at(20, 0),
            (0, 5, (0, 102, 255), "moonlight"),
        )

    def test_selected_moonlight_rgb_is_used_at_night(self) -> None:
        self.assertEqual(
            light_cycle_values(
                time(23),
                time(6),
                time(20),
                30,
                100,
                100,
                5,
                (24, 48, 96),
            ),
            (0, 5, (24, 48, 96), "moonlight"),
        )
        self.assertEqual(
            light_cycle_values(
                time(6, 15),
                time(6),
                time(20),
                30,
                100,
                100,
                5,
                (24, 48, 96),
            ),
            (50, 52, (140, 99, 88), "dawn"),
        )

    def test_zero_transition_switches_directly_to_day(self) -> None:
        self.assertEqual(
            light_cycle_values(time(6), time(6), time(20), 0, 80, 60, 5),
            (80, 60, (255, 150, 80), "day"),
        )


if __name__ == "__main__":
    unittest.main()
