"""Diagnostics."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import SmartVentilationConfigEntry
from .readings import read_outside, read_room


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SmartVentilationConfigEntry
) -> dict[str, Any]:
    """Return everything a calculation is based on."""
    coordinator = entry.runtime_data
    fan = hass.states.get(coordinator.fan_entity_id)
    return {
        "config": dict(entry.data),
        "tuning": coordinator.tuning,
        "night": {key: str(value) for key, value in coordinator.night.items()},
        "is_night": coordinator.is_night,
        "automatic": coordinator.automatic,
        "fan": fan.as_dict() if fan else None,
        "outside": asdict(read_outside(hass, entry.data)),
        "speed": coordinator.result.speed,
        "rooms": [
            {
                "name": room.title,
                "config": dict(room.data),
                "readings": asdict(read_room(hass, room.data)),
                "result": asdict(coordinator.result.rooms[room_id])
                if room_id in coordinator.result.rooms
                else None,
            }
            for room_id, room in coordinator.rooms.items()
        ],
    }
