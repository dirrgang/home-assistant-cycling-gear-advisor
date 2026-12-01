"""Repair flow for the weather-source issue: choose working weather sources.

The coordinator raises the issue (see ``coordinator.py``). The fix flow offers the
same form as *Reconfigure*, updates the entry data and reloads the entry; finishing
the flow removes the issue.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .config_flow import sources_schema, validate_sources
from .const import CONF_WEATHER_ENTITY


class WeatherSourceRepairFlow(RepairsFlow):
    """Replace the weather sources of an entry."""

    def __init__(self, entry: ConfigEntry | None) -> None:
        self._entry = entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        """Start the flow (Home Assistant passes the issue id as input here)."""
        if self._entry is None:
            return self.async_abort(reason="entry_not_found")
        return await self.async_step_sources()

    async def async_step_sources(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Choose the weather sources."""
        entry = self._entry
        assert entry is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_sources(self.hass, user_input)
            if not errors:
                self.hass.config_entries.async_update_entry(entry, data=user_input)
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="sources",
            data_schema=self.add_suggested_values_to_schema(
                sources_schema(include_name=False), user_input or entry.data
            ),
            errors=errors,
            description_placeholders={
                "name": entry.title,
                "entity_id": entry.data[CONF_WEATHER_ENTITY],
            },
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str | int | float | None] | None
) -> RepairsFlow:
    """Create the fix flow for an issue of this integration."""
    entry_id = str((data or {}).get("entry_id", ""))
    return WeatherSourceRepairFlow(hass.config_entries.async_get_entry(entry_id))
