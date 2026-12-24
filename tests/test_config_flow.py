"""Setting up through the UI."""

import json
from pathlib import Path

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
import pytest

import custom_components.smart_ventilation as integration
from custom_components.smart_ventilation.const import DOMAIN

from .conftest import BATH_CONFIG, FAN, LIVING_CONFIG, WEATHER

DIMMABLE = {"supported_color_modes": ["brightness"]}


async def submit(manager, flow, data):
    return await manager.async_configure(flow["flow_id"], data)


async def test_create_system(hass, calls) -> None:
    flows = hass.config_entries.flow
    hass.states.async_set(FAN, "off", DIMMABLE)
    flow = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["type"] is FlowResultType.FORM
    flow = await submit(flows, flow, {"fan": FAN})
    assert flow["errors"] == {"weather": "outside_required"}
    flow = await submit(flows, flow, {"fan": FAN, "weather": WEATHER})
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["title"] == "Smart Ventilation"
    await hass.async_block_till_done()
    assert calls == []  # Without rooms there is nothing to base a speed on.

    flow = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
    flow = await submit(flows, flow, {"fan": FAN, "weather": WEATHER})
    assert flow["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("attributes", "error"),
    [
        (None, "fan_not_found"),
        ({"supported_color_modes": ["onoff"]}, "fan_without_speed"),
    ],
)
async def test_unsuitable_fan(hass, attributes, error) -> None:
    if attributes:
        hass.states.async_set(FAN, "off", attributes)
    flows = hass.config_entries.flow
    flow = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
    flow = await submit(flows, flow, {"fan": FAN, "weather": WEATHER})
    assert flow["errors"] == {"fan": error}


async def test_reconfigure_system(hass, system) -> None:
    hass.states.async_set(FAN, "on", DIMMABLE)
    flow = await system.start_reconfigure_flow(hass)
    data = {"fan": FAN, "outside_temperature": "sensor.outside"}
    flow = await submit(hass.config_entries.flow, flow, data)
    assert flow["reason"] == "reconfigure_successful"
    assert system.data == data


async def test_add_and_change_room(hass, system) -> None:
    flows = hass.config_entries.subentries
    flow = await flows.async_init(
        (system.entry_id, "room"), context={"source": SOURCE_USER}
    )
    base = {"name": " Attic ", "cooling": True, "overrides": {}}
    flow = await submit(flows, flow, base)
    assert flow["errors"] == {"base": "nothing_to_control"}
    flow = await submit(flows, flow, {**base, "humidity": "sensor.attic_humidity"})
    assert flow["errors"] == {"temperature": "temperature_required"}
    flow = await submit(flows, flow, {**base, "name": " ", "co2": "sensor.attic_co2"})
    assert flow["errors"] == {"name": "name_required"}
    hass.states.async_set("sensor.attic_co2", "1250")
    flow = await submit(flows, flow, {**base, "co2": "sensor.attic_co2"})
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    demand = "sensor.attic_ventilation_demand"
    assert hass.states.get(demand).state == "50"

    room_id = next(k for k, s in system.subentries.items() if s.title == "Attic")
    flow = await flows.async_init(
        (system.entry_id, "room"),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": room_id},
    )
    changed = {**base, "co2": "sensor.attic_co2", "overrides": {"max_co2_demand": 30}}
    flow = await submit(flows, flow, changed)
    assert flow["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert hass.states.get(demand).state == "30"


def test_translations_are_complete() -> None:
    def keys(value, path=()):
        if not isinstance(value, dict):
            return {path}
        return {k for key, item in value.items() for k in keys(item, (*path, key))}

    folder = Path(integration.__file__).parent / "translations"
    english, dutch = (
        json.loads((folder / f"{language}.json").read_text())
        for language in ("en", "nl")
    )
    assert keys(english) == keys(dutch)
    fields = english["config_subentries"]["room"]["step"]["user"]["data"]
    assert (LIVING_CONFIG | BATH_CONFIG).keys() - {"overrides"} <= fields.keys()
