"""Speeds of lights, fans and numbers."""

from homeassistant.components.fan import FanEntityFeature
from homeassistant.core import State
import pytest

from custom_components.smart_ventilation.output import (
    current_speed,
    is_available,
    matches,
    speed_command,
    supports_speed,
)

FEATURES = FanEntityFeature.SET_SPEED | FanEntityFeature.TURN_ON


def fan(state="on", percentage=None, step=100 / 3, features=FEATURES) -> State:
    return State(
        "fan.x",
        state,
        {
            "percentage": percentage,
            "percentage_step": step,
            "supported_features": features,
        },
    )


def light(state="on", brightness=None) -> State:
    return State("light.x", state, {"brightness": brightness})


def volt(value, step=0.1) -> State:
    return State("number.x", str(value), {"min": 0, "max": 10, "step": step})


@pytest.mark.parametrize(
    ("state", "speed", "expected"),
    [
        (light("on", 19 * 2.55), 20, True),
        (light("on", 18 * 2.55), 20, False),
        (light("on"), 20, False),
        (light("off"), 1, False),  # Off is not the lowest speed
        (light("off"), 0, True),
        (light("on", 3), 0, False),
        (fan("on", 33), 20, True),  # Lowest of three speeds
        (fan("on", 33), 60, False),
        (fan("off", 0), 1, False),
        (volt(2), 20, True),
        (volt(3), 20, False),
        (volt(0), 1, False),
        (volt("unknown"), 0, False),
    ],
)
def test_matches(state, speed, expected) -> None:
    assert matches(state, speed) is expected


@pytest.mark.parametrize(
    ("state", "speed", "service", "data"),
    [
        (light(), 42, "turn_on", {"brightness_pct": 42}),
        (light(), 0, "turn_off", {}),
        (fan("off"), 1, "turn_on", {"percentage": 33}),
        (fan("on"), 40, "set_percentage", {"percentage": 33}),
        (fan("on"), 50, "set_percentage", {"percentage": 33}),
        (fan("on"), 60, "set_percentage", {"percentage": 66}),
        (fan("on"), 100, "set_percentage", {"percentage": 100}),
        (fan("on", step=1), 42, "set_percentage", {"percentage": 42}),
        (
            fan("off", features=FanEntityFeature.SET_SPEED),
            42,
            "set_percentage",
            {"percentage": 33},
        ),
        (fan("on"), 0, "turn_off", {}),
        (volt(0), 42, "set_value", {"value": 4.2}),
        (volt(0, step=1), 1, "set_value", {"value": 1}),
        (volt(5), 0, "set_value", {"value": 0}),
    ],
)
def test_command(state, speed, service, data) -> None:
    assert speed_command(state, speed) == (
        state.domain,
        service,
        {"entity_id": state.entity_id, **data},
    )


def test_number_range_is_scaled_from_its_minimum() -> None:
    state = State("number.x", "30", {"min": 20, "max": 40, "step": 1})
    assert current_speed(state) == 50
    assert speed_command(state, 25)[2]["value"] == 25


def test_availability() -> None:
    assert not is_available(None)
    assert not is_available(light("unavailable"))
    assert not is_available(light("unknown"))
    assert is_available(volt("unknown"))
    assert not is_available(volt("unavailable"))


def test_supports_speed() -> None:
    assert supports_speed(
        State("light.x", "on", {"supported_color_modes": ["brightness"]})
    )
    assert not supports_speed(
        State("light.x", "on", {"supported_color_modes": ["onoff"]})
    )
    assert supports_speed(fan())
    assert not supports_speed(fan(features=FanEntityFeature.TURN_ON))
    assert supports_speed(volt(1))
