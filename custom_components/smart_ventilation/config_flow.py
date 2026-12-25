"""Config flow: the system, its settings, and a subentry for each room."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, override

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME, PERCENTAGE, UnitOfTemperature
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
    DEFAULT_NIGHT,
    DEFAULT_TUNING,
    DOMAIN,
    HUMIDITY_RANGE,
    MAX_CO2_DEMAND,
    MAX_HUMIDITY,
    MAX_HUMIDITY_DEMAND,
    MAX_NIGHT_SPEED,
    MAX_TEMPERATURE_DEMAND,
    MIN_HUMIDITY,
    MIN_SPEED,
    NAME,
    NIGHT_END,
    NIGHT_START,
    SUBENTRY_ROOM,
    TARGET_CO2,
    TARGET_TEMPERATURE,
    TEMPERATURE_GAIN,
)
from .output import supports_speed

# Sections only group the fields of a form. What is stored does not depend on them.
SECTION_OUTSIDE = "outside"
SECTION_TEMPERATURE = "temperature"
SECTION_HUMIDITY = "humidity"
SECTION_CO2 = "co2"
SECTION_SPEED = "speed"


def _sensor(device_class: str) -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain="sensor", device_class=device_class)
    )


def _number(low: float, high: float, step: float, unit: str) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=low,
            max=high,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _percentage(low: float = 0, high: float = 100) -> selector.NumberSelector:
    return _number(low, high, 1, PERCENTAGE)


SETTINGS: dict[str, selector.NumberSelector | selector.TimeSelector] = {
    TARGET_TEMPERATURE: _number(10, 35, 0.1, UnitOfTemperature.CELSIUS),
    TEMPERATURE_GAIN: _number(0, 20, 0.1, "%/°C"),
    MAX_TEMPERATURE_DEMAND: _percentage(),
    MIN_HUMIDITY: _percentage(1, 50),
    MAX_HUMIDITY: _percentage(50, 90),
    HUMIDITY_RANGE: _percentage(1),
    MAX_HUMIDITY_DEMAND: _percentage(),
    TARGET_CO2: _number(300, 2000, 10, "ppm"),
    CO2_RANGE: _number(100, 5000, 10, "ppm"),
    MAX_CO2_DEMAND: _percentage(),
    MIN_SPEED: _percentage(),
    MAX_NIGHT_SPEED: _percentage(),
    NIGHT_START: selector.TimeSelector(),
    NIGHT_END: selector.TimeSelector(),
}
DEFAULT_SETTINGS: dict[str, Any] = {
    **DEFAULT_TUNING,
    **{key: value.isoformat() for key, value in DEFAULT_NIGHT.items()},
}

# The settings a room can replace with its own.
OVERRIDES = (
    TEMPERATURE_GAIN,
    MAX_TEMPERATURE_DEMAND,
    HUMIDITY_RANGE,
    MAX_HUMIDITY_DEMAND,
    CO2_RANGE,
    MAX_CO2_DEMAND,
)


def _settings(*keys: str, collapsed: bool = False) -> section:
    return section(
        vol.Schema({vol.Required(key): SETTINGS[key] for key in keys}),
        {"collapsed": collapsed},
    )


def _overrides(*keys: str) -> dict[vol.Marker, Any]:
    return {vol.Optional(key): SETTINGS[key] for key in keys}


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
        vol.Required(SECTION_OUTSIDE): section(
            vol.Schema(
                {
                    vol.Optional(CONF_WEATHER): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="weather")
                    ),
                    vol.Optional(CONF_OUTSIDE_TEMPERATURE): _sensor("temperature"),
                    vol.Optional(CONF_OUTSIDE_HUMIDITY): _sensor("humidity"),
                }
            )
        ),
    }
)

SETTINGS_SCHEMA = vol.Schema(
    {
        vol.Required(SECTION_TEMPERATURE): _settings(
            TARGET_TEMPERATURE, TEMPERATURE_GAIN, MAX_TEMPERATURE_DEMAND
        ),
        vol.Required(SECTION_HUMIDITY): _settings(
            MIN_HUMIDITY,
            MAX_HUMIDITY,
            HUMIDITY_RANGE,
            MAX_HUMIDITY_DEMAND,
            collapsed=True,
        ),
        vol.Required(SECTION_CO2): _settings(
            TARGET_CO2, CO2_RANGE, MAX_CO2_DEMAND, collapsed=True
        ),
        vol.Required(SECTION_SPEED): _settings(
            MIN_SPEED, MAX_NIGHT_SPEED, NIGHT_START, NIGHT_END
        ),
    }
)

ROOM_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME): selector.TextSelector(),
        vol.Required(SECTION_TEMPERATURE): section(
            vol.Schema(
                {
                    vol.Optional(CONF_TEMPERATURE): _sensor("temperature"),
                    vol.Required(CONF_COOLING, default=True): (
                        selector.BooleanSelector()
                    ),
                    vol.Optional(CONF_THERMOSTAT): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="climate")
                    ),
                    **_overrides(TEMPERATURE_GAIN, MAX_TEMPERATURE_DEMAND),
                }
            )
        ),
        vol.Required(SECTION_HUMIDITY): section(
            vol.Schema(
                {
                    vol.Optional(CONF_HUMIDITY): _sensor("humidity"),
                    **_overrides(HUMIDITY_RANGE, MAX_HUMIDITY_DEMAND),
                }
            )
        ),
        vol.Required(SECTION_CO2): section(
            vol.Schema(
                {
                    vol.Optional(CONF_CO2): _sensor("carbon_dioxide"),
                    **_overrides(CO2_RANGE, MAX_CO2_DEMAND),
                }
            )
        ),
    }
)


def _flatten(schema: vol.Schema, user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Take the fields out of their sections."""
    values: dict[str, Any] = {}
    for key, field in schema.schema.items():
        if isinstance(field, section):
            values.update(user_input[key])
        elif key in user_input:
            values[key.schema] = user_input[key]
    return values


