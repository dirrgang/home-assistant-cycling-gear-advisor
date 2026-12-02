"""Config flow, reconfigure, options (incl. import/export) and gear-item subentries."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.cycling_gear_advisor.config_flow import (
    form_to_item,
    item_to_form,
    unique_item_id,
)
from custom_components.cycling_gear_advisor.const import (
    CONF_COMMUTE_DAYS,
    CONF_DURATION,
    CONF_GUST_ENTITY,
    CONF_OUTBOUND_TIME,
    CONF_PROFILE,
    CONF_RETURN_TIME,
    CONF_WEATHER_ENTITY,
    DOMAIN,
    SUBENTRY_GEAR,
)

from ..conftest import WEATHER_ID, FakeWeather

RIDE_INPUT = {
    CONF_OUTBOUND_TIME: "07:30:00",
    CONF_RETURN_TIME: "16:45:00",
    CONF_DURATION: 25,
    CONF_COMMUTE_DAYS: ["1", "2", "3", "4"],
}


async def settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the refresh debouncer (10 s cooldown) run deferred refreshes."""
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _start(hass: HomeAssistant) -> dict[str, Any]:
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})


async def test_full_flow_with_commuter_profile(hass: HomeAssistant, weather: FakeWeather) -> None:
    """User → ride → profile creates an entry with the starter inventory."""
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Commute", CONF_WEATHER_ENTITY: WEATHER_ID}
    )
    assert result["step_id"] == "ride"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], RIDE_INPUT)
    assert result["step_id"] == "profile"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PROFILE: "commuter"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.title == "Commute"
    assert entry.data == {CONF_WEATHER_ENTITY: WEATHER_ID}
    assert entry.options[CONF_DURATION] == 25
    assert entry.options[CONF_COMMUTE_DAYS] == [1, 2, 3, 4]
    assert entry.options[CONF_OUTBOUND_TIME] == "07:30:00"
    assert entry.options["precipitation"]["light_mm_h"] == 0.5
    items = [s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_GEAR]
    assert [s.unique_id for s in items][:3] == ["gloves_thin", "gloves_thick", "gloves_lobster"]
    assert len(items) == 9
    await hass.async_block_till_done()
    state = hass.states.get("sensor.commute_recommendation_outbound")
    assert state is not None
    assert state.attributes["window"]["start"] == "2026-12-01T07:30:00+01:00"
    assert hass.states.get("time.commute_return_departure").state == "16:45:00"


async def test_flow_empty_profile_in_german(hass: HomeAssistant, weather: FakeWeather) -> None:
    """The empty profile creates no items; the entry still works."""
    hass.config.language = "de"
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Rad", CONF_WEATHER_ENTITY: WEATHER_ID}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], RIDE_INPUT)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PROFILE: "empty"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert not result["result"].subentries
    await hass.async_block_till_done()
    assert hass.states.get("sensor.rad_empfehlung_hinfahrt").state == "Keine zusätzliche Ausrüstung"


async def test_flow_validates_sources(hass: HomeAssistant, weather: FakeWeather) -> None:
    """Unknown entities and weather entities without hourly forecasts are rejected."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "x", CONF_WEATHER_ENTITY: "weather.unknown"}
    )
    assert result["errors"] == {CONF_WEATHER_ENTITY: "entity_not_found"}

    hass.states.async_set("weather.daily_only", "sunny", {"supported_features": 1})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "x", CONF_WEATHER_ENTITY: "weather.daily_only"}
    )
    assert result["errors"] == {CONF_WEATHER_ENTITY: "no_hourly_forecast"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "x", CONF_WEATHER_ENTITY: WEATHER_ID, CONF_GUST_ENTITY: "sensor.none"},
    )
    assert result["errors"] == {CONF_GUST_ENTITY: "entity_not_found"}


async def test_flow_validates_ride(hass: HomeAssistant, weather: FakeWeather) -> None:
    """At least one commute day is required."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "x", CONF_WEATHER_ENTITY: WEATHER_ID}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**RIDE_INPUT, CONF_COMMUTE_DAYS: []}
    )
    assert result["errors"] == {"base": "invalid_days"}


async def test_multiple_entries(hass: HomeAssistant, weather: FakeWeather) -> None:
    """Independent advisors can coexist."""
    for name in ("Alice", "Bob"):
        result = await _start(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_NAME: name, CONF_WEATHER_ENTITY: WEATHER_ID}
        )
        result = await hass.config_entries.flow.async_configure(result["flow_id"], RIDE_INPUT)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PROFILE: "commuter"}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alice_recommendation_now") is not None
    assert hass.states.get("sensor.bob_recommendation_now") is not None


