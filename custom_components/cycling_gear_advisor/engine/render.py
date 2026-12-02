"""Render recommendations into entity state and attributes (schema version 1).

The attribute schema is documented in ``docs/entities.md``. Ids and keys are
English and stable; values are metric; texts are rendered in the Home Assistant
language and unit system.
"""

from __future__ import annotations

from datetime import datetime, tzinfo
from typing import Any

from .messages import Messages, UnitSystem
from .models import (
    AdvisorConfig,
    CarryDecision,
    GearItem,
    Hint,
    HintId,
    ItemDecision,
    Level,
    PrecipitationClass,
    Problem,
    ProblemId,
    Reason,
    ReasonKind,
    RideKind,
    RideRecommendation,
    Status,
)

SCHEMA_VERSION = 1
MAX_STATE_LENGTH = 255
REASON_SEPARATOR = "; "


def _iso(value: datetime | None, tz: tzinfo) -> str | None:
    return value.astimezone(tz).isoformat() if value is not None else None


def _clock(value: datetime | None, tz: tzinfo) -> str:
    return value.astimezone(tz).strftime("%H:%M") if value is not None else "–"


class Renderer:
    """Turns engine results into texts and attributes (language, units, time zone)."""

    def __init__(
        self,
        config: AdvisorConfig,
        language: str | None,
        tz: tzinfo,
        units: UnitSystem = UnitSystem.METRIC,
    ) -> None:
        self.config = config
        self.messages = Messages(language, units)
        self.tz = tz
        self.items: dict[str, GearItem] = {item.id: item for item in config.inventory}

    # ---------------------------------------------------------------- texts

    def _precipitation_extra(self, reason: Reason) -> str:
        summary = reason.precipitation
        assert summary is not None
        m = self.messages
        parts = []
        if summary.intensity is not None and summary.intensity > 0:
            parts.append(m.intensity(summary.intensity))
        if summary.probability is not None:
            parts.append(m.percent(summary.probability))
        return f" ({', '.join(parts)})" if parts else ""

    def reason_text(self, reason: Reason) -> str:
        """Text of a single reason."""
        m = self.messages
        if reason.kind is ReasonKind.TEMPERATURE:
            if reason.effective_temperature is not None:
                return m.text(
                    "reason.temperature_wind",
                    temperature=m.temperature(reason.temperature),
                    wind=m.speed(reason.wind_speed),
                    effective=m.temperature(reason.effective_temperature),
                )
            return m.text("reason.temperature", temperature=m.temperature(reason.temperature))
        if reason.kind is ReasonKind.PRECIPITATION_UNKNOWN:
            return m.text("reason.precipitation_unknown")
        if reason.kind is ReasonKind.WET_ROAD:
            return m.text("reason.wet_road", time=_clock(reason.wet_until, self.tz))
        if reason.kind is ReasonKind.RETURN_RIDE:
            texts = dict.fromkeys(self.reason_text(r) for r in reason.return_reasons)
            return m.text("reason.return_ride", reason=REASON_SEPARATOR.join(texts))
        if reason.kind is ReasonKind.WATERPROOF:
            labels = (self.items[i].label for i in reason.items if i in self.items)
            return m.text("reason.waterproof", items=", ".join(labels))
        summary = reason.precipitation
        assert summary is not None
        klass = m.text(f"class.{summary.precipitation_class.key}")
        extra = self._precipitation_extra(reason)
        if reason.kind is ReasonKind.PRECIPITATION_POSSIBLE:
            return m.text("reason.precipitation_possible", klass=klass, extra=extra)
        if summary.raining_now and summary.precipitation_class <= PrecipitationClass.DRIZZLE:
            return m.text("reason.precipitation_raining", extra=extra)
        if summary.raining_now:
            return m.text("reason.precipitation_raining_class", klass=klass, extra=extra)
        return m.text("reason.precipitation_expected", klass=klass, extra=extra)

    def decision_text(self, decision: ItemDecision) -> str:
        """All reasons of a decision, strongest first, without duplicates."""
        texts = list(dict.fromkeys(self.reason_text(r) for r in decision.reasons))
        text = REASON_SEPARATOR.join(texts)
        if decision.alternative is not None:
            winner = self.items[decision.alternative.winner]
            key = (
                "reason.alternative_warmer"
                if decision.alternative.warmer
                else "reason.alternative_lighter"
            )
            text = self.messages.text(key, item=winner.label, reason=text)
        return text

    def carry_text(self, carry: CarryDecision) -> str:
        """Reason to take an item along for the return ride."""
        key = "reason.carry_warmer" if carry.warmer_on_return else "reason.carry"
        return self.messages.text(key, reason=self.decision_text(carry.decision))

    def hint_text(self, hint: Hint) -> str:
        """Text of a hint."""
        m = self.messages
        p = hint.params
        if hint.id in (HintId.ICE_LIKELY, HintId.ICE_POSSIBLE):
            temperature = m.temperature(_float(p.get("temperature")))
            return m.text(f"hint.{hint.id}", temperature=temperature)
        if hint.id is HintId.STRONG_WIND:
            gust = _float(p.get("gust"))
            if gust is not None:
                return m.text("hint.strong_wind_gust", gust=m.speed(gust))
            return m.text("hint.strong_wind", wind=m.speed(_float(p.get("wind"))))
        if hint.id is HintId.VENTILATION:
            names = [self.items[i].label for i in str(p.get("items", "")).split(",") if i]
            return m.text("hint.ventilation", items=", ".join(names))
        if hint.id is HintId.ITEM_NOTE:
            return m.text("hint.item_note", item=self.items[str(p["item"])].label, note=p["note"])
        if hint.id is HintId.COLD_HANDS:
            return m.text("hint.cold_hands", item=self.items[str(p["item"])].name)
        return m.text(f"hint.{hint.id}")

    def problem_text(self, problem: Problem) -> str:
        """Text of a data-quality problem."""
        m = self.messages
        p = problem.params
        if problem.id is ProblemId.WEATHER_STALE:
            return m.text("problem.weather_stale", time=_clock(_dt(p.get("reported_at")), self.tz))
        if problem.id is ProblemId.OUTSIDE_FORECAST:
            return m.text("problem.outside_forecast", time=_clock(_dt(p.get("until")), self.tz))
        if problem.id is ProblemId.UNKNOWN_UNIT:
            return m.text("problem.unknown_unit", unit=p.get("unit"))
        if problem.id is ProblemId.UNKNOWN_PRECIPITATION_TYPE:
            return m.text("problem.unknown_precipitation_type", value=p.get("value"))
        return m.text(f"problem.{problem.id}")

    def summary(self, ride: RideRecommendation) -> str:
        """Entity state: names of the recommended items (≤ 255 characters)."""
        m = self.messages
        if ride.status is Status.NO_FORECAST:
            return m.text("summary.no_forecast")
        if ride.status is Status.NO_DATA:
            return m.text("summary.no_data")
        if ride.status is Status.NO_TIME:
            return m.text("summary.no_time")
        names = [self.items[i].name for i in ride.recommended]
        text = ", ".join(names) if names else m.text("summary.none")
        if len(text) > MAX_STATE_LENGTH:
            text = text[: MAX_STATE_LENGTH - 1].rstrip(", ") + "…"
        return text

    # ----------------------------------------------------------- attributes

    def _gear(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        return {
            item_id: {
                "name": item.name,
                "short_name": item.label,
                "icon": item.icon,
                "region": item.region.value,
            }
            for item_id in dict.fromkeys(ids)
            if (item := self.items.get(item_id)) is not None
        }

    @staticmethod
    def _codes(decision: ItemDecision) -> list[str]:
        codes = list(dict.fromkeys(r.kind.value for r in decision.reasons))
        if decision.alternative is not None:
            codes.append(
                "alternative_warmer" if decision.alternative.warmer else "alternative_lighter"
            )
        return codes

    def _weather(self, ride: RideRecommendation) -> dict[str, Any]:
        if ride.status is Status.NO_TIME:
            return {}
        w = ride.weather
        return {
            "temperature": w.temperature,
            "temperature_max": w.temperature_max,
            "temperature_wind_adjusted": w.temperature_wind_adjusted,
            "wind_speed": w.wind_speed,
            "wind_gust": w.wind_gust,
            "strong_wind": w.strong_wind,
            "precipitation": w.precipitation.value,
            "precipitation_class": w.precipitation_class.key if w.precipitation_class else None,
            "precipitation_intensity": w.precipitation_intensity,
            "precipitation_probability": w.precipitation_probability,
            "wet_road": w.wet_road,
            "wet_road_estimated": w.wet_road_estimated,
            "last_precipitation": _iso(w.last_precipitation, self.tz),
            "humidity": w.humidity,
        }

    def _trace(self, ride: RideRecommendation) -> list[dict[str, Any]]:
        return [
            {
                "time": _iso(row.time, self.tz),
                "temperature": row.temperature,
                "precipitation": row.precipitation,
                "probability": row.probability,
                "wind_speed": row.wind_speed,
                "condition": row.condition,
                "measured": row.measured,
            }
            for row in ride.weather.trace
        ]

    def attributes(self, ride: RideRecommendation) -> dict[str, Any]:
        """State attributes of a recommendation entity."""
        decisions = {d.item_id: d for d in ride.decisions}
        attributes: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "ride": ride.window.kind.value,
            "status": ride.status.value,
            "window": {
                "start": _iso(ride.window.start, self.tz),
                "end": _iso(ride.window.end, self.tz),
            },
            "recommended": ride.recommended,
            "optional": ride.optional,
        }
        referenced = list(decisions)
        if ride.window.kind is RideKind.OUTBOUND:
            carry = {c.item_id: c for c in ride.carry}
            attributes["carry"] = ride.carry_ids(Level.RECOMMENDED)
            attributes["carry_optional"] = ride.carry_ids(Level.OPTIONAL)
            back = ride.return_ride
            attributes["return_ride"] = {
                "start": _iso(back.window.start, self.tz) if back else None,
                "end": _iso(back.window.end, self.tz) if back else None,
                "status": back.status.value if back else Status.NO_TIME.value,
                "temperature": back.temperature if back else None,
                "precipitation": back.precipitation.value if back and back.precipitation else None,
            }
            attributes["carry_reasons"] = {
                item_id: {
                    "text": self.carry_text(c),
                    "codes": [
                        *self._codes(c.decision),
                        *(["warmer_on_return"] if c.warmer_on_return else []),
                    ],
                }
                for item_id, c in carry.items()
            }
            referenced += list(carry)
        attributes["gear"] = self._gear(referenced)
        attributes["reasons"] = {
            item_id: {"text": self.decision_text(d), "codes": self._codes(d)}
            for item_id, d in decisions.items()
        }
        attributes["hints"] = [
            {
                "id": hint.id.value,
                "category": hint.category.value,
                "estimated": hint.estimated,
                "item": hint.params.get("item"),
                "text": self.hint_text(hint),
            }
            for hint in ride.hints
        ]
        attributes["weather"] = self._weather(ride)
        attributes["problems"] = [
            {"id": problem.id.value, "text": self.problem_text(problem)}
            for problem in ride.problems
        ]
        attributes["forecast"] = self._trace(ride)
        attributes["data"] = {
            "weather_updated": _iso(ride.reported_at, self.tz),
            "forecast_hours": ride.forecast_hours,
        }
        return attributes


def _float(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def _dt(value: object) -> datetime | None:
    return value if isinstance(value, datetime) else None
