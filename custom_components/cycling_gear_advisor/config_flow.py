"""Config flow, options flow and gear-item subentry flow.

* Config flow: weather sources → commute → starter profile.
* Reconfigure: change the weather sources.
* Options: ride settings, rule thresholds, YAML export and import.
* Subentries: one per gear item (add, edit; delete via the native UI).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

import probatio as vol
import yaml
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.components.weather.const import (
    DOMAIN as WEATHER_DOMAIN,
)
from homeassistant.components.weather.const import (
    WeatherEntityFeature,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import ATTR_SUPPORTED_FEATURES, CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    IconSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    ObjectSelector,
    ObjectSelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TimeSelector,
)
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import slugify

from .const import (
    CONF_COMMUTE_DAYS,
    CONF_DURATION,
    CONF_GUST_ENTITY,
    CONF_OUTBOUND_TIME,
    CONF_PRECIPITATION_TYPE_ENTITY,
    CONF_PROFILE,
    CONF_RETURN_TIME,
    CONF_WEATHER_ENTITY,
    CONFIG_MINOR_VERSION,
    CONFIG_VERSION,
    DEFAULT_COMMUTE_DAYS,
    DEFAULT_DURATION,
    DEFAULT_NAME,
    DEFAULT_OUTBOUND_TIME,
    DEFAULT_RETURN_TIME,
    DOMAIN,
    SUBENTRY_GEAR,
)
from .engine.config import (
    RULE_FIELDS,
    SECTION_PRECIPITATION,
    SECTION_WIND,
    WIND_REGIONS_KEY,
    ConfigError,
    export_document,
    gear_item_from_dict,
    gear_item_to_dict,
    import_document,
    rules_from_options,
    rules_to_options,
    schedule_from,
)
from .engine.models import WET_CLASSES, BodyRegion, Level, Rules
from .engine.profiles import PROFILE_COMMUTER, PROFILES, profile
from .settings import advisor_config, commute_days, duration_min, item_data

LEVELS = [level.key for level in Level]
ZONE_LEVELS = [Level.OPTIONAL.key, Level.RECOMMENDED.key]
REGIONS = [region.value for region in BodyRegion]
WEEKDAYS = [str(day) for day in range(1, 8)]
DOCUMENT = "document"

# Gear form sections
TEMPERATURE = "temperature"
ZONES = "zones"
PRECIPITATION = "precipitation"
WET_ROAD = "wet_road"
ALTERNATIVE = "alternative"
GROUP = "group"
WARMTH = "warmth"


# --------------------------------------------------------------------- schemas


def sources_schema(include_name: bool) -> vol.Schema:
    """Weather sources form (setup, reconfigure and the weather-source repair)."""
    fields: dict[Any, Any] = {}
    if include_name:
        fields[vol.Required(CONF_NAME, default=DEFAULT_NAME)] = TextSelector()
    fields |= {
        vol.Required(CONF_WEATHER_ENTITY): EntitySelector(
            EntitySelectorConfig(domain=WEATHER_DOMAIN)
        ),
        vol.Optional(CONF_GUST_ENTITY): EntitySelector(
            EntitySelectorConfig(domain=SENSOR_DOMAIN, device_class=SensorDeviceClass.WIND_SPEED)
        ),
        vol.Optional(CONF_PRECIPITATION_TYPE_ENTITY): EntitySelector(
            EntitySelectorConfig(domain=SENSOR_DOMAIN)
        ),
    }
    return vol.Schema(fields)


def _ride_fields() -> dict[Any, Any]:
    return {
        vol.Required(CONF_DURATION): NumberSelector(
            NumberSelectorConfig(
                min=1, max=180, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="min"
            )
        ),
        vol.Required(CONF_COMMUTE_DAYS): SelectSelector(
            SelectSelectorConfig(
                options=WEEKDAYS,
                multiple=True,
                mode=SelectSelectorMode.LIST,
                translation_key="weekday",
            )
        ),
    }


RIDE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_OUTBOUND_TIME): TimeSelector(),
        vol.Required(CONF_RETURN_TIME): TimeSelector(),
        **_ride_fields(),
    }
)
OPTIONS_RIDE_SCHEMA = vol.Schema(_ride_fields())
PROFILE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PROFILE, default=PROFILE_COMMUTER): SelectSelector(
            SelectSelectorConfig(
                options=list(PROFILES), mode=SelectSelectorMode.LIST, translation_key="profile"
            )
        )
    }
)


def _number(minimum: float, maximum: float, step: float, unit: str | None) -> NumberSelector:
    config = NumberSelectorConfig(min=minimum, max=maximum, step=step, mode=NumberSelectorMode.BOX)
    if unit is not None:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


_UNITS: dict[str, tuple[float, str | None]] = {
    "drizzle_mm_h": (0.1, "mm/h"),
    "light_mm_h": (0.1, "mm/h"),
    "moderate_mm_h": (0.1, "mm/h"),
    "heavy_mm_h": (0.1, "mm/h"),
    "likely_probability": (1, "%"),
    "possible_probability": (1, "%"),
    "threshold_kmh": (1, "km/h"),
    "correction_k": (0.5, "K"),
    "gust_warning_kmh": (1, "km/h"),
    "warning_kmh": (1, "km/h"),
    "wet_road_hours": (0.5, "h"),
    "ice_max_temperature_c": (0.5, "°C"),
    "ice_humidity_min": (1, "%"),
    "wet_gloves_max_temperature_c": (0.5, "°C"),
    "max_age_min": (5, "min"),
}


def _rules_schema() -> vol.Schema:
    sections: dict[Any, Any] = {}
    for name, fields in RULE_FIELDS.items():
        schema: dict[Any, Any] = {
            vol.Required(key): _number(minimum, maximum, *_UNITS[key])
            for key, (_, minimum, maximum) in fields.items()
        }
        if name == SECTION_WIND:
            schema[vol.Required(WIND_REGIONS_KEY)] = SelectSelector(
                SelectSelectorConfig(
                    options=REGIONS,
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                    translation_key="region",
                )
            )
        sections[vol.Required(name)] = section(
            vol.Schema(schema), {"collapsed": name != SECTION_PRECIPITATION}
        )
    return vol.Schema(sections)


def _level_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=LEVELS, mode=SelectSelectorMode.DROPDOWN, translation_key="level"
        )
    )


async def zone_level_labels(hass: HomeAssistant) -> dict[str, str]:
    """Translated names of the zone levels (key → label) in the Home Assistant language.

    The frontend does not translate select options inside an object selector, neither in
    its add/edit dialog nor in the list, so the zone level uses the labels as values;
    ``form_to_item``/``item_to_form`` map them to the stored keys.
    """
    translations = await async_get_translations(hass, hass.config.language, "selector", {DOMAIN})
    prefix = f"component.{DOMAIN}.selector.level.options."
    return {key: translations.get(prefix + key) or key for key in ZONE_LEVELS}


def _gear_schema(levels: Mapping[str, str]) -> vol.Schema:
    zone_level = {"select": {"options": [levels[key] for key in ZONE_LEVELS]}}
    zone_temperature = {
        "number": {"min": -40, "max": 50, "step": 0.5, "mode": "box", "unit_of_measurement": "°C"}
    }
    return vol.Schema(
        {
            vol.Required(CONF_NAME): TextSelector(),
            vol.Optional("short_name"): TextSelector(),
            vol.Optional("icon"): IconSelector(),
            vol.Required("region"): SelectSelector(
                SelectSelectorConfig(
                    options=REGIONS, mode=SelectSelectorMode.DROPDOWN, translation_key="region"
                )
            ),
            vol.Required("enabled", default=True): BooleanSelector(),
            vol.Required("waterproof", default=False): BooleanSelector(),
            vol.Required("carriable", default=True): BooleanSelector(),
            vol.Optional("note"): TextSelector(),
            vol.Required(TEMPERATURE): section(
                vol.Schema(
                    {
                        vol.Optional(ZONES): ObjectSelector(
                            # No label_field: the list shows level and bounds, the
                            # bounds via their overview_label translations.
                            ObjectSelectorConfig(
                                multiple=True,
                                translation_key="temperature_zone",
                                fields={
                                    "level": {"required": True, "selector": zone_level},
                                    "above": {"required": False, "selector": zone_temperature},
                                    "up_to": {"required": False, "selector": zone_temperature},
                                },
                            )
                        )
                    }
                ),
                {"collapsed": False},
            ),
            vol.Required(PRECIPITATION): section(
                vol.Schema(
                    {
                        **{
                            vol.Required(klass.key, default="none"): _level_selector()
                            for klass in WET_CLASSES
                        },
                        vol.Required(WET_ROAD, default="none"): _level_selector(),
                    }
                ),
                {"collapsed": False},
            ),
            vol.Required(ALTERNATIVE): section(
                vol.Schema(
                    {
                        vol.Optional(GROUP): TextSelector(),
                        vol.Required(WARMTH, default=0): _number(0, 10, 1, None),
                    }
                ),
                {"collapsed": True},
            ),
        }
    )


def _document_schema() -> vol.Schema:
    return vol.Schema({vol.Required(DOCUMENT): TextSelector(TextSelectorConfig(multiline=True))})


# ------------------------------------------------------------------- helpers


def validate_sources(hass: HomeAssistant, user_input: Mapping[str, Any]) -> dict[str, str]:
    """Form errors for the weather sources (empty when valid)."""
    errors: dict[str, str] = {}
    weather = hass.states.get(user_input[CONF_WEATHER_ENTITY])
    if weather is None:
        errors[CONF_WEATHER_ENTITY] = "entity_not_found"
    elif not int(weather.attributes.get(ATTR_SUPPORTED_FEATURES) or 0) & (
        WeatherEntityFeature.FORECAST_HOURLY
    ):
        errors[CONF_WEATHER_ENTITY] = "no_hourly_forecast"
    for key in (CONF_GUST_ENTITY, CONF_PRECIPITATION_TYPE_ENTITY):
        if (entity_id := user_input.get(key)) and hass.states.get(entity_id) is None:
            errors[key] = "entity_not_found"
    return errors


def _validate_ride(user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Validated ride options; raises ``ConfigError``."""
    schedule = schedule_from(
        None, None, user_input[CONF_DURATION], user_input.get(CONF_COMMUTE_DAYS, [])
    )
    if not schedule.commute_days:
        raise ConfigError("invalid_days", "no commute day selected")
    return {
        CONF_DURATION: int(schedule.duration.total_seconds() // 60),
        CONF_COMMUTE_DAYS: sorted(schedule.commute_days),
    }


def form_to_item(
    item_id: str, form: Mapping[str, Any], levels: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Stored gear item from the subentry form (``levels``: zone level key → label)."""
    keys: dict[Any, str] = {label: key for key, label in (levels or {}).items()}
    temperature = form.get(TEMPERATURE) or {}
    precipitation = form.get(PRECIPITATION) or {}
    alternative = form.get(ALTERNATIVE) or {}
    return {
        "id": item_id,
        "name": form.get(CONF_NAME),
        "short_name": form.get("short_name"),
        "icon": form.get("icon"),
        "region": form.get("region"),
        "enabled": form.get("enabled", True),
        "waterproof": form.get("waterproof", False),
        "carriable": form.get("carriable", True),
        "note": form.get("note"),
        "temperature": [
            {**zone, "level": keys.get(zone.get("level"), zone.get("level"))}
            if isinstance(zone, Mapping)
            else zone
            for zone in temperature.get(ZONES) or []
        ],
        "precipitation": {k.key: precipitation.get(k.key, "none") for k in WET_CLASSES},
        "wet_road": precipitation.get(WET_ROAD, "none"),
        "group": alternative.get(GROUP),
        "warmth": alternative.get(WARMTH, 0),
    }


def item_to_form(
    data: Mapping[str, Any], levels: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Subentry form values of a stored gear item (``levels``: zone level key → label)."""
    labels = levels or {}
    precipitation = data.get("precipitation") or {}
    form: dict[str, Any] = {
        CONF_NAME: data.get("name"),
        "region": data.get("region"),
        "enabled": data.get("enabled", True),
        "waterproof": data.get("waterproof", False),
        "carriable": data.get("carriable", True),
        TEMPERATURE: {
            ZONES: [
                {**zone, "level": labels.get(zone.get("level"), zone.get("level"))}
                for zone in data.get("temperature") or []
            ]
        },
        PRECIPITATION: {
            **{k.key: precipitation.get(k.key, "none") for k in WET_CLASSES},
            WET_ROAD: data.get("wet_road", "none"),
        },
        ALTERNATIVE: {WARMTH: data.get("warmth", 0)},
    }
    for key in ("short_name", "icon", "note"):
        if data.get(key):
            form[key] = data[key]
    if data.get("group"):
        form[ALTERNATIVE][GROUP] = data["group"]
    return form


def unique_item_id(name: str, existing: set[str]) -> str:
    """Stable id derived from the name, unique within the entry."""
    has_text = any(char.isalnum() for char in name)
    base = (slugify(name) if has_text else "item")[:56]
    if not base[0].isalnum():
        base = f"item_{base}"
    candidate, index = base, 2
    while candidate in existing:
        candidate, index = f"{base}_{index}", index + 1
    return candidate


def _error(err: ConfigError) -> tuple[dict[str, str], dict[str, str]]:
    return {"base": err.key}, {"detail": err.detail}


def _yaml_error(err: yaml.YAMLError) -> str:
    """Short location and reason of a YAML syntax error."""
    mark = getattr(err, "problem_mark", None)
    problem = getattr(err, "problem", None) or str(err).splitlines()[0]
    if mark is None:
        return str(problem)[:300]
    return f"line {mark.line + 1}, column {mark.column + 1}: {problem}"[:300]


# ---------------------------------------------------------------- config flow


class CyclingGearAdvisorConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up an advisor: weather sources → commute → starter profile."""

    VERSION = CONFIG_VERSION
    MINOR_VERSION = CONFIG_MINOR_VERSION

    def __init__(self) -> None:
        self._title = DEFAULT_NAME
        self._data: dict[str, Any] = {}
        self._options: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowHandler:
        """Options flow."""
        return OptionsFlowHandler()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Gear items are subentries."""
        return {SUBENTRY_GEAR: GearItemSubentryFlow}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the weather entity and optional extra sources."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_sources(self.hass, user_input)
            if not errors:
                self._title = str(user_input.pop(CONF_NAME, DEFAULT_NAME)).strip() or DEFAULT_NAME
                self._data = user_input
                return await self.async_step_ride()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                sources_schema(include_name=True), user_input or {}
            ),
            errors=errors,
        )

    async def async_step_ride(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Departure times, ride duration and commute days."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"detail": ""}
        if user_input is not None:
            try:
                ride = _validate_ride(user_input)
            except ConfigError as err:
                errors, placeholders = _error(err)
            else:
                self._options = {
                    **ride,
                    CONF_OUTBOUND_TIME: user_input[CONF_OUTBOUND_TIME],
                    CONF_RETURN_TIME: user_input[CONF_RETURN_TIME],
                }
                return await self.async_step_profile()
        defaults = {
            CONF_OUTBOUND_TIME: DEFAULT_OUTBOUND_TIME,
            CONF_RETURN_TIME: DEFAULT_RETURN_TIME,
            CONF_DURATION: DEFAULT_DURATION,
            CONF_COMMUTE_DAYS: [str(day) for day in DEFAULT_COMMUTE_DAYS],
        }
        return self.async_show_form(
            step_id="ride",
            data_schema=self.add_suggested_values_to_schema(RIDE_SCHEMA, user_input or defaults),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_profile(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optional starter inventory, created in the Home Assistant language."""
        if user_input is None:
            return self.async_show_form(step_id="profile", data_schema=PROFILE_SCHEMA)
        items = profile(user_input[CONF_PROFILE], self.hass.config.language)
        subentries = [
            ConfigSubentryData(
                data=gear_item_to_dict(item),
                subentry_type=SUBENTRY_GEAR,
                title=item.name,
                unique_id=item.id,
            )
            for item in items
        ]
        return self.async_create_entry(
            title=self._title,
            data=self._data,
            options={**self._options, **rules_to_options(Rules())},
            subentries=subentries,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the weather sources."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_sources(self.hass, user_input)
            if not errors:
                return self.async_update_reload_and_abort(entry, data=user_input)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                sources_schema(include_name=False), user_input or entry.data
            ),
            errors=errors,
        )


# --------------------------------------------------------------- options flow


class OptionsFlowHandler(OptionsFlow):
    """Ride settings, rules and YAML import/export.

    The coordinator reads options on every refresh and is notified of changes,
    so saving does not need to reload the entry.
    """

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["ride", "rules", "export_document", "import_document"],
        )

    async def async_step_ride(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ride duration and commute days."""
        errors: dict[str, str] = {}
        placeholders = {"detail": ""}
        options = self.config_entry.options
        if user_input is not None:
            try:
                ride = _validate_ride(user_input)
            except ConfigError as err:
                errors, placeholders = _error(err)
            else:
                return self.async_create_entry(data={**options, **ride})
        current = {
            CONF_DURATION: duration_min(options),
            CONF_COMMUTE_DAYS: [str(day) for day in commute_days(options)],
        }
        return self.async_show_form(
            step_id="ride",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_RIDE_SCHEMA, user_input or current
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_rules(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Thresholds of the recommendation rules."""
        errors: dict[str, str] = {}
        placeholders = {"detail": ""}
        options = self.config_entry.options
        if user_input is not None:
            try:
                rules = rules_from_options(user_input)
            except ConfigError as err:
                errors, placeholders = _error(err)
            else:
                return self.async_create_entry(data={**options, **rules_to_options(rules)})
        try:
            current = rules_to_options(rules_from_options(options))
        except ConfigError:
            current = rules_to_options(Rules())
        return self.async_show_form(
            step_id="rules",
            data_schema=self.add_suggested_values_to_schema(_rules_schema(), user_input or current),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_export_document(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show schedule, rules and inventory as YAML for backup or sharing."""
        if user_input is not None:
            return self.async_abort(reason="export_done")
        entry = self.config_entry
        schedule = schedule_from(
            None, None, duration_min(entry.options), commute_days(entry.options)
        )
        document = export_document(advisor_config(entry), schedule)
        text = yaml.safe_dump(document, allow_unicode=True, sort_keys=False)
        return self.async_show_form(
            step_id="export_document",
            data_schema=self.add_suggested_values_to_schema(_document_schema(), {DOCUMENT: text}),
        )

    async def async_step_import_document(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace schedule settings, rules and inventory from a YAML/JSON document."""
        errors: dict[str, str] = {}
        placeholders = {"detail": ""}
        if user_input is not None:
            try:
                parsed = yaml.safe_load(user_input[DOCUMENT])
            except yaml.YAMLError as err:
                errors, placeholders = {"base": "invalid_yaml"}, {"detail": _yaml_error(err)}
            else:
                try:
                    document = import_document(parsed)
                except ConfigError as err:
                    errors, placeholders = _error(err)
                else:
                    return self._apply_import(document)
        return self.async_show_form(
            step_id="import_document",
            data_schema=self.add_suggested_values_to_schema(_document_schema(), user_input or {}),
            errors=errors,
            description_placeholders=placeholders,
        )

    def _apply_import(self, document: Any) -> ConfigFlowResult:
        entry = self.config_entry
        manager = self.hass.config_entries
        for subentry_id, subentry in list(entry.subentries.items()):
            if subentry.subentry_type == SUBENTRY_GEAR:
                manager.async_remove_subentry(entry, subentry_id)
        for item in document.config.inventory:
            manager.async_add_subentry(
                entry,
                ConfigSubentry(
                    data=MappingProxyType(gear_item_to_dict(item)),
                    subentry_type=SUBENTRY_GEAR,
                    title=item.name,
                    unique_id=item.id,
                ),
            )
        options = {**entry.options, **rules_to_options(document.config.rules)}
        if document.schedule is not None:
            options[CONF_DURATION] = int(document.schedule.duration.total_seconds() // 60)
            options[CONF_COMMUTE_DAYS] = sorted(document.schedule.commute_days)
        return self.async_create_entry(data=options)


# ------------------------------------------------------------- subentry flow


class GearItemSubentryFlow(ConfigSubentryFlow):
    """Add or edit one gear item."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Add a gear item."""
        errors: dict[str, str] = {}
        placeholders = {"detail": ""}
        levels = await zone_level_labels(self.hass)
        if user_input is not None:
            entry = self._get_entry()
            existing = {s.unique_id for s in entry.subentries.values() if s.unique_id}
            item_id = unique_item_id(str(user_input.get(CONF_NAME, "")), existing)
            try:
                item = gear_item_from_dict(form_to_item(item_id, user_input, levels))
            except ConfigError as err:
                errors, placeholders = _error(err)
            else:
                return self.async_create_entry(
                    title=item.name, data=gear_item_to_dict(item), unique_id=item.id
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_gear_schema(levels), user_input or {}),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Edit a gear item; its id stays stable."""
        entry = self._get_entry()
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        placeholders = {"detail": ""}
        levels = await zone_level_labels(self.hass)
        if user_input is not None:
            try:
                item = gear_item_from_dict(form_to_item(subentry.data["id"], user_input, levels))
            except ConfigError as err:
                errors, placeholders = _error(err)
            else:
                return self.async_update_and_abort(
                    entry, subentry, title=item.name, data=gear_item_to_dict(item)
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _gear_schema(levels), user_input or item_to_form(item_data(subentry), levels)
            ),
            errors=errors,
            description_placeholders=placeholders,
        )
