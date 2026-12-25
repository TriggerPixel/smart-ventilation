"""A ventilation system with simulated sensors and a simulated dimmable fan."""

from __future__ import annotations

from collections.abc import Callable, Generator
from typing import Any

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.smart_ventilation.const import DOMAIN, NAME, SUBENTRY_ROOM

FAN = "light.fan"
WEATHER = "weather.home"
LIVING = "sensor.living_ventilation_demand"
BATH = "sensor.bath_ventilation_demand"
SPEED = "sensor.smart_ventilation_target_speed"

LIVING_CONFIG = {
    "temperature": "sensor.living_temperature",
    "humidity": "sensor.living_humidity",
    "co2": "sensor.living_co2",
    "cooling": True,
    "thermostat": "climate.living",
    "overrides": {},
}
BATH_CONFIG = {
    "temperature": "sensor.bath_temperature",
    "humidity": "sensor.bath_humidity",
    "cooling": False,
    "overrides": {"humidity_range": 10, "max_humidity_demand": 80},
}


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from this repository."""


@pytest.fixture(autouse=True)
def _no_warnings(caplog: pytest.LogCaptureFixture) -> Generator[None]:
    """Fail when Home Assistant reports deprecated or incorrect use of its API."""
    yield
    reports = [
        record.getMessage()
        for record in caplog.get_records("call") + caplog.get_records("setup")
        if record.levelname == "ERROR" or "Detected" in record.getMessage()
    ]
    assert not reports


@pytest.fixture
def entry() -> MockConfigEntry:
    """Return a system with a living room and a bathroom."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=NAME,
        data={"fan": FAN, "weather": WEATHER},
        subentries_data=[
            ConfigSubentryData(
                data=config,
                subentry_type=SUBENTRY_ROOM,
                title=title,
                unique_id=None,
            )
            for title, config in (("Living", LIVING_CONFIG), ("Bath", BATH_CONFIG))
        ],
    )


@pytest.fixture
def calls(hass: HomeAssistant) -> list[int]:
    """Simulate the fan and return the speeds it was set to."""
    speeds: list[int] = []

    async def turn_on(call: ServiceCall) -> None:
        speeds.append(call.data["brightness_pct"])
        hass.states.async_set(
            FAN, "on", {"brightness": round(call.data["brightness_pct"] * 2.55)}
        )

    async def turn_off(call: ServiceCall) -> None:
        speeds.append(0)
        hass.states.async_set(FAN, "off")

    hass.services.async_register("light", "turn_on", turn_on)
    hass.services.async_register("light", "turn_off", turn_off)
    hass.states.async_set(FAN, "off")
    return speeds


@pytest.fixture
def neutral(hass: HomeAssistant) -> None:
    """Set readings that need no ventilation."""
    set_weather(hass)
    for room in ("living", "bath"):
        hass.states.async_set(f"sensor.{room}_temperature", "21")
        hass.states.async_set(f"sensor.{room}_humidity", "50")
    hass.states.async_set("sensor.living_co2", "500")
    hass.states.async_set("climate.living", "off")


@pytest.fixture
async def system(
    hass: HomeAssistant, entry: MockConfigEntry, calls: list[int], neutral: None
) -> MockConfigEntry:
    """Set up the system."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def set_weather(
    hass: HomeAssistant, temperature: float | None = 10, humidity: float | None = 50
) -> None:
    """Change the outside air."""
    hass.states.async_set(
        WEATHER, "sunny", {"temperature": temperature, "humidity": humidity}
    )


@pytest.fixture
def change(hass: HomeAssistant) -> Callable[..., Any]:
    """Return a function that changes a state and waits for the effects."""

    async def _change(
        entity_id: str, state: Any, attributes: dict[str, Any] | None = None
    ) -> None:
        hass.states.async_set(entity_id, str(state), attributes)
        await hass.async_block_till_done()

    return _change


@pytest.fixture
def number(hass: HomeAssistant) -> Callable[..., Any]:
    """Return a function that changes a tuning value."""

    async def _number(key: str, value: float) -> None:
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": f"number.smart_ventilation_{key}", "value": value},
            blocking=True,
        )
        await hass.async_block_till_done()

    return _number
