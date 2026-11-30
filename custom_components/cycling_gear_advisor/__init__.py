"""Cycling Gear Advisor: recommends which of your own cycling gear to wear or carry."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import CONFIG_VERSION, LOGGER, PLATFORMS, STORAGE_VERSION
from .coordinator import AdvisorConfigEntry, AdvisorCoordinator, storage_key


async def async_setup_entry(hass: HomeAssistant, entry: AdvisorConfigEntry) -> bool:
    """Set up an advisor from a config entry."""
    coordinator = AdvisorCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    coordinator.async_start_listeners()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AdvisorConfigEntry) -> bool:
    """Unload a config entry; listeners are removed via ``async_on_unload``."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: AdvisorConfigEntry) -> None:
    """Delete the persistent state of a removed entry."""
    await Store[dict[str, object]](
        hass, STORAGE_VERSION, storage_key(entry.entry_id)
    ).async_remove()


async def async_migrate_entry(hass: HomeAssistant, entry: AdvisorConfigEntry) -> bool:
    """Migrate stored configuration to the current version.

    Version history:
        1.1  initial schema (data: weather sources; options: schedule and rule
             sections; subentries: gear items, see docs/configuration.md)
    """
    if entry.version > CONFIG_VERSION:
        LOGGER.error(
            "Cannot downgrade configuration version %s.%s of %s; restore a backup or"
            " install a newer version of the integration",
            entry.version,
            entry.minor_version,
            entry.title,
        )
        return False
    # No migrations exist yet; future steps go here, e.g.
    # if entry.version == 1 and entry.minor_version < 2: ...
    return True
