"""Setting up through the UI."""

import json
from pathlib import Path

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType, section
import pytest

import custom_components.smart_ventilation as integration
from custom_components.smart_ventilation.config_flow import (
    DEFAULT_SETTINGS,
    ROOM_SCHEMA,
    SETTINGS,
    SETTINGS_SCHEMA,
    SYSTEM_SCHEMA,
)
from custom_components.smart_ventilation.const import DOMAIN

from .conftest import BATH_CONFIG, FAN, WEATHER

DIMMABLE = {"supported_color_modes": ["brightness"]}


async def submit(manager, flow, data):
    return await manager.async_configure(flow["flow_id"], data)


def system_input(**outside):
    return {"fan": FAN, "outside": outside}


def room_input(name="Attic", temperature=None, humidity=None, co2=None):
    return {
        "name": name,
        "temperature": {"cooling": True, **(temperature or {})},
        "humidity": humidity or {},
        "co2": co2 or {},
    }


def shown(schema):
    """Return the values that a form is filled with, by section."""
    return {
        key.schema: shown(field.schema)
        if isinstance(field, section)
        else key.description["suggested_value"]
        for key, field in schema.schema.items()
        if isinstance(field, section) or key.description
    }


async def test_create_system(hass, calls) -> None:
    flows = hass.config_entries.flow
    hass.states.async_set(FAN, "off", DIMMABLE)
    flow = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["type"] is FlowResultType.FORM
    flow = await submit(flows, flow, system_input())
    assert flow["errors"] == {"outside": "outside_required"}
    flow = await submit(flows, flow, system_input(weather=WEATHER))
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"] == {"fan": FAN, "weather": WEATHER}
    assert flow["title"] == "Smart Ventilation"
    await hass.async_block_till_done()
    assert calls == []  # Without rooms there is nothing to base a speed on.

    flow = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
    flow = await submit(flows, flow, system_input(weather=WEATHER))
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
    flow = await submit(flows, flow, system_input(weather=WEATHER))
    assert flow["errors"] == {"fan": error}


async def test_reconfigure_system(hass, system) -> None:
    hass.states.async_set(FAN, "on", DIMMABLE)
    flow = await system.start_reconfigure_flow(hass)
    assert shown(flow["data_schema"]) == system_input(weather=WEATHER)
    flow = await submit(
        hass.config_entries.flow,
        flow,
        system_input(outside_temperature="sensor.outside"),
    )
    assert flow["reason"] == "reconfigure_successful"
    assert system.data == {"fan": FAN, "outside_temperature": "sensor.outside"}


async def test_change_settings(hass, system, calls) -> None:
    hass.states.async_set("sensor.living_co2", "1250")
    flows = hass.config_entries.options
    flow = await flows.async_init(system.entry_id)
    values = shown(flow["data_schema"])
    assert {k: v for part in values.values() for k, v in part.items()} == (
        DEFAULT_SETTINGS
    )
    values["co2"]["max_co2_demand"] = 30
    values["speed"]["night_end"] = "06:15:00"
    flow = await submit(flows, flow, values)
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    changed = {**DEFAULT_SETTINGS, "max_co2_demand": 30, "night_end": "06:15:00"}
    assert system.options == changed
    assert calls[-1] == 30

    flow = await flows.async_init(system.entry_id)
    assert shown(flow["data_schema"]) == values


async def test_add_and_change_room(hass, system) -> None:
    flows = hass.config_entries.subentries
    flow = await flows.async_init(
        (system.entry_id, "room"), context={"source": SOURCE_USER}
    )
    flow = await submit(flows, flow, room_input())
    assert flow["errors"] == {"base": "nothing_to_control"}
    data = room_input(humidity={"humidity": "sensor.attic_humidity"})
    flow = await submit(flows, flow, data)
    assert flow["errors"] == {"temperature": "temperature_required"}
    assert shown(flow["data_schema"]) == data
    co2 = {"co2": "sensor.attic_co2"}
    flow = await submit(flows, flow, room_input(name=" ", co2=co2))
    assert flow["errors"] == {"name": "name_required"}
    hass.states.async_set("sensor.attic_co2", "1250")
    flow = await submit(flows, flow, room_input(name=" Attic ", co2=co2))
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    demand = "sensor.attic_ventilation_demand"
    assert hass.states.get(demand).state == "50"
    room_id = next(k for k, s in system.subentries.items() if s.title == "Attic")

    async def change(data):
        flow = await flows.async_init(
            (system.entry_id, "room"),
            context={"source": SOURCE_RECONFIGURE, "subentry_id": room_id},
        )
        before = shown(flow["data_schema"])
        flow = await submit(flows, flow, data)
        assert flow["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        return before

    own = room_input(co2={**co2, "max_co2_demand": 30})
    assert await change(own) == room_input(co2=co2)
    assert system.subentries[room_id].data == {
        "cooling": True,
        "co2": "sensor.attic_co2",
        "overrides": {"max_co2_demand": 30},
    }
    assert hass.states.get(demand).state == "30"
    # Emptying a room's own setting brings back the shared one.
    assert await change(room_input(co2=co2)) == own
    assert hass.states.get(demand).state == "50"


async def test_room_of_earlier_version_is_shown_in_sections(hass, system) -> None:
    room = next(s for s in system.subentries.values() if s.title == "Bath")
    flow = await hass.config_entries.subentries.async_init(
        (system.entry_id, "room"),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": room.subentry_id},
    )
    assert shown(flow["data_schema"]) == {
        "name": "Bath",
        "temperature": {"temperature": BATH_CONFIG["temperature"], "cooling": False},
        "humidity": {
            "humidity": BATH_CONFIG["humidity"],
            "humidity_range": 10,
            "max_humidity_demand": 80,
        },
        "co2": {},
    }


def test_translations_are_complete() -> None:
    def keys(value, path=()):
        if not isinstance(value, dict):
            return {path}
        return {k for key, item in value.items() for k in keys(item, (*path, key))}

    def labels(schema):
        return {
            key.schema: labels(field.schema) if isinstance(field, section) else None
            for key, field in schema.schema.items()
        }

    def translated(step):
        return dict.fromkeys(step.get("data", {})) | {
            key: translated(part) for key, part in step.get("sections", {}).items()
        }

    folder = Path(integration.__file__).parent / "translations"
    english, dutch = (
        json.loads((folder / f"{language}.json").read_text())
        for language in ("en", "nl")
    )
    assert keys(english) == keys(dutch)
    for steps, schema in (
        (english["config"]["step"], SYSTEM_SCHEMA),
        (english["config_subentries"]["room"]["step"], ROOM_SCHEMA),
        (english["options"]["step"], SETTINGS_SCHEMA),
    ):
        for step in steps.values():
            assert translated(step) == labels(schema)
    assert DEFAULT_SETTINGS.keys() == SETTINGS.keys()
