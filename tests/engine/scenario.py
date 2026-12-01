"""Synthetic scenarios for the engine tests (no Home Assistant, no personal data).

Mirrors the scenario builder of the reference test suite: a weather entity
with current values, 24 hourly forecast slots and a commute 08:00/17:00.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from custom_components.cycling_gear_advisor.engine.messages import UnitSystem
from custom_components.cycling_gear_advisor.engine.models import (
    AdvisorConfig,
    Evaluation,
    Rules,
    Schedule,
)
from custom_components.cycling_gear_advisor.engine.normalize import RawWeather, normalize
from custom_components.cycling_gear_advisor.engine.profiles import commuter_profile
from custom_components.cycling_gear_advisor.engine.recommend import evaluate
from custom_components.cycling_gear_advisor.engine.render import Renderer

TZ = ZoneInfo("Europe/Berlin")
GLOVES = {"gloves_thin", "gloves_thick", "gloves_lobster"}
HEAD = {"neck_gaiter", "balaclava"}


def hour(
    temp: float | None = 10,
    mm: float | None = 0.0,
    prob: float | None = 0,
    wind: float = 10,
    condition: str = "cloudy",
    humidity: float = 70,
    **extra: Any,
) -> dict[str, Any]:
    """One forecast slot as returned by ``weather.get_forecasts``."""
    return {
        "temperature": temp,
        "precipitation": mm,
        "precipitation_probability": prob,
        "wind_speed": wind,
        "condition": condition,
        "humidity": humidity,
        **extra,
    }


class Scenario:
    """Raw inputs for one evaluation."""

    def __init__(
        self,
        now: datetime = datetime(2026, 12, 1, 6, 30, tzinfo=TZ),
        temp: float | None = 10,
        wind: float = 10,
        condition: str = "cloudy",
        language: str = "de",
    ) -> None:
        self.now = now
        self.language = language
        self.units = UnitSystem.METRIC
        self.condition: str | None = condition
        self.reported_at: datetime | None = now
        self.attributes: dict[str, Any] = {
            "temperature": temp,
            "temperature_unit": "°C",
            "wind_speed": wind,
            "wind_speed_unit": "km/h",
            "humidity": 70,
            "precipitation_unit": "mm",
        }
        self.gust: tuple[Any, str | None] = ("unknown", "m/s")
        self.precipitation_type: str | None = "none"
        self.outbound: time | None = time(8, 0)
        self.return_: time | None = time(17, 0)
        self.last_precipitation: datetime | None = None
        self.rules = Rules()
        self.inventory = commuter_profile(language)
        start = now.replace(minute=0, second=0, microsecond=0).astimezone(UTC)
        self.hours: dict[datetime, dict[str, Any]] = {
            (start + timedelta(hours=i)).astimezone(TZ): hour(temp, wind=wind) for i in range(24)
        }
        self.forecast_override: list[Any] | None = None

    def set(self, first: int, last: int, **values: Any) -> Scenario:
        """Overwrite forecast slots starting in local hours ``first..last``."""
        for start, slot in self.hours.items():
            if first <= start.hour <= last:
                slot.update(
                    hour(**{"temp": slot["temperature"], "wind": slot["wind_speed"], **values})
                )
        return self

    @property
    def config(self) -> AdvisorConfig:
        return AdvisorConfig(self.rules, self.inventory)

    def raw(self) -> RawWeather:
        forecast = self.forecast_override
        if forecast is None:
            forecast = [
                {**slot, "datetime": start.astimezone(UTC).isoformat()}
                for start, slot in sorted(self.hours.items())
            ]
        return RawWeather(
            now=self.now,
            condition=self.condition,
            reported_at=self.reported_at,
            attributes=self.attributes,
            forecast=forecast,
            gust_value=self.gust[0],
            gust_unit=self.gust[1],
            precipitation_type=self.precipitation_type,
            last_precipitation=self.last_precipitation,
        )

    def evaluation(self) -> Evaluation:
        schedule = Schedule(
            self.outbound, self.return_, timedelta(minutes=30), frozenset(range(1, 6))
        )
        return evaluate(self.config, schedule, normalize(self.raw(), self.rules))

    def result(self) -> dict[str, dict[str, Any]]:
        """Rendered state and attributes per ride, like the entities expose them."""
        evaluation = self.evaluation()
        renderer = Renderer(self.config, self.language, TZ, self.units)
        result: dict[str, dict[str, Any]] = {}
        for name, ride in (
            ("now", evaluation.now),
            ("outbound", evaluation.outbound),
            ("return", evaluation.return_),
        ):
            result[name] = {"state": renderer.summary(ride), **renderer.attributes(ride)}
        result["last_precipitation"] = {"value": evaluation.last_precipitation}
        return result


def rate(
    temp: float, wind: float = 10, mm: float = 0.0, prob: float = 0, condition: str = "cloudy"
) -> dict[str, Any]:
    """Outbound ride at 08:00 with constant weather."""
    scenario = Scenario(temp=temp, wind=wind).set(
        0, 23, temp=temp, wind=wind, mm=mm, prob=prob, condition=condition
    )
    return scenario.result()["outbound"]


def ids(entries: list[dict[str, Any]], category: str | None = None) -> list[str]:
    """Ids of hints or problems, optionally filtered by hint category."""
    return [e["id"] for e in entries if category in (None, e.get("category"))]


def reason(result: dict[str, Any], item_id: str) -> str:
    """Reason text of an item."""
    return str(result["reasons"][item_id]["text"])
