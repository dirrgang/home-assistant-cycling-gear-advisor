"""The example dashboard card renders in strict mode (as the frontend does)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.cycling_gear_advisor.const import CONF_WEATHER_ENTITY, DOMAIN

from ..conftest import START, TZ, WEATHER_ID, FakeWeather, entry_options, gear_subentries

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "dashboard-section.yaml"


def _cards() -> list[dict[str, Any]]:
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))["cards"]


def _render(hass: HomeAssistant, **settings: str) -> str:
    """Render the markdown card; ``settings`` replace its variables (as a user would)."""
    content = next(c["content"] for c in _cards() if c["type"] == "markdown")
    for old, new in settings.items():
        assert old in content, old
        content = content.replace(old, new)
    return Template(content, hass).async_render(strict=True, parse_result=False)


async def _setup(
    hass: HomeAssistant, title: str = "Cycling Gear Advisor", **options: Any
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=title,
        data={CONF_WEATHER_ENTITY: WEATHER_ID},
        options=entry_options(**options),
        subentries_data=gear_subentries(hass.config.language),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _clean(html: str) -> None:
    for wrong in ("None", "Undefined", "{{", "{%"):
        assert wrong not in html


async def test_badges_reference_existing_entities(
    hass: HomeAssistant, weather: FakeWeather
) -> None:
    """The heading badges point to the departure time entities."""
    await _setup(hass)
    heading = next(c for c in _cards() if c["type"] == "heading")
    for badge in heading["badges"]:
        assert hass.states.get(badge["entity"]) is not None, badge["entity"]


async def test_card_with_carry_and_safety_hints(hass: HomeAssistant, weather: FakeWeather) -> None:
    """Cold outbound ride, rainy return: carry list, safety and comfort hints."""
    weather._attr_native_temperature = 1.0
    weather.set_forecast(START, temperature=1.0)
    for slot in weather.hours:
        hour = datetime.fromisoformat(slot["datetime"]).astimezone(TZ).hour
        if 16 <= hour <= 18:
            slot.update(
                native_temperature=6.0, native_precipitation=1.5, precipitation_probability=80
            )
    await _setup(hass)
    html = _render(hass)
    _clean(html)
    assert html.count("<details") == 3
    assert "<details open><summary><b>Outbound</b> · Tue 08:00 · 1 °C · dry" in html
    assert "Take along for the return ride" in html
    assert "<b>Rain trousers</b>" in html
    assert '<ha-alert alert-type="warning">Ice possible (estimate, 1 °C)' in html
    assert "Estimates for your own gear" in html


async def test_card_without_forecast(
    hass: HomeAssistant, weather: FakeWeather, freezer: FrozenDateTimeFactory
) -> None:
    """Friday evening: Monday is beyond the forecast; the card explains it."""
    freezer.move_to(datetime(2026, 12, 4, 18, 0, tzinfo=TZ))
    weather.set_forecast(datetime(2026, 12, 4, 18, 0, tzinfo=TZ))
    weather.async_write_ha_state()
    await _setup(hass)
    html = _render(hass)
    _clean(html)
    assert "Hourly forecast only reaches until" in html
    assert "<details open><summary><b>Now</b>" in html


async def test_card_in_another_language(hass: HomeAssistant, weather: FakeWeather) -> None:
    """German entity ids: the card finds the sensors by their ``ride`` attribute."""
    hass.config.language = "de"
    weather.set_forecast(START, temperature=2.5)
    await _setup(hass, title="Fahrrad")
    assert hass.states.get("sensor.fahrrad_empfehlung_jetzt") is not None
    assert hass.states.get("sensor.cycling_gear_advisor_recommendation_now") is None
    html = _render(hass, **{"'decimal': '.'": "'decimal': ','"})
    _clean(html)
    assert "not available" not in html
    assert html.count("<details") == 3
    assert "<details open><summary><b>Outbound</b> · Tue 08:00 · 2,5 °C · dry" in html
    # Reason texts come from the integration in German, with the same separator.
    assert "Handschuhe" in html
    assert "2,5 °C" in html
    assert "2.5" not in html


async def test_card_in_us_customary_units(hass: HomeAssistant, weather: FakeWeather) -> None:
    """With ``us_units`` the card's numbers match the integration's texts (°F, mph, in/h)."""
    await hass.config.async_update(unit_system="us_customary")
    # Precipitation kept in mm for this entity, so drizzle is not rounded to 0.00 in.
    er.async_get(hass).async_update_entity_options(
        WEATHER_ID, "weather", {"precipitation_unit": "mm"}
    )
    weather.set_forecast(START, temperature=1.0, wind=20.0)
    for slot in weather.hours:
        hour = datetime.fromisoformat(slot["datetime"]).astimezone(TZ).hour
        if hour in (8, 9):
            slot.update(
                native_precipitation=1.0 if hour == 8 else 0.1, precipitation_probability=80
            )
    weather.async_write_ha_state()
    await _setup(hass, ride_duration_min=90)
    html = _render(hass, **{"set us_units = false": "set us_units = true"})
    _clean(html)
    assert "<b>Outbound</b> · Tue 08:00 · 34 °F · light rain" in html
    assert "08:00 34 °F 0.04 in/h → 09:00 34 °F <0.01 in/h" in html
    assert "Wind 12 mph" in html
    assert "Light rain expected (0.04 in/h, 80%)" in html  # reason text of the integration
    for metric in ("°C", "km/h", "mm/h"):
        assert metric not in html


async def test_card_selects_one_of_several_advisors(
    hass: HomeAssistant, weather: FakeWeather
) -> None:
    """With several advisors, the card shows the one whose title is set."""
    await _setup(hass)
    await _setup(hass, title="Weekend", outbound_time="09:15:00")
    html = _render(hass, **{"set advisor = 'cycling_gear_advisor'": "set advisor = 'Weekend'"})
    _clean(html)
    assert "<b>Outbound</b> · Tue 09:15" in html
    assert "08:00" not in html


async def test_card_with_missing_entities(hass: HomeAssistant) -> None:
    """Without the integration the card still renders."""
    html = _render(hass)
    _clean(html)
    assert html.count("not available") == 3


async def test_card_with_unavailable_weather(hass: HomeAssistant, weather: FakeWeather) -> None:
    """Weather service unavailable: no gear, a clear data-quality note."""
    weather._attr_condition = None
    weather._attr_native_temperature = None
    weather.hours = []
    weather.async_write_ha_state()
    await _setup(hass)
    html = _render(hass)
    _clean(html)
    assert "Weather service unavailable" in html
    assert "No additional gear needed." not in html


async def test_documented_templates_render(hass: HomeAssistant, weather: FakeWeather) -> None:
    """The template examples in docs/entities.md work."""
    weather.set_forecast(START, temperature=12.0)
    for slot in weather.hours:
        if datetime.fromisoformat(slot["datetime"]).astimezone(TZ).hour == 17:
            slot.update(native_precipitation=2.0, precipitation_probability=90)
    await _setup(hass)
    docs = (EXAMPLE.parents[1] / "docs" / "entities.md").read_text(encoding="utf-8")
    block = docs.split("```jinja\n", 1)[1].split("```", 1)[0]
    result = Template(block, hass).async_render(strict=True, parse_result=False)
    assert "Rain jacket, Rain trousers, Shoe covers" in result
    assert result.strip().endswith("False")
