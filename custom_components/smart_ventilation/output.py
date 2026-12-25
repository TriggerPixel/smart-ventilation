"""Read and set the speed of a light, fan or number entity as a percentage."""

from __future__ import annotations

from math import ceil, floor
from typing import Any

from homeassistant.components.fan import (
    ATTR_PERCENTAGE,
    ATTR_PERCENTAGE_STEP,
    SERVICE_SET_PERCENTAGE,
    FanEntityFeature,
)
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_SUPPORTED_COLOR_MODES,
    brightness_supported,
)
from homeassistant.components.number import (
    ATTR_MAX,
    ATTR_MIN,
    ATTR_STEP,
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State, split_entity_id

from .readings import to_float

FAN_DOMAINS = ["light", "fan", "number"]
# Smaller differences are not worth a command; dimmers round to 8 bits anyway.
TOLERANCE = 1

type Command = tuple[str, str, dict[str, Any]]


def is_available(state: State | None) -> bool:
    """Return if the entity can be controlled."""
    if state is None or state.state == STATE_UNAVAILABLE:
        return False
    # A number may have no known value yet, but can still be set.
    return state.state != STATE_UNKNOWN or state.domain == "number"


def supports_speed(state: State) -> bool:
    """Return if the entity has an adjustable speed."""
    if state.domain == "light":
        return brightness_supported(state.attributes.get(ATTR_SUPPORTED_COLOR_MODES))
    if state.domain == "fan":
        return bool(
            state.attributes.get(ATTR_SUPPORTED_FEATURES, 0)
            & FanEntityFeature.SET_SPEED
        )
    return state.domain == "number"


def current_speed(state: State) -> float | None:
    """Return the reported speed in %, or None if it is not known."""
    if state.domain == "number":
        low, high = _number_range(state)
        value = to_float(state.state)
        return None if value is None else (value - low) / (high - low) * 100
    if state.state != STATE_ON:
        return 0
    if state.domain == "fan":
        return to_float(state.attributes.get(ATTR_PERCENTAGE))
    brightness = to_float(state.attributes.get(ATTR_BRIGHTNESS))
    return None if brightness is None else brightness / 255 * 100


def supported_speed(state: State, speed: float) -> float:
    """Return the speed that the entity can actually run at, nearest to speed.

    Ties go to the quieter step. A speed above 0 never becomes 0.
    """
    if speed <= 0:
        return 0
    if state.domain == "fan":
        step = to_float(state.attributes.get(ATTR_PERCENTAGE_STEP)) or 1
    elif state.domain == "number":
        low, high = _number_range(state)
        step = (to_float(state.attributes.get(ATTR_STEP)) or 1) / (high - low) * 100
    else:
        return speed
    return min(max(ceil(speed / step - 0.5 - 1e-9), 1) * step, 100)


def matches(state: State, speed: float) -> bool:
    """Return if the entity already runs at (about) this speed."""
    current = current_speed(state)
    if current is None:
        return False
    wanted = supported_speed(state, speed)
    # Off and the lowest speed may be within tolerance, but are not the same.
    return (current > 0) == (wanted > 0) and abs(current - wanted) <= TOLERANCE + 1e-9


def speed_command(state: State, speed: float) -> Command:
    """Return the action that sets the speed."""
    target: dict[str, Any] = {ATTR_ENTITY_ID: state.entity_id}
    domain = split_entity_id(state.entity_id)[0]
    wanted = supported_speed(state, speed)
    if domain == "number":
        low, high = _number_range(state)
        value = round(low + wanted / 100 * (high - low), 6)
        return domain, SERVICE_SET_VALUE, {**target, ATTR_VALUE: value}
    if wanted <= 0:
        return domain, SERVICE_TURN_OFF, target
    if domain == "light":
        return domain, SERVICE_TURN_ON, {**target, ATTR_BRIGHTNESS_PCT: wanted}
    # Home Assistant rounds a percentage up to the next step, so round down here.
    data = {**target, ATTR_PERCENTAGE: max(floor(wanted + 1e-9), 1)}
    features = state.attributes.get(ATTR_SUPPORTED_FEATURES, 0)
    if state.state != STATE_ON and features & FanEntityFeature.TURN_ON:
        return domain, SERVICE_TURN_ON, data
    return domain, SERVICE_SET_PERCENTAGE, data


async def async_set_speed(hass: HomeAssistant, state: State, speed: float) -> None:
    """Send the speed to the entity."""
    domain, service, data = speed_command(state, speed)
    await hass.services.async_call(domain, service, data, blocking=True)


def _number_range(state: State) -> tuple[float, float]:
    low = to_float(state.attributes.get(ATTR_MIN))
    high = to_float(state.attributes.get(ATTR_MAX))
    if low is None or high is None or high <= low:
        return 0, 100
    return low, high
