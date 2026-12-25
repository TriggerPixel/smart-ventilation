"""Demand-controlled ventilation based on temperature, humidity and CO₂."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .coordinator import SmartVentilationConfigEntry, VentilationCoordinator
from .entity import device_details
from .migration import settings_from_entities

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]


async def async_migrate_entry(
    hass: HomeAssistant, entry: SmartVentilationConfigEntry
) -> bool:
    """Migrate an entry of an earlier version."""
    if entry.minor_version < 2:
        hass.config_entries.async_update_entry(
            entry,
            options={**settings_from_entities(hass, entry), **entry.options},
            minor_version=2,
        )
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: SmartVentilationConfigEntry
) -> bool:
    """Set up a ventilation system."""
    coordinator = entry.runtime_data = VentilationCoordinator(hass, entry)
    # The rooms refer to this device, so it has to exist before their entities.
    coordinator.device_id = (
        dr.async_get(hass)
        .async_get_or_create(
            config_entry_id=entry.entry_id,
            **device_details(entry.entry_id, entry.title),
        )
        .id
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_start()
    # Also covers rooms being added, changed and removed.
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: SmartVentilationConfigEntry
) -> bool:
    """Unload a ventilation system."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(
    hass: HomeAssistant, entry: SmartVentilationConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
