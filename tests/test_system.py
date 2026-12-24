"""The running system: sensors in, fan out."""

import asyncio
from datetime import timedelta

from homeassistant.const import UnitOfTemperature
from homeassistant.core import CoreState, HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    mock_restore_cache,
    mock_restore_cache_with_extra_data,
)

from custom_components.smart_ventilation.const import DEFAULT_TUNING, DOMAIN
from custom_components.smart_ventilation.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import BATH, FAN, LIVING, SPEED, WEATHER, set_weather

SWITCH = "switch.smart_ventilation_automatic_control"


def value(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def test_starts_at_minimum_with_defaults(hass, system, calls) -> None:
    assert calls == [1]
    assert value(hass, SPEED) == "1"
    assert hass.states.get(SPEED).attributes["deciding_room"] is None
    for key, default in DEFAULT_TUNING.items():
        translated = {
            "temperature_gain": "temperature_response",
            "min_humidity": "minimum_humidity",
            "max_humidity": "maximum_humidity",
            "min_speed": "minimum_speed",
            "max_night_speed": "maximum_speed_at_night",
        }.get(key, key.replace("max_", "maximum_"))
        assert float(value(hass, f"number.smart_ventilation_{translated}")) == default


async def test_highest_room_wins(hass, system, calls, change) -> None:
    await change("sensor.living_co2", 1250)
    assert (value(hass, LIVING), value(hass, SPEED), calls[-1]) == ("50", "50", 50)
    assert hass.states.get(SPEED).attributes["deciding_room"] == "Living"
    attributes = hass.states.get(LIVING).attributes
    assert attributes["co2_demand"] == 50
    assert attributes["temperature_demand"] == 0
    assert attributes["humidity_demand"] == 0

    await change("sensor.bath_humidity", 70)
    assert (value(hass, BATH), calls[-1]) == ("80", 80)  # Own range and maximum
    assert "temperature_demand" not in hass.states.get(BATH).attributes
    await change("sensor.living_co2", 500)
    assert calls == [1, 50, 80]


async def test_no_cooling_while_heating(hass, system, calls, change) -> None:
    await change("sensor.living_temperature", 25)
    assert value(hass, LIVING) == "20"
    await change("climate.living", "heat")
    assert value(hass, LIVING) == "0"
    await change("climate.living", "unavailable")
    assert value(hass, LIVING) == "20"


async def test_weather_attributes_are_followed(hass, system, change) -> None:
    await change("sensor.living_temperature", 25)
    set_weather(hass, temperature=24)
    await hass.async_block_till_done()
    assert value(hass, LIVING) == "5"
    # The attributes of unavailable weather are stale.
    await change(WEATHER, "unavailable", {"temperature": 10, "humidity": 50})
    assert hass.states.get(LIVING).attributes["temperature_demand"] is None


async def test_fahrenheit(hass, system, change) -> None:
    unit = {"unit_of_measurement": UnitOfTemperature.FAHRENHEIT}
    await change("sensor.living_temperature", 77, unit)
    assert value(hass, LIVING) == "20"


async def test_missing_readings(hass, system, calls, change) -> None:
    await change("sensor.living_co2", 1250)
    await change("sensor.living_temperature", "unavailable")
    assert value(hass, LIVING) == "50"
    await change("sensor.living_co2", "unknown")
    assert value(hass, LIVING) == "unknown"
    assert calls[-1] == 1  # The bathroom still works.
    calls.clear()
    await change("sensor.bath_humidity", "garbage")
    assert value(hass, SPEED) == "unknown"
    assert calls == []


async def test_settings_apply_immediately(hass, system, calls, change, number) -> None:
    await change("sensor.living_co2", 1250)
    await number("target_co2", 650)
    assert calls[-1] == 40
    await number("co2_range", 1000)
    assert calls[-1] == 60
    await number("maximum_co2_demand", 55)
    assert calls[-1] == 55
    await number("minimum_speed", 70)
    assert calls[-1] == 70


async def test_minimum_zero_turns_fan_off(hass, system, calls, number) -> None:
    await number("minimum_speed", 0)
    assert value(hass, FAN) == "off"


async def test_manual_speed_holds_until_demand_changes(
    hass, system, calls, change
) -> None:
    await change("sensor.living_co2", 1250)
    await change(FAN, "on", {"brightness": 255})
    await change("sensor.living_co2", 1251)  # Still 50%
    assert calls == [1, 50]
    await change("sensor.living_co2", 1310)
    assert calls == [1, 50, 54]


async def test_automatic_control_switch(hass, system, calls, change) -> None:
    async def switch(service: str) -> None:
        await hass.services.async_call(
            "switch", service, {"entity_id": SWITCH}, blocking=True
        )
        await hass.async_block_till_done()

    await switch("turn_off")
    await change("sensor.living_co2", 1250)
    assert value(hass, SPEED) == "50"
    assert calls == [1]
    await switch("turn_on")
    assert calls == [1, 50]


async def test_fan_recovery(hass, system, calls, change) -> None:
    await change(FAN, "unavailable")
    await change("sensor.living_co2", 1250)
    assert calls == [1]
    await change(FAN, "off")
    assert calls == [1, 50]


async def test_failed_command_is_retried(hass, system, calls, change, caplog) -> None:
    failures = []

    async def fail(call) -> None:
        failures.append(call.data["brightness_pct"])
        raise HomeAssistantError("no connection")

    hass.services.async_register("light", "turn_on", fail)
    await change("sensor.living_co2", 1250)
    await change("sensor.living_co2", 1251)
    assert failures == [50, 50]
    assert caplog.text.count("Could not set light.fan") == 1


async def test_commands_do_not_overlap(hass, system, change) -> None:
    speeds, running, release = [], 0, asyncio.Event()

    async def slow(call) -> None:
        nonlocal running
        running += 1
        assert running == 1
        speeds.append(call.data["brightness_pct"])
        await release.wait()
        running -= 1
        # This fan reports nothing back, like one that is polled.

    hass.services.async_register("light", "turn_on", slow)
    for co2 in (1250, 1310, 1400, 500):
        hass.states.async_set("sensor.living_co2", str(co2))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
    release.set()
    await hass.async_block_till_done()
    # Back to 1%: the fan still reports 1%, but was told 50% in between.
    assert speeds == [50, 1]


async def test_night_cap(hass, system, calls, change, number, freezer) -> None:
    await number("maximum_speed_at_night", 40)
    await change("sensor.living_co2", 2000)

    async def at(hour: int, minute: int = 0) -> int:
        now = dt_util.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
        if now <= dt_util.now():
            now += timedelta(days=1)
        freezer.move_to(now)
        async_fire_time_changed(hass, now)
        await hass.async_block_till_done()
        return calls[-1]

    assert await at(12) == 75
    assert await at(21, 59) == 75
    assert await at(22) == 40
    assert await at(3) == 40
    assert value(hass, LIVING) == "75"  # The cap limits the fan, not the demand.
    assert await at(8) == 75

    await hass.services.async_call(
        "time",
        "set_value",
        {"entity_id": "time.smart_ventilation_night_start", "time": "20:30:00"},
        blocking=True,
    )
    assert await at(20, 29) == 75
    assert await at(20, 30) == 40
    await hass.services.async_call(
        "time",
        "set_value",
        {"entity_id": "time.smart_ventilation_night_end", "time": "20:30:00"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert calls[-1] == 75  # Equal times: no night.


async def test_restores_settings(hass, entry, calls, neutral) -> None:
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State("number.smart_ventilation_target_co2", "800"),
                {
                    "native_value": 800,
                    "native_min_value": 300,
                    "native_max_value": 2000,
                    "native_step": 10,
                    "native_unit_of_measurement": "ppm",
                },
            )
        ],
    )
    hass.states.async_set("sensor.living_co2", "1250")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert value(hass, "number.smart_ventilation_target_co2") == "800"
    assert calls == [30]


