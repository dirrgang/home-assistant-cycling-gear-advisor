"""Edge cases beyond the reference suite: validation, units, time zones, deviations."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest

from custom_components.cycling_gear_advisor.engine.config import (
    ConfigError,
    export_document,
    gear_item_from_dict,
    gear_item_to_dict,
    import_document,
    parse_time,
    rules_from_options,
    rules_to_options,
    schedule_from,
    validate_inventory,
)
from custom_components.cycling_gear_advisor.engine.messages import Messages, UnitSystem
from custom_components.cycling_gear_advisor.engine.models import (
    AdvisorConfig,
    BodyRegion,
    Level,
    RideKind,
    Rules,
    Schedule,
)
from custom_components.cycling_gear_advisor.engine.normalize import (
    RawWeather,
    normalize,
    number,
    parse_datetime,
    to_celsius,
    to_kmh,
    to_mm,
)
from custom_components.cycling_gear_advisor.engine.profiles import commuter_profile, profile
from custom_components.cycling_gear_advisor.engine.schedule import (
    next_departure,
    paired_return,
    ride_windows,
)

from .scenario import TZ, Scenario, ids

ITEM: dict[str, Any] = {
    "id": "rain_cape",
    "name": "Rain cape",
    "region": "torso",
    "temperature": [{"level": "recommended", "up_to": 10}],
    "precipitation": {"light": "recommended"},
}


class TestConfigValidation:
    def test_item_round_trip_and_defaults(self) -> None:
        item = gear_item_from_dict(ITEM)
        assert item.short_name is None
        assert item.label == "Rain cape"
        assert item.enabled is True
        assert item.waterproof is False
        assert item.carriable is True
        assert item.warmth == 0
        assert gear_item_from_dict(gear_item_to_dict(item)) == item

    @pytest.mark.parametrize(
        ("change", "key"),
        [
            ({"id": "Rain Cape"}, "invalid_id"),
            ({"id": None}, "invalid_id"),
            ({"region": "elbows"}, "invalid_region"),
            ({"warmth": 1.5}, "invalid_number"),
            ({"warmth": "warm"}, "invalid_number"),
            ({"precipitation": ["light"]}, "invalid_level"),
            ({"precipitation": {"hail": "recommended"}}, "invalid_level"),
            ({"precipitation": {"light": "always"}}, "invalid_level"),
            ({"enabled": "yes"}, "invalid_text"),
            ({"waterproof": 1}, "invalid_text"),
            ({"carriable": None}, "invalid_text"),
            ({"name": "  "}, "missing_name"),
            ({"name": 42}, "invalid_text"),
            ({"name": "x" * 101}, "text_too_long"),
            ({"note": "x" * 201}, "text_too_long"),
            ({"temperature": {"level": "optional"}}, "invalid_zone"),
            ({"temperature": ["optional"]}, "invalid_zone"),
            ({"temperature": [{"level": "optional", "above": 5, "up_to": 5}]}, "invalid_zone"),
            ({"temperature": [{"level": "optional", "above": "cold"}]}, "invalid_number"),
            ({"wet_road": "sometimes"}, "invalid_level"),
        ],
    )
    def test_invalid_items(self, change: dict[str, Any], key: str) -> None:
        with pytest.raises(ConfigError) as err:
            gear_item_from_dict({**ITEM, **change})
        assert err.value.key == key

    def test_none_level_zones_are_dropped(self) -> None:
        item = gear_item_from_dict({**ITEM, "temperature": [{"level": "none", "above": 1}]})
        assert item.temperature_zones == ()

    def test_duplicate_ids(self) -> None:
        item = gear_item_from_dict(ITEM)
        with pytest.raises(ConfigError, match="duplicate_id"):
            validate_inventory([item, item])

    def test_rules_round_trip_and_partial_options(self) -> None:
        rules = Rules(wind_threshold_kmh=20, wind_regions=frozenset({BodyRegion.HANDS}))
        assert rules_from_options(rules_to_options(rules)) == rules
        assert rules_from_options({}) == Rules()
        assert rules_from_options({"wind": {"correction_k": 2}}).wind_correction_k == 2

    @pytest.mark.parametrize(
        ("options", "key"),
        [
            ({"wind": {"threshold_kmh": -1}}, "invalid_number"),
            ({"wind": {"threshold_kmh": "x"}}, "invalid_number"),
            ({"wind": "strong"}, "invalid_number"),
            ({"wind": {"regions": ["wings"]}}, "invalid_region"),
            ({"precipitation": {"light_mm_h": 3}}, "invalid_thresholds"),
            ({"precipitation": {"possible_probability": 50}}, "invalid_thresholds"),
        ],
    )
    def test_invalid_rules(self, options: dict[str, Any], key: str) -> None:
        with pytest.raises(ConfigError) as err:
            rules_from_options(options)
        assert err.value.key == key

    def test_schedule_validation(self) -> None:
        assert schedule_from(None, None, "25", ["1", 2]).commute_days == {1, 2}
        with pytest.raises(ConfigError, match="invalid_duration"):
            schedule_from(None, None, 0, [1])
        with pytest.raises(ConfigError, match="invalid_days"):
            schedule_from(None, None, 30, [8])
        with pytest.raises(ConfigError, match="invalid_days"):
            schedule_from(None, None, 30, ["mon"])

    def test_parse_time(self) -> None:
        assert parse_time("07:30:15") == time(7, 30)
        assert parse_time("7:30") is None
        assert parse_time(time(7, 30, 5)) == time(7, 30)
        assert parse_time(None) is None
        assert parse_time("unknown") is None

    def test_import_export_round_trip(self) -> None:
        config = AdvisorConfig(Rules(), commuter_profile("en"))
        schedule = Schedule(None, None, timedelta(minutes=25), frozenset({1, 3}))
        document = import_document(export_document(config, schedule))
        assert document.config == config
        assert document.schedule is not None
        assert document.schedule.duration == timedelta(minutes=25)
        assert document.schedule.commute_days == {1, 3}

    @pytest.mark.parametrize(
        "document",
        [
            [],
            {"version": 2, "inventory": []},
            {"version": 1, "inventory": {}},
            {"version": 1, "inventory": ["item"]},
            {"version": 1, "inventory": [], "rules": []},
            {"version": 1, "inventory": [], "schedule": []},
        ],
    )
    def test_invalid_documents(self, document: Any) -> None:
        with pytest.raises(ConfigError, match="invalid_import"):
            import_document(document)

    def test_import_without_schedule(self) -> None:
        assert import_document({"version": 1, "inventory": [ITEM]}).schedule is None

    def test_unknown_profile(self) -> None:
        assert profile("empty", "en") == ()
        with pytest.raises(ValueError, match="unknown profile"):
            profile("racing", "en")


class TestNormalization:
    def test_numbers(self) -> None:
        assert number("3.5") == 3.5
        assert number(True) is None
        assert number(float("nan")) is None
        assert number("inf") is None
        assert number([1]) is None

    def test_units(self) -> None:
        assert to_celsius(273.15, "K") == pytest.approx(0)
        assert to_celsius(50, "°F") == pytest.approx(10)
        assert to_celsius(10, "°X") is None
        assert to_kmh(10, "m/s") == pytest.approx(36)
        assert to_kmh(4, "Beaufort") == pytest.approx(24.08, abs=0.1)  # HA's formula
        assert to_kmh(-1, "Beaufort") is None
        assert to_kmh(10, None) is None
        assert to_mm(1, "cm") == 10
        assert to_mm(1, None) is None

    def test_datetimes(self) -> None:
        assert parse_datetime("2026-12-01T07:00:00") == datetime(2026, 12, 1, 7, tzinfo=UTC)
        assert parse_datetime("2026-12-01T07:00:00Z") == datetime(2026, 12, 1, 7, tzinfo=UTC)
        assert parse_datetime("yesterday") is None
        assert parse_datetime(1700000000) is None

    def test_beaufort_is_supported(self) -> None:
        """Deviation: the reference treated Beaufort as unknown."""
        scenario = Scenario(wind=5)
        scenario.attributes["wind_speed_unit"] = "Beaufort"
        result = scenario.result()["now"]
        assert result["weather"]["wind_speed"] == 34  # max of 5 Bft (34 km/h) and forecast
        assert "unknown_unit" not in ids(result["problems"])

    def test_unknown_precipitation_type_is_reported(self) -> None:
        """Deviation: unknown type values are flagged instead of silently ignored."""
        scenario = Scenario()
        scenario.precipitation_type = "frogs"
        result = scenario.result()["now"]
        assert "unknown_precipitation_type" in ids(result["problems"])
        assert result["status"] == "uncertain"

    def test_gust_fallback_to_weather_attribute(self) -> None:
        scenario = Scenario()
        scenario.attributes["wind_gust_speed"] = 60
        assert scenario.result()["now"]["weather"]["wind_gust"] == 60
        scenario.gust = ("10", "m/s")
        assert scenario.result()["now"]["weather"]["wind_gust"] == 36

    def test_malformed_forecast_entries_are_skipped(self) -> None:
        scenario = Scenario()
        scenario.forecast_override = ["text", {"datetime": "never"}, {"temperature": 3}]
        result = scenario.result()["now"]
        assert "forecast_missing" in ids(result["problems"])
        scenario.forecast_override = "not a list"  # type: ignore[assignment]
        assert "forecast_missing" in ids(scenario.result()["now"]["problems"])

    def test_forecast_units_differ_from_state_units(self) -> None:
        """Right after a unit-system change the forecast is converted, the state is not yet."""
        start = Scenario().now.replace(minute=0)
        raw = RawWeather(
            now=Scenario().now,
            condition="cloudy",
            reported_at=Scenario().now,
            attributes={
                "temperature": 8.0,
                "temperature_unit": "°C",
                "wind_speed": 10.0,
                "wind_speed_unit": "km/h",
                "precipitation_unit": "mm",
            },
            forecast=[
                {
                    "datetime": (start + timedelta(hours=i)).isoformat(),
                    "temperature": 46.4,
                    "wind_speed": 6.21,
                    "wind_gust_speed": 12.43,
                    "precipitation": 0.04,
                }
                for i in range(3)
            ],
            forecast_units={
                "temperature_unit": "°F",
                "wind_speed_unit": "mph",
                "precipitation_unit": "in",
            },
        )
        weather = normalize(raw, Rules())
        assert weather.current is not None
        assert weather.current.temperature == 8.0
        hour = weather.hours[0]
        assert hour.temperature == pytest.approx(8.0)
        assert hour.wind_speed == pytest.approx(10.0, abs=0.01)
        assert hour.wind_gust == pytest.approx(20.0, abs=0.01)
        assert hour.precipitation == pytest.approx(1.016)
        assert not weather.problems

        unknown = normalize(
            replace(raw, forecast_units={"temperature_unit": "°X", "wind_speed_unit": "km/h"}),
            Rules(),
        )
        assert [p.params["unit"] for p in unknown.problems] == ["°X"]
        assert unknown.hours[0].temperature is None
        assert unknown.hours[0].precipitation == pytest.approx(0.04)  # state unit (mm)

    def test_missing_report_time_is_stale(self) -> None:
        weather = normalize(
            RawWeather(now=Scenario().now, condition="sunny", reported_at=None), Rules()
        )
        assert weather.stale
        assert weather.current is None


class TestSchedule:
    schedule = Schedule(time(8, 0), time(17, 0), timedelta(minutes=30), frozenset(range(1, 6)))

    def test_no_commute_day(self) -> None:
        schedule = Schedule(time(8, 0), time(17, 0), timedelta(minutes=30), frozenset())
        assert next_departure(datetime(2026, 12, 1, 6, tzinfo=TZ), time(8, 0), schedule) is None
        _, outbound, _ = ride_windows(datetime(2026, 12, 1, 6, tzinfo=TZ), schedule)
        assert outbound.start is None

    def test_nonexistent_local_time(self) -> None:
        """02:30 does not exist on the spring-forward day; it resolves to 03:30 CEST."""
        schedule = Schedule(time(2, 30), None, timedelta(minutes=30), frozenset(range(1, 8)))
        start = next_departure(datetime(2027, 3, 28, 1, 0, tzinfo=TZ), time(2, 30), schedule)
        assert start is not None
        _, outbound, _ = ride_windows(datetime(2027, 3, 28, 1, 0, tzinfo=TZ), schedule)
        assert outbound.start is not None
        assert outbound.start.isoformat() == "2027-03-28T03:30:00+02:00"
        assert outbound.end is not None
        assert outbound.end - outbound.start == timedelta(minutes=30)

    def test_ambiguous_local_time(self) -> None:
        """02:30 occurs twice on the fall-back day; the first occurrence is used."""
        schedule = Schedule(time(2, 30), None, timedelta(minutes=30), frozenset(range(1, 8)))
        _, outbound, _ = ride_windows(datetime(2026, 10, 25, 1, 0, tzinfo=TZ), schedule)
        assert outbound.start is not None
        assert outbound.start.isoformat() == "2026-10-25T02:30:00+02:00"

    def test_window_across_midnight(self) -> None:
        schedule = Schedule(time(23, 50), None, timedelta(minutes=30), frozenset(range(1, 8)))
        _, outbound, _ = ride_windows(datetime(2026, 12, 1, 12, tzinfo=TZ), schedule)
        assert outbound.end is not None
        assert outbound.end.isoformat() == "2026-12-02T00:20:00+01:00"

    def test_night_shift_pairs_return_next_day(self) -> None:
        """Deviation: a return time before the departure pairs with the next day."""
        schedule = Schedule(time(22, 0), time(6, 0), timedelta(minutes=30), frozenset(range(1, 8)))
        _, outbound, _ = ride_windows(datetime(2026, 12, 1, 12, tzinfo=TZ), schedule)
        pair = paired_return(outbound, schedule)
        assert pair.start is not None
        assert pair.start.isoformat() == "2026-12-02T06:00:00+01:00"

    def test_pair_without_return_time(self) -> None:
        schedule = Schedule(time(8, 0), None)
        _, outbound, _ = ride_windows(datetime(2026, 12, 1, 6, tzinfo=TZ), schedule)
        assert paired_return(outbound, schedule).start is None


class TestRenderingAndEvaluation:
    def test_return_ride_without_return_time(self) -> None:
        scenario = Scenario()
        scenario.return_ = None
        result = scenario.result()
        assert result["return"]["status"] == "no_time"
        assert result["return"]["weather"] == {}
        assert result["outbound"]["return_ride"]["status"] == "no_time"
        assert "return_pending" in ids(result["outbound"]["hints"])

    def test_english_texts(self) -> None:
        scenario = Scenario(temp=3, language="en").set(0, 23, temp=3, mm=1, prob=70)
        outbound = scenario.result()["outbound"]
        assert (
            outbound["state"] == "Lobster mitts, Balaclava, Rain jacket, Rain trousers, Shoe covers"
        )
        assert (
            outbound["reasons"]["rain_jacket"]["text"] == "3 °C; Light rain expected (1 mm/h, 70%)"
        )
        hints = {h["id"]: h["text"] for h in outbound["hints"]}
        assert "item_note" not in hints  # the commuter profile has no item notes
        cold = Scenario(temp=1, language="en").set(0, 23, temp=1, mm=1, prob=70)
        hints = {h["id"]: h["text"] for h in cold.result()["outbound"]["hints"]}
        assert hints["ice_likely"].startswith("Increased risk of ice (estimate): 1 °C")

    def test_item_note_of_a_user_item(self) -> None:
        """A note set on an item is shown as a comfort hint while it is recommended."""
        scenario = Scenario(temp=3, language="en")
        scenario.inventory = tuple(
            replace(item, note="Batteries charged?") if item.id == "balaclava" else item
            for item in scenario.inventory
        )
        hints = scenario.result()["outbound"]["hints"]
        note = next(h for h in hints if h["id"] == "item_note")
        assert note["category"] == "comfort"
        assert note["item"] == "balaclava"
        assert note["text"] == "Balaclava: Batteries charged?"

    def test_us_customary_texts(self) -> None:
        """Texts follow the unit system; decisions and attributes stay metric."""
        metric = Scenario(temp=3, language="en").set(0, 23, temp=3, mm=1, prob=70)
        us = Scenario(temp=3, language="en").set(0, 23, temp=3, mm=1, prob=70)
        us.units = UnitSystem.US_CUSTOMARY
        metric_out, us_out = metric.result()["outbound"], us.result()["outbound"]
        for key in ("recommended", "optional", "weather", "forecast", "problems"):
            assert us_out[key] == metric_out[key], key
        assert us_out["weather"]["temperature"] == 3
        assert us_out["weather"]["precipitation_intensity"] == 1
        assert us_out["reasons"]["rain_jacket"]["text"] == (
            "37 °F; Light rain expected (0.04 in/h, 70%)"
        )
        assert us_out["reasons"]["gloves_thick"]["text"] == "Lighter alternative to Lobster (37 °F)"

        windy = Scenario(temp=-2, wind=30, language="en").set(0, 23, temp=-2, wind=30)
        windy.units = UnitSystem.US_CUSTOMARY
        out = windy.result()["outbound"]
        assert out["reasons"]["balaclava"]["text"] == "28 °F, wind 19 mph (like 23 °F)"
        hints = {h["id"]: h["text"] for h in out["hints"]}
        assert hints["ice_possible"].startswith("Ice possible (estimate, 28 °F)")

        storm = Scenario(temp=12, wind=45, condition="pouring", language="en")
        storm.units = UnitSystem.US_CUSTOMARY
        hints = {h["id"]: h["text"] for h in storm.result()["now"]["hints"]}
        assert hints["strong_wind"].startswith("Strong wind (28 mph)")

    @pytest.mark.parametrize(
        ("language", "units", "expected"),
        [
            ("en", UnitSystem.METRIC, ["−2.5 °C", "30 km/h", "0.1 mm/h", "– °C"]),
            ("en", UnitSystem.US_CUSTOMARY, ["28 °F", "19 mph", "<0.01 in/h", "– °F"]),
            ("de", UnitSystem.US_CUSTOMARY, ["28 °F", "19 mph", "<0,01 in/h", "– °F"]),
        ],
    )
    def test_unit_formatting(self, language: str, units: UnitSystem, expected: list[str]) -> None:
        m = Messages(language, units)
        assert [m.temperature(-2.5), m.speed(30), m.intensity(0.1), m.temperature(None)] == (
            expected
        )
        if units is UnitSystem.US_CUSTOMARY:
            assert m.intensity(10) == ("0,39 in/h" if language == "de" else "0.39 in/h")
            assert m.temperature(-20) == "−4 °F"
            assert m.speed(None) == "– mph"
            assert m.intensity(None) == "– in/h"
            assert m.intensity(0) == "0 in/h"

    def test_disabled_items_are_ignored(self) -> None:
        scenario = Scenario(temp=3).set(0, 23, temp=3)
        scenario.inventory = tuple(
            item
            if item.id != "gloves_lobster"
            else type(item)(**{**{f: getattr(item, f) for f in item.__slots__}, "enabled": False})
            for item in scenario.inventory
        )
        outbound = scenario.result()["outbound"]
        assert "gloves_lobster" not in outbound["recommended"] + outbound["optional"]
        assert "gloves_thick" in outbound["optional"]

    def test_state_is_truncated(self) -> None:
        scenario = Scenario(temp=3).set(0, 23, temp=3)
        scenario.inventory = tuple(
            type(item)(**{**{f: getattr(item, f) for f in item.__slots__}, "name": item.name * 12})
            for item in scenario.inventory
        )
        state = scenario.result()["outbound"]["state"]
        assert len(state) <= 255
        assert state.endswith("…")

    def test_heavy_rain_now_and_storm_without_gusts(self) -> None:
        scenario = Scenario(temp=12, wind=45, condition="pouring")
        now = scenario.result()["now"]
        assert now["weather"]["precipitation_class"] == "heavy"
        assert now["reasons"]["rain_jacket"]["text"].startswith("Starkregen – es regnet bereits")
        texts = {h["id"]: h["text"] for h in now["hints"]}
        assert texts["strong_wind"].startswith("Starker Wind (45 km/h)")
        assert "heavy_rain" in texts

    def test_evaluation_accessors(self) -> None:
        evaluation = Scenario().evaluation()
        assert evaluation.ride(RideKind.RETURN) is evaluation.return_
        assert evaluation.outbound.carry_ids(Level.OPTIONAL) == []

    def test_level_keys(self) -> None:
        assert Level.from_key("optional") is Level.OPTIONAL
        with pytest.raises(ValueError, match="unknown level"):
            Level.from_key("maybe")
