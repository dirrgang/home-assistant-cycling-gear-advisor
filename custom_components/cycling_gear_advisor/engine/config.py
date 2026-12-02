"""Versioned, validated configuration format.

The same dictionaries are stored in config entries (options and gear-item
subentries) and used for the YAML/JSON import and export. Validation errors
carry a stable key so the config flow can show a translated message.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import time, timedelta
from typing import Any

from .models import (
    WET_CLASSES,
    AdvisorConfig,
    BodyRegion,
    GearItem,
    Level,
    PrecipitationClass,
    Rules,
    Schedule,
    TemperatureZone,
)
from .normalize import number

EXPORT_VERSION = 1
ITEM_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")
MAX_TEXT = 100
MAX_NOTE = 200

# Option keys (nested by option-flow section).
SECTION_PRECIPITATION = "precipitation"
SECTION_WIND = "wind"
SECTION_ROAD = "road"
SECTION_DATA = "data"

RULE_FIELDS: dict[str, dict[str, tuple[str, float, float]]] = {
    # section -> option key -> (Rules attribute, minimum, maximum)
    SECTION_PRECIPITATION: {
        "drizzle_mm_h": ("drizzle_mm_h", 0.0, 100.0),
        "light_mm_h": ("light_mm_h", 0.0, 100.0),
        "moderate_mm_h": ("moderate_mm_h", 0.0, 100.0),
        "heavy_mm_h": ("heavy_mm_h", 0.0, 100.0),
        "likely_probability": ("likely_probability", 0.0, 100.0),
        "possible_probability": ("possible_probability", 0.0, 100.0),
    },
    SECTION_WIND: {
        "threshold_kmh": ("wind_threshold_kmh", 0.0, 200.0),
        "correction_k": ("wind_correction_k", 0.0, 20.0),
        "gust_warning_kmh": ("gust_warning_kmh", 0.0, 300.0),
        "warning_kmh": ("wind_warning_kmh", 0.0, 300.0),
    },
    SECTION_ROAD: {
        "wet_road_hours": ("wet_road_hours", 0.0, 24.0),
        "ice_max_temperature_c": ("ice_max_temperature_c", -20.0, 10.0),
        "ice_humidity_min": ("ice_humidity_min", 0.0, 100.0),
        "wet_gloves_max_temperature_c": ("wet_gloves_max_temperature_c", -30.0, 40.0),
    },
    SECTION_DATA: {
        "max_age_min": ("max_data_age_min", 5.0, 1440.0),
    },
}
WIND_REGIONS_KEY = "regions"
BOOLEAN_FIELDS: dict[str, bool] = {"enabled": True, "waterproof": False, "carriable": True}
"""Yes/no fields of a gear item and their defaults (missing in older documents)."""


class ConfigError(ValueError):
    """Invalid configuration; ``key`` is a translation key for the config flow."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key = key
        self.detail = detail


def _level(value: Any, where: str) -> Level:
    if isinstance(value, Level):
        return value
    try:
        return Level.from_key(str(value))
    except ValueError as err:
        raise ConfigError("invalid_level", f"{where}: {value!r}") from err


def _optional_number(value: Any, where: str) -> float | None:
    if value is None or value == "":
        return None
    result = number(value)
    if result is None:
        raise ConfigError("invalid_number", f"{where}: {value!r}")
    return result


def _text(value: Any, where: str, *, required: bool, limit: int = MAX_TEXT) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ConfigError("missing_name", where)
        return None
    if not isinstance(value, str):
        raise ConfigError("invalid_text", f"{where}: {value!r}")
    text = value.strip()
    if len(text) > limit:
        raise ConfigError("text_too_long", f"{where}: {limit}")
    return text


def zones_from_list(data: Any, where: str = "temperature") -> tuple[TemperatureZone, ...]:
    """Temperature zones from ``[{level, above, up_to}, ...]``."""
    if data is None:
        return ()
    if not isinstance(data, list):
        raise ConfigError("invalid_zone", f"{where}: expected a list")
    zones: list[TemperatureZone] = []
    for index, raw in enumerate(data):
        if not isinstance(raw, Mapping):
            raise ConfigError("invalid_zone", f"{where}[{index}]: expected a mapping")
        level = _level(raw.get("level"), f"{where}[{index}].level")
        above = _optional_number(raw.get("above"), f"{where}[{index}].above")
        up_to = _optional_number(raw.get("up_to"), f"{where}[{index}].up_to")
        if level == Level.NONE:
            continue
        if above is not None and up_to is not None and above >= up_to:
            raise ConfigError("invalid_zone", f"{where}[{index}]: above must be below up_to")
        zones.append(TemperatureZone(level, above, up_to))
    return tuple(zones)