async def test_restores_switch_and_night(hass, entry, calls, neutral) -> None:
    mock_restore_cache(
        hass,
        [State(SWITCH, "off"), State("time.smart_ventilation_night_end", "06:15:00")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert value(hass, SWITCH) == "off"
    assert value(hass, "time.smart_ventilation_night_end") == "06:15:00"
    assert calls == []


async def test_reload_keeps_settings(hass, system, calls, number) -> None:
    await number("target_co2", 900)
    assert await hass.config_entries.async_reload(system.entry_id)
    await hass.async_block_till_done()
    assert value(hass, "number.smart_ventilation_target_co2") == "900.0"
    assert calls == [1]


async def test_waits_for_home_assistant_to_start(hass, entry, calls, neutral) -> None:
    hass.set_state(CoreState.not_running)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert calls == []
    await hass.async_start()
    await hass.async_block_till_done()
    assert calls == [1]


async def test_unload_and_room_removal(hass, system, calls, change) -> None:
    bath = next(s for s in system.subentries.values() if s.title == "Bath")
    devices = dr.async_get(hass)
    system_device, room_device = (
        devices.async_get_device_by_identifier((DOMAIN, owner), system.entry_id)
        for owner in (system.entry_id, bath.subentry_id)
    )
    assert room_device.via_device_id == system_device.id
    hass.config_entries.async_remove_subentry(system, bath.subentry_id)
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get(BATH) is None
    assert value(hass, LIVING) == "0"

    assert await hass.config_entries.async_unload(system.entry_id)
    calls.clear()
    await change("sensor.living_co2", 2000)
    assert calls == []


async def test_diagnostics(hass, system) -> None:
    result = await async_get_config_entry_diagnostics(hass, system)
    assert result["speed"] == 1
    assert [room["name"] for room in result["rooms"]] == ["Living", "Bath"]
    assert result["rooms"][1]["readings"]["humidity"] == 50