def _nest(schema: vol.Schema, values: Mapping[str, Any]) -> dict[str, Any]:
    """Put the fields into their sections."""
    return {
        key.schema: _nest(field.schema, values)
        if isinstance(field, section)
        else values[key]
        for key, field in schema.schema.items()
        if isinstance(field, section) or key in values
    }


def _system_errors(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, str]:
    errors = {}
    fan = hass.states.get(data[CONF_FAN])
    if fan is None:
        errors[CONF_FAN] = "fan_not_found"
    elif fan.state != "unavailable" and not supports_speed(fan):
        errors[CONF_FAN] = "fan_without_speed"
    if CONF_WEATHER not in data and CONF_OUTSIDE_TEMPERATURE not in data:
        errors[SECTION_OUTSIDE] = "outside_required"
    return errors


def _room_errors(data: Mapping[str, Any]) -> dict[str, str]:
    if not data[CONF_NAME].strip():
        return {CONF_NAME: "name_required"}
    if CONF_HUMIDITY in data and CONF_TEMPERATURE not in data:
        return {SECTION_TEMPERATURE: "temperature_required"}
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
    MINOR_VERSION = 2

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the subentries: rooms."""
        return {SUBENTRY_ROOM: RoomFlow}

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> SettingsFlow:
        """Return the flow for the settings that the rooms share."""
        return SettingsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a ventilation system."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _flatten(SYSTEM_SCHEMA, user_input)
            self._async_abort_entries_match({CONF_FAN: user_input[CONF_FAN]})
            if not (errors := _system_errors(self.hass, user_input)):
                title = NAME
                if self._async_current_entries():
                    title += f" ({self.hass.states.get(user_input[CONF_FAN]).name})"
                return self.async_create_entry(title=title, data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                SYSTEM_SCHEMA, _nest(SYSTEM_SCHEMA, user_input or {})
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change a ventilation system."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _flatten(SYSTEM_SCHEMA, user_input)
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
                SYSTEM_SCHEMA, _nest(SYSTEM_SCHEMA, user_input or entry.data)
            ),
            errors=errors,
        )


class SettingsFlow(OptionsFlow):
    """Change the settings that the rooms share."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the settings."""
        if user_input is not None:
            # The update listener reloads the entry.
            return self.async_create_entry(data=_flatten(SETTINGS_SCHEMA, user_input))
        settings = {**DEFAULT_SETTINGS, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                SETTINGS_SCHEMA, _nest(SETTINGS_SCHEMA, settings)
            ),
        )


class RoomFlow(ConfigSubentryFlow):
    """Add or change a room."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a room."""
        errors: dict[str, str] = {}
        values: dict[str, Any] = {}
        if user_input is not None:
            values = _flatten(ROOM_SCHEMA, user_input)
            if not (errors := _room_errors(values)):
                title, data = _split_room(values)
                return self.async_create_entry(title=title, data=data)
        return self._show("user", values, errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a room."""
        room = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        values = {
            CONF_NAME: room.title,
            **room.data,
            **room.data.get(CONF_OVERRIDES, {}),
        }
        if user_input is not None:
            values = _flatten(ROOM_SCHEMA, user_input)
            if not (errors := _room_errors(values)):
                title, data = _split_room(values)
                return self.async_update_and_abort(
                    self._get_entry(), room, title=title, data=data
                )
        return self._show("reconfigure", values, errors)

    def _show(
        self, step: str, values: Mapping[str, Any], errors: dict[str, str]
    ) -> SubentryFlowResult:
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(
                ROOM_SCHEMA, _nest(ROOM_SCHEMA, values)
            ),
            errors=errors,
        )


def _split_room(values: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    """Return the name of a room and the data to store."""
    data = {key: value for key, value in values.items() if key not in OVERRIDES}
    data[CONF_OVERRIDES] = {key: values[key] for key in OVERRIDES if key in values}
    return data.pop(CONF_NAME).strip(), data
