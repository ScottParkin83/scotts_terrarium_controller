"""Constants for Terrarium Controller."""

from datetime import timedelta

DOMAIN = "terrarium_controller"
PLATFORMS = ["sensor", "switch"]
UPDATE_INTERVAL = timedelta(seconds=15)

CONF_NAME = "name"
CONF_TEMPERATURE_SENSOR = "temperature_sensor"
CONF_ROOM_TEMPERATURE_SENSOR = "room_temperature_sensor"
CONF_HUMIDITY_SENSOR = "humidity_sensor"
CONF_HEATER = "heater"
CONF_FAN = "fan"
CONF_FAN_BREEZE_ENABLED = "fan_breeze_enabled"
CONF_FAN_BREEZE_SPEED = "fan_breeze_speed"
CONF_FAN_BREEZE_DURATION = "fan_breeze_duration"
CONF_FAN_BREEZE_INTERVAL = "fan_breeze_interval"
CONF_FAN_DEMAND_START_SPEED = "fan_demand_start_speed"
CONF_FAN_HUMIDITY_FULL_SPEED = "fan_humidity_full_speed"
CONF_MISTER = "mister"
CONF_TARGET_TEMPERATURE = "target_temperature"
CONF_TEMPERATURE_HYSTERESIS = "temperature_hysteresis"
CONF_MAX_TEMPERATURE = "max_temperature"
CONF_MIN_FAN_TEMPERATURE = "min_fan_temperature"
CONF_MIN_HUMIDITY = "min_humidity"
CONF_TARGET_HUMIDITY = "target_humidity"
CONF_MAX_HUMIDITY = "max_humidity"
CONF_HUMIDITY_HYSTERESIS = "humidity_hysteresis"
CONF_ENABLED = "enabled"
CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_NIGHT_MODE_ENABLED = "night_mode_enabled"

CONFIG_KEYS = (
    CONF_NAME,
    CONF_TEMPERATURE_SENSOR,
    CONF_ROOM_TEMPERATURE_SENSOR,
    CONF_HUMIDITY_SENSOR,
    CONF_HEATER,
    CONF_FAN,
    CONF_FAN_BREEZE_ENABLED,
    CONF_FAN_BREEZE_SPEED,
    CONF_FAN_BREEZE_DURATION,
    CONF_FAN_BREEZE_INTERVAL,
    CONF_FAN_DEMAND_START_SPEED,
    CONF_FAN_HUMIDITY_FULL_SPEED,
    CONF_MISTER,
    CONF_TARGET_TEMPERATURE,
    CONF_TEMPERATURE_HYSTERESIS,
    CONF_MAX_TEMPERATURE,
    CONF_MIN_FAN_TEMPERATURE,
    CONF_MIN_HUMIDITY,
    CONF_TARGET_HUMIDITY,
    CONF_MAX_HUMIDITY,
    CONF_HUMIDITY_HYSTERESIS,
)
