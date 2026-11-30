"""Diagnostics: configuration and the latest evaluation (no secrets are involved)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import AdvisorConfigEntry
from .engine.config import ConfigError, export_document, schedule_from
from .settings import advisor_config, commute_days, duration_min


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AdvisorConfigEntry
) -> dict[str, Any]:
    """Diagnostics for a config entry."""
    coordinator = entry.runtime_data
    try:
        schedule = schedule_from(
            None, None, duration_min(entry.options), commute_days(entry.options)
        )
        document: dict[str, Any] | str = export_document(advisor_config(entry), schedule)
    except ConfigError as err:
        document = f"invalid configuration: {err}"
    data = coordinator.data
    return {
        "entry": {
            "version": f"{entry.version}.{entry.minor_version}",
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "configuration": document,
        "departures": {
            "outbound": coordinator.outbound.isoformat() if coordinator.outbound else None,
            "return": coordinator.return_.isoformat() if coordinator.return_ else None,
        },
        "last_precipitation": (
            coordinator.last_precipitation.isoformat() if coordinator.last_precipitation else None
        ),
        "last_update_success": coordinator.last_update_success,
        "rides": {
            kind.value: {"state": ride.state, "attributes": ride.attributes}
            for kind, ride in (data.rides.items() if data else ())
        },
    }
