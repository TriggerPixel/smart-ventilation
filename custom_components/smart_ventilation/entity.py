"""Base entity."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME
from .coordinator import VentilationCoordinator


def device_details(owner_id: str, name: str) -> dict[str, Any]:
    """Describe the device of the system or a room."""
    return {
        "identifiers": {(DOMAIN, owner_id)},
        "name": name,
        "manufacturer": NAME,
        "entry_type": DeviceEntryType.SERVICE,
    }


class VentilationEntity(Entity):
    """An entity of the ventilation system, or of one of its rooms."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: VentilationCoordinator,
        key: str,
        room: ConfigSubentry | None = None,
    ) -> None:
        """Initialize."""
        self.coordinator = coordinator
        entry = coordinator.entry
        owner_id = room.subentry_id if room else entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{owner_id}_{key}"
        details = device_details(owner_id, (room or entry).title)
        if room:
            details["via_device_id"] = coordinator.device_id
        self._attr_device_info = DeviceInfo(**details)
