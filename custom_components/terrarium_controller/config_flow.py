"""UI configuration for Terrarium Controller."""

from __future__ import annotations

from datetime import time

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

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
)
from .light_control import (
    DAYLIGHT_RGB,
    MOONLIGHT_RGB,
    SUNRISE_RGB,
    SUNSET_RGB,
    parse_rgb_color_waypoints,
)


def _light_schedule_error(user_input: dict) -> str | None:
    """Validate the shared light schedule and avoid overlapping ramps."""
    if user_input.get(CONF_GROW_LIGHT) and (
        user_input[CONF_GROW_LIGHT] == user_input.get(CONF_RGB_LIGHT)
    ):
        return "light_entities_must_be_distinct"

    start = time.fromisoformat(user_input[CONF_LIGHT_DAY_START])
    end = time.fromisoformat(user_input[CONF_LIGHT_DAY_END])
    if start >= end:
        return "light_day_times_must_be_ordered"

    day_minutes = (
        end.hour * 60 + end.minute - start.hour * 60 - start.minute
    )
    transition = user_input[CONF_LIGHT_TRANSITION_MINUTES]
    if transition > 0 and transition * 2 >= day_minutes:
        return "light_ramp_too_long"
    try:
        parse_rgb_color_waypoints(
            user_input.get(CONF_RGB_COLOR_WAYPOINTS, ""),
            start,
            end,
        )
    except ValueError:
        return "rgb_color_waypoints_invalid"
    return None


