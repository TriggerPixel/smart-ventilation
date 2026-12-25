"""Tuning values."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CO2_RANGE,
    HUMIDITY_RANGE,
    MAX_CO2_DEMAND,
    MAX_HUMIDITY,
    MAX_HUMIDITY_DEMAND,
    MAX_NIGHT_SPEED,
    MAX_TEMPERATURE_DEMAND,
    MIN_HUMIDITY,
    MIN_SPEED,
    TARGET_CO2,
    TARGET_TEMPERATURE,
    TEMPERATURE_GAIN,
)
from .coordinator import SmartVentilationConfigEntry, VentilationCoordinator
from .entity import VentilationEntity


@dataclass(frozen=True, kw_only=True)
class TuningDescription(NumberEntityDescription):
    """A tuning value."""

    entity_category: EntityCategory | None = EntityCategory.CONFIG
    mode: NumberMode = NumberMode.BOX


def _percentage(key: str, low: float = 0, high: float = 100) -> TuningDescription:
    return TuningDescription(
        key=key,
        native_min_value=low,
        native_max_value=high,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
    )


def _ppm(key: str, low: float, high: float) -> TuningDescription:
    return TuningDescription(
        key=key,
        native_min_value=low,
        native_max_value=high,
        native_step=10,
        native_unit_of_measurement="ppm",
    )


NUMBERS = {
    description.key: description
    for description in (
        TuningDescription(
            key=TARGET_TEMPERATURE,
            device_class=NumberDeviceClass.TEMPERATURE,
            native_min_value=10,
            native_max_value=35,
            native_step=0.1,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        ),
        TuningDescription(
            key=TEMPERATURE_GAIN,
            native_min_value=0,
            native_max_value=20,
            native_step=0.1,
            native_unit_of_measurement="%/°C",
        ),
        _percentage(MAX_TEMPERATURE_DEMAND),
        _percentage(MIN_HUMIDITY, 1, 50),
        _percentage(MAX_HUMIDITY, 50, 90),
        _percentage(HUMIDITY_RANGE, 1),
        _percentage(MAX_HUMIDITY_DEMAND),
        _ppm(TARGET_CO2, 300, 2000),
        _ppm(CO2_RANGE, 100, 5000),
        _percentage(MAX_CO2_DEMAND),
        _percentage(MIN_SPEED),
        _percentage(MAX_NIGHT_SPEED),
    )
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartVentilationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the tuning values."""
    async_add_entities(
        TuningNumber(entry.runtime_data, description)
        for description in NUMBERS.values()
    )


class TuningNumber(VentilationEntity, RestoreNumber):
    """A tuning value that survives restarts."""

    entity_description: TuningDescription

    def __init__(
        self, coordinator: VentilationCoordinator, description: TuningDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_added_to_hass(self) -> None:
        """Restore the value."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if (
            last
            and last.native_value is not None
            and self.native_min_value <= last.native_value <= self.native_max_value
        ):
            self.coordinator.async_set_tuning(
                self.entity_description.key, last.native_value
            )

    @property
    def native_value(self) -> float:
        """Return the value in use."""
        return self.coordinator.tuning[self.entity_description.key]

    async def async_set_native_value(self, value: float) -> None:
        """Change the value."""
        self.coordinator.async_set_tuning(self.entity_description.key, value)
        self.async_write_ha_state()
