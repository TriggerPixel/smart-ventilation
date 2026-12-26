"""Settings were entities in version 1.1 and are options since 1.2."""

from homeassistant.core import State
from homeassistant.helpers import entity_registry as er, restore_state
from homeassistant.util import dt as dt_util
import pytest

from custom_components.smart_ventilation.config_flow import SETTINGS
from custom_components.smart_ventilation.const import (
    DEFAULT_NIGHT,
    DEFAULT_TUNING,
    DOMAIN,
)


@pytest.fixture
def old_entry(hass, entry, calls, neutral):
    """Return an entry of version 1.1 with its setting entities."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, minor_version=1)
    registry = er.async_get(hass)
    for key in SETTINGS:
        registry.async_get_or_create(
            "time" if key in DEFAULT_NIGHT else "number",
            DOMAIN,
            f"{entry.entry_id}_{key}",
            suggested_object_id=f"smart_ventilation_{key}",
            config_entry=entry,
        )
    return entry


def number(entity_id, state, native_value):
    return State(entity_id, state), {"native_value": native_value}


async def load_stored_states(hass, hass_storage, states) -> None:
    """Load states the way Home Assistant does, which differs between versions."""
    now = dt_util.utcnow().isoformat()
    hass_storage[restore_state.STORAGE_KEY] = {
        "version": restore_state.STORAGE_VERSION,
        "key": restore_state.STORAGE_KEY,
        "data": [
            {"state": state.as_dict(), "extra_data": extra_data, "last_seen": now}
            for state, extra_data in states
        ],
    }
    await restore_state.async_get(hass).async_load()


async def test_settings_are_carried_over(hass, hass_storage, old_entry, calls) -> None:
    registry = er.async_get(hass)
    registry.async_update_entity(
        "number.smart_ventilation_target_co2", new_entity_id="number.renamed"
    )
    await load_stored_states(
        hass,
        hass_storage,
        [
            number("number.renamed", "800", 800),
            # Shown in °F, stored in °C.
            number("number.smart_ventilation_target_temperature", "71.6", 22),
            number("number.smart_ventilation_min_speed", "101", 101),
            number("number.smart_ventilation_co2_range", "unknown", None),
            (State("number.smart_ventilation_max_co2_demand", "30"), {}),
            (State("time.smart_ventilation_night_end", "06:15:00"), {}),
            (State("time.smart_ventilation_night_start", "unavailable"), {}),
        ],
    )
    hass.states.async_set("sensor.living_co2", "1250")
    assert await hass.config_entries.async_setup(old_entry.entry_id)
    await hass.async_block_till_done()
    assert old_entry.minor_version == 2
    assert old_entry.options == {
        "target_co2": 800,
        "target_temperature": 22,
        "night_end": "06:15:00",
    }
    assert calls == [30]
    entities = er.async_entries_for_config_entry(registry, old_entry.entry_id)
    assert {entity.domain for entity in entities} == {"sensor", "switch"}


async def test_defaults_without_stored_values(hass, old_entry) -> None:
    assert await hass.config_entries.async_setup(old_entry.entry_id)
    assert old_entry.options == {}
    assert old_entry.runtime_data.tuning == DEFAULT_TUNING
    assert old_entry.runtime_data.night == DEFAULT_NIGHT
