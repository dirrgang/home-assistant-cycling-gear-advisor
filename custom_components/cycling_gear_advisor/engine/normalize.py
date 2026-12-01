"""Normalize raw weather values into the engine's fixed units.

Unknown units and invalid values become ``None`` and are reported as
problems. They are never silently read as zero, calm or dry.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from .models import CurrentWeather, ForecastHour, Problem, ProblemId, Rules, WeatherData

UNAVAILABLE_STATES = frozenset({"", "unknown", "unavailable", "none"})

# Factors to km/h. Beaufort is converted separately.
WIND_FACTORS: dict[str, float] = {
    "km/h": 1.0,
    "m/s": 3.6,
    "mph": 1.609344,
    "kn": 1.852,
    "ft/s": 1.09728,
}
BEAUFORT = "Beaufort"
# Factors to mm (per forecast hour, i.e. mm/h for hourly forecasts).
PRECIPITATION_FACTORS: dict[str, float] = {"mm": 1.0, "cm": 10.0, "in": 25.4}
TEMPERATURE_UNITS = frozenset({"°C", "°F", "K"})
WIND_UNITS = frozenset({*WIND_FACTORS, BEAUFORT})
PRECIPITATION_UNITS = frozenset(PRECIPITATION_FACTORS)

WET_CONDITIONS = frozenset({"rainy", "pouring", "lightning-rainy", "snowy", "snowy-rainy", "hail"})
SNOW_CONDITIONS = frozenset({"snowy", "snowy-rainy", "hail"})
THUNDER_CONDITIONS = frozenset({"lightning", "lightning-rainy"})

DRY_PRECIPITATION_TYPES = frozenset({"none", "dry", "no_precipitation"})
SNOW_PRECIPITATION_TYPES = frozenset(
    {"snow", "sleet", "freezing_rain", "freezing_drizzle", "ice_pellets", "hail", "graupel"}
)
WET_PRECIPITATION_TYPES = SNOW_PRECIPITATION_TYPES | {"rain", "drizzle", "mixed"}


@dataclass(frozen=True, slots=True)
class RawWeather:
    """Raw values as Home Assistant provides them (display units of the user)."""

    now: datetime
    condition: str | None
    reported_at: datetime | None
    attributes: Mapping[str, Any] = field(default_factory=dict)
    forecast: Sequence[Any] | None = None
    forecast_units: Mapping[str, Any] | None = None
    """Units of the forecast values (``temperature_unit``, ``wind_speed_unit``,
    ``precipitation_unit``). Home Assistant converts the forecast when it is requested,
    while the state keeps its units until the weather entity writes it again, e.g.
    after a change of the unit system. Defaults to the units in ``attributes``."""
    gust_value: Any = None
    """State of an optional separate gust entity."""
    gust_unit: str | None = None
    precipitation_type: str | None = None
    """State of an optional precipitation-type entity."""
    last_precipitation: datetime | None = None
    """Last observed precipitation, restored from storage."""


def number(value: Any) -> float | None:
    """Finite float or ``None``; booleans and non-numeric strings are invalid."""
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except TypeError, ValueError:
        return None
    return result if math.isfinite(result) else None


def to_celsius(value: Any, unit: str | None) -> float | None:
    """Temperature in °C, ``None`` for invalid values or unknown units."""
    result = number(value)
    if result is None:
        return None
    if unit == "°C":
        return result
    if unit == "°F":
        return (result - 32) * 5 / 9
    if unit == "K":
        return result - 273.15
    return None


def to_kmh(value: Any, unit: str | None) -> float | None:
    """Wind speed in km/h; Beaufort uses the same formula as Home Assistant."""
    result = number(value)
    if result is None or unit is None:
        return None
    if unit == BEAUFORT:
        return 0.836 * result**1.5 * 3.6 if result >= 0 else None
    factor = WIND_FACTORS.get(unit)
    return result * factor if factor is not None else None


def to_mm(value: Any, unit: str | None) -> float | None:
    """Precipitation amount in mm."""
    result = number(value)
    factor = PRECIPITATION_FACTORS.get(unit) if unit is not None else None
    return result * factor if result is not None and factor is not None else None


def parse_datetime(value: Any) -> datetime | None:
    """Aware datetime from a datetime or ISO string; naive values are UTC."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _state(value: str | None) -> str | None:
    if value is None or value.strip().lower() in UNAVAILABLE_STATES:
        return None
    return value


