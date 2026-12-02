"""Waterproof and not carriable gear items, e.g. shoes instead of shoe covers (#29)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from custom_components.cycling_gear_advisor.engine.config import (
    gear_item_from_dict,
    gear_item_to_dict,
)
from custom_components.cycling_gear_advisor.engine.models import (
    BodyRegion,
    GearItem,
    Level,
    PrecipitationClass,
    TemperatureZone,
)

from .scenario import GLOVES, Scenario, ids, reason

RAIN = {"mm": 1.0, "prob": 80}  # light rain, expected


def shoes(
    *, waterproof: bool = True, carriable: bool = False, boots_in_rain: bool = True
) -> tuple[GearItem, GearItem]:
    """Everyday shoes for mild weather and waterproof winter boots."""
    rain = (PrecipitationClass.LIGHT, PrecipitationClass.MODERATE, PrecipitationClass.HEAVY)
    return (
        GearItem(
            id="shoes",
            name="Leather shoes",
            region=BodyRegion.FEET,
            group="shoes",
            warmth=1,
            temperature_zones=(TemperatureZone(Level.RECOMMENDED, above=5),),
            carriable=carriable,
        ),
        GearItem(
            id="boots",
            name="Winter boots",
            region=BodyRegion.FEET,
            group="shoes",
            warmth=2,
            temperature_zones=(TemperatureZone(Level.RECOMMENDED, up_to=5),),
            precipitation=dict.fromkeys(rain, Level.RECOMMENDED) if boots_in_rain else {},
            waterproof=waterproof,
            carriable=carriable,
        ),
    )


def scenario(
    outbound: float, back: float | None = None, language: str = "en", **shoe_options: Any
) -> Scenario:
    """Commute with the commuter profile plus shoes; ``back`` is the return temperature."""
    result = Scenario(temp=outbound, language=language).set(0, 23, temp=outbound)
    if back is not None:
        result.set(17, 17, temp=back)
    result.inventory = (*result.inventory, *shoes(**shoe_options))
    return result


def with_item(s: Scenario, item_id: str, **changes: Any) -> Scenario:
    s.inventory = tuple(replace(i, **changes) if i.id == item_id else i for i in s.inventory)
    return s


class TestWaterproof:
    def test_no_shoe_covers_over_waterproof_boots(self) -> None:
        out = scenario(3).set(8, 8, **RAIN).result()["outbound"]
        assert "boots" in out["recommended"]
        assert "shoe_covers" not in out["recommended"] + out["optional"]
        assert "waterproof" in out["reasons"]["boots"]["codes"]
        assert (
            reason(out, "boots")
            == "3 °C; Light rain expected (1 mm/h, 80%); Waterproof – not needed: Shoe covers"
        )

    def test_shoe_covers_over_boots_that_are_not_waterproof(self) -> None:
        out = scenario(3, waterproof=False).set(8, 8, **RAIN).result()["outbound"]
        assert {"boots", "shoe_covers"} <= set(out["recommended"])
        assert "waterproof" not in out["reasons"]["boots"]["codes"]

    def test_rain_prefers_the_waterproof_alternative(self) -> None:
        out = scenario(12).set(8, 8, **RAIN).result()["outbound"]
        assert "boots" in out["recommended"]
        assert "shoes" in out["optional"]
        assert "alternative_lighter" in out["reasons"]["shoes"]["codes"]
        assert "shoe_covers" not in out["recommended"] + out["optional"]

    def test_wet_road_needs_no_shoe_covers(self) -> None:
        out = scenario(3).set(5, 6, **RAIN).result()["outbound"]
        assert out["weather"]["wet_road_estimated"] is True
        assert "boots" in out["recommended"]
        assert "shoe_covers" not in out["recommended"] + out["optional"]

    def test_lighter_shoes_get_shoe_covers(self) -> None:
        out = scenario(12, boots_in_rain=False).set(8, 8, **RAIN).result()["outbound"]
        assert {"shoes", "shoe_covers"} <= set(out["recommended"])

    def test_temperature_level_of_another_item_stays(self) -> None:
        s = scenario(-2).set(8, 8, **RAIN)
        zone = (TemperatureZone(Level.OPTIONAL, up_to=0),)
        out = with_item(s, "shoe_covers", temperature_zones=zone).result()["outbound"]
        assert "shoe_covers" in out["optional"]
        assert out["reasons"]["shoe_covers"]["codes"] == ["temperature"]
        assert reason(out, "boots").endswith("Waterproof – not needed: Shoe covers")

    def test_same_level_from_temperature_is_kept_unchanged(self) -> None:
        s = scenario(-2).set(8, 8, **RAIN)
        zone = (TemperatureZone(Level.RECOMMENDED, up_to=0),)
        out = with_item(s, "shoe_covers", temperature_zones=zone).result()["outbound"]
        assert "shoe_covers" in out["recommended"]
        assert "waterproof" not in out["reasons"]["boots"]["codes"]

    def test_other_regions_are_not_affected(self) -> None:
        out = scenario(3).set(8, 8, **RAIN).result()["outbound"]
        assert {"rain_jacket", "rain_trousers"} <= set(out["recommended"])

    def test_wet_gloves_hint_only_for_gloves_that_are_not_waterproof(self) -> None:
        s = Scenario(temp=8, language="en").set(0, 23, temp=8).set(8, 8, **RAIN)
        assert "wet_gloves" in ids(s.result()["outbound"]["hints"])
        for glove in GLOVES:
            with_item(s, glove, waterproof=True)
        assert "wet_gloves" not in ids(s.result()["outbound"]["hints"])


class TestNotCarriable:
    def test_colder_return_ride_is_worn_on_the_way_out(self) -> None:
        out = scenario(8, back=3).result()["outbound"]
        assert "boots" in out["recommended"]
        assert out["reasons"]["boots"]["codes"] == ["return_ride"]
        assert reason(out, "boots") == "Worn for the return ride: 3 °C"
        assert "shoes" in out["optional"]
        assert "boots" not in out["carry"] + out["carry_optional"]

    def test_carriable_boots_are_carried(self) -> None:
        out = scenario(8, back=3, carriable=True).result()["outbound"]
        assert out["recommended"].count("shoes") == 1
        assert "boots" in out["carry"]

    def test_warmer_return_ride_keeps_the_warmer_shoes(self) -> None:
        result = scenario(3, back=12).result()
        out = result["outbound"]
        assert "boots" in out["recommended"]
        assert "shoes" in out["optional"]
        assert "return_ride" in out["reasons"]["shoes"]["codes"]
        assert "shoes" not in out["carry"] + out["carry_optional"]
        assert "shoes" in result["return"]["recommended"]

    def test_rain_on_the_return_ride(self) -> None:
        out = scenario(12, back=12).set(17, 17, **RAIN).result()["outbound"]
        assert "boots" in out["recommended"]
        assert reason(out, "boots") == (
            "Worn for the return ride: Light rain expected (1 mm/h, 80%); "
            "Waterproof – not needed: Shoe covers"
        )
        assert "shoe_covers" not in out["carry"] + out["carry_optional"]

    def test_no_shoe_covers_carried_for_waterproof_boots(self) -> None:
        s = scenario(3, back=12, boots_in_rain=False).set(17, 17, **RAIN)
        result = s.result()
        assert {"shoes", "shoe_covers"} <= set(result["return"]["recommended"])
        out = result["outbound"]
        assert "boots" in out["recommended"]
        assert "shoe_covers" not in out["carry"] + out["carry_optional"]
        assert "rain_trousers" in out["carry"]

    def test_shoe_covers_carried_for_boots_that_are_not_waterproof(self) -> None:
        s = scenario(3, back=12, boots_in_rain=False, waterproof=False).set(17, 17, **RAIN)
        assert "shoe_covers" in s.result()["outbound"]["carry"]

    def test_unknown_return_ride_changes_nothing(self) -> None:
        s = scenario(8)
        s.return_ = None
        out = s.result()["outbound"]
        assert "shoes" in out["recommended"]
        assert "boots" not in out["recommended"] + out["optional"]

    def test_german_texts(self) -> None:
        out = scenario(8, back=3, language="de").result()["outbound"]
        assert reason(out, "boots") == "Für die Rückfahrt getragen: 3 °C"
        out = scenario(3, language="de").set(8, 8, **RAIN).result()["outbound"]
        assert reason(out, "boots").endswith("Wasserdicht – nicht nötig: Schuhüberzieher")


def test_config_round_trip() -> None:
    for item in shoes():
        data = gear_item_to_dict(item)
        assert data["waterproof"] is item.waterproof
        assert data["carriable"] is False
        assert gear_item_from_dict(data) == item
    legacy = {
        k: v
        for k, v in gear_item_to_dict(shoes()[1]).items()
        if k not in ("waterproof", "carriable")
    }
    assert gear_item_from_dict(legacy) == replace(shoes()[1], waterproof=False, carriable=True)
