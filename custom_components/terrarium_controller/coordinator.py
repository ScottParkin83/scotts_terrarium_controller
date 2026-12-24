"""Periodic thermostat and humidity control with an explicit safety cutoff."""

from __future__ import annotations

import logging
from datetime import time
from time import monotonic

from homeassistant.components import persistent_notification
from homeassistant.components.fan import FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CONF_ENABLED,
    CONF_FAN,
    CONF_FAN_BREEZE_DURATION,
    CONF_FAN_BREEZE_ENABLED,
    CONF_FAN_BREEZE_INTERVAL,
    CONF_FAN_BREEZE_SPEED,
    CONF_FAN_DEMAND_START_SPEED,
    CONF_FAN_HUMIDITY_FULL_SPEED,
    CONF_FAN_RPM_SENSOR,
    FAN_RPM_ALERT_DELAY_SECONDS,
    CONF_GROW_LIGHT,
    CONF_GROW_LIGHT_DAY_BRIGHTNESS,
    CONF_HEATER,
    CONF_HUMIDITY_HYSTERESIS,
    CONF_HUMIDITY_SENSOR,
    CONF_LIGHT_DAY_END,
    CONF_LIGHT_DAY_START,
    CONF_LIGHT_TRANSITION_MINUTES,
    CONF_MISTER,
    CONF_MAX_HUMIDITY,
    CONF_MAX_TEMPERATURE,
    CONF_MIN_FAN_TEMPERATURE,
    CONF_MIN_HUMIDITY,
    CONF_NAME,
    CONF_NIGHT_END,
    CONF_NIGHT_MODE_ENABLED,
    CONF_NIGHT_START,
    CONF_ROOM_TEMPERATURE_SENSOR,
    CONF_RGB_LIGHT,
    CONF_RGB_LIGHT_DAY_BRIGHTNESS,
    CONF_RGB_DAYLIGHT_COLOR,
    CONF_RGB_COLOR_WAYPOINTS,
    CONF_RGB_MOONLIGHT_BRIGHTNESS,
    CONF_RGB_MOONLIGHT_COLOR,
    CONF_RGB_SUNRISE_COLOR,
    CONF_RGB_SUNSET_COLOR,
    CONF_TEMPERATURE_HYSTERESIS,
    CONF_TEMPERATURE_SENSOR,
    CONF_TARGET_TEMPERATURE,
    CONF_TARGET_HUMIDITY,
    DOMAIN,
    UPDATE_INTERVAL,
)
from .fan_control import (
    fan_speed_percentage,
    fan_rpm_alert_state,
    periodic_breeze_state,
    room_temperature_ventilation_requested,
    should_run_fan,
)
from .humidity_control import should_run_mister
from .light_control import (
    DAYLIGHT_RGB,
    MOONLIGHT_RGB,
    SUNRISE_RGB,
    SUNSET_RGB,
    light_cycle_values,
    parse_rgb_color_waypoints,
)

_LOGGER = logging.getLogger(__name__)


