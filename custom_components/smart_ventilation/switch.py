"""Switch between automatic and manual control."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import SmartVentilationConfigEntry
from .entity import VentilationEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartVentilationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switch."""
    async_add_entities([AutomaticSwitch(entry.runtime_data, "automatic")])


class AutomaticSwitch(VentilationEntity, SwitchEntity, RestoreEntity):
    """While off, demand is still calculated but the fan is left alone."""

    async def async_added_to_hass(self) -> None:
        """Restore the choice."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state == STATE_OFF:
            self.coordinator.async_set_automatic(False)

    @property
    def is_on(self) -> bool:
        """Return if the fan is controlled automatically."""
        return self.coordinator.automatic

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Take control of the fan."""
        self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Leave the fan to the user."""
        self._set(False)

    def _set(self, automatic: bool) -> None:
        self.coordinator.async_set_automatic(automatic)
        self.async_write_ha_state()