def _schema(defaults: dict) -> vol.Schema:
    """Return a form that selects the user's entities and control limits."""
    if CONF_MIN_FAN_TEMPERATURE not in defaults:
        max_temperature = float(defaults.get(CONF_MAX_TEMPERATURE, 18))
        defaults[CONF_MIN_FAN_TEMPERATURE] = min(18, max(0, max_temperature - 0.5))
    if CONF_MAX_HUMIDITY in defaults and CONF_HUMIDITY_HYSTERESIS in defaults:
        minimum = defaults.get(
            CONF_MIN_HUMIDITY,
            max(0, defaults[CONF_MAX_HUMIDITY] - defaults[CONF_HUMIDITY_HYSTERESIS]),
        )
        defaults.setdefault(CONF_MIN_HUMIDITY, minimum)
        defaults.setdefault(
            CONF_TARGET_HUMIDITY,
            (minimum + defaults[CONF_MAX_HUMIDITY]) / 2,
        )

    def required(key: str, fallback=None):
        if key in defaults:
            return vol.Required(key, default=defaults[key])
        if fallback is not None:
            return vol.Required(key, default=fallback)
        return vol.Required(key)

    def optional(key: str):
        if defaults.get(key):
            return vol.Optional(key, default=defaults[key])
        return vol.Optional(key)

    return vol.Schema(
        {
            required(CONF_NAME, "Terrarium"): selector.TextSelector(),
            required(CONF_TEMPERATURE_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
            ),
            optional(CONF_ROOM_TEMPERATURE_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
            ),
            required(CONF_HUMIDITY_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", device_class="humidity")
            ),
            optional(CONF_HEATER): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="switch")
            ),
            optional(CONF_FAN): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["fan", "switch"])
            ),
            optional(CONF_FAN_RPM_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            ),
            required(CONF_FAN_BREEZE_ENABLED, True): selector.BooleanSelector(),
            required(CONF_FAN_BREEZE_SPEED, 30): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_FAN_BREEZE_DURATION, 30): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=599, step=1, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_FAN_BREEZE_INTERVAL, 15): selector.NumberSelector(
                selector.NumberSelectorConfig(min=2, max=180, step=1, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_FAN_DEMAND_START_SPEED, 30): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=99, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_FAN_HUMIDITY_FULL_SPEED, 100): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=100, step=1, unit_of_measurement="%RH", mode=selector.NumberSelectorMode.BOX)
            ),
            optional(CONF_GROW_LIGHT): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="light")
            ),
            optional(CONF_RGB_LIGHT): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="light")
            ),
            required(CONF_LIGHT_DAY_START, "06:00:00"): selector.TimeSelector(),
            required(CONF_LIGHT_DAY_END, "20:00:00"): selector.TimeSelector(),
            required(CONF_LIGHT_TRANSITION_MINUTES, 30): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=180, step=1, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_GROW_LIGHT_DAY_BRIGHTNESS, 100): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_RGB_LIGHT_DAY_BRIGHTNESS, 100): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_RGB_MOONLIGHT_BRIGHTNESS, 5): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=30, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_RGB_MOONLIGHT_COLOR, list(MOONLIGHT_RGB)): (
                selector.ColorRGBSelector()
            ),
            required(CONF_RGB_SUNRISE_COLOR, list(SUNRISE_RGB)): (
                selector.ColorRGBSelector()
            ),
            required(CONF_RGB_DAYLIGHT_COLOR, list(DAYLIGHT_RGB)): (
                selector.ColorRGBSelector()
            ),
            required(CONF_RGB_SUNSET_COLOR, list(SUNSET_RGB)): (
                selector.ColorRGBSelector()
            ),
            required(CONF_RGB_COLOR_WAYPOINTS, ""): selector.TextSelector(),
            vol.Optional(CONF_MISTER): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["fan", "switch"])
            ),
            required(CONF_TARGET_TEMPERATURE): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=60, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_TEMPERATURE_HYSTERESIS): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.2, max=10, step=0.1, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_MAX_TEMPERATURE): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=70, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_MIN_FAN_TEMPERATURE, 18): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=50, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_MIN_HUMIDITY): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=99, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_TARGET_HUMIDITY): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_MAX_HUMIDITY): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_HUMIDITY_HYSTERESIS): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=30, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_NIGHT_START, "22:00:00"): selector.TimeSelector(),
            required(CONF_NIGHT_END, "06:00:00"): selector.TimeSelector(),
        }
    )


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up a terrarium controller from Home Assistant's UI."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        """Collect sensor, switch, and target settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_NIGHT_START] == user_input[CONF_NIGHT_END]:
                errors["base"] = "night_times_must_differ"
            elif user_input[CONF_MAX_TEMPERATURE] <= user_input[CONF_TARGET_TEMPERATURE] + user_input[CONF_TEMPERATURE_HYSTERESIS]:
                errors["base"] = "safety_limit_must_exceed_target"
            elif user_input[CONF_MIN_FAN_TEMPERATURE] >= user_input[CONF_MAX_TEMPERATURE]:
                errors["base"] = "fan_minimum_must_be_below_safety_limit"
            elif user_input[CONF_FAN_BREEZE_DURATION] >= (
                user_input[CONF_FAN_BREEZE_INTERVAL] * 60
            ):
                errors["base"] = "fan_breeze_duration_must_be_shorter_than_interval"
            elif user_input[CONF_FAN_HUMIDITY_FULL_SPEED] < user_input[CONF_MAX_HUMIDITY]:
                errors["base"] = "fan_humidity_curve_must_reach_maximum"
            elif (light_error := _light_schedule_error(user_input)) is not None:
                errors["base"] = light_error
            elif not (
                user_input[CONF_MIN_HUMIDITY]
                < user_input[CONF_TARGET_HUMIDITY]
                < user_input[CONF_MAX_HUMIDITY]
            ):
                errors["base"] = "humidity_limits_must_be_ordered"
            elif user_input.get(CONF_MISTER) and user_input.get(CONF_MISTER) in (
                user_input.get(CONF_HEATER),
                user_input.get(CONF_FAN),
            ):
                errors["base"] = "mister_must_be_distinct"
            else:
                user_input[CONF_HEATER] = user_input.get(CONF_HEATER) or ""
                user_input[CONF_FAN] = user_input.get(CONF_FAN) or ""
                user_input[CONF_RGB_COLOR_WAYPOINTS] = (
                    user_input.get(CONF_RGB_COLOR_WAYPOINTS) or ""
                )
                user_input[CONF_MISTER] = user_input.get(CONF_MISTER) or ""
                user_input[CONF_ROOM_TEMPERATURE_SENSOR] = (
                    user_input.get(CONF_ROOM_TEMPERATURE_SENSOR) or ""
                )
                user_input[CONF_FAN_RPM_SENSOR] = (
                    user_input.get(CONF_FAN_RPM_SENSOR) or ""
                )
                user_input[CONF_GROW_LIGHT] = user_input.get(CONF_GROW_LIGHT) or ""
                user_input[CONF_RGB_LIGHT] = user_input.get(CONF_RGB_LIGHT) or ""
                return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema(user_input or {}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Allow later changes from the integration's Configure button."""
        return TerrariumOptionsFlow()


class TerrariumOptionsFlow(config_entries.OptionsFlow):
    """Edit entities and control limits after setup."""

    async def async_step_init(self, user_input: dict | None = None):
        """Update the controller's settings."""
        defaults = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            user_input[CONF_ENABLED] = defaults.get(CONF_ENABLED, True)
            user_input[CONF_NIGHT_MODE_ENABLED] = defaults.get(CONF_NIGHT_MODE_ENABLED, True)
            user_input[CONF_HEATER] = user_input.get(CONF_HEATER) or ""
            user_input[CONF_FAN] = user_input.get(CONF_FAN) or ""
            user_input[CONF_RGB_COLOR_WAYPOINTS] = (
                user_input.get(CONF_RGB_COLOR_WAYPOINTS) or ""
            )
            user_input[CONF_MISTER] = user_input.get(CONF_MISTER) or ""
            user_input[CONF_ROOM_TEMPERATURE_SENSOR] = (
                user_input.get(CONF_ROOM_TEMPERATURE_SENSOR) or ""
            )
            user_input[CONF_FAN_RPM_SENSOR] = (
                user_input.get(CONF_FAN_RPM_SENSOR) or ""
            )
            user_input[CONF_GROW_LIGHT] = user_input.get(CONF_GROW_LIGHT) or ""
            user_input[CONF_RGB_LIGHT] = user_input.get(CONF_RGB_LIGHT) or ""
            if user_input[CONF_NIGHT_START] == user_input[CONF_NIGHT_END]:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "night_times_must_differ"},
                )
            if user_input[CONF_MAX_TEMPERATURE] <= user_input[CONF_TARGET_TEMPERATURE] + user_input[CONF_TEMPERATURE_HYSTERESIS]:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "safety_limit_must_exceed_target"},
                )
            if user_input[CONF_MIN_FAN_TEMPERATURE] >= user_input[CONF_MAX_TEMPERATURE]:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "fan_minimum_must_be_below_safety_limit"},
                )
            if user_input[CONF_FAN_BREEZE_DURATION] >= (
                user_input[CONF_FAN_BREEZE_INTERVAL] * 60
            ):
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "fan_breeze_duration_must_be_shorter_than_interval"},
                )
            if user_input[CONF_FAN_HUMIDITY_FULL_SPEED] < user_input[CONF_MAX_HUMIDITY]:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "fan_humidity_curve_must_reach_maximum"},
                )
            if (light_error := _light_schedule_error(user_input)) is not None:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": light_error},
                )
            if not (
                user_input[CONF_MIN_HUMIDITY]
                < user_input[CONF_TARGET_HUMIDITY]
                < user_input[CONF_MAX_HUMIDITY]
            ):
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "humidity_limits_must_be_ordered"},
                )
            if user_input.get(CONF_MISTER) and user_input[CONF_MISTER] in (
                user_input.get(CONF_HEATER),
                user_input.get(CONF_FAN),
            ):
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "mister_must_be_distinct"},
                )
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(defaults))
