"""Message catalogs for dynamically generated texts (English and German).

Home Assistant's translation files only cover fixed strings (config flow,
entity names, enumerated states). Reasons and hints are composed at runtime
from parameters, so they are rendered here in the configured Home Assistant
language and unit system. Machine-readable ids are always provided next to
the text; attribute values stay metric.
To add a language, add a catalog with the same keys; ``tests`` check that all
catalogs are complete.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

EN: Final[dict[str, str]] = {
    "summary.none": "No additional gear",
    "summary.no_forecast": "No hourly forecast yet",
    "summary.no_data": "No weather data",
    "summary.no_time": "No valid departure time",
    "class.drizzle": "Drizzle",
    "class.light": "Light rain",
    "class.moderate": "Moderate rain",
    "class.heavy": "Heavy rain",
    "reason.temperature": "{temperature}",
    "reason.temperature_wind": "{temperature}, wind {wind} (like {effective})",
    "reason.precipitation_expected": "{klass} expected{extra}",
    "reason.precipitation_raining": "It is raining{extra}",
    "reason.precipitation_raining_class": "{klass} – already raining{extra}",
    "reason.precipitation_possible": "{klass} possible{extra}",
    "reason.precipitation_unknown": "Precipitation data missing",
    "reason.wet_road": "Wet road likely (estimate, precipitation until {time})",
    "reason.alternative_warmer": "Warmer alternative to {item} ({reason})",
    "reason.alternative_lighter": "Lighter alternative to {item} ({reason})",
    "reason.carry": "Return ride: {reason}",
    "reason.carry_warmer": "Warmer return ride: {reason}",
    "reason.return_ride": "Worn for the return ride: {reason}",
    "reason.waterproof": "Waterproof – not needed: {items}",
    "hint.snow_ice": (
        "Snow, hail or freezing rain: slippery roads and longer braking distances"
        " – consider postponing the ride"
    ),
    "hint.ice_likely": (
        "Increased risk of ice (estimate): {temperature} and moisture"
        " – avoid bridges, shady spots and wet leaves"
    ),
    "hint.ice_possible": (
        "Ice possible (estimate, {temperature}) – watch out on bridges and in shady spots"
    ),
    "hint.thunderstorm": "Thunderstorms possible – consider postponing the ride",
    "hint.heavy_rain": (
        "Heavy rain: poor visibility and longer braking distances – consider postponing the ride"
    ),
    "hint.strong_wind_gust": (
        "Strong wind with gusts up to {gust} – take care with crosswinds and on bridges"
    ),
    "hint.strong_wind": "Strong wind ({wind}) – take care with crosswinds and on bridges",
    "hint.ventilation": "Dry: open the vents ({items})",
    "hint.spray": "Wet road (estimate): spray although no rain is expected",
    "hint.item_note": "{item}: {note}",
    "hint.cold_hands": "If your fingers get cold, take the {item} right away",
    "hint.wet_gloves": "Gloves are not proven to be waterproof – wet fingers cool down faster",
    "hint.return_pending": "Return ride cannot be assessed yet – check what to carry later",
    "problem.weather_unavailable": "Weather service unavailable",
    "problem.weather_stale": "Weather data outdated (last update {time})",
    "problem.unknown_unit": "Unknown unit “{unit}”",
    "problem.forecast_missing": "No hourly forecast",
    "problem.outside_forecast": "Hourly forecast only reaches until {time}",
    "problem.forecast_incomplete": "Forecast covers the ride only partially",
    "problem.precipitation_unknown": "Precipitation data partly missing",
    "problem.wind_missing": "No wind data",
    "problem.current_values_missing": "No current measurements, forecast only",
    "problem.unknown_precipitation_type": "Unknown precipitation type “{value}”",
    "problem.invalid_time": "Departure time not set",
    "unit.percent": "{value}%",
}

DE: Final[dict[str, str]] = {
    "summary.none": "Keine zusätzliche Ausrüstung",
    "summary.no_forecast": "Noch keine stündliche Prognose",
    "summary.no_data": "Keine Wetterdaten",
    "summary.no_time": "Keine gültige Abfahrtszeit",
    "class.drizzle": "Nieselregen",
    "class.light": "Leichter Regen",
    "class.moderate": "Mäßiger Regen",
    "class.heavy": "Starkregen",
    "reason.temperature": "{temperature}",
    "reason.temperature_wind": "{temperature}, Wind {wind} (wie {effective})",
    "reason.precipitation_expected": "{klass} erwartet{extra}",
    "reason.precipitation_raining": "Es regnet{extra}",
    "reason.precipitation_raining_class": "{klass} – es regnet bereits{extra}",
    "reason.precipitation_possible": "{klass} möglich{extra}",
    "reason.precipitation_unknown": "Niederschlagsdaten fehlen",
    "reason.wet_road": "Nasse Fahrbahn wahrscheinlich (Schätzung, Niederschlag bis {time})",
    "reason.alternative_warmer": "Wärmere Alternative zu {item} ({reason})",
    "reason.alternative_lighter": "Leichtere Alternative zu {item} ({reason})",
    "reason.carry": "Rückfahrt: {reason}",
    "reason.carry_warmer": "Rückfahrt wärmer: {reason}",
    "reason.return_ride": "Für die Rückfahrt getragen: {reason}",
    "reason.waterproof": "Wasserdicht – nicht nötig: {items}",
    "hint.snow_ice": (
        "Schnee, Hagel oder Eisregen: Glätte und längerer Bremsweg"
        " – Fahrt gegebenenfalls verschieben"
    ),
    "hint.ice_likely": (
        "Erhöhte Glättegefahr (Schätzung): {temperature} und Feuchtigkeit"
        " – Brücken, schattige Stellen und Laub meiden"
    ),
    "hint.ice_possible": (
        "Glätte möglich (Schätzung, {temperature}) – auf Brücken und schattigen Stellen achten"
    ),
    "hint.thunderstorm": "Gewitter möglich – Fahrt gegebenenfalls verschieben",
    "hint.heavy_rain": (
        "Starkregen: schlechte Sicht und längerer Bremsweg – Fahrt gegebenenfalls verschieben"
    ),
    "hint.strong_wind_gust": (
        "Starker Wind mit Böen bis {gust} – Vorsicht bei Seitenwind und auf Brücken"
    ),
    "hint.strong_wind": "Starker Wind ({wind}) – Vorsicht bei Seitenwind und auf Brücken",
    "hint.ventilation": "Trocken: Lüftungsschlitze öffnen ({items})",
    "hint.spray": "Nasse Fahrbahn (Schätzung): Spritzwasser trotz ausbleibenden Regens",
    "hint.item_note": "{item}: {note}",
    "hint.cold_hands": "Bei kalten Fingern gleich {item} nehmen",
    "hint.wet_gloves": (
        "Handschuhe sind nicht nachweislich wasserdicht – nasse Finger kühlen schneller aus"
    ),
    "hint.return_pending": "Rückfahrt noch nicht bewertbar – Mitnahme später prüfen",
    "problem.weather_unavailable": "Wetterdienst nicht verfügbar",
    "problem.weather_stale": "Wetterdaten veraltet (Stand {time})",
    "problem.unknown_unit": "Unbekannte Einheit „{unit}“",
    "problem.forecast_missing": "Keine stündliche Vorhersage",
    "problem.outside_forecast": "Stündliche Vorhersage reicht nur bis {time}",
    "problem.forecast_incomplete": "Vorhersage deckt die Fahrt nur teilweise ab",
    "problem.precipitation_unknown": "Niederschlagsdaten fehlen teilweise",
    "problem.wind_missing": "Keine Windwerte",
    "problem.current_values_missing": "Keine aktuellen Messwerte, nur Vorhersage",
    "problem.unknown_precipitation_type": "Unbekannte Niederschlagsart „{value}“",
    "problem.invalid_time": "Abfahrtszeit nicht gesetzt",
    "unit.percent": "{value} %",
}

CATALOGS: Final[dict[str, dict[str, str]]] = {"en": EN, "de": DE}
DECIMAL_COMMA: Final[frozenset[str]] = frozenset({"de"})
KMH_PER_MPH: Final = 1.609344
MM_PER_INCH: Final = 25.4


class UnitSystem(StrEnum):
    """Units of values in texts; the engine and the attributes stay metric."""

    METRIC = "metric"
    """°C, km/h, mm/h"""
    US_CUSTOMARY = "us_customary"
    """°F, mph, in/h"""


def base_language(language: str | None) -> str:
    """Supported base language for a Home Assistant language tag (``de-CH`` → ``de``)."""
    base = (language or "en").replace("_", "-").split("-")[0].lower()
    return base if base in CATALOGS else "en"


class Messages:
    """Formatting helper bound to one language and unit system."""

    def __init__(self, language: str | None, units: UnitSystem = UnitSystem.METRIC) -> None:
        self.language = base_language(language)
        self.units = units
        self._catalog = CATALOGS[self.language]

    def text(self, key: str, **params: object) -> str:
        """Message with placeholders filled in (English fallback for missing keys)."""
        template = self._catalog.get(key) or EN[key]
        return template.format(**params)

    def number(self, value: float | None, digits: int = 1) -> str:
        """Rounded number like the reference: no trailing ``.0``, true minus sign."""
        if value is None:
            return "–"
        rounded = round(value, digits) + 0.0
        text = str(int(rounded)) if rounded == int(rounded) else str(rounded)
        if self.language in DECIMAL_COMMA:
            text = text.replace(".", ",")
        return text.replace("-", "−")

    @property
    def _us(self) -> bool:
        return self.units is UnitSystem.US_CUSTOMARY

    def temperature(self, celsius: float | None) -> str:
        """Temperature (given in °C) with unit."""
        if self._us:
            fahrenheit = None if celsius is None else celsius * 9 / 5 + 32
            return f"{self.number(fahrenheit, 0)} °F"
        return f"{self.number(celsius)} °C"

    def speed(self, kmh: float | None) -> str:
        """Wind speed (given in km/h) with unit."""
        if self._us:
            return f"{self.number(None if kmh is None else kmh / KMH_PER_MPH, 0)} mph"
        return f"{self.number(kmh, 0)} km/h"

    def intensity(self, mm_per_hour: float | None) -> str:
        """Precipitation intensity (given in mm/h) with unit."""
        if not self._us:
            return f"{self.number(mm_per_hour)} mm/h"
        inches = None if mm_per_hour is None else mm_per_hour / MM_PER_INCH
        if inches is not None and 0 < inches < 0.005:
            return f"<{self.number(0.01, 2)} in/h"  # drizzle would round to "0"
        return f"{self.number(inches, 2)} in/h"

    def percent(self, value: float | None) -> str:
        """Percentage with unit."""
        return self.text("unit.percent", value=self.number(value, 0))
