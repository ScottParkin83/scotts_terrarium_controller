"""Scheduled grow-light and RGB day/night lighting."""

from datetime import time


DAYLIGHT_RGB = (255, 214, 170)
MOONLIGHT_RGB = (80, 110, 255)


def light_cycle_values(
    current_time: time,
    day_start: time,
    day_end: time,
    transition_minutes: int,
    grow_day_brightness: int,
    rgb_day_brightness: int,
    moonlight_brightness: int,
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
    rgb_color = (
        round(MOONLIGHT_RGB[0] + (DAYLIGHT_RGB[0] - MOONLIGHT_RGB[0]) * progress),
        round(MOONLIGHT_RGB[1] + (DAYLIGHT_RGB[1] - MOONLIGHT_RGB[1]) * progress),
        round(MOONLIGHT_RGB[2] + (DAYLIGHT_RGB[2] - MOONLIGHT_RGB[2]) * progress),
    )
    return grow_brightness, rgb_brightness, rgb_color, phase
