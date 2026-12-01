"""Repair issue for a missing weather entity or hourly forecast, and its fix flow."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.cycling_gear_advisor.const import CONF_WEATHER_ENTITY, DOMAIN
from custom_components.cycling_gear_advisor.coordinator import source_issue_id

from ..conftest import WEATHER_ID, FakeWeather

OUTBOUND = "sensor.commute_recommendation_outbound"


async def _advance(hass: HomeAssistant, freezer: FrozenDateTimeFactory, minutes: float) -> None:
    """Let time pass; the coordinator refreshes every 2 minutes without a forecast."""
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _issue(hass: HomeAssistant, entry: MockConfigEntry) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, source_issue_id(entry.entry_id))


async def _missing_source_issue(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> ir.IssueEntry:
    """Point the entry at a removed weather entity and wait until the issue is raised."""
    hass.config_entries.async_update_entry(
        config_entry, data={CONF_WEATHER_ENTITY: "weather.removed"}
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    await _advance(hass, freezer, 61)
    issue = _issue(hass, config_entry)
    assert issue is not None
    return issue


async def test_missing_weather_entity_raises_issue_after_delay(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """No issue during startup delays; an issue once the entity is missing for an hour."""
    hass.config_entries.async_update_entry(
        config_entry, data={CONF_WEATHER_ENTITY: "weather.removed"}
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass, config_entry) is None
    await _advance(hass, freezer, 30)
    assert _issue(hass, config_entry) is None
    await _advance(hass, freezer, 31)
    issue = _issue(hass, config_entry)
    assert issue is not None
    assert issue.translation_key == "weather_entity_missing"
    assert issue.severity is ir.IssueSeverity.ERROR
    assert issue.is_fixable
    assert issue.translation_placeholders == {"name": "Commute", "entity_id": "weather.removed"}
    assert issue.data == {"entry_id": config_entry.entry_id}


async def test_missing_forecast_issue_is_removed_when_it_returns(
    hass: HomeAssistant,
    weather: FakeWeather,
    loaded_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A forecast missing for an hour raises a warning; it disappears with the forecast."""
    hours, weather.hours = weather.hours, []
    await _advance(hass, freezer, 16)  # next regular refresh notices the gap
    assert _issue(hass, loaded_entry) is None
    await _advance(hass, freezer, 46)
    assert _issue(hass, loaded_entry) is None  # 46 minutes since the gap was noticed
    await _advance(hass, freezer, 15)
    issue = _issue(hass, loaded_entry)
    assert issue is not None
    assert issue.translation_key == "no_hourly_forecast"
    assert issue.severity is ir.IssueSeverity.WARNING

    weather.hours = hours
    await _advance(hass, freezer, 2)
    assert _issue(hass, loaded_entry) is None
    assert hass.states.get(OUTBOUND).attributes["status"] == "ok"


async def test_short_outage_raises_no_issue(
    hass: HomeAssistant,
    weather: FakeWeather,
    loaded_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The delay starts again after the source has worked in between."""
    hours = weather.hours
    weather.hours = []
    await _advance(hass, freezer, 16)
    await _advance(hass, freezer, 40)
    weather.hours = hours
    await _advance(hass, freezer, 2)
    weather.hours = []
    await _advance(hass, freezer, 2)
    await _advance(hass, freezer, 40)
    assert _issue(hass, loaded_entry) is None


async def test_unload_removes_issue(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Disabling or removing the advisor removes its issue."""
    await _missing_source_issue(hass, config_entry, freezer)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass, config_entry) is None


async def test_remove_deletes_issue(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A removed advisor leaves no issue behind."""
    await _missing_source_issue(hass, config_entry, freezer)
    assert await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass, config_entry) is None


async def test_fix_flow_replaces_weather_entity(
    hass: HomeAssistant,
    weather: FakeWeather,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The fix flow validates the new source, updates the entry and reloads it."""
    issue = await _missing_source_issue(hass, config_entry, freezer)
    assert await async_setup_component(hass, "repairs", {})
    manager = repairs_flow_manager(hass)
    assert manager is not None

    result = await manager.async_init(DOMAIN, context={"issue_id": issue.issue_id})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "sources"
    assert result["description_placeholders"] == {
        "name": "Commute",
        "entity_id": "weather.removed",
    }

    result = await manager.async_configure(
        result["flow_id"], {CONF_WEATHER_ENTITY: "weather.still_missing"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_WEATHER_ENTITY: "entity_not_found"}

    result = await manager.async_configure(result["flow_id"], {CONF_WEATHER_ENTITY: WEATHER_ID})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert config_entry.data == {CONF_WEATHER_ENTITY: WEATHER_ID}
    assert config_entry.state is ConfigEntryState.LOADED
    assert _issue(hass, config_entry) is None
    assert hass.states.get(OUTBOUND).attributes["status"] == "ok"


async def test_fix_flow_for_removed_entry_aborts(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """An issue whose advisor no longer exists cannot be fixed, only dismissed."""
    assert await async_setup_component(hass, "repairs", {})
    ir.async_create_issue(
        hass,
        DOMAIN,
        "weather_source_gone",
        data={"entry_id": "gone"},
        is_fixable=True,
        severity=ir.IssueSeverity.ERROR,
        translation_key="weather_entity_missing",
        translation_placeholders={"name": "Gone", "entity_id": "weather.gone"},
    )
    manager = repairs_flow_manager(hass)
    assert manager is not None
    result = await manager.async_init(DOMAIN, context={"issue_id": "weather_source_gone"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "entry_not_found"