def zones_to_list(zones: Iterable[TemperatureZone]) -> list[dict[str, Any]]:
    """Serializable temperature zones; open bounds are omitted."""
    result: list[dict[str, Any]] = []
    for zone in zones:
        entry: dict[str, Any] = {"level": zone.level.key}
        if zone.above is not None:
            entry["above"] = zone.above
        if zone.up_to is not None:
            entry["up_to"] = zone.up_to
        result.append(entry)
    return result


def gear_item_from_dict(data: Mapping[str, Any]) -> GearItem:
    """Validated gear item from its stored or imported form."""
    item_id = data.get("id")
    if not isinstance(item_id, str) or not ITEM_ID_PATTERN.match(item_id):
        raise ConfigError("invalid_id", repr(item_id))
    where = item_id
    region_raw = data.get("region")
    try:
        region = BodyRegion(str(region_raw))
    except ValueError as err:
        raise ConfigError("invalid_region", f"{where}: {region_raw!r}") from err
    warmth = number(data.get("warmth", 0))
    if warmth is None or warmth != int(warmth):
        raise ConfigError("invalid_number", f"{where}.warmth")
    precipitation_raw = data.get("precipitation") or {}
    if not isinstance(precipitation_raw, Mapping):
        raise ConfigError("invalid_level", f"{where}.precipitation: expected a mapping")
    unknown = set(precipitation_raw) - {c.key for c in WET_CLASSES}
    if unknown:
        raise ConfigError("invalid_level", f"{where}.precipitation: {sorted(unknown)}")
    precipitation: dict[PrecipitationClass, Level] = {}
    for klass in WET_CLASSES:
        level = _level(precipitation_raw.get(klass.key, "none"), f"{where}.precipitation")
        if level > Level.NONE:
            precipitation[klass] = level
    flags = {key: data.get(key, default) for key, default in BOOLEAN_FIELDS.items()}
    for key, value in flags.items():
        if not isinstance(value, bool):
            raise ConfigError("invalid_text", f"{where}.{key}: expected true or false")
    return GearItem(
        id=item_id,
        name=_text(data.get("name"), f"{where}.name", required=True) or item_id,
        region=region,
        short_name=_text(data.get("short_name"), f"{where}.short_name", required=False),
        icon=_text(data.get("icon"), f"{where}.icon", required=False),
        group=_text(data.get("group"), f"{where}.group", required=False),
        warmth=int(warmth),
        temperature_zones=zones_from_list(data.get("temperature"), f"{where}.temperature"),
        precipitation=precipitation,
        wet_road=_level(data.get("wet_road", "none"), f"{where}.wet_road"),
        note=_text(data.get("note"), f"{where}.note", required=False, limit=MAX_NOTE),
        **flags,
    )


def gear_item_to_dict(item: GearItem) -> dict[str, Any]:
    """Stored and exported form of a gear item (stable keys)."""
    return {
        "id": item.id,
        "name": item.name,
        "short_name": item.short_name,
        "icon": item.icon,
        "region": item.region.value,
        "group": item.group,
        "warmth": item.warmth,
        "temperature": zones_to_list(item.temperature_zones),
        "precipitation": {klass.key: item.precipitation_level(klass).key for klass in WET_CLASSES},
        "wet_road": item.wet_road.key,
        "note": item.note,
        "enabled": item.enabled,
        "waterproof": item.waterproof,
        "carriable": item.carriable,
    }


def validate_inventory(items: Iterable[GearItem]) -> tuple[GearItem, ...]:
    """Inventory with unique ids."""
    result = tuple(items)
    seen: set[str] = set()
    for item in result:
        if item.id in seen:
            raise ConfigError("duplicate_id", item.id)
        seen.add(item.id)
    return result