async def test_reconfigure(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """The weather sources can be changed; the entry reloads."""
    hass.states.async_set("sensor.gusts", "10", {"unit_of_measurement": "m/s"})
    result = await loaded_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEATHER_ENTITY: WEATHER_ID, CONF_GUST_ENTITY: "sensor.gusts"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert loaded_entry.data[CONF_GUST_ENTITY] == "sensor.gusts"
    now = hass.states.get("sensor.commute_recommendation_now")
    assert now.attributes["weather"]["wind_gust"] == 36


async def test_options_ride(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """Ride options are applied without reconfiguring."""
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "ride"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_DURATION: 45, CONF_COMMUTE_DAYS: []}
    )
    assert result["errors"] == {"base": "invalid_days"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_DURATION: 45, CONF_COMMUTE_DAYS: ["2", "3"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert loaded_entry.options[CONF_COMMUTE_DAYS] == [2, 3]
    window = hass.states.get("sensor.commute_recommendation_outbound").attributes["window"]
    assert window["end"] == "2026-12-01T08:45:00+01:00"


async def test_options_rules(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """Rule thresholds are validated and change the recommendation."""
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "rules"}
    )
    assert result["step_id"] == "rules"
    current = dict(loaded_entry.options)
    sections = {k: dict(current[k]) for k in ("precipitation", "wind", "road", "data")}
    bad = {**sections, "precipitation": {**sections["precipitation"], "light_mm_h": 0.05}}
    result = await hass.config_entries.options.async_configure(result["flow_id"], bad)
    assert result["errors"] == {"base": "invalid_thresholds"}
    # Lower the wind threshold: 10 km/h now counts as strong wind for hands and head.
    good = {**sections, "wind": {**sections["wind"], "threshold_kmh": 10}}
    result = await hass.config_entries.options.async_configure(result["flow_id"], good)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    outbound = hass.states.get("sensor.commute_recommendation_outbound")
    assert outbound.attributes["recommended"] == ["gloves_lobster", "balaclava", "rain_jacket"]


async def test_options_export_and_import(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Export → edit → import replaces inventory and rules."""
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "export_document"}
    )
    schema = result["data_schema"].schema
    exported = next(k.description["suggested_value"] for k in schema if k == "document")
    document = yaml.safe_load(exported)
    assert document["version"] == 1
    assert len(document["inventory"]) == 9
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"document": ""})
    assert result["type"] is FlowResultType.ABORT  # nothing is saved
    assert result["reason"] == "export_done"

    # keep only the rain jacket and make it recommended up to 20 °C
    jacket = next(i for i in document["inventory"] if i["id"] == "rain_jacket")
    jacket["temperature"] = [{"level": "recommended", "up_to": 20}]
    document["inventory"] = [jacket]
    document["schedule"]["duration_min"] = 20
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "import_document"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"document": "inventory: [unclosed"}
    )
    assert result["errors"] == {"base": "invalid_yaml"}
    assert result["description_placeholders"] == {
        "detail": "line 1, column 21: expected ',' or ']', but got '<stream end>'"
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"document": "version: 99\ninventory: []"}
    )
    assert result["errors"] == {"base": "invalid_import"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"document": yaml.safe_dump(document)}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await settle(hass, freezer)
    assert [s.unique_id for s in loaded_entry.subentries.values()] == ["rain_jacket"]
    assert loaded_entry.options[CONF_DURATION] == 20
    outbound = hass.states.get("sensor.commute_recommendation_outbound")
    assert outbound.state == "Rain jacket"
    assert outbound.attributes["window"]["end"] == "2026-12-01T08:20:00+01:00"


async def test_subentry_add_and_edit(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Gear items are added and edited via subentry flows without reloading."""
    result = await hass.config_entries.subentries.async_init(
        (loaded_entry.entry_id, SUBENTRY_GEAR), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    form = {
        CONF_NAME: "Rain cape",
        "region": "torso",
        "enabled": True,
        "temperature": {"zones": [{"level": "Recommended", "above": 10, "up_to": 5}]},
        "precipitation": {
            "drizzle": "none",
            "light": "optional",
            "moderate": "recommended",
            "heavy": "recommended",
            "wet_road": "none",
        },
        "alternative": {"warmth": 0},
    }
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], form)
    assert result["errors"] == {"base": "invalid_zone"}
    form["temperature"] = {"zones": [{"level": "Recommended", "up_to": 9}]}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], form)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    subentry = next(s for s in loaded_entry.subentries.values() if s.unique_id == "rain_cape")
    assert subentry.title == "Rain cape"
    assert subentry.data["temperature"] == [{"level": "recommended", "up_to": 9.0}]
    outbound = hass.states.get("sensor.commute_recommendation_outbound")
    assert "rain_cape" in outbound.attributes["recommended"]

    # edit: rename and disable; the id stays stable
    result = await loaded_entry.start_subentry_reconfigure_flow(hass, subentry.subentry_id)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**form, CONF_NAME: "Poncho", "enabled": False}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await settle(hass, freezer)
    assert loaded_entry.subentries[subentry.subentry_id].data["id"] == "rain_cape"
    assert loaded_entry.subentries[subentry.subentry_id].title == "Poncho"
    outbound = hass.states.get("sensor.commute_recommendation_outbound")
    assert "rain_cape" not in outbound.attributes["recommended"]


