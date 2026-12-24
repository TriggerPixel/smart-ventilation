"""The formulas."""

import pytest

from custom_components.smart_ventilation.control import (
    OutsideAir,
    RoomReadings,
    RoomTuning,
    co2_demand,
    fan_speed,
    humidity_demand,
    room_demand,
    temperature_demand,
)

TUNING = RoomTuning()
# A single 50% humidity target makes the humidity examples easy to follow.
TARGET_50 = RoomTuning(min_humidity=50, max_humidity=50)


@pytest.mark.parametrize(
    ("inside", "outside", "heating", "expected"),
    [
        (20, 10, False, 0),
        (21, 10, False, 0),
        (22, 10, False, 5),
        (25, 10, False, 20),
        (35, 10, False, 50),  # Capped
        (22, 21.8, False, 1),  # Limited by the small difference with outside
        (25, 25, False, 0),
        (25, 30, False, 0),
        (25, 10, True, 0),
        (None, 10, False, None),
        (25, None, False, None),
        (100, 10, False, None),
        (float("nan"), 10, False, None),
        (None, 10, True, None),
    ],
)
def test_temperature(inside, outside, heating, expected) -> None:
    room = RoomReadings(temperature=inside, heating=heating)
    demand = temperature_demand(room, OutsideAir(temperature=outside), TUNING)
    assert demand == (None if expected is None else pytest.approx(expected))


@pytest.mark.parametrize(
    ("inside", "outside", "expected"),
    [
        (50, 50, 0),
        (70, 80, 0),  # Too humid, but outside air is more humid
        (30, 20, 0),  # Too dry, but outside air is drier
        (70, 60, 25),
        (30, 40, 25),
        (70, 50, 50),
        (70, 30, 50),
        (30, 70, 50),
        (101, 50, None),
        (None, 50, None),
        (50, None, None),
    ],
)
def test_humidity_at_equal_temperature(inside, outside, expected) -> None:
    room = RoomReadings(temperature=21, humidity=inside)
    air = OutsideAir(temperature=21, humidity=outside)
    assert humidity_demand(room, air, TARGET_50) == (
        None if expected is None else pytest.approx(expected)
    )


@pytest.mark.parametrize(
    ("humidity", "expected"), [(39, 2.5), (40, 0), (60, 0), (64, 0)]
)
def test_humidity_comfort_band_with_humid_air(humidity, expected) -> None:
    room = RoomReadings(temperature=21, humidity=humidity)
    air = OutsideAir(temperature=21, humidity=90)
    assert humidity_demand(room, air, TUNING) == pytest.approx(expected)


def test_humidity_compares_air_at_indoor_temperature() -> None:
    room = RoomReadings(temperature=21, humidity=60)
    cold = OutsideAir(temperature=10, humidity=90)
    warm = OutsideAir(temperature=30, humidity=50)
    assert humidity_demand(room, cold, TARGET_50) == pytest.approx(25)
    assert humidity_demand(room, warm, TARGET_50) == 0


@pytest.mark.parametrize(
    ("co2", "expected"),
    [(300, 0), (500, 0), (1250, 50), (1625, 75), (2000, 75), (None, None), (-1, None)],
)
def test_co2(co2, expected) -> None:
    demand = co2_demand(RoomReadings(co2=co2), TUNING)
    assert demand == (None if expected is None else pytest.approx(expected))


@pytest.mark.parametrize(
    ("loops", "expected"),
    [
        ([], None),
        ([None], None),
        ([None, 0.0], 0),
        ([10, 20.4], 20),
        ([2.5], 2),
        ([3.5], 4),
    ],
)
def test_room_uses_strongest_loop(loops, expected) -> None:
    assert room_demand(loops) == expected


@pytest.mark.parametrize(
    ("demands", "minimum", "maximum", "expected"),
    [
        ([], 1, 100, None),
        ([None, None], 1, 100, None),
        ([None, 0], 1, 100, 1),
        ([0], 0, 100, 0),
        ([10, 60], 1, 100, 60),
        ([10, 60], 1, 40, 40),
        ([10], 50, 40, 40),
    ],
)
def test_fan_speed(demands, minimum, maximum, expected) -> None:
    assert fan_speed(demands, minimum=minimum, maximum=maximum) == expected


def test_overrides_only_change_given_values() -> None:
    tuning = TUNING.with_overrides({"humidity_range": 10})
    assert tuning.humidity_range == 10
    assert tuning.max_humidity_demand == TUNING.max_humidity_demand
