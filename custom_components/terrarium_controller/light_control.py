"""Scheduled grow-light and RGB day/night lighting."""

import re
from collections.abc import Sequence
from datetime import time


SUNRISE_RGB = (255, 150, 80)
DAYLIGHT_RGB = (255, 235, 210)
SUNSET_RGB = (255, 105, 45)
MOONLIGHT_RGB = (0, 102, 255)


def parse_rgb_color_waypoints(
    value: str,
    day_start: time,
    day_end: time,
) -> tuple[tuple[int, tuple[int, int, int]], ...]:
    """Parse ordered daytime color stops written as HH:MM=#RRGGBB."""
    if not isinstance(value, str):
        raise ValueError("Color waypoints must be text")
    if not value.strip():
        return ()

    start_minutes = day_start.hour * 60 + day_start.minute
    end_minutes = day_end.hour * 60 + day_end.minute
    waypoints = []
    previous_minute = start_minutes
    for entry in value.split(","):
        parts = entry.strip().split("=", maxsplit=1)
        if len(parts) != 2 or not re.fullmatch(r"\d{1,2}:\d{2}", parts[0].strip()):
            raise ValueError("Color waypoints must use HH:MM=#RRGGBB")
        try:
            waypoint_time = time.fromisoformat(parts[0].strip())
        except ValueError as err:
            raise ValueError("Color waypoint time is invalid") from err
        match = re.fullmatch(r"#?([0-9a-fA-F]{6})", parts[1].strip())
        if match is None:
            raise ValueError("Color waypoints must use six-digit RGB hex colors")

        minute = waypoint_time.hour * 60 + waypoint_time.minute
        if not start_minutes < minute < end_minutes or minute <= previous_minute:
            raise ValueError(
                "Color waypoints must be strictly ordered within the daytime schedule"
            )
        hex_color = match.group(1)
        color = (
            int(hex_color[0:2], 16),
            int(hex_color[2:4], 16),
            int(hex_color[4:6], 16),
        )
        waypoints.append((minute, color))
        previous_minute = minute
    return tuple(waypoints)


def _interpolate_rgb(
    start_color: Sequence[int],
    end_color: Sequence[int],
    progress: float,
) -> tuple[int, int, int]:
    """Blend two RGB colors by a normalized amount."""
    return (
        round(start_color[0] + (end_color[0] - start_color[0]) * progress),
        round(start_color[1] + (end_color[1] - start_color[1]) * progress),
        round(start_color[2] + (end_color[2] - start_color[2]) * progress),
    )


def light_cycle_values(
    current_time: time,
    day_start: time,
    day_end: time,
    transition_minutes: int,
    grow_day_brightness: int,
    rgb_day_brightness: int,
    moonlight_brightness: int,
    moonlight_color: Sequence[int] = MOONLIGHT_RGB,
    sunrise_color: Sequence[int] = SUNRISE_RGB,
    daylight_color: Sequence[int] = DAYLIGHT_RGB,
    sunset_color: Sequence[int] = SUNSET_RGB,
    color_waypoints: Sequence[tuple[int, Sequence[int]]] = (),
) -> tuple[int, int, tuple[int, int, int], str]:
    """Return grow/RGB brightness, RGB color, and the current cycle phase."""
    current_minutes = (
        current_time.hour * 60
        + current_time.minute
        + current_time.second / 60
        + current_time.microsecond / 60_000_000
    )
    start_minutes = day_start.hour * 60 + day_start.minute
    end_minutes = day_end.hour * 60 + day_end.minute
    transition = transition_minutes
    daytime = start_minutes <= current_minutes < end_minutes

    if not daytime:
        progress = 0.0
        phase = "moonlight"
    elif transition == 0:
        progress = 1.0
        phase = "day"
    elif current_minutes < start_minutes + transition:
        progress = (current_minutes - start_minutes) / transition
        phase = "dawn"
    elif current_minutes >= end_minutes - transition:
        progress = (end_minutes - current_minutes) / transition
        phase = "dusk"
    else:
        progress = 1.0
        phase = "day"

    grow_brightness = round(grow_day_brightness * progress)
    rgb_brightness = round(
        moonlight_brightness
        + (rgb_day_brightness - moonlight_brightness) * progress
    )
    if phase == "moonlight":
        rgb_color = _interpolate_rgb(moonlight_color, moonlight_color, 0)
    else:
        midpoint = (start_minutes + end_minutes) / 2
        anchors = {
            start_minutes: sunrise_color,
            midpoint: daylight_color,
            end_minutes: sunset_color,
        }
        anchors.update(
            {minute: color for minute, color in color_waypoints}
        )
        ordered_anchors = sorted(anchors.items())
        for (left_minute, left_color), (
            right_minute,
            right_color,
        ) in zip(ordered_anchors, ordered_anchors[1:]):
            if current_minutes <= right_minute:
                color_progress = (
                    (current_minutes - left_minute)
                    / (right_minute - left_minute)
                )
                day_color = _interpolate_rgb(
                    left_color, right_color, color_progress
                )
                break
        else:
            last_color = ordered_anchors[-1][1]
            day_color = _interpolate_rgb(last_color, last_color, 0)

        rgb_color = (
            _interpolate_rgb(moonlight_color, day_color, progress)
            if phase in ("dawn", "dusk")
            else day_color
        )
    return grow_brightness, rgb_brightness, rgb_color, phase
