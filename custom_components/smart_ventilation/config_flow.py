"""Config flow: the system, and a subentry for each room."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, override

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
import voluptuous as vol

from .const import (
    CO2_RANGE,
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
    DOMAIN,
    HUMIDITY_RANGE,
    MAX_CO2_DEMAND,
    MAX_HUMIDITY_DEMAND,
    MAX_TEMPERATURE_DEMAND,
    NAME,
    SUBENTRY_ROOM,
    TEMPERATURE_GAIN,
)
from .number import NUMBERS
from .output import supports_speed

OVERRIDES = (
    TEMPERATURE_GAIN,
    MAX_TEMPERATURE_DEMAND,
    HUMIDITY_RANGE,
    MAX_HUMIDITY_DEMAND,
    CO2_RANGE,
    MAX_CO2_DEMAND,
)


def _sensor(device_class: str) -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain="sensor", device_class=device_class)
    )


def _override(key: str) -> selector.NumberSelector:
    number = NUMBERS[key]
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=number.native_min_value,
            max=number.native_max_value,
            step=number.native_step,
            unit_of_measurement=number.native_unit_of_measurement,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


SYSTEM_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_FAN): selector.EntitySelector(
            selector.EntitySelectorConfig(
                filter=[
                    {"domain": "light"},
                    {
                        "domain": "fan",
                        "supported_features": ["fan.FanEntityFeature.SET_SPEED"],
                    },
                    {"domain": "number"},
                ]
            )
        ),
        vol.Optional(CONF_WEATHER): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="weather")
        ),
        vol.Optional(CONF_OUTSIDE_TEMPERATURE): _sensor("temperature"),
        vol.Optional(CONF_OUTSIDE_HUMIDITY): _sensor("humidity"),
    }
)

ROOM_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME): selector.TextSelector(),
        vol.Optional(CONF_TEMPERATURE): _sensor("temperature"),
        vol.Optional(CONF_HUMIDITY): _sensor("humidity"),
        vol.Optional(CONF_CO2): _sensor("carbon_dioxide"),
        vol.Required(CONF_COOLING, default=True): selector.BooleanSelector(),
        vol.Optional(CONF_THERMOSTAT): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="climate")
        ),
        vol.Required(CONF_OVERRIDES): section(
            vol.Schema({vol.Optional(key): _override(key) for key in OVERRIDES}),
            {"collapsed": True},
        ),
    }
)


def _system_errors(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, str]:
    errors = {}
    fan = hass.states.get(data[CONF_FAN])
    if fan is None:
        errors[CONF_FAN] = "fan_not_found"
    elif fan.state != "unavailable" and not supports_speed(fan):
        errors[CONF_FAN] = "fan_without_speed"
    if CONF_WEATHER not in data and CONF_OUTSIDE_TEMPERATURE not in data:
        errors[CONF_WEATHER] = "outside_required"
    return errors


def _room_errors(data: Mapping[str, Any]) -> dict[str, str]:
    if not data[CONF_NAME].strip():
        return {CONF_NAME: "name_required"}
    if CONF_HUMIDITY in data and CONF_TEMPERATURE not in data:
        return {CONF_TEMPERATURE: "temperature_required"}
    if (
        CONF_HUMIDITY not in data
        and CONF_CO2 not in data
        and not (CONF_TEMPERATURE in data and data[CONF_COOLING])
    ):
        return {"base": "nothing_to_control"}
    return {}


class SmartVentilationConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure the fan and the outside air."""

    VERSION = 1

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the subentries: rooms."""
        return {SUBENTRY_ROOM: RoomFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a ventilation system."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match({CONF_FAN: user_input[CONF_FAN]})
            if not (errors := _system_errors(self.hass, user_input)):
                title = NAME
                if self._async_current_entries():
                    title += f" ({self.hass.states.get(user_input[CONF_FAN]).name})"
                return self.async_create_entry(title=title, data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SYSTEM_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change a ventilation system."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            if any(
                other.data[CONF_FAN] == user_input[CONF_FAN]
                for other in self._async_current_entries()
                if other.entry_id != entry.entry_id
            ):
                return self.async_abort(reason="already_configured")
            if not (errors := _system_errors(self.hass, user_input)):
                # The update listener reloads the entry.
                return self.async_update_and_abort(entry, data=user_input)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                SYSTEM_SCHEMA, user_input or entry.data
            ),
            errors=errors,
        )


class RoomFlow(ConfigSubentryFlow):
    """Add or change a room."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a room."""
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := _room_errors(user_input)):
            title, data = _split_name(user_input)
            return self.async_create_entry(title=title, data=data)
        return self._show("user", user_input, errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a room."""
        room = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := _room_errors(user_input)):
            title, data = _split_name(user_input)
            return self.async_update_and_abort(
                self._get_entry(), room, title=title, data=data
            )
        return self._show(
            "reconfigure", user_input or {CONF_NAME: room.title, **room.data}, errors
        )

    def _show(
        self, step: str, values: Mapping[str, Any] | None, errors: dict[str, str]
    ) -> SubentryFlowResult:
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(ROOM_SCHEMA, values),
            errors=errors,
        )


def _split_name(user_input: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    data = dict(user_input)
    return data.pop(CONF_NAME).strip(), data
