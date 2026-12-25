"""Demand calculations. Pure functions without Home Assistant dependencies.

All temperatures are in °C, humidity in %RH, CO₂ in ppm and demands in %.
A loop returns None when it cannot be calculated and 0 when it needs no air.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields, replace
from math import exp, isfinite
from typing import Self

# Magnus coefficients for the saturation vapour pressure of water.
MAGNUS_A = 17.27
MAGNUS_B = 237.3


@dataclass(frozen=True, slots=True, kw_only=True)
class RoomTuning:
    """The values that decide how strongly a room asks for air."""

    target_temperature: float = 21
    temperature_gain: float = 5
    max_temperature_demand: float = 50
    min_humidity: float = 40
    max_humidity: float = 60
    humidity_range: float = 20
    max_humidity_demand: float = 50
    target_co2: float = 500
    co2_range: float = 1500
    max_co2_demand: float = 75

    @classmethod
    def from_values(cls, values: Mapping[str, float]) -> Self:
        """Pick the room values from a larger mapping."""
        return cls(**{f.name: values[f.name] for f in fields(cls) if f.name in values})

    def with_overrides(self, overrides: Mapping[str, float]) -> Self:
        """Return a copy in which a room's own values win."""
        return replace(self, **overrides)


@dataclass(frozen=True, slots=True, kw_only=True)
class RoomReadings:
    """Current measurements of a room. None means missing or unusable."""

    temperature: float | None = None
    humidity: float | None = None
    co2: float | None = None
    heating: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class OutsideAir:
    """Current outside air. None means missing or unusable."""

    temperature: float | None = None
    humidity: float | None = None


def _limit(value: float, maximum: float) -> float:
    return max(0.0, min(value, maximum))


def _valid_temperature(value: float | None) -> bool:
    return value is not None and isfinite(value) and -100 < value < 100


def _valid_humidity(value: float | None) -> bool:
    return value is not None and isfinite(value) and 0 <= value <= 100


def humidity_at_temperature(
    humidity: float, temperature: float, new_temperature: float
) -> float:
    """Return the relative humidity of air after it changes temperature."""
    return humidity * exp(
        MAGNUS_A * temperature / (temperature + MAGNUS_B)
        - MAGNUS_A * new_temperature / (new_temperature + MAGNUS_B)
    )


def temperature_demand(
    room: RoomReadings, outside: OutsideAir, tuning: RoomTuning
) -> float | None:
    """Cool with outside air, but never against the heating."""
    if not _valid_temperature(room.temperature) or not _valid_temperature(
        outside.temperature
    ):
        return None
    if room.heating:
        return 0.0
    gain = tuning.temperature_gain
    available = gain * (room.temperature - outside.temperature)
    return _limit(
        gain * (room.temperature - tuning.target_temperature),
        min(tuning.max_temperature_demand, available),
    )


def humidity_demand(
    room: RoomReadings, outside: OutsideAir, tuning: RoomTuning
) -> float | None:
    """Move towards the comfort band when the outside air helps with that."""
    if (
        not _valid_temperature(room.temperature)
        or not _valid_temperature(outside.temperature)
        or not _valid_humidity(room.humidity)
        or not _valid_humidity(outside.humidity)
    ):
        return None
    gain = tuning.max_humidity_demand / tuning.humidity_range
    incoming = humidity_at_temperature(
        outside.humidity, outside.temperature, room.temperature
    )
    if room.humidity >= incoming:  # Outside air dries the room.
        error = room.humidity - tuning.max_humidity
    else:  # Outside air humidifies the room.
        error = tuning.min_humidity - room.humidity
    available = gain * abs(room.humidity - incoming)
    return _limit(gain * error, min(tuning.max_humidity_demand, available))


def co2_demand(room: RoomReadings, tuning: RoomTuning) -> float | None:
    """Dilute CO₂. Outside air always helps, so this needs no weather data."""
    if room.co2 is None or not isfinite(room.co2) or not 0 <= room.co2 <= 1_000_000:
        return None
    return _limit(
        100 / tuning.co2_range * (room.co2 - tuning.target_co2),
        tuning.max_co2_demand,
    )


def room_demand(loops: Iterable[float | None]) -> int | None:
    """Return the strongest loop as a whole percentage (ties to even)."""
    valid = [demand for demand in loops if demand is not None]
    return round(max(valid)) if valid else None


def fan_speed(
    demands: Iterable[int | None], *, minimum: float, maximum: float = 100
) -> int | None:
    """Return the fan speed for all rooms. The maximum wins from the minimum."""
    valid = [demand for demand in demands if demand is not None]
    if not valid:
        return None
    return int(_limit(max(*valid, minimum), min(maximum, 100)))