async def test_zone_levels_are_translated(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """Zone levels show translated labels (the frontend cannot translate them there)."""
    for language, labels in (
        ("en", ["Optional", "Recommended"]),
        ("de", ["Optional", "Empfohlen"]),
    ):
        hass.config.language = language
        gloves = next(s for s in loaded_entry.subentries.values() if s.unique_id == "gloves_thick")
        result = await loaded_entry.start_subentry_reconfigure_flow(hass, gloves.subentry_id)
        temperature = next(k for k in result["data_schema"].schema if k == "temperature")
        section_schema = result["data_schema"].schema[temperature].schema.schema
        zones_key = next(k for k in section_schema if k == "zones")
        selector = section_schema[zones_key].config
        assert selector["fields"]["level"]["selector"]["select"]["options"] == labels
        # no label field: the list shows level and bounds ("… · above 0 °C · up to 5 °C")
        assert "label_field" not in selector
        suggested = zones_key.description["suggested_value"]
        assert {zone["level"] for zone in suggested} <= set(labels)
        assert suggested[0]["level"] == labels[1]  # stored key "recommended"
        hass.config_entries.subentries.async_abort(result["flow_id"])


async def test_renamed_gear_item(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """*Rename* in the UI changes the subentry title only; it becomes the item's name."""
    gaiter = next(s for s in loaded_entry.subentries.values() if s.unique_id == "neck_gaiter")
    assert hass.config_entries.async_update_subentry(loaded_entry, gaiter, title="Buff")
    await settle(hass, freezer)
    outbound = hass.states.get("sensor.commute_recommendation_outbound")
    assert outbound.attributes["gear"]["neck_gaiter"]["name"] == "Buff"
    assert "Buff" in outbound.state
    result = await loaded_entry.start_subentry_reconfigure_flow(hass, gaiter.subentry_id)
    name = next(k for k in result["data_schema"].schema if k == CONF_NAME)
    assert name.description["suggested_value"] == "Buff"
    hass.config_entries.subentries.async_abort(result["flow_id"])
    # an over-long title keeps the stored name instead of breaking the advisor
    assert hass.config_entries.async_update_subentry(loaded_entry, gaiter, title="x" * 101)
    await settle(hass, freezer)
    outbound = hass.states.get("sensor.commute_recommendation_outbound")
    assert outbound.attributes["gear"]["neck_gaiter"]["name"] == "Neck gaiter"


async def test_subentry_remove(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """Deleting a gear item updates the recommendation."""
    jacket = next(s for s in loaded_entry.subentries.values() if s.unique_id == "rain_jacket")
    assert hass.config_entries.async_remove_subentry(loaded_entry, jacket.subentry_id)
    await hass.async_block_till_done()
    outbound = hass.states.get("sensor.commute_recommendation_outbound")
    assert "rain_jacket" not in outbound.attributes["recommended"]


def test_form_round_trip() -> None:
    """Stored items survive the form conversion unchanged."""
    from custom_components.cycling_gear_advisor.engine.config import gear_item_to_dict
    from custom_components.cycling_gear_advisor.engine.profiles import commuter_profile

    levels = {"optional": "Optional", "recommended": "Empfohlen"}
    for item in commuter_profile("en"):
        stored = gear_item_to_dict(item)
        assert form_to_item(item.id, item_to_form(stored)) == stored
        assert form_to_item(item.id, item_to_form(stored, levels), levels) == stored


def test_unique_item_id() -> None:
    """Ids are slugs of the name, unique within the entry."""
    assert unique_item_id("Lobster mitts", set()) == "lobster_mitts"
    assert unique_item_id("Lobster mitts", {"lobster_mitts"}) == "lobster_mitts_2"
    assert unique_item_id("Überschuhe", set()) == "uberschuhe"
    assert unique_item_id("!!!", set()) == "item"


def test_yaml_error_without_location() -> None:
    """Errors without a position (e.g. from a custom loader) keep their first line."""
    from custom_components.cycling_gear_advisor.config_flow import _yaml_error

    assert _yaml_error(yaml.YAMLError("unsupported\ndetails")) == "unsupported"
