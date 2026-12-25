"""Recalculate demand when something changes and drive the fan."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, time
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import output
from .const import (
    CONF_CO2,
    CONF_COOLING,
    CONF_FAN,
    CONF_HUMIDITY,
    CONF_OUTSIDE_HUMIDITY,
    CONF_OUTSIDE_TEMPERATURE,
    CONF_OVERRIDES,
    CONF_TEMPERATURE,
    CONF_THERMOSTAT,
    CONF_WEATHER,
    DEFAULT_NIGHT,
    DEFAULT_TUNING,
    MAX_NIGHT_SPEED,
    MIN_SPEED,
    NIGHT_END,
    NIGHT_START,
    SUBENTRY_ROOM,
)
from .control import (
    OutsideAir,
    RoomTuning,
    co2_demand,
    fan_speed,
    humidity_demand,
    room_demand,
    temperature_demand,
)
from .readings import read_outside, read_room

_LOGGER = logging.getLogger(__name__)

COMMAND_TIMEOUT = 30

type SmartVentilationConfigEntry = ConfigEntry[VentilationCoordinator]


@dataclass(frozen=True, slots=True)
class RoomResult:
    """Demand of one room. Loops hold only what the room is configured for."""

    demand: int | None
    loops: dict[str, float | None]


@dataclass(frozen=True, slots=True)
class Result:
    """Outcome of one calculation."""

    speed: int | None = None
    rooms: dict[str, RoomResult] = field(default_factory=dict)


class VentilationCoordinator:
    """Combine the rooms of a config entry into one fan speed."""

    def __init__(self, hass: HomeAssistant, entry: SmartVentilationConfigEntry) -> None:
        """Initialize with defaults; the entities restore the user's values."""
        self.hass = hass
        self.entry = entry
        self.device_id: str | None = None
        self.fan_entity_id: str = entry.data[CONF_FAN]
        self.rooms = {
            subentry_id: subentry
            for subentry_id, subentry in entry.subentries.items()
            if subentry.subentry_type == SUBENTRY_ROOM
        }
        self.tuning: dict[str, float] = dict(DEFAULT_TUNING)
        self.night: dict[str, time] = dict(DEFAULT_NIGHT)
        self.automatic = True
        self.result = Result()
        self._started = False
        self._listeners: list[CALLBACK_TYPE] = []
        self._unsub_night: list[CALLBACK_TYPE] = []
        self._task: asyncio.Task[None] | None = None
        self._apply_again = False
        # The last command, until the fan reports a state again.
        self._unconfirmed_speed: int | None = None
        self._command_failed = False

    @callback
    def async_start(self) -> None:
        """Start listening, after the entities restored their values."""
        sources = {
            config[key]
            for config, keys in (
                (
                    self.entry.data,
                    (CONF_WEATHER, CONF_OUTSIDE_TEMPERATURE, CONF_OUTSIDE_HUMIDITY),
                ),
                *(
                    (
                        room.data,
                        (CONF_TEMPERATURE, CONF_HUMIDITY, CONF_CO2, CONF_THERMOSTAT),
                    )
                    for room in self.rooms.values()
                ),
            )
            for key in keys
            if key in config
        }
        on_unload = self.entry.async_on_unload
        on_unload(
            async_track_state_change_event(self.hass, sources, self._source_changed)
        )
        on_unload(
            async_track_state_change_event(
                self.hass, self.fan_entity_id, self._fan_changed
            )
        )
        on_unload(self._stop_night)
        self._track_night()
        # Sensors come and go while Home Assistant starts; do not chase them.
        on_unload(async_at_started(self.hass, self._hass_started))

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> Callable[[], None]:
        """Call the listener after each calculation."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_set_tuning(self, key: str, value: float) -> None:
        """Change a tuning value."""
        self.tuning[key] = value
        self.async_recalculate(force=True)

    @callback
    def async_set_night(self, key: str, value: time) -> None:
        """Change the start or end of the night."""
        self.night[key] = value
        if self._started:
            self._track_night()
        self.async_recalculate(force=True)

    @callback
    def async_set_automatic(self, automatic: bool) -> None:
        """Hand the fan over to the user, or take it back."""
        self.automatic = automatic
        self.async_recalculate(force=True)

    @property
    def is_night(self) -> bool:
        """Return if the night cap applies. Equal times mean no night."""
        now = dt_util.now().time()
        start, end = self.night[NIGHT_START], self.night[NIGHT_END]
        if start <= end:
            return start <= now < end
        return now >= start or now < end

    @callback
    def async_recalculate(self, *, force: bool = False) -> None:
        """Recalculate, and adjust the fan if the demand changed or on force.

        A manual fan change therefore holds until the demand changes.
        """
        if not self._started:
            return
        previous, self.result = self.result, self._calculate()
        for listener in list(self._listeners):
            listener()
        changed = self.result.speed != previous.speed or any(
            previous.rooms.get(room_id) is None
            or previous.rooms[room_id].demand != room.demand
            for room_id, room in self.result.rooms.items()
        )
        if force or changed or self._command_failed:
            self._request_apply()

    def _calculate(self) -> Result:
        outside = read_outside(self.hass, self.entry.data)
        shared = RoomTuning.from_values(self.tuning)
        rooms = {
            room_id: self._calculate_room(room.data, outside, shared)
            for room_id, room in self.rooms.items()
        }
        return Result(
            speed=fan_speed(
                (room.demand for room in rooms.values()),
                minimum=self.tuning[MIN_SPEED],
                maximum=self.tuning[MAX_NIGHT_SPEED] if self.is_night else 100,
            ),
            rooms=rooms,
        )

    def _calculate_room(
        self, config: Mapping[str, Any], outside: OutsideAir, shared: RoomTuning
    ) -> RoomResult:
        readings = read_room(self.hass, config)
        tuning = shared.with_overrides(config.get(CONF_OVERRIDES, {}))
        loops: dict[str, float | None] = {}
        if CONF_TEMPERATURE in config and config.get(CONF_COOLING):
            loops[CONF_TEMPERATURE] = temperature_demand(readings, outside, tuning)
        if CONF_HUMIDITY in config:
            loops[CONF_HUMIDITY] = humidity_demand(readings, outside, tuning)
        if CONF_CO2 in config:
            loops[CONF_CO2] = co2_demand(readings, tuning)
        return RoomResult(demand=room_demand(loops.values()), loops=loops)

    @callback
    def _hass_started(self, _hass: HomeAssistant) -> None:
        self._started = True
        self.async_recalculate(force=True)

    @callback
    def _source_changed(self, _event: Event[EventStateChangedData]) -> None:
        self.async_recalculate()

    @callback
    def _fan_changed(self, event: Event[EventStateChangedData]) -> None:
        self._unconfirmed_speed = None
        if output.is_available(event.data["new_state"]) and not output.is_available(
            event.data["old_state"]
        ):
            self.async_recalculate(force=True)

    @callback
    def _track_night(self) -> None:
        self._stop_night()
        self._unsub_night = [
            async_track_time_change(
                self.hass,
                self._night_changed,
                hour=moment.hour,
                minute=moment.minute,
                second=moment.second,
            )
            for moment in set(self.night.values())
        ]

    @callback
    def _stop_night(self) -> None:
        while self._unsub_night:
            self._unsub_night.pop()()

    @callback
    def _night_changed(self, _now: datetime) -> None:
        self.async_recalculate(force=True)

    @callback
    def _request_apply(self) -> None:
        """Send one command at a time; a waiting one uses the latest speed."""
        self._apply_again = True
        if self._task is None or self._task.done():
            self._task = self.entry.async_create_task(
                self.hass, self._async_apply(), "smart_ventilation set fan speed"
            )

    async def _async_apply(self) -> None:
        while self._apply_again:
            self._apply_again = False
            speed = self.result.speed
            state = self.hass.states.get(self.fan_entity_id)
            if not self.automatic or speed is None or not output.is_available(state):
                continue
            if (
                not self._command_failed
                and self._unconfirmed_speed in (None, speed)
                and output.matches(state, speed)
            ):
                continue
            self._unconfirmed_speed = speed
            try:
                async with asyncio.timeout(COMMAND_TIMEOUT):
                    await output.async_set_speed(self.hass, state, speed)
            except (HomeAssistantError, TimeoutError) as err:
                if not self._command_failed:
                    _LOGGER.warning(
                        "Could not set %s to %s%%, retrying on the next update: %s",
                        self.fan_entity_id,
                        speed,
                        err or type(err).__name__,
                    )
                self._command_failed = True
            else:
                self._command_failed = False