def rules_from_options(options: Mapping[str, Any]) -> Rules:
    """Rules from the nested option sections; missing values keep the defaults."""
    values: dict[str, Any] = {}
    for section, fields in RULE_FIELDS.items():
        raw = options.get(section) or {}
        if not isinstance(raw, Mapping):
            raise ConfigError("invalid_number", f"{section}: expected a mapping")
        for key, (attribute, minimum, maximum) in fields.items():
            if key not in raw:
                continue
            value = number(raw[key])
            if value is None or not minimum <= value <= maximum:
                raise ConfigError("invalid_number", f"{section}.{key}: {raw[key]!r}")
            values[attribute] = value
    regions_raw = (options.get(SECTION_WIND) or {}).get(WIND_REGIONS_KEY)
    if regions_raw is not None:
        try:
            values["wind_regions"] = frozenset(BodyRegion(str(r)) for r in regions_raw)
        except (TypeError, ValueError) as err:
            raise ConfigError("invalid_region", f"wind.regions: {regions_raw!r}") from err
    rules = replace(Rules(), **values)
    thresholds = (rules.drizzle_mm_h, rules.light_mm_h, rules.moderate_mm_h, rules.heavy_mm_h)
    if list(thresholds) != sorted(thresholds) or len(set(thresholds)) != len(thresholds):
        raise ConfigError("invalid_thresholds", "precipitation classes must increase")
    if rules.possible_probability > rules.likely_probability:
        raise ConfigError("invalid_thresholds", "possible probability above likely probability")
    return rules


def rules_to_options(rules: Rules) -> dict[str, Any]:
    """Nested option sections for a ``Rules`` instance."""
    result: dict[str, Any] = {}
    for section, fields in RULE_FIELDS.items():
        result[section] = {key: getattr(rules, attr) for key, (attr, _, _) in fields.items()}
    result[SECTION_WIND][WIND_REGIONS_KEY] = [
        region.value for region in BodyRegion if region in rules.wind_regions
    ]
    return result


def parse_time(value: Any) -> time | None:
    """``HH:MM[:SS]`` or ``time`` → ``time``; invalid values → ``None``."""
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0, tzinfo=None)
    if not isinstance(value, str):
        return None
    try:
        parsed = time.fromisoformat(value.strip())
    except ValueError:
        return None
    return parsed.replace(second=0, microsecond=0, tzinfo=None)


def schedule_from(
    outbound: time | None,
    return_: time | None,
    duration_min: Any,
    commute_days: Iterable[Any],
) -> Schedule:
    """Validated schedule."""
    duration = number(duration_min)
    if duration is None or not 1 <= duration <= 600:
        raise ConfigError("invalid_duration", repr(duration_min))
    try:
        days = frozenset(int(day) for day in commute_days)
    except (TypeError, ValueError) as err:
        raise ConfigError("invalid_days", repr(commute_days)) from err
    if not days <= set(range(1, 8)):
        raise ConfigError("invalid_days", repr(sorted(days)))
    return Schedule(outbound, return_, timedelta(minutes=duration), days)


@dataclass(frozen=True, slots=True)
class ImportedDocument:
    """Validated content of an import document."""

    config: AdvisorConfig
    schedule: Schedule | None
    """Duration and commute days, if present (departure times are not part of it)."""


def export_document(config: AdvisorConfig, schedule: Schedule) -> dict[str, Any]:
    """Portable document with schedule, rules and inventory (YAML/JSON friendly)."""
    return {
        "version": EXPORT_VERSION,
        "schedule": {
            "duration_min": schedule.duration.total_seconds() / 60,
            "commute_days": sorted(schedule.commute_days),
        },
        "rules": rules_to_options(config.rules),
        "inventory": [gear_item_to_dict(item) for item in config.inventory],
    }


def import_document(document: Any) -> ImportedDocument:
    """Validate an exported document; raises ``ConfigError``."""
    if not isinstance(document, Mapping):
        raise ConfigError("invalid_import", "expected a mapping at the top level")
    version = document.get("version")
    if version != EXPORT_VERSION:
        raise ConfigError("invalid_import", f"unsupported version {version!r}")
    inventory_raw = document.get("inventory")
    if not isinstance(inventory_raw, list):
        raise ConfigError("invalid_import", "inventory must be a list")
    items = []
    for raw in inventory_raw:
        if not isinstance(raw, Mapping):
            raise ConfigError("invalid_import", "inventory entries must be mappings")
        items.append(gear_item_from_dict(raw))
    rules_raw = document.get("rules")
    if rules_raw is None:
        rules_raw = {}
    if not isinstance(rules_raw, Mapping):
        raise ConfigError("invalid_import", "rules must be a mapping")
    schedule_raw = document.get("schedule")
    schedule = None
    if schedule_raw is not None:
        if not isinstance(schedule_raw, Mapping):
            raise ConfigError("invalid_import", "schedule must be a mapping")
        schedule = schedule_from(
            None,
            None,
            schedule_raw.get("duration_min", 30),
            schedule_raw.get("commute_days", [1, 2, 3, 4, 5]),
        )
    return ImportedDocument(
        AdvisorConfig(rules_from_options(rules_raw), validate_inventory(items)), schedule
    )
