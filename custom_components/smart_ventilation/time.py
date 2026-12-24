"""Start and end of the night."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import NIGHT_END, NIGHT_START
from .coordinator import SmartVentilationConfigEntry, VentilationCoordinator
from .entity import VentilationEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartVentilationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the times."""
    async_add_entities(
        NightTime(entry.runtime_data, key) for key in (NIGHT_START, NIGHT_END)
    )


class NightTime(VentilationEntity, TimeEntity, RestoreEntity):
    """A boundary of the period in which the night cap applies."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: VentilationCoordinator, key: str) -> None:
        """Initialize."""
        super().__init__(coordinator, key)
        self._key = key

    async def async_added_to_hass(self) -> None:
        """Restore the time."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and (value := dt_util.parse_time(last.state)):
            self.coordinator.async_set_night(self._key, value)

    @property
    def native_value(self) -> time:
        """Return the time in use."""
        return self.coordinator.night[self._key]

    async def async_set_value(self, value: time) -> None:
        """Change the time."""
        self.coordinator.async_set_night(self._key, value)
        self.async_write_ha_state()
