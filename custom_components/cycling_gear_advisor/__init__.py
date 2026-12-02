"""Cycling Gear Advisor: recommends which of your own cycling gear to wear or carry."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from .const import CONFIG_VERSION, DOMAIN, LOGGER, PLATFORMS, STORAGE_VERSION, SUBENTRY_GEAR
from .coordinator import AdvisorConfigEntry, AdvisorCoordinator, source_issue_id, storage_key
from .engine.config import BOOLEAN_FIELDS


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
    """Unload a config entry; listeners are removed via ``async_on_unload``.

    The weather-source repair issue goes with it (disabled or removed entry); after a
    reload the coordinator raises it again if the problem persists.
    """
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        ir.async_delete_issue(hass, DOMAIN, source_issue_id(entry.entry_id))
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: AdvisorConfigEntry) -> None:
    """Delete the persistent state and the repair issue of a removed entry."""
    ir.async_delete_issue(hass, DOMAIN, source_issue_id(entry.entry_id))
    await Store[dict[str, object]](
        hass, STORAGE_VERSION, storage_key(entry.entry_id)
    ).async_remove()


async def async_migrate_entry(hass: HomeAssistant, entry: AdvisorConfigEntry) -> bool:
    """Migrate stored configuration to the current version.

    Version history:
        1.1  initial schema (data: weather sources; options: schedule and rule
             sections; subentries: gear items, see docs/configuration.md)
        1.2  gear items: ``waterproof`` (default false) and ``carriable``
             (default true)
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
    if entry.version == 1 and entry.minor_version < 2:
        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_GEAR:
                hass.config_entries.async_update_subentry(
                    entry, subentry, data={**BOOLEAN_FIELDS, **subentry.data}
                )
        hass.config_entries.async_update_entry(entry, minor_version=2)
        LOGGER.debug("Migrated %s to configuration version 1.2", entry.title)
    return True
