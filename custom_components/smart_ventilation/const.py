"""Constants for Smart Ventilation."""

from __future__ import annotations

from datetime import time

DOMAIN = "smart_ventilation"
NAME = "Smart Ventilation"

SUBENTRY_ROOM = "room"

# Hub configuration
CONF_FAN = "fan"
CONF_WEATHER = "weather"
CONF_OUTSIDE_TEMPERATURE = "outside_temperature"
CONF_OUTSIDE_HUMIDITY = "outside_humidity"

# Room configuration
CONF_TEMPERATURE = "temperature"
CONF_HUMIDITY = "humidity"
CONF_CO2 = "co2"
CONF_THERMOSTAT = "thermostat"
CONF_COOLING = "cooling"
CONF_OVERRIDES = "overrides"

# Tuning. The room keys match the fields of control.RoomTuning.
TARGET_TEMPERATURE = "target_temperature"
TEMPERATURE_GAIN = "temperature_gain"
MAX_TEMPERATURE_DEMAND = "max_temperature_demand"
MIN_HUMIDITY = "min_humidity"
MAX_HUMIDITY = "max_humidity"
HUMIDITY_RANGE = "humidity_range"
MAX_HUMIDITY_DEMAND = "max_humidity_demand"
TARGET_CO2 = "target_co2"
CO2_RANGE = "co2_range"
MAX_CO2_DEMAND = "max_co2_demand"
MIN_SPEED = "min_speed"
MAX_NIGHT_SPEED = "max_night_speed"

NIGHT_START = "night_start"
NIGHT_END = "night_end"

DEFAULT_TUNING: dict[str, float] = {
    TARGET_TEMPERATURE: 21,
    TEMPERATURE_GAIN: 5,
    MAX_TEMPERATURE_DEMAND: 50,
    MIN_HUMIDITY: 40,
    MAX_HUMIDITY: 60,
    HUMIDITY_RANGE: 20,
    MAX_HUMIDITY_DEMAND: 50,
    TARGET_CO2: 500,
    CO2_RANGE: 1500,
    MAX_CO2_DEMAND: 75,
    MIN_SPEED: 1,
    MAX_NIGHT_SPEED: 100,
}
DEFAULT_NIGHT = {NIGHT_START: time(22), NIGHT_END: time(8)}
