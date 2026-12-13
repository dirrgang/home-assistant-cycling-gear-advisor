"""Lifecycle, entities, event-driven updates and persistence."""

from __future__ import annotations

from datetime import time, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.cycling_gear_advisor.const import (
    CONF_PRECIPITATION_TYPE_ENTITY,
    CONF_WEATHER_ENTITY,
    DOMAIN,
)
from custom_components.cycling_gear_advisor.diagnostics import (
    async_get_config_entry_diagnostics,
)

from ..conftest import START, WEATHER_ID, FakeWeather, entry_options, gear_subentries

NOW = "sensor.commute_recommendation_now"
OUTBOUND = "sensor.commute_recommendation_outbound"
RETURN = "sensor.commute_recommendation_return"
LAST_RAIN = "sensor.commute_last_observed_precipitation"
OUT_TIME = "time.commute_outbound_departure"
RETURN_TIME = "time.commute_return_departure"


def attrs(hass: HomeAssistant, entity_id: str) -> dict[str, Any]:
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return dict(state.attributes)


async def test_setup_creates_entities(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """Three recommendations, a diagnostic sensor and two departure times on one device."""
    assert loaded_entry.state is ConfigEntryState.LOADED
    state = hass.states.get(OUTBOUND)
    assert state is not None
    # 8 °C, dry, calm: thick gloves, neck gaiter, rain jacket (English starter profile)
    assert state.state == "Thick gloves, Neck gaiter, Rain jacket"
    outbound = attrs(hass, OUTBOUND)
    assert outbound["status"] == "ok"
    assert outbound["ride"] == "outbound"
    assert outbound["recommended"] == ["gloves_thick", "neck_gaiter", "rain_jacket"]
    assert outbound["optional"] == ["gloves_lobster", "balaclava"]
    assert outbound["window"]["start"] == "2026-12-01T08:00:00+01:00"
    assert outbound["gear"]["gloves_thick"]["name"] == "Thick gloves"
    assert outbound["reasons"]["rain_jacket"] == {"text": "8 °C", "codes": ["temperature"]}
    assert {h["id"] for h in outbound["hints"]} == {"ventilation", "cold_hands"}
    assert outbound["return_ride"]["start"] == "2026-12-01T17:00:00+01:00"
    assert outbound["carry"] == []
    assert attrs(hass, NOW)["status"] == "ok"
    assert attrs(hass, RETURN)["window"]["start"] == "2026-12-01T17:00:00+01:00"
    assert hass.states.get(OUT_TIME).state == "08:00:00"
    assert hass.states.get(RETURN_TIME).state == "17:00:00"
    assert hass.states.get(LAST_RAIN) is None  # diagnostic sensor, disabled by default

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), loaded_entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert device.name == "Commute"
    assert device.identifiers == {(DOMAIN, loaded_entry.entry_id)}
    entities = er.async_entries_for_config_entry(er.async_get(hass), loaded_entry.entry_id)
    assert len(entities) == 6
    assert {e.device_id for e in entities} == {device.id}


