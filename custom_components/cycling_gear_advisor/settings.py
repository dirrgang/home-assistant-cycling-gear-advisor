"""Build engine configuration from a config entry (options and subentries)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry

from .const import (
    CONF_COMMUTE_DAYS,
    CONF_DURATION,
    DEFAULT_COMMUTE_DAYS,
    DEFAULT_DURATION,
    SUBENTRY_GEAR,
)
from .engine.config import MAX_TEXT, gear_item_from_dict, rules_from_options, validate_inventory
from .engine.models import AdvisorConfig, GearItem


def item_data(subentry: ConfigSubentry) -> dict[str, Any]:
    """Stored gear item; a title changed with *Rename* in the UI replaces its name.

    Home Assistant renames subentries without a flow, so the title can differ from the
    stored name. The id stays the same.
    """
    data = dict(subentry.data)
    title = subentry.title.strip()
    if title and len(title) <= MAX_TEXT:
        data["name"] = title
    return data


def inventory_from_entry(entry: ConfigEntry) -> tuple[GearItem, ...]:
    """Gear items stored as subentries, in creation order."""
    return validate_inventory(
        gear_item_from_dict(item_data(subentry))
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_GEAR
    )


def advisor_config(entry: ConfigEntry) -> AdvisorConfig:
    """Rules and inventory of an entry; raises ``engine.config.ConfigError``."""
    return AdvisorConfig(rules_from_options(entry.options), inventory_from_entry(entry))


def duration_min(options: Mapping[str, Any]) -> Any:
    """Ride duration option (validated later)."""
    return options.get(CONF_DURATION, DEFAULT_DURATION)


def commute_days(options: Mapping[str, Any]) -> list[int]:
    """Commute days option as ISO weekday integers."""
    return [int(day) for day in options.get(CONF_COMMUTE_DAYS, DEFAULT_COMMUTE_DAYS)]
