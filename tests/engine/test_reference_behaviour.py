"""Port of the reference test suite (functional requirements only).

Each test corresponds to a test of the reference implementation. Ids and keys
are translated to the new schema (see ``tests/reference_mapping.py``); the
German texts are asserted with the German starter profile. Jinja- and
package-specific tests are covered by the integration tests instead.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from custom_components.cycling_gear_advisor.engine.profiles import commuter_profile

from .scenario import GLOVES, HEAD, TZ, Scenario, ids, rate, reason

INVENTORY_IDS = {item.id for item in commuter_profile("de")}


class TestTemperature:
    @pytest.mark.parametrize(
        ("temp", "recommended", "optional"),
        [
            (22, [], {"gloves_thin"}),
            (12, ["gloves_thin"], {"neck_gaiter", "rain_jacket"}),
            (8, ["gloves_thick", "neck_gaiter", "rain_jacket"], {"gloves_lobster", "balaclava"}),
            (
                3,
                ["gloves_lobster", "balaclava", "rain_jacket"],
                {"gloves_thick", "neck_gaiter", "rain_trousers"},
            ),
            (-3, ["gloves_lobster", "balaclava", "rain_jacket", "rain_trousers"], set()),
            (-8, ["gloves_lobster", "balaclava", "rain_jacket", "rain_trousers"], set()),
        ],
    )
    def test_requirement_scenarios_dry(self, temp, recommended, optional):
        result = rate(temp)
        assert result["status"] == "ok"
        assert result["recommended"] == recommended
        assert set(result["optional"]) == optional

    def test_summary_state(self):
        assert rate(22)["state"] == "Keine zusätzliche Ausrüstung"
        assert rate(3)["state"] == "Lobster-Handschuhe, Balaclava, Regenjacke"

    @pytest.mark.parametrize(
        ("temp", "glove"), [(15, "gloves_thin"), (10, "gloves_thick"), (5, "gloves_lobster")]
    )
    def test_boundaries_belong_to_colder_zone(self, temp, glove):
        assert glove in rate(temp)["recommended"]
        assert glove not in rate(temp + 0.1)["recommended"]

    def test_more_boundaries(self):
        assert "rain_trousers" in rate(0)["recommended"]
        assert "rain_trousers" in rate(0.1)["optional"]
        assert "rain_jacket" in rate(10)["recommended"]
        assert "rain_jacket" in rate(10.1)["optional"]
        assert rate(15.1)["recommended"] == []

    @pytest.mark.parametrize("temp", [5, 0, -10, 20])
    def test_covers_never_for_temperature_alone(self, temp):
        result = rate(temp)
        assert not {"helmet_cover", "shoe_covers"} & set(result["recommended"] + result["optional"])

    def test_alternatives_are_explained(self):
        result = rate(3)
        assert reason(result, "gloves_thick") == "Leichtere Alternative zu Lobster (3 °C)"
        assert reason(result, "neck_gaiter") == "Leichtere Alternative zu Balaclava (3 °C)"
        assert reason(rate(8), "gloves_lobster").startswith("Wärmere Alternative")
        assert reason(result, "gloves_lobster") == "3 °C"
        assert reason(rate(-3), "rain_trousers") == "−3 °C"
        assert result["reasons"]["gloves_thick"]["codes"] == ["temperature", "alternative_lighter"]


class TestWind:
    def test_strong_wind_chooses_warmer_hands_and_head(self):
        calm, windy = rate(7, wind=10), rate(7, wind=30)
        assert calm["recommended"] == ["gloves_thick", "neck_gaiter", "rain_jacket"]
        assert windy["recommended"] == ["gloves_lobster", "balaclava", "rain_jacket"]
        assert "Wind 30 km/h (wie 4 °C)" in reason(windy, "gloves_lobster")
        assert reason(windy, "rain_jacket") == "7 °C"  # torso without correction
        assert windy["weather"]["temperature_wind_adjusted"] == 4
        assert windy["weather"]["strong_wind"] is True

    def test_threshold_and_no_wind_chill(self):
        assert rate(7, wind=24.9)["recommended"] == ["gloves_thick", "neck_gaiter", "rain_jacket"]
        assert "gloves_lobster" in rate(7, wind=25)["recommended"]
        result = rate(12, wind=30)  # 12 − 3 = 9 °C for hands/head, jacket stays optional
        assert result["recommended"] == ["gloves_thick", "neck_gaiter"]
        assert "rain_jacket" in result["optional"]

    def test_gusts_and_storm_are_safety_hints(self):
        scenario = Scenario(temp=10)
        scenario.gust = (15, "m/s")  # 54 km/h
        result = scenario.result()["now"]
        assert result["weather"]["wind_gust"] == 54
        assert "strong_wind" in ids(result["hints"], "safety")
        assert "strong_wind" not in ids(rate(10, wind=20)["hints"])
        assert "strong_wind" in ids(rate(10, wind=40)["hints"])


class TestPrecipitation:
    def test_moderate_rain_full_rain_protection(self):
        result = rate(18, mm=4, prob=80, condition="rainy")
        assert result["recommended"] == [
            "helmet_cover",
            "rain_jacket",
            "rain_trousers",
            "shoe_covers",
        ]
        assert result["weather"]["precipitation_class"] == "moderate"
        assert "Mäßiger Regen erwartet (4 mm/h, 80 %)" in reason(result, "rain_trousers")
        assert "ventilation" not in ids(result["hints"])

    def test_light_rain_adds_to_temperature_rules(self):
        result = rate(8, mm=1, prob=70, condition="rainy")
        assert result["recommended"] == [
            "gloves_thick",
            "neck_gaiter",
            "rain_jacket",
            "rain_trousers",
            "shoe_covers",
        ]
        assert "helmet_cover" in result["optional"]
        assert reason(result, "rain_jacket") == "8 °C; Leichter Regen erwartet (1 mm/h, 70 %)"
        assert "wet_gloves" in ids(result["hints"])

    @staticmethod
    def _rain(mm, prob):
        result = rate(18, mm=mm, prob=prob)
        weather = result["weather"]
        return (
            weather["precipitation"],
            weather["precipitation_class"],
            result["recommended"],
            result["optional"],
        )

    def test_classes_and_probability(self):
        assert self._rain(0.2, 80)[:2] == ("expected", "drizzle")
        assert self._rain(0.2, 80)[2:] == (
            ["rain_jacket"],
            ["gloves_thin", "helmet_cover", "rain_trousers", "shoe_covers"],
        )
        assert self._rain(10, 90)[:2] == ("expected", "heavy")
        # same intensity, only possible: one level weaker
        status, klass, recommended, optional = self._rain(4, 30)
        assert (status, klass, recommended) == ("possible", "moderate", [])
        assert optional == [
            "gloves_thin",
            "helmet_cover",
            "rain_jacket",
            "rain_trousers",
            "shoe_covers",
        ]
        assert self._rain(4, 10)[:3] == ("dry", None, [])
        # high probability without measurable intensity is at least drizzle
        assert self._rain(0, 60)[:2] == ("expected", "drizzle")
        texts = [h["text"].split(":")[0] for h in rate(10, mm=10, prob=90)["hints"]]
        assert "Starkregen" in texts

    def test_missing_precipitation_is_not_dry(self):
        result = Scenario(temp=18).set(0, 23, mm=None, prob=None).result()["outbound"]
        assert result["weather"]["precipitation"] == "unknown"
        assert result["status"] == "uncertain"
        assert "rain_jacket" in result["optional"]
        assert reason(result, "rain_jacket") == "Niederschlagsdaten fehlen"
        assert "precipitation_unknown" in ids(result["problems"])
        # a low probability without amount is a statement, not a gap
        result = Scenario(temp=18).set(0, 23, mm=None, prob=5).result()["outbound"]
        assert (result["weather"]["precipitation"], result["status"]) == ("dry", "ok")

    def test_current_rain_counts_without_probability(self):
        scenario = Scenario(temp=12, condition="rainy").set(6, 6, mm=0.3, prob=10)
        result = scenario.result()
        assert result["now"]["weather"]["precipitation"] == "expected"
        assert "rain_jacket" in result["now"]["recommended"]
        assert reason(result["now"], "rain_jacket").startswith("Es regnet")
        assert result["last_precipitation"]["value"] == scenario.now
        scenario = Scenario(temp=12)
        scenario.precipitation_type = "rain"  # type sensor reports rain, condition still cloudy
        assert scenario.result()["now"]["weather"]["precipitation"] == "expected"

    def test_wet_road_is_a_marked_estimate(self):
        scenario = Scenario(temp=12).set(
            6, 6, mm=2, prob=90, condition="rainy"
        )  # rain 06–07, ride 08:00
        result = scenario.result()["outbound"]
        assert result["weather"]["precipitation"] == "dry"
        assert result["weather"]["wet_road_estimated"] is True
        assert "shoe_covers" in result["recommended"]
        assert "Schätzung" in reason(result, "shoe_covers")
        spray = [h for h in result["hints"] if h["id"] == "spray"]
        assert spray[0]["category"] == "comfort"
        assert spray[0]["estimated"] is True
        assert "rain_trousers" not in result["recommended"] + result["optional"]
        # return ride nine hours later: road counts as dry again
        assert scenario.result()["return"]["weather"]["wet_road"] is False

    def test_observed_rain_is_remembered(self):
        scenario = Scenario(temp=12)
        scenario.last_precipitation = scenario.now - timedelta(hours=1)
        assert "shoe_covers" in scenario.result()["now"]["recommended"]
        scenario.last_precipitation = scenario.now - timedelta(hours=4)
        assert "shoe_covers" not in scenario.result()["now"]["recommended"]
        scenario.last_precipitation = scenario.now + timedelta(hours=1)  # future is invalid
        assert scenario.result()["last_precipitation"]["value"] is None


class TestHints:
    def test_ice(self):
        assert "ice_possible" in ids(rate(2)["hints"])
        assert "ice_possible" not in ids(rate(2.1)["hints"])
        assert "ice_likely" in ids(rate(1, mm=0.3, prob=60)["hints"])
        snowy = rate(-1, mm=1, prob=80, condition="snowy")
        assert "snow_ice" in ids(snowy["hints"])
        assert ids(snowy["hints"], "safety") == ["snow_ice"]

    def test_comfort_hints_only_when_needed(self):
        assert "ventilation" in ids(rate(8)["hints"])
        assert "cold_hands" in ids(rate(8)["hints"])
        # Deviation (docs/parity.md): no glasses hint for the balaclava.
        assert "balaclava" in rate(3)["recommended"]
        assert "item_note" not in ids(rate(3)["hints"])
        assert ids(rate(22)["hints"]) == []
        assert ids(rate(12)["hints"]) == []


class TestRideWindows:
    def test_dry_outbound_rainy_return(self):
        result = Scenario(temp=16).set(16, 18, mm=1.5, prob=80, condition="rainy").result()
        outbound = result["outbound"]
        assert outbound["recommended"] == []
        assert outbound["carry"] == ["rain_jacket", "rain_trousers", "shoe_covers"]
        assert outbound["carry_optional"] == ["helmet_cover"]
        assert outbound["carry_reasons"]["rain_trousers"]["text"].startswith(
            "Rückfahrt: Leichter Regen erwartet"
        )
        assert outbound["return_ride"]["precipitation"] == "expected"
        assert result["return"]["recommended"] == ["rain_jacket", "rain_trousers", "shoe_covers"]

    def test_cold_outbound_warm_return(self):
        result = Scenario(temp=2).set(16, 18, temp=14).result()
        assert result["outbound"]["recommended"] == ["gloves_lobster", "balaclava", "rain_jacket"]
        assert result["return"]["recommended"] == ["gloves_thin"]
        assert result["outbound"]["carry"] == []
        assert result["outbound"]["carry_optional"] == ["gloves_thin"]
        text = result["outbound"]["carry_reasons"]["gloves_thin"]["text"]
        assert text.startswith("Rückfahrt wärmer")

    def test_carry_warmer_gloves_for_cold_return(self):
        outbound = Scenario(temp=12).set(16, 18, temp=3).result()["outbound"]
        assert outbound["recommended"] == ["gloves_thin"]
        assert outbound["carry"] == ["gloves_lobster", "balaclava", "rain_jacket"]

    def test_window_uses_hourly_values_not_daily_extremes(self):
        result = Scenario(temp=12).set(8, 8, temp=4).set(13, 14, temp=-5).result()
        assert result["outbound"]["weather"]["temperature"] == 4
        assert result["return"]["weather"]["temperature"] == 12
        assert [row["time"][11:16] for row in result["outbound"]["forecast"]] == ["08:00"]

    def test_now_combines_measurement_and_next_30_minutes(self):
        scenario = Scenario(now=datetime(2026, 12, 1, 6, 45, tzinfo=TZ), temp=11).set(7, 7, temp=9)
        result = scenario.result()["now"]
        weather = result["weather"]
        assert (weather["temperature"], weather["temperature_max"]) == (9, 11)
        assert [row["measured"] for row in result["forecast"]] == [True, False, False]
        assert result["window"]["end"] == datetime(2026, 12, 1, 7, 15, tzinfo=TZ).isoformat()

    def test_next_rides_and_commute_days(self):
        # Tuesday 10:00: outbound tomorrow, return today, carry refers to tomorrow
        result = Scenario(now=datetime(2026, 12, 1, 10, 0, tzinfo=TZ)).result()
        assert result["outbound"]["window"]["start"] == "2026-12-02T08:00:00+01:00"
        assert result["return"]["window"]["start"] == "2026-12-01T17:00:00+01:00"
        assert result["outbound"]["return_ride"]["start"] == "2026-12-02T17:00:00+01:00"
        assert result["outbound"]["return_ride"]["status"] == "no_forecast"
        assert "return_pending" in ids(result["outbound"]["hints"])
        # while riding it stays the current ride
        result = Scenario(now=datetime(2026, 12, 1, 8, 20, tzinfo=TZ)).result()
        assert result["outbound"]["window"]["start"] == "2026-12-01T08:00:00+01:00"
        # Friday evening: Monday is outside the 24 h forecast
        result = Scenario(now=datetime(2026, 12, 4, 18, 0, tzinfo=TZ)).result()
        outbound = result["outbound"]
        assert outbound["window"]["start"] == "2026-12-07T08:00:00+01:00"
        assert outbound["status"] == "no_forecast"
        assert outbound["state"] == "Noch keine stündliche Prognose"
        assert outbound["recommended"] == []
        assert "outside_forecast" in ids(outbound["problems"])
        assert result["now"]["status"] == "ok"

    def test_daylight_saving_change(self):
        result = Scenario(now=datetime(2027, 3, 26, 18, 0, tzinfo=TZ)).result()  # Friday before
        assert result["outbound"]["window"]["start"] == "2027-03-29T08:00:00+02:00"

    def test_invalid_departure_time(self):
        scenario = Scenario()
        scenario.outbound = None
        result = scenario.result()
        assert result["outbound"]["status"] == "no_time"
        assert result["outbound"]["recommended"] == []
        assert result["outbound"]["state"] == "Keine gültige Abfahrtszeit"
        assert result["return"]["status"] == "ok"


class TestDataQuality:
    def test_missing_weather_data(self):
        scenario = Scenario()
        scenario.condition = "unavailable"
        scenario.attributes["temperature"] = None
        scenario.hours = {}
        result = scenario.result()
        assert result["now"]["status"] == "no_data"
        assert result["now"]["state"] == "Keine Wetterdaten"
        assert result["outbound"]["status"] == "no_forecast"
        for ride in ("now", "outbound", "return"):
            entry = result[ride]
            assert entry["recommended"] + entry["optional"] + entry.get("carry", []) == []
            assert "weather_unavailable" in ids(entry["problems"])

    def test_stale_data_ignores_measurements(self):
        scenario = Scenario(temp=20).set(0, 23, temp=8)
        scenario.reported_at = scenario.now - timedelta(minutes=61)
        result = scenario.result()["now"]
        assert result["status"] == "uncertain"
        assert result["weather"]["temperature"] == 8  # 20 °C measurement discarded
        assert "weather_stale" in ids(result["problems"])
        scenario.reported_at = scenario.now - timedelta(minutes=59)
        assert scenario.result()["now"]["status"] == "ok"

    def test_now_without_forecast_is_uncertain(self):
        scenario = Scenario(temp=8)
        scenario.hours = {}
        result = scenario.result()["now"]
        assert result["status"] == "uncertain"
        assert result["recommended"] == ["gloves_thick", "neck_gaiter", "rain_jacket"]
        assert result["weather"]["precipitation"] == "unknown"

    def test_units_are_converted(self):
        scenario = Scenario(temp=46.4, wind=8.33).set(0, 23, temp=46.4, wind=8.33)  # 8 °C, 30 km/h
        scenario.attributes.update(
            temperature_unit="°F", wind_speed_unit="m/s", precipitation_unit="in"
        )
        scenario.set(16, 17, mm=0.06, prob=90)  # 1.5 mm/h
        result = scenario.result()
        assert result["outbound"]["weather"]["temperature"] == 8
        assert result["outbound"]["weather"]["wind_speed"] == 30
        assert result["outbound"]["recommended"] == ["gloves_lobster", "balaclava", "rain_jacket"]
        assert result["return"]["weather"]["precipitation_class"] == "light"
        # The reference used Beaufort as its unknown unit; Beaufort is supported now.
        scenario.attributes["wind_speed_unit"] = "furlong/fortnight"
        result = scenario.result()["now"]
        assert result["weather"]["wind_speed"] is None
        assert "unknown_unit" in ids(result["problems"])

    def test_partially_covered_window(self):
        scenario = Scenario(now=datetime(2026, 12, 1, 18, 0, tzinfo=TZ))
        scenario.outbound = time(17, 45)  # 17:45–18:15 next day, last slot 17:00
        result = scenario.result()["outbound"]
        assert result["status"] == "uncertain"
        assert "forecast_incomplete" in ids(result["problems"])


class TestConsistency:
    @pytest.mark.parametrize("temp", [x / 2 for x in range(-30, 61)])
    def test_no_contradictions_over_temperature_wind_and_rain(self, temp):
        for wind, mm, prob in [(5, 0, 0), (40, 0, 0), (10, 1, 70), (30, 10, 90), (10, 3, 30)]:
            result = rate(temp, wind=wind, mm=mm, prob=prob)
            recommended, optional = set(result["recommended"]), set(result["optional"])
            assert len(recommended & GLOVES) <= 1
            assert len(recommended & HEAD) <= 1
            assert not recommended & optional
            assert set(result["reasons"]) == recommended | optional
            assert recommended <= INVENTORY_IDS
            assert all(entry["text"] for entry in result["reasons"].values())
            assert not (recommended | optional) & set(result["carry"])
            assert len(result["state"]) <= 255

    def test_profile_items_all_have_rules(self):
        for item in commuter_profile("de"):
            assert item.temperature_zones or item.has_precipitation_rules, item.id
            for zone in item.temperature_zones:
                assert zone.above is None or zone.up_to is None or zone.above < zone.up_to
        assert not commuter_profile("de")[5].temperature_zones  # helmet cover
