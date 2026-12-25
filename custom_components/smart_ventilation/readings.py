"""Read measurements from Home Assistant states."""

from __future__ import annotations

from collections.abc import Mapping
from math import isfinite
from typing import Any

from homeassistant.components.climate import HVACMode
from homeassistant.components.weather import (
    ATTR_WEATHER_HUMIDITY,
    ATTR_WEATHER_TEMPERATURE,
    ATTR_WEATHER_TEMPERATURE_UNIT,
)
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CONF_CO2,
    CONF_HUMIDITY,
    CONF_OUTSIDE_HUMIDITY,
    CONF_OUTSIDE_TEMPERATURE,
    CONF_TEMPERATURE,
    CONF_THERMOSTAT,
    CONF_WEATHER,
)
from .control import OutsideAir, RoomReadings


def to_float(value: Any) -> float | None:
    """Return a finite number, or None."""
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if isfinite(number) else None


def _celsius(hass: HomeAssistant, value: Any, unit: str | None) -> float | None:
    number = to_float(value)
    unit = unit or hass.config.units.temperature_unit
    if number is None or unit not in TemperatureConverter.VALID_UNITS:
        return None
    return TemperatureConverter.convert(number, unit, UnitOfTemperature.CELSIUS)


def _sensor(hass: HomeAssistant, entity_id: str | None) -> float | None:
    state = hass.states.get(entity_id) if entity_id else None
    return to_float(state.state) if state else None


def _temperature_sensor(hass: HomeAssistant, entity_id: str | None) -> float | None:
    state = hass.states.get(entity_id) if entity_id else None
    if state is None:
        return None
    return _celsius(hass, state.state, state.attributes.get(ATTR_UNIT_OF_MEASUREMENT))


def read_outside(hass: HomeAssistant, config: Mapping[str, Any]) -> OutsideAir:
    """Read the outside air. A configured sensor replaces the weather's value."""
    temperature = humidity = None
    weather = hass.states.get(config[CONF_WEATHER]) if CONF_WEATHER in config else None
    if weather and weather.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        temperature = _celsius(
            hass,
            weather.attributes.get(ATTR_WEATHER_TEMPERATURE),
            weather.attributes.get(ATTR_WEATHER_TEMPERATURE_UNIT),
        )
        humidity = to_float(weather.attributes.get(ATTR_WEATHER_HUMIDITY))
    if CONF_OUTSIDE_TEMPERATURE in config:
        temperature = _temperature_sensor(hass, config[CONF_OUTSIDE_TEMPERATURE])
    if CONF_OUTSIDE_HUMIDITY in config:
        humidity = _sensor(hass, config[CONF_OUTSIDE_HUMIDITY])
    return OutsideAir(temperature=temperature, humidity=humidity)


def read_room(hass: HomeAssistant, config: Mapping[str, Any]) -> RoomReadings:
    """Read the sensors of a room."""
    thermostat = (
        hass.states.get(config[CONF_THERMOSTAT]) if CONF_THERMOSTAT in config else None
    )
    return RoomReadings(
        temperature=_temperature_sensor(hass, config.get(CONF_TEMPERATURE)),
        humidity=_sensor(hass, config.get(CONF_HUMIDITY)),
        co2=_sensor(hass, config.get(CONF_CO2)),
        heating=thermostat is not None
        and thermostat.state in (HVACMode.HEAT, HVACMode.HEAT_COOL),
    )
