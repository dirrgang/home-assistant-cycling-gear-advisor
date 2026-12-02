"""The example dashboard card renders in strict mode (as the frontend does)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.cycling_gear_advisor.const import CONF_WEATHER_ENTITY, DOMAIN

from ..conftest import START, TZ, WEATHER_ID, FakeWeather, entry_options, gear_subentries

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "dashboard-section.yaml"
EXAMPLE_DE = EXAMPLE.with_name("dashboard-section.de.yaml")


def _cards(example: Path = EXAMPLE) -> list[dict[str, Any]]:
    return yaml.safe_load(example.read_text(encoding="utf-8"))["cards"]


def _render(hass: HomeAssistant, example: Path = EXAMPLE, **settings: str) -> str:
    """Render the markdown card; ``settings`` replace its variables (as a user would)."""
    content = next(c["content"] for c in _cards(example) if c["type"] == "markdown")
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


def _rides(html: str) -> list[str]:
    """Ride labels in display order (the next ride first, then the folded ones)."""
    return re.findall(r"<b>([^<]+)</b> · ", html)


@pytest.mark.parametrize(("example", "language"), [(EXAMPLE, "en"), (EXAMPLE_DE, "de")])
async def test_badges_reference_existing_entities(
    hass: HomeAssistant, weather: FakeWeather, example: Path, language: str
) -> None:
    """The heading badges point to the departure time entities of a default advisor."""
    hass.config.language = language
    await _setup(hass)
    heading = next(c for c in _cards(example) if c["type"] == "heading")
    for badge in heading["badges"]:
        assert hass.states.get(badge["entity"]) is not None, badge["entity"]


def test_german_variant_matches_english() -> None:
    """The German example differs only in language, heading, badge names and entity ids."""
    english, german = _cards(EXAMPLE), _cards(EXAMPLE_DE)
    assert [c["type"] for c in english] == [c["type"] for c in german]

    def content(cards: list[dict[str, Any]]) -> str:
        return str(next(c["content"] for c in cards if c["type"] == "markdown"))

    assert content(german) == content(english).replace("set language = 'en'", "set language = 'de'")

    def neutral(cards: list[dict[str, Any]]) -> dict[str, Any]:
        heading = next(c for c in cards if c["type"] == "heading")
        badges = [{**b, "entity": None, "name": None} for b in heading["badges"]]
        return {**heading, "heading": None, "badges": badges}

    assert neutral(german) == neutral(english)


async def test_card_with_carry_and_safety_hints(hass: HomeAssistant, weather: FakeWeather) -> None:
    """Cold outbound ride, rainy return: next ride on top, carry list, safety hint."""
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
    assert _rides(html) == ["Outbound", "Now", "Return"]
    assert html.startswith("<b>Outbound</b> · Tue 08:00")
    assert "<h1>1 °C</h1>" in html
    assert '<ha-icon icon="mdi:weather-cloudy"></ha-icon> dry' in html
    assert '<ha-alert alert-type="warning">Ice possible (estimate, 1 °C)' in html
    assert '<ha-icon icon="mdi:hand-back-left"></ha-icon><br><small>Lobster mitts</small>' in html
    assert (
        '<ha-alert alert-type="info" title="Take along for the return ride · 17:00 · 6 °C · rain">'
        in html
    )
    assert "Rain trousers – Return ride: Light rain expected (1.5 mm/h, 80%)" in html
    assert "Lobster mitts – 1 °C" not in html  # plain temperature reasons are left out
    assert html.count("<summary><b>") == 2  # the other rides are folded
    assert "Estimates for your own gear" in html


async def test_card_when_nothing_is_needed(hass: HomeAssistant, weather: FakeWeather) -> None:
    """Warm and dry: a positive note instead of an empty gear grid."""
    weather._attr_native_temperature = 22.0
    weather.set_forecast(START, temperature=22.0)
    weather.async_write_ha_state()
    await _setup(hass)
    html = _render(hass)
    _clean(html)
    assert "<h1>22 °C</h1>" in html
    assert html.count('<ha-alert alert-type="success">No additional gear needed.</ha-alert>') == 3
    assert '<td align="center"' not in html  # no gear grid


async def test_weather_icon_shows_the_worst_condition(
    hass: HomeAssistant, weather: FakeWeather
) -> None:
    """The icon of the next ride stands for the most severe condition in its window."""
    for slot in weather.hours:
        hour = datetime.fromisoformat(slot["datetime"]).astimezone(TZ).hour
        slot.update(condition={8: "pouring", 9: "partlycloudy"}.get(hour, "cloudy"))
    await _setup(hass, ride_duration_min=90)
    html = _render(hass)
    _clean(html)
    hero = html.split("<hr>", 1)[0]
    assert '<ha-icon icon="mdi:weather-pouring"></ha-icon>' in hero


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
    assert _rides(html) == ["Now", "Outbound", "Return"]


async def test_card_in_german(hass: HomeAssistant, weather: FakeWeather) -> None:
    """German example: German labels without editing; sensors found by ``ride``."""
    hass.config.language = "de"
    weather.set_forecast(START, temperature=2.5)
    await _setup(hass, title="Fahrrad")
    assert hass.states.get("sensor.fahrrad_empfehlung_jetzt") is not None
    assert hass.states.get("sensor.cycling_gear_advisor_recommendation_now") is None
    html = _render(hass, EXAMPLE_DE)
    _clean(html)
    assert _rides(html) == ["Hinfahrt", "Jetzt", "Rückfahrt"]
    assert html.startswith("<b>Hinfahrt</b> · Di 08:00")
    assert "<h1>2,5 °C</h1>" in html
    assert "</ha-icon> trocken" in html
    assert "Handschuhe" in html  # item names from the integration in German
    assert "Schätzungen für die eigene Ausrüstung" in html
    for english in ("not available", "Outbound", "Return", " dry", "Estimates", "2.5"):
        assert english not in html, english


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
    assert html.startswith("<b>Outbound</b> · Tue 08:00")
    assert "<h1>34 °F</h1>" in html
    assert "</ha-icon> light rain<br><small>Wind 12 mph</small>" in html
    assert "08:00 34 °F 0.04 in/h → 09:00 34 °F <0.01 in/h" in html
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
    assert html.startswith("<b>Outbound</b> · Tue 09:15")
    assert "08:00" not in html


async def test_card_with_missing_entities(hass: HomeAssistant) -> None:
    """Without the integration the card still renders."""
    html = _render(hass)
    _clean(html)
    assert html.count("not available") == 3
    assert _rides(html) == ["Now", "Outbound", "Return"]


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
