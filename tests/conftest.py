"""Shared fixtures: a fake weather entity and a frozen clock (no network, no personal data)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.weather import Forecast, WeatherEntity, WeatherEntityFeature
from homeassistant.components.weather.const import DOMAIN as WEATHER_DOMAIN
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import UnitOfPrecipitationDepth, UnitOfSpeed, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    setup_test_component_platform,
)

from custom_components.cycling_gear_advisor.const import (
    CONF_COMMUTE_DAYS,
    CONF_DURATION,
    CONF_OUTBOUND_TIME,
    CONF_RETURN_TIME,
    CONF_WEATHER_ENTITY,
    DOMAIN,
    SUBENTRY_GEAR,
)
from custom_components.cycling_gear_advisor.engine.config import (
    gear_item_to_dict,
    rules_to_options,
)
from custom_components.cycling_gear_advisor.engine.models import Rules
from custom_components.cycling_gear_advisor.engine.profiles import commuter_profile

TZ = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 1, 6, 30, tzinfo=TZ)  # Tuesday
WEATHER_ID = "weather.test"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Allow loading custom integrations in all tests."""


class FakeWeather(WeatherEntity):
    """Weather entity with a controllable hourly forecast."""

    _attr_name = "Test"
    _attr_unique_id = "test_weather"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_wind_speed_unit = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_native_precipitation_unit = UnitOfPrecipitationDepth.MILLIMETERS
    _attr_supported_features = WeatherEntityFeature.FORECAST_HOURLY

    def __init__(self) -> None:
        self._attr_condition = "cloudy"
        self._attr_native_temperature = 8.0
        self._attr_native_wind_speed = 10.0
        self._attr_humidity = 70
        self.hours: list[Forecast] = []
        self.set_forecast(START, temperature=8.0)

    def set_forecast(self, start: datetime, hours: int = 24, **values: Any) -> None:
        """Constant hourly forecast from the hour of ``start``."""
        first = start.replace(minute=0, second=0, microsecond=0).astimezone(UTC)
        self.hours = [
            Forecast(
                datetime=(first + timedelta(hours=i)).isoformat(),
                condition=values.get("condition", "cloudy"),
                native_temperature=values.get("temperature", 8.0),
                native_precipitation=values.get("precipitation", 0.0),
                precipitation_probability=values.get("probability", 0),
                native_wind_speed=values.get("wind", 10.0),
                humidity=values.get("humidity", 70),
            )
            for i in range(hours)
        ]

    async def async_forecast_hourly(self) -> list[Forecast] | None:
        """Hourly forecast."""
        return self.hours


@pytest.fixture
async def weather(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> FakeWeather:
    """Registered fake weather entity at a fixed time in Europe/Berlin."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)
    entity = FakeWeather()
    setup_test_component_platform(hass, WEATHER_DOMAIN, [entity])
    assert await async_setup_component(hass, WEATHER_DOMAIN, {WEATHER_DOMAIN: {"platform": "test"}})
    await hass.async_block_till_done()
    assert hass.states.get(WEATHER_ID) is not None
    return entity


def entry_options(**overrides: Any) -> dict[str, Any]:
    """Options as created by the config flow."""
    return {
        CONF_DURATION: 30,
        CONF_COMMUTE_DAYS: [1, 2, 3, 4, 5],
        CONF_OUTBOUND_TIME: "08:00:00",
        CONF_RETURN_TIME: "17:00:00",
        **rules_to_options(Rules()),
        **overrides,
    }


def gear_subentries(language: str = "en") -> list[ConfigSubentryData]:
    """Commuter profile as subentries."""
    return [
        ConfigSubentryData(
            data=gear_item_to_dict(item),
            subentry_type=SUBENTRY_GEAR,
            title=item.name,
            unique_id=item.id,
        )
        for item in commuter_profile(language)
    ]


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Config entry with the commuter profile (not yet set up)."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Commute",
        data={CONF_WEATHER_ENTITY: WEATHER_ID},
        options=entry_options(),
        subentries_data=gear_subentries(),
        version=1,
        minor_version=1,
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def loaded_entry(
    hass: HomeAssistant, weather: FakeWeather, config_entry: MockConfigEntry
) -> MockConfigEntry:
    """Set up config entry."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
