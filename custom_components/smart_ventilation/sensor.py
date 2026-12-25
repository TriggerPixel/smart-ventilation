"""Calculated demand and fan speed."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SmartVentilationConfigEntry, VentilationCoordinator
from .entity import VentilationEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartVentilationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities([TargetSpeedSensor(coordinator, "target_speed")])
    for room_id, room in coordinator.rooms.items():
        async_add_entities(
            [DemandSensor(coordinator, "demand", room)], config_subentry_id=room_id
        )


class _PercentageSensor(VentilationEntity, SensorEntity):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    async def async_added_to_hass(self) -> None:
        """Follow the calculations."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_listener(self.async_write_ha_state)
        )


class TargetSpeedSensor(_PercentageSensor):
    """The speed the fan should run at."""

    @property
    def native_value(self) -> int | None:
        """Return the speed."""
        return self.coordinator.result.speed

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the room that asks for the most air, if any does."""
        rooms = self.coordinator.result.rooms
        deciding = max(rooms, key=lambda key: rooms[key].demand or 0, default=None)
        if deciding is not None and not rooms[deciding].demand:
            deciding = None
        return {
            "deciding_room": self.coordinator.rooms[deciding].title
            if deciding
            else None
        }


class DemandSensor(_PercentageSensor):
    """The air a room asks for."""

    def __init__(
        self, coordinator: VentilationCoordinator, key: str, room: ConfigSubentry
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, key, room)
        self._room_id = room.subentry_id

    @property
    def native_value(self) -> int | None:
        """Return the demand."""
        room = self.coordinator.result.rooms.get(self._room_id)
        return room.demand if room else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what the demand is made of."""
        room = self.coordinator.result.rooms.get(self._room_id)
        return {
            f"{loop}_demand": None if demand is None else round(demand, 1)
            for loop, demand in (room.loops if room else {}).items()
        }
