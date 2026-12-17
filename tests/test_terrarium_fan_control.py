"""Tests for minimum-temperature fan activation."""

import importlib.util
from pathlib import Path
import sys
import unittest

CONTROL_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "terrarium_controller"
    / "fan_control.py"
)
CONTROL_SPEC = importlib.util.spec_from_file_location(
    "terrarium_fan_control_test", CONTROL_PATH
)
assert CONTROL_SPEC is not None and CONTROL_SPEC.loader is not None
CONTROL_MODULE = importlib.util.module_from_spec(CONTROL_SPEC)
sys.modules[CONTROL_SPEC.name] = CONTROL_MODULE
CONTROL_SPEC.loader.exec_module(CONTROL_MODULE)
should_run_fan = CONTROL_MODULE.should_run_fan
fan_speed_percentage = CONTROL_MODULE.fan_speed_percentage
periodic_breeze_state = CONTROL_MODULE.periodic_breeze_state
room_temperature_ventilation_requested = (
    CONTROL_MODULE.room_temperature_ventilation_requested
)
fan_rpm_alert_state = CONTROL_MODULE.fan_rpm_alert_state


class FanControlTests(unittest.TestCase):
    def test_fan_speed_ramps_linearly_and_caps_at_full_speed(self) -> None:
        self.assertEqual(fan_speed_percentage(25, 25, 35, 30), 30)
        self.assertEqual(fan_speed_percentage(30, 25, 35, 30), 65)
        self.assertEqual(fan_speed_percentage(40, 25, 35, 30), 100)

    def test_fan_speed_handles_equal_curve_thresholds(self) -> None:
        self.assertEqual(fan_speed_percentage(80, 80, 80, 30), 100)
        self.assertEqual(fan_speed_percentage(79, 80, 80, 30), 30)

    def test_periodic_breeze_starts_and_reschedules(self) -> None:
        active, next_at, until = periodic_breeze_state(0, None, None, 900, 30)
        self.assertFalse(active)
        self.assertEqual(next_at, 900)
        self.assertIsNone(until)

        active, next_at, until = periodic_breeze_state(900, next_at, until, 900, 30)
        self.assertTrue(active)
        self.assertIsNone(next_at)
        self.assertEqual(until, 930)

        active, next_at, until = periodic_breeze_state(930, next_at, until, 900, 30)
        self.assertFalse(active)
        self.assertEqual(next_at, 1830)
        self.assertIsNone(until)


    def test_minimum_temperature_blocks_cooling_and_humidity_ventilation(self) -> None:
        self.assertFalse(should_run_fan(17.5, 18, False, True, False, False))
        self.assertFalse(should_run_fan(17.5, 18, False, False, True, False))

    def test_fan_can_run_at_minimum_temperature_for_humidity(self) -> None:
        self.assertTrue(should_run_fan(18, 18, False, False, True, False))

    def test_minimum_temperature_does_not_disable_safety_ventilation(self) -> None:
        self.assertTrue(should_run_fan(30, 18, True, False, False, True))

    def test_night_mode_still_suppresses_non_safety_ventilation(self) -> None:
        self.assertFalse(should_run_fan(22, 18, False, True, True, True))

    def test_warmer_room_starts_ventilation_at_target(self) -> None:
        self.assertTrue(
            room_temperature_ventilation_requested(24, 24, 25, False)
        )

    def test_warmer_room_allows_humidity_ventilation_below_minimum(self) -> None:
        demand = room_temperature_ventilation_requested(17, 24, 18, True)
        self.assertTrue(demand)
        self.assertTrue(should_run_fan(17, 18, False, False, True, False, demand))

    def test_room_temperature_does_not_trigger_without_early_or_humidity_demand(self) -> None:
        self.assertFalse(
            room_temperature_ventilation_requested(24, 24, None, False)
        )
        self.assertFalse(
            room_temperature_ventilation_requested(24, 24, 23, False)
        )
        self.assertFalse(
            room_temperature_ventilation_requested(23, 24, 24, False)
        )

    def test_early_room_ventilation_is_suppressed_at_night(self) -> None:
        self.assertFalse(should_run_fan(17, 18, False, False, False, True, True))

    def test_zero_rpm_alert_requires_continuous_zero_for_delay(self) -> None:
        since, due, clear = fan_rpm_alert_state(True, 0, None, 10, 30)
        self.assertEqual(since, 10)
        self.assertFalse(due)
        self.assertFalse(clear)

        since, due, clear = fan_rpm_alert_state(True, 0, since, 39, 30)
        self.assertFalse(due)
        self.assertFalse(clear)
        since, due, clear = fan_rpm_alert_state(True, 0, since, 40, 30)
        self.assertTrue(due)
        self.assertFalse(clear)

    def test_zero_rpm_alert_timer_resets_on_recovery_or_missing_reading(self) -> None:
        self.assertEqual(
            fan_rpm_alert_state(True, 20, 10, 20, 30),
            (None, False, True),
        )
        self.assertEqual(
            fan_rpm_alert_state(False, 0, 10, 20, 30),
            (None, False, True),
        )
        self.assertEqual(
            fan_rpm_alert_state(True, None, 10, 20, 30),
            (None, False, False),
        )


if __name__ == "__main__":
    unittest.main()
