"""Move the settings of version 1.1, which were entities, to the options."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, restore_state
import voluptuous as vol

from .config_flow import SETTINGS
from .const import DEFAULT_NIGHT, DOMAIN


@callback
def settings_from_entities(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Return the last values of the setting entities, and remove the entities."""
    registry = er.async_get(hass)
    last_states = restore_state.async_get(hass).last_states
    settings: dict[str, Any] = {}
    for key, selector in SETTINGS.items():
        is_time = key in DEFAULT_NIGHT
        entity_id = registry.async_get_entity_id(
            Platform.TIME if is_time else Platform.NUMBER,
            DOMAIN,
            f"{entry.entry_id}_{key}",
        )
        if entity_id is None:
            continue
        registry.async_remove(entity_id)
        if (stored := last_states.get(entity_id)) is None:
            continue
        if is_time:
            value = stored.state.state
        else:
            # The state can be in another unit, such as °F.
            extra = stored.extra_data.as_dict() if stored.extra_data else {}
            value = extra.get("native_value")
        try:
            settings[key] = selector(value)
        except vol.Invalid:
            continue  # The default applies.
    return settings
