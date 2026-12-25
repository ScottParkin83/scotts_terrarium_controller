"""Scheduled grow-light and RGB day/night lighting."""

from collections.abc import Sequence
from datetime import time


SUNRISE_RGB = (255, 150, 80)
DAYLIGHT_RGB = (255, 235, 210)
SUNSET_RGB = (255, 105, 45)
MOONLIGHT_RGB = (0, 102, 255)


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
        rgb_color = (
            moonlight_color[0],
            moonlight_color[1],
            moonlight_color[2],
        )
    else:
        dawn_end = start_minutes + transition
        midpoint = (start_minutes + end_minutes) / 2
        dusk_start = end_minutes - transition
        if transition > 0 and current_minutes < dawn_end:
            start_color, end_color = moonlight_color, sunrise_color
            color_progress = (current_minutes - start_minutes) / transition
        elif current_minutes < midpoint:
            start_color, end_color = sunrise_color, daylight_color
            color_progress = (current_minutes - dawn_end) / max(
                1, midpoint - dawn_end
            )
        elif transition > 0 and current_minutes >= dusk_start:
            start_color, end_color = sunset_color, moonlight_color
            color_progress = (current_minutes - dusk_start) / transition
        else:
            start_color, end_color = daylight_color, sunset_color
            color_progress = (current_minutes - midpoint) / max(
                1, dusk_start - midpoint
            )
        color_progress = min(1.0, max(0.0, color_progress))
        red = round(
            start_color[0] + (end_color[0] - start_color[0]) * color_progress
        )
        green = round(
            start_color[1] + (end_color[1] - start_color[1]) * color_progress
        )
        blue = round(
            start_color[2] + (end_color[2] - start_color[2]) * color_progress
        )
        rgb_color = (
            red,
            green,
            blue,
        )
    return grow_brightness, rgb_brightness, rgb_color, phase