def normalize(raw: RawWeather, rules: Rules) -> WeatherData:
    """Convert raw Home Assistant values into ``WeatherData``."""
    attrs = raw.attributes
    temperature_unit = attrs.get("temperature_unit")
    wind_unit = attrs.get("wind_speed_unit")
    precipitation_unit = attrs.get("precipitation_unit")
    forecast_units = raw.forecast_units or {}
    forecast_temperature_unit = forecast_units.get("temperature_unit", temperature_unit)
    forecast_wind_unit = forecast_units.get("wind_speed_unit", wind_unit)
    forecast_precipitation_unit = forecast_units.get("precipitation_unit", precipitation_unit)
    condition = _state(raw.condition)
    stale = raw.reported_at is None or raw.now - raw.reported_at > timedelta(
        minutes=rules.max_data_age_min
    )

    problems: list[Problem] = []
    if condition is None:
        problems.append(Problem(ProblemId.WEATHER_UNAVAILABLE))
    elif stale:
        problems.append(Problem(ProblemId.WEATHER_STALE, {"reported_at": raw.reported_at}))
    if condition is not None:
        units = (
            (temperature_unit, forecast_temperature_unit, TEMPERATURE_UNITS),
            (wind_unit, forecast_wind_unit, WIND_UNITS),
            (precipitation_unit, forecast_precipitation_unit, PRECIPITATION_UNITS),
        )
        problems.extend(
            Problem(ProblemId.UNKNOWN_UNIT, {"unit": str(unit)})
            for unit, _, known in units
            if unit not in known
        )
        problems.extend(
            Problem(ProblemId.UNKNOWN_UNIT, {"unit": str(forecast_unit)})
            for unit, forecast_unit, known in units
            if forecast_unit != unit and forecast_unit not in known
        )

    current: CurrentWeather | None = None
    if condition is not None and not stale:
        precipitation_type = _state(raw.precipitation_type)
        if precipitation_type is not None:
            precipitation_type = precipitation_type.strip().lower()
            if precipitation_type not in DRY_PRECIPITATION_TYPES | WET_PRECIPITATION_TYPES:
                problems.append(
                    Problem(ProblemId.UNKNOWN_PRECIPITATION_TYPE, {"value": precipitation_type})
                )
                precipitation_type = None
        # A dedicated gust entity wins; the weather entity's own gusts are the fallback.
        gust = to_kmh(raw.gust_value, raw.gust_unit)
        if gust is None:
            gust = to_kmh(attrs.get("wind_gust_speed"), wind_unit)
        current = CurrentWeather(
            condition=condition,
            temperature=to_celsius(attrs.get("temperature"), temperature_unit),
            wind_speed=to_kmh(attrs.get("wind_speed"), wind_unit),
            wind_gust=gust,
            humidity=number(attrs.get("humidity")),
            precipitation_type=precipitation_type,
            precipitating=condition in WET_CONDITIONS
            or precipitation_type in WET_PRECIPITATION_TYPES,
        )

    hours: list[ForecastHour] = []
    forecast = raw.forecast
    if isinstance(forecast, Sequence) and not isinstance(forecast, str):
        for entry in forecast:
            if not isinstance(entry, Mapping):
                continue
            start = parse_datetime(entry.get("datetime"))
            if start is None:
                continue
            hours.append(
                ForecastHour(
                    start=start,
                    temperature=to_celsius(entry.get("temperature"), forecast_temperature_unit),
                    precipitation=to_mm(entry.get("precipitation"), forecast_precipitation_unit),
                    probability=number(entry.get("precipitation_probability")),
                    wind_speed=to_kmh(entry.get("wind_speed"), forecast_wind_unit),
                    wind_gust=to_kmh(entry.get("wind_gust_speed"), forecast_wind_unit),
                    humidity=number(entry.get("humidity")),
                    condition=c if isinstance(c := entry.get("condition"), str) else None,
                )
            )
    hours.sort(key=lambda hour: hour.start)
    if not hours and condition is not None:
        problems.append(Problem(ProblemId.FORECAST_MISSING))

    previous = raw.last_precipitation
    if previous is not None and previous > raw.now:
        previous = None  # a timestamp from the future is invalid
    last_precipitation = raw.now if current is not None and current.precipitating else previous

    return WeatherData(
        now=raw.now,
        reported_at=raw.reported_at,
        stale=stale,
        current=current,
        hours=tuple(hours),
        last_precipitation=last_precipitation,
        problems=tuple(problems),
    )