async def test_unrecorded_attributes(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """Bulky details are excluded from the recorder."""
    from custom_components.cycling_gear_advisor.sensor import RecommendationSensor

    assert {"forecast", "data", "gear"} <= RecommendationSensor._unrecorded_attributes


async def test_unload_and_reload(
    hass: HomeAssistant, weather: FakeWeather, loaded_entry: MockConfigEntry
) -> None:
    """Unloading removes entities and listeners; reloading restores them."""
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(OUTBOUND).state == "unavailable"
    # listeners are gone: weather changes do not raise or recreate states
    weather._attr_condition = "rainy"
    weather.async_write_ha_state()
    await hass.async_block_till_done()
    assert hass.states.get(OUTBOUND).state == "unavailable"

    assert await hass.config_entries.async_setup(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert attrs(hass, NOW)["weather"]["precipitation"] == "expected"


async def test_condition_change_triggers_update(
    hass: HomeAssistant, weather: FakeWeather, loaded_entry: MockConfigEntry
) -> None:
    """A condition change re-evaluates; attribute-only changes wait for the interval."""
    weather._attr_native_temperature = 2.0
    weather.async_write_ha_state()  # attribute change only
    await hass.async_block_till_done()
    assert attrs(hass, NOW)["weather"]["temperature_max"] == 8.0

    weather._attr_condition = "rainy"
    weather.async_write_ha_state()
    await hass.async_block_till_done()
    now = attrs(hass, NOW)
    assert now["weather"]["precipitation"] == "expected"
    assert now["weather"]["temperature"] == 2.0
    assert "rain_jacket" in now["recommended"]
    assert loaded_entry.runtime_data.last_precipitation == START


async def test_time_interval_update(
    hass: HomeAssistant,
    weather: FakeWeather,
    loaded_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The 'now' window follows the clock."""
    freezer.tick(timedelta(minutes=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert attrs(hass, NOW)["window"]["start"] == "2026-12-01T06:45:00+01:00"


async def test_refresh_on_the_quarter_hours_of_the_clock(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Regular refreshes follow the clock like the reference, not the setup time.

    Set up at 06:38: the next refresh is at 06:45, not 15 minutes after setup.
    """
    freezer.move_to(START + timedelta(minutes=8))
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert attrs(hass, NOW)["window"]["start"] == "2026-12-01T06:38:00+01:00"
    for minutes, expected in ((6.9, "06:38"), (0.1, "06:45"), (14.9, "06:45"), (0.1, "07:00")):
        freezer.tick(timedelta(minutes=minutes))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert attrs(hass, NOW)["window"]["start"] == f"2026-12-01T{expected}:00+01:00"


async def test_ride_end_switches_to_next_ride(
    hass: HomeAssistant,
    weather: FakeWeather,
    loaded_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Right after the outbound ride ends, the next outbound ride is evaluated."""
    freezer.move_to(START.replace(hour=8, minute=30, second=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert attrs(hass, OUTBOUND)["window"]["start"] == "2026-12-02T08:00:00+01:00"


async def test_departure_time_change_persists(
    hass: HomeAssistant,
    weather: FakeWeather,
    loaded_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Departure times are changed via time entities and survive a reload."""
    await hass.services.async_call(
        "time", "set_value", {"entity_id": OUT_TIME, "time": "07:15:00"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(OUT_TIME).state == "07:15:00"
    assert attrs(hass, OUTBOUND)["window"]["start"] == "2026-12-01T07:15:00+01:00"
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)  # flush delayed store write
    await hass.async_block_till_done()

    assert await hass.config_entries.async_reload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(OUT_TIME).state == "07:15:00"
    assert loaded_entry.runtime_data.outbound == time(7, 15)


async def test_restores_last_precipitation(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """Observed precipitation from before a restart still marks the road as wet."""
    hass_storage[f"{DOMAIN}.{config_entry.entry_id}"] = {
        "version": 1,
        "minor_version": 1,
        "key": f"{DOMAIN}.{config_entry.entry_id}",
        "data": {
            "outbound": "08:00:00",
            "return": "17:00:00",
            "last_precipitation": (START - timedelta(hours=1)).isoformat(),
        },
    }
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    now = attrs(hass, NOW)
    assert now["weather"]["wet_road_estimated"] is True
    assert "shoe_covers" in now["recommended"]
    assert config_entry.runtime_data.last_precipitation == START - timedelta(hours=1)


async def test_last_precipitation_sensor(
    hass: HomeAssistant, weather: FakeWeather, loaded_entry: MockConfigEntry
) -> None:
    """The diagnostic sensor shows the remembered precipitation once enabled."""
    registry = er.async_get(hass)
    registry.async_update_entity(LAST_RAIN, disabled_by=None)
    assert await hass.config_entries.async_reload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(LAST_RAIN).state == "unknown"
    weather._attr_condition = "pouring"
    weather.async_write_ha_state()
    await hass.async_block_till_done()
    assert dt_util.parse_datetime(hass.states.get(LAST_RAIN).state) == START


async def test_remove_entry_deletes_storage(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Removing the entry deletes its persistent state."""
    await hass.services.async_call(
        "time", "set_value", {"entity_id": OUT_TIME, "time": "07:00:00"}, blocking=True
    )
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    key = f"{DOMAIN}.{loaded_entry.entry_id}"
    assert key in hass_storage
    assert await hass.config_entries.async_remove(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage


async def test_missing_weather_entity(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """A missing weather entity yields explicit 'no data' states, not a dry recommendation."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Commute",
        data={CONF_WEATHER_ENTITY: "weather.missing"},
        options=entry_options(),
        subentries_data=gear_subentries(),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(NOW).state == "No weather data"
    assert attrs(hass, NOW)["status"] == "no_data"
    assert attrs(hass, OUTBOUND)["status"] == "no_forecast"
    assert attrs(hass, OUTBOUND)["recommended"] == []
    assert [p["id"] for p in attrs(hass, NOW)["problems"]] == ["weather_unavailable"]


async def test_forecast_unavailable(
    hass: HomeAssistant, weather: FakeWeather, loaded_entry: MockConfigEntry
) -> None:
    """Without a forecast, 'now' relies on current values and is marked uncertain."""
    weather._attr_supported_features = WeatherEntityFeatureNone
    weather._attr_condition = "sunny"
    weather.async_write_ha_state()
    await hass.async_block_till_done()
    now = attrs(hass, NOW)
    assert now["status"] == "uncertain"
    assert "forecast_missing" in [p["id"] for p in now["problems"]]
    assert now["weather"]["precipitation"] == "unknown"
    assert attrs(hass, OUTBOUND)["status"] == "no_forecast"


WeatherEntityFeatureNone = 0


async def test_precipitation_type_sensor(
    hass: HomeAssistant, weather: FakeWeather, freezer: FrozenDateTimeFactory
) -> None:
    """A precipitation-type sensor marks rain before the condition changes."""
    hass.states.async_set("sensor.precipitation_type", "none")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Commute",
        data={
            CONF_WEATHER_ENTITY: WEATHER_ID,
            CONF_PRECIPITATION_TYPE_ENTITY: "sensor.precipitation_type",
        },
        options=entry_options(),
        subentries_data=gear_subentries(),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert attrs(hass, NOW)["weather"]["precipitation"] == "dry"
    hass.states.async_set("sensor.precipitation_type", "rain")
    await hass.async_block_till_done()
    assert attrs(hass, NOW)["weather"]["precipitation"] == "expected"


async def test_german_texts(
    hass: HomeAssistant, weather: FakeWeather, freezer: FrozenDateTimeFactory
) -> None:
    """Dynamic texts follow the Home Assistant language."""
    hass.config.language = "de"
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Commute",
        data={CONF_WEATHER_ENTITY: WEATHER_ID},
        options=entry_options(),
        subentries_data=gear_subentries("de"),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    outbound = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_recommendation_outbound"
    )
    assert outbound == "sensor.commute_empfehlung_hinfahrt"
    assert hass.states.get(outbound).state == "Dicke Handschuhe, Schlauchschal, Regenjacke"
    hints = {h["id"]: h["text"] for h in attrs(hass, outbound)["hints"]}
    assert hints["cold_hands"] == "Bei kalten Fingern gleich Lobster-Handschuhe nehmen"


async def test_texts_follow_unit_system(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Texts use the Home Assistant unit system; values and decisions stay metric."""
    await hass.config.async_update(unit_system="us_customary")
    weather.async_write_ha_state()  # the weather integration reports in the new units
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    outbound = attrs(hass, OUTBOUND)
    assert outbound["reasons"]["rain_jacket"]["text"] == "46 °F"
    # Home Assistant rounds converted values (46 °F); attributes are °C again.
    assert outbound["weather"]["temperature"] == pytest.approx(8.0, abs=0.3)
    assert outbound["weather"]["wind_speed"] == pytest.approx(10.0, abs=0.1)
    assert outbound["recommended"] == ["gloves_thick", "neck_gaiter", "rain_jacket"]

    await hass.config.async_update(unit_system="metric")
    weather.async_write_ha_state()
    freezer.tick(timedelta(minutes=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert attrs(hass, OUTBOUND)["reasons"]["rain_jacket"]["text"] == "8 °C"


async def test_unit_system_change_before_weather_update(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
) -> None:
    """The forecast already uses new units while the weather state still has the old ones."""
    await hass.config.async_update(unit_system="us_customary")
    assert hass.states.get(WEATHER_ID).attributes["temperature_unit"] == "°C"  # not rewritten
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    outbound = attrs(hass, OUTBOUND)
    assert outbound["status"] == "ok"
    assert outbound["weather"]["temperature"] == pytest.approx(8.0, abs=0.3)
    assert outbound["weather"]["wind_speed"] == pytest.approx(10.0, abs=0.1)
    assert outbound["recommended"] == ["gloves_thick", "neck_gaiter", "rain_jacket"]
    assert attrs(hass, NOW)["weather"]["temperature"] == pytest.approx(8.0, abs=0.3)


async def test_weather_entity_unit_override(
    hass: HomeAssistant, weather: FakeWeather, config_entry: MockConfigEntry
) -> None:
    """Units chosen for the weather entity are honoured for the forecast."""
    er.async_get(hass).async_update_entity_options(
        WEATHER_ID,
        "weather",
        {"temperature_unit": "°F", "wind_speed_unit": "m/s", "precipitation_unit": "in"},
    )
    await hass.async_block_till_done()
    assert hass.states.get(WEATHER_ID).attributes["temperature_unit"] == "°F"
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    outbound = attrs(hass, OUTBOUND)
    assert outbound["status"] == "ok"
    assert outbound["weather"]["temperature"] == pytest.approx(8.0, abs=0.3)
    assert outbound["weather"]["wind_speed"] == pytest.approx(10.0, abs=0.2)
    assert outbound["problems"] == []


@pytest.mark.parametrize("version", [2])
async def test_migration_rejects_newer_version(
    hass: HomeAssistant, weather: FakeWeather, version: int
) -> None:
    """A configuration from a newer major version is not loaded (downgrade)."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Commute",
        data={CONF_WEATHER_ENTITY: WEATHER_ID},
        options=entry_options(),
        version=version,
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_migration_current_version(hass: HomeAssistant, weather: FakeWeather) -> None:
    """An older minor version of the current schema loads unchanged."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Commute",
        data={CONF_WEATHER_ENTITY: WEATHER_ID},
        options=entry_options(),
        subentries_data=gear_subentries(),
        version=1,
        minor_version=0,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED


async def test_migration_adds_gear_flags(hass: HomeAssistant, weather: FakeWeather) -> None:
    """1.1 → 1.2: gear items get ``waterproof`` and ``carriable`` with their defaults."""
    subentries = gear_subentries()
    for subentry in subentries:
        data = dict(subentry["data"])
        del data["waterproof"], data["carriable"]
        subentry["data"] = data
    subentries[0]["data"] = {**subentries[0]["data"], "waterproof": True}
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Commute",
        data={CONF_WEATHER_ENTITY: WEATHER_ID},
        options=entry_options(),
        subentries_data=subentries,
        version=1,
        minor_version=1,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED
    assert (entry.version, entry.minor_version) == (1, 2)
    stored = sorted(entry.subentries.values(), key=lambda s: s.unique_id or "")
    flags = {s.unique_id: (s.data["waterproof"], s.data["carriable"]) for s in stored}
    assert flags.pop(subentries[0]["unique_id"]) == (True, True)
    assert set(flags.values()) == {(False, True)}


async def test_invalid_stored_configuration(hass: HomeAssistant, weather: FakeWeather) -> None:
    """Corrupt stored options are reported and retried instead of guessed."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Commute",
        data={CONF_WEATHER_ENTITY: WEATHER_ID},
        options=entry_options(ride_duration_min=0),
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_diagnostics(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """Diagnostics contain the configuration and the latest evaluation."""
    result = await async_get_config_entry_diagnostics(hass, loaded_entry)
    assert result["entry"]["version"] == "1.2"
    assert result["configuration"]["version"] == 1
    assert len(result["configuration"]["inventory"]) == 9
    assert result["departures"] == {"outbound": "08:00:00", "return": "17:00:00"}
    assert result["rides"]["outbound"]["attributes"]["status"] == "ok"


async def test_forecast_retry_interval(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """While the forecast is missing, re-evaluate every 2 minutes as well."""
    hours, weather.hours = weather.hours, []
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert attrs(hass, OUTBOUND)["status"] == "no_forecast"
    assert config_entry.runtime_data.update_interval == timedelta(minutes=2)
    weather.hours = hours  # forecast becomes available without a state change
    freezer.tick(timedelta(minutes=2, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert attrs(hass, OUTBOUND)["status"] == "ok"
    assert config_entry.runtime_data.update_interval is None  # quarter hours only


async def test_refresh_after_home_assistant_started(
    hass: HomeAssistant, weather: FakeWeather, config_entry: MockConfigEntry
) -> None:
    """Set up during startup: evaluate again once Home Assistant has started."""
    hass.set_state(CoreState.not_running)
    hours, weather.hours = weather.hours, []
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert attrs(hass, OUTBOUND)["status"] == "no_forecast"
    weather.hours = hours
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert attrs(hass, OUTBOUND)["status"] == "ok"
