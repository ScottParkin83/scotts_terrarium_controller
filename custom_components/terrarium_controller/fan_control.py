"""Fan activation rules."""


def room_temperature_ventilation_requested(
    temperature: float,
    target_temperature: float,
    room_temperature: float | None,
    humidity_ventilation_requested: bool,
) -> bool:
    """Vent early at the target, or allow humidity ventilation, when the room is warmer."""
    return (
        room_temperature is not None
        and room_temperature > temperature
        and (temperature >= target_temperature or humidity_ventilation_requested)
    )


def should_run_fan(
    temperature: float,
    minimum_temperature: float,
    overheating: bool,
    cooling_requested: bool,
    humidity_ventilation_requested: bool,
    night_mode_active: bool,
    room_temperature_demand: bool = False,
) -> bool:
    """Run for safety or demand, with a warmer-room demand bypassing the minimum."""
    if overheating:
        return True
    if room_temperature_demand:
        return not night_mode_active
    if temperature < minimum_temperature:
        return False
    return (
        cooling_requested or humidity_ventilation_requested
    ) and not night_mode_active


def fan_speed_percentage(
    value: float,
    demand_threshold: float,
    full_speed_threshold: float,
    start_percentage: float,
) -> int:
    """Interpolate fan speed from the demand threshold to full speed."""
    if full_speed_threshold <= demand_threshold:
        return 100 if value >= full_speed_threshold else round(start_percentage)
    proportion = min(
        1.0,
        max(
            0.0,
            (value - demand_threshold) / (full_speed_threshold - demand_threshold),
        ),
    )
    return round(start_percentage + (100 - start_percentage) * proportion)


def periodic_breeze_state(
    now: float,
    next_breeze_at: float | None,
    breeze_until: float | None,
    interval_seconds: float,
    duration_seconds: float,
) -> tuple[bool, float | None, float | None]:
    """Advance the breeze timer and return active, next-start, and end time."""
    if breeze_until is not None and now < breeze_until:
        return True, next_breeze_at, breeze_until
    if breeze_until is not None:
        return False, now + interval_seconds, None
    if next_breeze_at is None:
        return False, now + interval_seconds, None
    if now >= next_breeze_at:
        return True, None, now + duration_seconds
    return False, next_breeze_at, None


def fan_rpm_alert_state(
    fan_requested: bool,
    rpm: float | None,
    zero_rpm_since: float | None,
    now: float,
    delay_seconds: float,
) -> tuple[float | None, bool, bool]:
    """Track sustained zero RPM, returning timer, alert-due, and clear-alert."""
    if not fan_requested or (rpm is not None and rpm > 0):
        return None, False, True
    if rpm is None or rpm < 0:
        return None, False, False
    zero_rpm_since = now if zero_rpm_since is None else zero_rpm_since
    return zero_rpm_since, now - zero_rpm_since >= delay_seconds, False