class TerrariumCoordinator(DataUpdateCoordinator[dict]):
    """Read sensors and control the selected heater, fan, and optional mister."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            config_entry=entry,
        )
        self.entry = entry
        self.number_entity_ids: dict[str, str | None] = {}
        self._next_breeze_at: float | None = None
        self._breeze_until: float | None = None
        self._fan_zero_rpm_since: float | None = None
        self._fan_rpm_alert_active = False
        self._fan_rpm_alert_initialized = False
        self._fan_rpm_notification_id = (
            f"{DOMAIN}_{entry.entry_id}_fan_rpm_zero"
        )
        self.set_settings({**entry.data, **entry.options})

    def set_settings(self, settings: dict) -> None:
        """Apply entry settings and supply defaults for older entries."""
        self.settings = dict(settings)
        maximum_temperature = float(self.settings[CONF_MAX_TEMPERATURE])
        self.settings.setdefault(
            CONF_MIN_FAN_TEMPERATURE,
            min(18.0, max(0.0, maximum_temperature - 0.5)),
        )
        maximum_humidity = float(self.settings[CONF_MAX_HUMIDITY])
        humidity_band = float(self.settings[CONF_HUMIDITY_HYSTERESIS])
        self.settings.setdefault(CONF_MISTER, "")
        self.settings.setdefault(CONF_HEATER, "")
        self.settings.setdefault(CONF_FAN, "")
        self.settings.setdefault(CONF_FAN_RPM_SENSOR, "")
        self.settings.setdefault(CONF_FAN_BREEZE_ENABLED, True)
        self.settings.setdefault(CONF_FAN_BREEZE_SPEED, 30)
        self.settings.setdefault(CONF_FAN_BREEZE_DURATION, 30)
        self.settings.setdefault(CONF_FAN_BREEZE_INTERVAL, 15)
        self.settings.setdefault(CONF_FAN_DEMAND_START_SPEED, 30)
        self.settings.setdefault(CONF_FAN_HUMIDITY_FULL_SPEED, 100)
        self.settings.setdefault(CONF_GROW_LIGHT, "")
        self.settings.setdefault(CONF_RGB_LIGHT, "")
        self.settings.setdefault(CONF_LIGHT_DAY_START, "06:00:00")
        self.settings.setdefault(CONF_LIGHT_DAY_END, "20:00:00")
        self.settings.setdefault(CONF_LIGHT_TRANSITION_MINUTES, 30)
        self.settings.setdefault(CONF_GROW_LIGHT_DAY_BRIGHTNESS, 100)
        self.settings.setdefault(CONF_RGB_LIGHT_DAY_BRIGHTNESS, 100)
        self.settings.setdefault(CONF_RGB_MOONLIGHT_BRIGHTNESS, 5)
        self.settings.setdefault(CONF_RGB_MOONLIGHT_COLOR, list(MOONLIGHT_RGB))
        self.settings.setdefault(CONF_RGB_SUNRISE_COLOR, list(SUNRISE_RGB))
        self.settings.setdefault(CONF_RGB_DAYLIGHT_COLOR, list(DAYLIGHT_RGB))
        self.settings.setdefault(CONF_RGB_SUNSET_COLOR, list(SUNSET_RGB))
        self.settings.setdefault(CONF_RGB_COLOR_WAYPOINTS, "")
        self.settings.setdefault(
            CONF_MIN_HUMIDITY, max(0.0, maximum_humidity - humidity_band)
        )
        self.settings.setdefault(
            CONF_TARGET_HUMIDITY,
            (self.settings[CONF_MIN_HUMIDITY] + maximum_humidity) / 2,
        )
        self.enabled = self.settings.get(CONF_ENABLED, True)
        self.night_mode_enabled = self.settings.get(CONF_NIGHT_MODE_ENABLED, True)

    async def _async_update_data(self) -> dict:
        """Apply one control cycle and publish its status."""
        temperature = self._temperature_celsius()
        room_temperature = self._room_temperature_celsius()
        humidity = self._humidity()
        fan_rpm = self._fan_rpm()
        target = float(self.settings[CONF_TARGET_TEMPERATURE])
        temp_band = float(self.settings[CONF_TEMPERATURE_HYSTERESIS])
        max_temp = float(self.settings[CONF_MAX_TEMPERATURE])
        minimum_fan_temperature = float(self.settings[CONF_MIN_FAN_TEMPERATURE])
        min_humidity = float(self.settings[CONF_MIN_HUMIDITY])
        target_humidity = float(self.settings[CONF_TARGET_HUMIDITY])
        max_humidity = float(self.settings[CONF_MAX_HUMIDITY])
        humidity_band = float(self.settings[CONF_HUMIDITY_HYSTERESIS])
        night_start = time.fromisoformat(self.settings.get(CONF_NIGHT_START, "22:00:00"))
        night_end = time.fromisoformat(self.settings.get(CONF_NIGHT_END, "06:00:00"))
        local_time = dt_util.now().time().replace(tzinfo=None)
        night_schedule_active = (
            night_start <= local_time < night_end
            if night_start < night_end
            else local_time >= night_start or local_time < night_end
        )
        night_mode_active = self.night_mode_enabled and night_schedule_active
        day_start = time.fromisoformat(self.settings[CONF_LIGHT_DAY_START])
        day_end = time.fromisoformat(self.settings[CONF_LIGHT_DAY_END])
        color_waypoints = parse_rgb_color_waypoints(
            self.settings[CONF_RGB_COLOR_WAYPOINTS],
            day_start,
            day_end,
        )
        grow_brightness, rgb_brightness, rgb_color, light_phase = light_cycle_values(
            local_time,
            day_start,
            day_end,
            int(self.settings[CONF_LIGHT_TRANSITION_MINUTES]),
            int(self.settings[CONF_GROW_LIGHT_DAY_BRIGHTNESS]),
            int(self.settings[CONF_RGB_LIGHT_DAY_BRIGHTNESS]),
            int(self.settings[CONF_RGB_MOONLIGHT_BRIGHTNESS]),
            self.settings[CONF_RGB_MOONLIGHT_COLOR],
            self.settings[CONF_RGB_SUNRISE_COLOR],
            self.settings[CONF_RGB_DAYLIGHT_COLOR],
            self.settings[CONF_RGB_SUNSET_COLOR],
            color_waypoints,
        )
        if self.enabled:
            light_success = await self._set_scheduled_lights(
                grow_brightness, rgb_brightness, rgb_color
            )
        else:
            light_success = await self._set_scheduled_lights(0, 0, None)
        minimum_temperature = target - temp_band
        upper_temperature = target + temp_band
        humidity_fan_stop = max_humidity - humidity_band
        details = {
            "automatic_control_enabled": self.enabled,
            "temperature": temperature,
            "temperature_unit": "°C",
            "room_temperature": room_temperature,
            "room_temperature_unit": "°C",
            "room_temperature_sensor_configured": bool(
                self.settings.get(CONF_ROOM_TEMPERATURE_SENSOR)
            ),
            "room_temperature_sensor_valid": room_temperature is not None,
            "room_temperature_sensor_entity": self.settings.get(
                CONF_ROOM_TEMPERATURE_SENSOR
            )
            or None,
            "humidity": humidity,
            "humidity_unit": "%RH",
            "temperature_sensor_valid": temperature is not None,
            "humidity_sensor_valid": humidity is not None,
            "controller_domain": DOMAIN,
            "controller_name": self.settings[CONF_NAME],
            "temperature_sensor_entity": self.settings[CONF_TEMPERATURE_SENSOR],
            "humidity_sensor_entity": self.settings[CONF_HUMIDITY_SENSOR],
            "fan_rpm_sensor_entity": self.settings[CONF_FAN_RPM_SENSOR] or None,
            "fan_rpm_sensor_configured": bool(
                self.settings[CONF_FAN_RPM_SENSOR]
            ),
            "fan_rpm": fan_rpm,
            "fan_rpm_sensor_valid": fan_rpm is not None,
            "temperature_target_entity": self.number_entity_ids.get(
                "temperature_target_entity"
            ),
            "humidity_target_entity": self.number_entity_ids.get(
                "humidity_target_entity"
            ),
            "heater_entity": self.settings[CONF_HEATER],
            "fan_entity": self.settings[CONF_FAN],
            "mister_entity": self.settings[CONF_MISTER] or None,
            "grow_light_entity": self.settings[CONF_GROW_LIGHT] or None,
            "rgb_light_entity": self.settings[CONF_RGB_LIGHT] or None,
            "light_cycle_phase": light_phase if self.enabled else "paused",
            "grow_light_requested_brightness": (
                grow_brightness
                if self.enabled and self.settings[CONF_GROW_LIGHT]
                else 0
            ),
            "rgb_light_requested_brightness": (
                rgb_brightness
                if self.enabled and self.settings[CONF_RGB_LIGHT]
                else 0
            ),
            "rgb_light_requested_color": (
                list(rgb_color)
                if self.enabled and self.settings[CONF_RGB_LIGHT]
                else None
            ),
            "rgb_moonlight_color": self.settings[CONF_RGB_MOONLIGHT_COLOR],
            "grow_light_day_brightness": int(
                self.settings[CONF_GROW_LIGHT_DAY_BRIGHTNESS]
            ),
            "rgb_light_day_brightness": int(
                self.settings[CONF_RGB_LIGHT_DAY_BRIGHTNESS]
            ),
            "rgb_moonlight_brightness": int(
                self.settings[CONF_RGB_MOONLIGHT_BRIGHTNESS]
            ),
            "rgb_sunrise_color": self.settings[CONF_RGB_SUNRISE_COLOR],
            "rgb_daylight_color": self.settings[CONF_RGB_DAYLIGHT_COLOR],
            "rgb_sunset_color": self.settings[CONF_RGB_SUNSET_COLOR],
            "rgb_color_waypoints": self.settings[CONF_RGB_COLOR_WAYPOINTS],
            "light_control_success": light_success,
            "light_day_start": self.settings[CONF_LIGHT_DAY_START],
            "light_day_end": self.settings[CONF_LIGHT_DAY_END],
            "light_cycle_current_time": local_time.isoformat(timespec="minutes"),
            "light_transition_minutes": self.settings[
                CONF_LIGHT_TRANSITION_MINUTES
            ],
            "temperature_target": target,
            "temperature_minimum_threshold": minimum_temperature,
            "temperature_upper_threshold": upper_temperature,
            "temperature_deadband": temp_band,
            "temperature_safety_cutoff": max_temp,
            "fan_minimum_temperature": minimum_fan_temperature,
            "humidity_minimum": min_humidity,
            "humidity_target": target_humidity,
            "humidity_maximum": max_humidity,
            "humidity_fan_start_threshold": max_humidity,
            "humidity_fan_stop_threshold": humidity_fan_stop,
            "humidity_deadband": humidity_band,
            "night_mode_enabled": self.night_mode_enabled,
            "night_mode_active": night_mode_active,
            "night_mode_start": night_start.isoformat(),
            "night_mode_end": night_end.isoformat(),
            "control_interval_seconds": int(UPDATE_INTERVAL.total_seconds()),
        }
        if not self.enabled:
            await self._set_output(CONF_HEATER, False)
            await self._set_output(CONF_FAN, False)
            await self._set_output(CONF_MISTER, False)
            await self._async_update_fan_rpm_alert(False, fan_rpm)
            return {
                **details,
                "fan_rpm_alert_active": self._fan_rpm_alert_active,
                "status": "paused",
                "reason": (
                    "Controller is paused; all configured outputs are commanded off"
                    if light_success
                    else "Controller is paused; outputs are commanded off, but a scheduled light did not respond"
                ),
                "heater_reason": "Automatic control is paused",
                "fan_reason": "Automatic control is paused",
                "mister_reason": "Automatic control is paused",
                "humidity_reason": "Automatic control is paused",
                "heater_requested": False,
                "fan_requested": False,
                "mister_requested": False,
                "grow_light_requested": False,
                "rgb_light_requested": False,
                "heater_state_reported": self._is_on(CONF_HEATER),
                "fan_state_reported": self._is_on(CONF_FAN),
                "mister_state_reported": self._is_on(CONF_MISTER),
            }

        if temperature is None:
            await self._set_output(CONF_HEATER, False)
            await self._set_output(CONF_FAN, False)
            await self._set_output(CONF_MISTER, False)
            await self._async_update_fan_rpm_alert(False, fan_rpm)
            return {
                **details,
                "fan_rpm_alert_active": self._fan_rpm_alert_active,
                "status": "sensor unavailable",
                "reason": (
                    "Temperature sensor is missing, unavailable, or reports an unsupported unit; heater, fan, and mister are commanded off while scheduled lights follow their time cycle"
                    if light_success
                    else "Temperature sensor is unavailable; climate outputs are off, and a scheduled light did not respond"
                ),
                "heater_reason": "Temperature reading is unavailable, so the heater is commanded off",
                "fan_reason": "Temperature reading is unavailable, so ventilation is commanded off",
                "mister_reason": "Temperature reading is unavailable, so humidity control is suspended",
                "humidity_reason": "Humidity reading is shown when available, but automatic humidity control is paused because temperature is unavailable",
                "heater_requested": False,
                "fan_requested": False,
                "mister_requested": False,
                "grow_light_requested": bool(
                    self.settings[CONF_GROW_LIGHT] and grow_brightness > 0
                ),
                "rgb_light_requested": bool(
                    self.settings[CONF_RGB_LIGHT] and rgb_brightness > 0
                ),
                "heater_state_reported": self._is_on(CONF_HEATER),
                "fan_state_reported": self._is_on(CONF_FAN),
                "mister_state_reported": self._is_on(CONF_MISTER),
            }

        heater_state = self._is_on(CONF_HEATER)
        fan_state = self._is_on(CONF_FAN)
        mister_state = self._is_on(CONF_MISTER)
        overheating = temperature >= max_temp
        below_minimum = temperature <= minimum_temperature

        humidity_request = False
        if humidity is not None:
            if fan_state:
                humidity_request = humidity > humidity_fan_stop
            else:
                humidity_request = humidity >= max_humidity

        temperature_cooling_request = temperature >= upper_temperature
        room_temperature_demand = room_temperature_ventilation_requested(
            temperature,
            target,
            room_temperature,
            humidity_request,
        )
        room_temperature_cooling_request = (
            room_temperature_demand and temperature >= target
        )

        # Humidity fan requests do not change heating. Temperature and early
        # room-assisted cooling requests do.
        if overheating:
            heater_on = False
        elif below_minimum:
            heater_on = True
        elif temperature >= upper_temperature or room_temperature_cooling_request:
            heater_on = False
        else:
            heater_on = heater_state

        fan_demand = (
            overheating
            or temperature_cooling_request
            or humidity_request
            or room_temperature_demand
        )
        fan_configured = bool(self.settings[CONF_FAN])
        fan_temperature_blocked = (
            temperature < minimum_fan_temperature and not room_temperature_demand
        )
        fan_on = should_run_fan(
            temperature,
            minimum_fan_temperature,
            overheating,
            temperature_cooling_request,
            humidity_request,
            night_mode_active,
            room_temperature_demand,
        ) and fan_configured
        fan_percentage: int | None = None
        breeze_active = False
        fan_supports_percentage = self._fan_supports_percentage()
        if fan_on and fan_supports_percentage:
            if overheating:
                fan_percentage = 100
            else:
                demand_speeds = []
                demand_start_speed = float(
                    self.settings[CONF_FAN_DEMAND_START_SPEED]
                )
                if temperature_cooling_request:
                    demand_speeds.append(
                        fan_speed_percentage(
                            temperature,
                            upper_temperature,
                            max_temp,
                            demand_start_speed,
                        )
                    )
                elif room_temperature_demand:
                    demand_speeds.append(round(demand_start_speed))
                if humidity_request and humidity is not None:
                    demand_speeds.append(
                        fan_speed_percentage(
                            humidity,
                            max_humidity,
                            float(self.settings[CONF_FAN_HUMIDITY_FULL_SPEED]),
                            demand_start_speed,
                        )
                    )
                fan_percentage = max(
                    demand_speeds, default=round(demand_start_speed)
                )

        breeze_eligible = (
            fan_configured
            and self.settings[CONF_FAN_BREEZE_ENABLED]
            and fan_supports_percentage
            and not fan_demand
            and not night_mode_active
            and temperature is not None
            and humidity is not None
            and temperature >= minimum_fan_temperature
            and temperature < upper_temperature
            and humidity < max_humidity
        )
        breeze_active = self._periodic_breeze(breeze_eligible, monotonic())
        if breeze_active:
            fan_on = True
            fan_percentage = int(self.settings[CONF_FAN_BREEZE_SPEED])
        elif fan_demand or night_mode_active or not breeze_eligible:
            self._defer_next_breeze(monotonic())

        mister_on = bool(self.settings[CONF_MISTER]) and should_run_mister(
            humidity,
            mister_state,
            min_humidity,
            target_humidity,
            max_humidity,
            temperature_safety_cutoff_reached=overheating,
        )
        # The fan is evaluated independently. Safety or upper-temperature cooling
        # still turns heating off through the heater logic above; humidity-only
        # ventilation does not participate in heater hysteresis.

        fan_reasons = []
        if not fan_configured:
            fan_reasons.append("No fan entity is configured")
        elif fan_temperature_blocked:
            fan_reasons.append(
                f"temperature is below the minimum fan temperature of {minimum_fan_temperature:g} °C; fan activation is blocked"
            )
        elif overheating:
            fan_reasons.append("maximum safety temperature reached")
        elif room_temperature_demand:
            fan_reasons.append(
                "room temperature is warmer than the terrarium; ventilation starts early"
            )
        elif temperature_cooling_request:
            fan_reasons.append("temperature is above the upper control threshold")
        if humidity_request:
            fan_reasons.append("humidity is above the fan start threshold")
        if not fan_reasons:
            fan_reasons.append(
                "humidity reading is unavailable; fan is not needed for temperature"
                if humidity is None
                else "fan is not currently needed"
            )
        if breeze_active:
            fan_reasons = [f"periodic gentle breeze at {fan_percentage}% speed"]
        elif fan_on and fan_percentage is not None:
            fan_reasons.append(f"fan speed set to {fan_percentage}%")
        if night_mode_active and not overheating and not fan_temperature_blocked:
            fan_reasons = [
                "night mode is active; ventilation is suppressed"
                + (f" despite demand for {', '.join(fan_reasons)}" if fan_demand else "")
            ]

        if humidity is None:
            humidity_reason = "Humidity control is suspended because its sensor is unavailable or out of range"
        elif humidity_request:
            humidity_reason = "Humidity has reached the fan start threshold or has not yet fallen to the fan stop threshold"
        elif humidity < humidity_fan_stop:
            humidity_reason = "Humidity is below the fan stop threshold"
        else:
            humidity_reason = "Humidity is between the fan start and stop thresholds"
        if fan_temperature_blocked and humidity_request:
            humidity_reason += (
                f"; fan ventilation is blocked below {minimum_fan_temperature:g} °C"
            )
        if night_mode_active and humidity_request and not overheating:
            humidity_reason += "; night mode is suppressing ventilation"

        if not self.settings[CONF_MISTER]:
            mister_reason = "No mister entity is configured"
        elif overheating:
            mister_reason = "Maximum safety temperature reached; the mister is commanded off"
        elif humidity is None:
            mister_reason = "Humidity reading is unavailable, so the mister is commanded off"
        elif humidity >= max_humidity:
            mister_reason = "Maximum humidity reached; the mister is commanded off"
        elif mister_on:
            mister_reason = "Humidity is below target; the mister stays on until target humidity is reached"
        else:
            mister_reason = "Humidity is at or above the mister start threshold"

        if overheating:
            heater_reason = "Heater is off because the maximum safety temperature was reached"
        elif below_minimum:
            heater_reason = "Temperature is at or below the minimum heating threshold; heating stays on even while the fan runs"
        elif temperature >= upper_temperature:
            heater_reason = "Heater is off above the upper temperature threshold"
        elif room_temperature_cooling_request:
            heater_reason = (
                "Heater is off because the warmer room is triggering early ventilation"
            )
        elif humidity_request and fan_temperature_blocked:
            heater_reason = (
                "Temperature is in the deadband; the heater keeps its previous on state while the fan is blocked by its minimum temperature"
                if heater_state
                else "Temperature is in the deadband; the heater keeps its previous off state while the fan is blocked by its minimum temperature"
            )
        elif humidity_request:
            # A humidity fan request does not participate in heater hysteresis.
            heater_reason = (
                "Temperature is in the deadband; the heater keeps its previous on state while the humidity fan runs"
                if heater_state
                else "Temperature is in the deadband; the heater keeps its previous off state while the humidity fan runs"
            )
        elif heater_state:
            heater_reason = "Temperature is in the deadband; the heater keeps its previous on state"
        else:
            heater_reason = "Temperature is in the deadband; the heater keeps its previous off state"

        heater_configured = bool(self.settings[CONF_HEATER])
        if not heater_configured:
            heater_on = False
            heater_reason = "No heater entity is configured"
        success = await self._set_output(CONF_HEATER, heater_on)
        success = await self._set_output(
            CONF_FAN, fan_on, percentage=fan_percentage
        ) and success
        success = await self._set_output(CONF_MISTER, mister_on) and success
        success = light_success and success
        await self._async_update_fan_rpm_alert(fan_on, fan_rpm)

        if overheating and not success:
            status, reason = "safety control error", f"Temperature reached {max_temp:g} °C; one or more configured outputs did not respond"
        elif overheating and not fan_configured:
            status, reason = (
                "safety cutoff",
                f"Temperature reached the configured {max_temp:g} °C cutoff; heat is off and no fan entity is configured",
            )
        elif overheating:
            status, reason = "safety ventilation", f"Temperature reached the configured {max_temp:g} °C cutoff; heat is off and ventilation is on"
        elif not success:
            status, reason = "control error", "A device service call failed; check the selected entities and Home Assistant logs"
        elif breeze_active:
            status, reason = (
                "breezing",
                f"A scheduled gentle breeze is running at {fan_percentage}% speed",
            )
        elif night_mode_active:
            status, reason = "night mode", "Night mode is active; ventilation is off except when the maximum-temperature safety cutoff is reached"
        elif heater_on and fan_on and below_minimum:
            status, reason = "heating and ventilating", "Temperature is at or below the minimum heating threshold, so the heater stays on while the fan responds to its cooling or humidity request"
        elif heater_on and fan_on:
            status, reason = "heating and ventilating", "Temperature is in the deadband, so the heater keeps its previous state independently of the humidity fan request"
        elif heater_on and mister_on:
            status, reason = "heating and humidifying", "Temperature control is heating while the mister raises humidity toward its target"
        elif mister_on:
            status, reason = "humidifying", "The mister is raising humidity toward its configured target"
        elif fan_on and humidity_request and temperature < target + temp_band:
            status, reason = "ventilating", "Humidity is above its configured maximum; ventilation is reducing humidity"
        elif fan_on and room_temperature_cooling_request:
            status, reason = (
                "ventilating",
                "The room is warmer than the terrarium; ventilation starts early at the target temperature",
            )
        elif fan_on:
            status, reason = "ventilating", "Ventilation is cooling the enclosure"
        elif heater_on:
            status, reason = "heating", "Temperature is below the configured heating band"
        elif humidity is None:
            status, reason = "humidity sensor unavailable", "Temperature control is active; humidity ventilation is suspended until the humidity sensor reports a valid value"
        elif humidity < humidity_fan_stop:
            status, reason = "holding", "Temperature is in range; humidity is below the fan ventilation threshold"
        else:
            status, reason = "holding", "Temperature is in range"

        return {
            **details,
            "status": status,
            "heater_on": heater_on,
            "fan_on": fan_on,
            "fan_speed_percentage": fan_percentage,
            "fan_speed_reported_percentage": self._reported_fan_percentage(),
            "fan_rpm_alert_active": self._fan_rpm_alert_active,
            "fan_breeze_active": breeze_active,
            "reason": reason,
            "heater_reason": heater_reason,
            "fan_reason": "; ".join(fan_reasons),
            "humidity_reason": humidity_reason,
            "mister_reason": mister_reason,
            "heater_requested": heater_on,
            "fan_requested": fan_on,
            "mister_requested": mister_on,
            "grow_light_requested": bool(
                self.enabled
                and self.settings[CONF_GROW_LIGHT]
                and grow_brightness > 0
            ),
            "rgb_light_requested": bool(
                self.enabled
                and self.settings[CONF_RGB_LIGHT]
                and rgb_brightness > 0
            ),
            "heater_state_reported": self._is_on(CONF_HEATER),
            "fan_state_reported": self._is_on(CONF_FAN),
            "mister_state_reported": self._is_on(CONF_MISTER),
        }

    def _temperature_celsius(self) -> float | None:
        """Read the selected temperature sensor, normalized to Celsius."""
        return self._temperature_entity_celsius(
            self.settings[CONF_TEMPERATURE_SENSOR]
        )

    def _room_temperature_celsius(self) -> float | None:
        """Read the optional room temperature sensor, normalized to Celsius."""
        entity_id = self.settings.get(CONF_ROOM_TEMPERATURE_SENSOR)
        if not entity_id:
            return None
        return self._temperature_entity_celsius(entity_id)

    def _temperature_entity_celsius(self, entity_id: str) -> float | None:
        """Read one temperature sensor, normalized to Celsius."""
        state = self.hass.states.get(entity_id)
        value = self._number(state.state if state else None)
        if value is None:
            return None
        unit = (state.attributes.get("unit_of_measurement") if state else None) or UnitOfTemperature.CELSIUS
        if unit == UnitOfTemperature.FAHRENHEIT:
            value = TemperatureConverter.convert(
                value, UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.CELSIUS
            )
        elif unit != UnitOfTemperature.CELSIUS:
            _LOGGER.warning("Terrarium temperature sensor %s reports unexpected unit %s", entity_id, unit)
            return None
        return float(value)

    def _humidity(self) -> float | None:
        """Read relative humidity in percent."""
        state = self.hass.states.get(self.settings[CONF_HUMIDITY_SENSOR])
        value = self._number(state.state if state else None)
        if value is None or not 0 <= value <= 100:
            return None
        return value

    def _fan_rpm(self) -> float | None:
        """Read a valid nonnegative RPM value from the optional sensor."""
        entity_id = self.settings.get(CONF_FAN_RPM_SENSOR)
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        rpm = self._number(state.state if state else None)
        return rpm if rpm is not None and rpm >= 0 else None

    async def _async_update_fan_rpm_alert(
        self, fan_requested: bool, rpm: float | None
    ) -> None:
        """Create or clear the persistent notification for a stalled fan."""
        has_rpm_sensor = bool(self.settings.get(CONF_FAN_RPM_SENSOR))
        (
            self._fan_zero_rpm_since,
            alert_due,
            clear_alert,
        ) = fan_rpm_alert_state(
            fan_requested and has_rpm_sensor,
            rpm if has_rpm_sensor else None,
            self._fan_zero_rpm_since,
            monotonic(),
            FAN_RPM_ALERT_DELAY_SECONDS,
        )
        if alert_due:
            if not self._fan_rpm_alert_active:
                persistent_notification.async_create(
                    self.hass,
                    (
                        f"{self.settings[CONF_FAN_RPM_SENSOR]} has reported 0 RPM "
                        f"for at least {FAN_RPM_ALERT_DELAY_SECONDS} seconds while "
                        "ventilation is commanded on. Check the fan and RPM sensor."
                    ),
                    title=f"{self.settings[CONF_NAME]}: Fan RPM alert",
                    notification_id=self._fan_rpm_notification_id,
                )
            self._fan_rpm_alert_active = True
        elif clear_alert:
            if self._fan_rpm_alert_active or not self._fan_rpm_alert_initialized:
                persistent_notification.async_dismiss(
                    self.hass, self._fan_rpm_notification_id
                )
            self._fan_rpm_alert_active = False
        self._fan_rpm_alert_initialized = True

    @staticmethod
    def _number(value: str | None) -> float | None:
        """Convert an entity state to a finite number."""
        if value in (None, "unknown", "unavailable", "none", ""):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if number == number and abs(number) != float("inf") else None

    def _is_on(self, key: str) -> bool:
        entity_id = self.settings.get(key)
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        return bool(state and state.state == "on")

    def _fan_supports_percentage(self) -> bool:
        """Return whether the selected fan supports percentage speed control."""
        entity_id = self.settings.get(CONF_FAN, "")
        state = self.hass.states.get(entity_id)
        if not entity_id.startswith("fan.") or state is None:
            return False
        return bool(
            int(state.attributes.get("supported_features", 0) or 0)
            & FanEntityFeature.SET_SPEED
        )

    def _reported_fan_percentage(self) -> int | None:
        """Return the speed reported by the fan entity, if available."""
        state = self.hass.states.get(self.settings.get(CONF_FAN, ""))
        percentage = state.attributes.get("percentage") if state else None
        if isinstance(percentage, (int, float)) and not isinstance(percentage, bool):
            return round(percentage)
        return None

    async def _set_scheduled_lights(
        self,
        grow_brightness: int,
        rgb_brightness: int,
        rgb_color: tuple[int, int, int] | None,
    ) -> bool:
        """Apply the current schedule to the optional grow and RGB lights."""
        grow_success = await self._set_light(
            self.settings[CONF_GROW_LIGHT], grow_brightness
        )
        rgb_success = await self._set_light(
            self.settings[CONF_RGB_LIGHT], rgb_brightness, rgb_color
        )
        return grow_success and rgb_success

    async def _set_light(
        self,
        entity_id: str,
        brightness_percentage: int,
        rgb_color: tuple[int, int, int] | None = None,
    ) -> bool:
        """Set a scheduled light's brightness and optional RGB color."""
        if not entity_id:
            return True
        current = self.hass.states.get(entity_id)
        if current is None or current.state in ("unknown", "unavailable"):
            _LOGGER.warning("Terrarium light %s is unavailable", entity_id)
            return False
        if brightness_percentage <= 0:
            if current.state == "off":
                return True
            service = "turn_off"
            service_data = {ATTR_ENTITY_ID: entity_id}
        else:
            modes = set(current.attributes.get("supported_color_modes", []) or [])
            if brightness_percentage < 100 and not modes.difference({"onoff"}):
                _LOGGER.error(
                    "Terrarium light %s does not support the requested dimming",
                    entity_id,
                )
                return False
            if rgb_color is not None and not modes.intersection(
                {"hs", "xy", "rgb", "rgbw", "rgbww"}
            ):
                _LOGGER.error(
                    "Terrarium light %s does not support the requested RGB color",
                    entity_id,
                )
                return False
            current_brightness = current.attributes.get("brightness")
            current_percentage = (
                round(float(current_brightness) * 100 / 255)
                if current_brightness is not None
                else None
            )
            if (
                current.state == "on"
                and brightness_percentage == 100
                and current_percentage is None
                and rgb_color is None
            ):
                return True
            current_color = current.attributes.get("rgb_color")
            color_matches = rgb_color is None or (
                current_color is not None
                and len(current_color) == 3
                and all(
                    abs(int(current) - target) <= 8
                    for current, target in zip(current_color, rgb_color)
                )
            )
            if (
                current.state == "on"
                and current_percentage is not None
                and current_percentage == brightness_percentage
                and color_matches
            ):
                return True
            service = "turn_on"
            service_data = {
                ATTR_ENTITY_ID: entity_id,
                "brightness_pct": brightness_percentage,
                "transition": int(UPDATE_INTERVAL.total_seconds()),
            }
            if rgb_color is not None:
                service_data["rgb_color"] = list(rgb_color)
        try:
            await self.hass.services.async_call(
                "light", service, service_data, blocking=True
            )
        except HomeAssistantError:
            _LOGGER.exception("Unable to control terrarium light %s", entity_id)
            return False
        return True

    def _periodic_breeze(self, eligible: bool, now: float) -> bool:
        """Run a brief breeze on its configured interval while conditions allow."""
        if not eligible:
            self._breeze_until = None
            self._next_breeze_at = None
            return False
        active, self._next_breeze_at, self._breeze_until = periodic_breeze_state(
            now,
            self._next_breeze_at,
            self._breeze_until,
            float(self.settings[CONF_FAN_BREEZE_INTERVAL]) * 60,
            float(self.settings[CONF_FAN_BREEZE_DURATION]),
        )
        return active

    def _defer_next_breeze(self, now: float) -> None:
        """Restart the breeze interval after ventilation demand or suppression."""
        self._breeze_until = None
        self._next_breeze_at = now + float(
            self.settings[CONF_FAN_BREEZE_INTERVAL]
        ) * 60

    async def _set_output(
        self, key: str, turn_on: bool, percentage: int | None = None
    ) -> bool:
        """Call the selected switch or fan service only when needed."""
        entity_id = self.settings.get(key)
        if not entity_id:
            return True
        current = self.hass.states.get(entity_id)
        if current is None or current.state in ("unknown", "unavailable"):
            _LOGGER.warning("Terrarium output %s is unavailable", entity_id)
            return False
        percentage_supported = (
            key == CONF_FAN
            and turn_on
            and percentage is not None
            and self._fan_supports_percentage()
        )
        current_percentage = current.attributes.get("percentage")
        if (
            (current.state == "on") == turn_on
            and (
                not percentage_supported
                or current.state != "on"
                or current_percentage == percentage
            )
        ):
            return True
        domain = entity_id.split(".", 1)[0]
        if domain not in ("switch", "fan"):
            _LOGGER.error("Terrarium output %s must be a switch or fan entity", entity_id)
            return False
        try:
            service_data = {ATTR_ENTITY_ID: entity_id}
            if percentage_supported:
                service_data["percentage"] = percentage
            await self.hass.services.async_call(
                domain,
                "turn_on" if turn_on else "turn_off",
                service_data,
                blocking=True,
            )
        except HomeAssistantError:
            _LOGGER.exception("Unable to control terrarium output %s", entity_id)
            return False
        return True

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or pause control and persist that choice."""
        self.enabled = enabled
        self.settings[CONF_ENABLED] = enabled
        options = {**self.entry.options, CONF_ENABLED: enabled}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        await self.async_refresh()

    async def async_set_night_mode_enabled(self, enabled: bool) -> None:
        """Enable or disable the scheduled night mode and persist that choice."""
        self.night_mode_enabled = enabled
        self.settings[CONF_NIGHT_MODE_ENABLED] = enabled
        options = {**self.entry.options, CONF_NIGHT_MODE_ENABLED: enabled}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        await self.async_refresh()

    async def async_set_setting(self, key: str, value: float) -> None:
        """Persist a setting after checking that its related limits remain valid."""
        updated = {**self.settings, key: value}
        if float(updated[CONF_MAX_TEMPERATURE]) <= (
            float(updated[CONF_TARGET_TEMPERATURE])
            + float(updated[CONF_TEMPERATURE_HYSTERESIS])
        ):
            raise HomeAssistantError(
                "Maximum safe temperature must exceed target temperature plus deadband"
            )
        if float(updated[CONF_MIN_FAN_TEMPERATURE]) >= float(
            updated[CONF_MAX_TEMPERATURE]
        ):
            raise HomeAssistantError(
                "Minimum fan temperature must be below maximum safe temperature"
            )
        if not (
            float(updated[CONF_MIN_HUMIDITY])
            < float(updated[CONF_TARGET_HUMIDITY])
            < float(updated[CONF_MAX_HUMIDITY])
        ):
            raise HomeAssistantError(
                "Humidity settings must satisfy minimum < target < maximum"
            )
        if float(updated[CONF_FAN_HUMIDITY_FULL_SPEED]) < float(
            updated[CONF_MAX_HUMIDITY]
        ):
            raise HomeAssistantError(
                "Fan full-speed humidity must be at least the maximum humidity threshold"
            )
        self.settings[key] = value
        options = {**self.entry.options, key: value}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        await self.async_refresh()

    async def async_shutdown(self) -> None:
        """Cancel scheduled coordinator work."""
        await super().async_shutdown()

    async def async_prepare_unload(self) -> None:
        """Leave all configured outputs off when the user removes the integration."""
        self.enabled = False
        await self._set_output(CONF_HEATER, False)
        await self._set_output(CONF_FAN, False)
        await self._set_output(CONF_MISTER, False)
        await self._set_light(self.settings[CONF_GROW_LIGHT], 0)
        await self._set_light(self.settings[CONF_RGB_LIGHT], 0)
        await self._async_update_fan_rpm_alert(False, None)
