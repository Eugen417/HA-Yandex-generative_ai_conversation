"""Diagnostics support for Yandex AI Studio."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PROMPT
from homeassistant.core import HomeAssistant

from .const import CONF_API_KEY, CONF_FOLDER_ID

TO_REDACT = {
    CONF_API_KEY,
    CONF_FOLDER_ID,
    CONF_PROMPT,
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    return async_redact_data(
        {
            "title": entry.title,
            "data": dict(entry.data),
            "options": dict(entry.options),
            "subentries": {
                subentry.subentry_id: {
                    "subentry_type": subentry.subentry_type,
                    "title": subentry.title,
                    "data": dict(subentry.data),
                }
                for subentry in entry.subentries.values()
            },
        },
        TO_REDACT,
    )


