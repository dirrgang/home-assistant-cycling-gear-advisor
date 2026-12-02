"""Domain model of the recommendation engine.

Everything in ``engine`` is plain Python: no Home Assistant imports, no global
state and no access to the system clock. Time, weather, inventory and rules are
passed in explicitly, which keeps the logic deterministic and testable.

Units inside the engine are fixed: °C, km/h, mm/h and percent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from enum import IntEnum, StrEnum


class Level(IntEnum):
    """Recommendation level of one gear item."""

    NONE = 0
    OPTIONAL = 1
    RECOMMENDED = 2

    @property
    def key(self) -> str:
        """Stable, language-independent identifier."""
        return _LEVEL_KEYS[self]

    @classmethod
    def from_key(cls, key: str) -> Level:
        """Parse a stable identifier."""
        for level, level_key in _LEVEL_KEYS.items():
            if level_key == key:
                return level
        raise ValueError(f"unknown level {key!r}")


_LEVEL_KEYS = {Level.NONE: "none", Level.OPTIONAL: "optional", Level.RECOMMENDED: "recommended"}


class BodyRegion(StrEnum):
    """Body region of a gear item; the order is the display order."""

    HANDS = "hands"
    HEAD_NECK = "head_neck"
    TORSO = "torso"
    LEGS = "legs"
    FEET = "feet"
    OTHER = "other"


BODY_REGION_ORDER: tuple[BodyRegion, ...] = tuple(BodyRegion)


class PrecipitationClass(IntEnum):
    """Hourly precipitation intensity class (lower bounds in ``Rules``)."""

    DRY = 0
    DRIZZLE = 1
    LIGHT = 2
    MODERATE = 3
    HEAVY = 4

    @property
    def key(self) -> str:
        """Stable, language-independent identifier."""
        return self.name.lower()


WET_CLASSES: tuple[PrecipitationClass, ...] = (
    PrecipitationClass.DRIZZLE,
    PrecipitationClass.LIGHT,
    PrecipitationClass.MODERATE,
    PrecipitationClass.HEAVY,
)


class PrecipitationStatus(StrEnum):
    """Summary of precipitation in a ride window."""

    DRY = "dry"
    POSSIBLE = "possible"
    EXPECTED = "expected"
    UNKNOWN = "unknown"


class RideKind(StrEnum):
    """The evaluated rides."""

    NOW = "now"
    OUTBOUND = "outbound"
    RETURN = "return"


class Status(StrEnum):
    """Overall quality of one recommendation."""

    OK = "ok"
    UNCERTAIN = "uncertain"
    NO_DATA = "no_data"
    NO_FORECAST = "no_forecast"
    NO_TIME = "no_time"

    @property
    def has_recommendation(self) -> bool:
        """Whether gear lists are meaningful for this status."""
        return self in (Status.OK, Status.UNCERTAIN)


class HintCategory(StrEnum):
    """Hint category; safety hints come before comfort hints."""

    SAFETY = "safety"
    COMFORT = "comfort"


class HintId(StrEnum):
    """Stable hint identifiers."""

    SNOW_ICE = "snow_ice"
    ICE_LIKELY = "ice_likely"
    ICE_POSSIBLE = "ice_possible"
    THUNDERSTORM = "thunderstorm"
    HEAVY_RAIN = "heavy_rain"
    STRONG_WIND = "strong_wind"
    VENTILATION = "ventilation"
    SPRAY = "spray"
    ITEM_NOTE = "item_note"
    COLD_HANDS = "cold_hands"
    WET_GLOVES = "wet_gloves"
    RETURN_PENDING = "return_pending"


class ProblemId(StrEnum):
    """Stable data-quality problem identifiers."""

    WEATHER_UNAVAILABLE = "weather_unavailable"
    WEATHER_STALE = "weather_stale"
    UNKNOWN_UNIT = "unknown_unit"
    FORECAST_MISSING = "forecast_missing"
    OUTSIDE_FORECAST = "outside_forecast"
    FORECAST_INCOMPLETE = "forecast_incomplete"
    PRECIPITATION_UNKNOWN = "precipitation_unknown"
    WIND_MISSING = "wind_missing"
    CURRENT_VALUES_MISSING = "current_values_missing"
    UNKNOWN_PRECIPITATION_TYPE = "unknown_precipitation_type"
    INVALID_TIME = "invalid_time"


class ReasonKind(StrEnum):
    """Stable reason identifiers for a gear decision."""

    TEMPERATURE = "temperature"
    PRECIPITATION_EXPECTED = "precipitation_expected"
    PRECIPITATION_POSSIBLE = "precipitation_possible"
    PRECIPITATION_UNKNOWN = "precipitation_unknown"
    WET_ROAD = "wet_road"
    RETURN_RIDE = "return_ride"
    """Not carriable: worn on the outbound ride because the return ride needs it."""
    WATERPROOF = "waterproof"
    """Waterproof: other items of its body region are not needed for wet weather."""


WET_REASONS: frozenset[ReasonKind] = frozenset(
    {
        ReasonKind.PRECIPITATION_EXPECTED,
        ReasonKind.PRECIPITATION_POSSIBLE,
        ReasonKind.PRECIPITATION_UNKNOWN,
        ReasonKind.WET_ROAD,
    }
)
"""Reasons that only protect against precipitation or a wet road."""


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TemperatureZone:
    """``level`` applies when ``above < T <= up_to`` (``None`` = open bound).

    At a shared boundary the colder zone wins, because the upper bound is
    inclusive.
    """

    level: Level
    above: float | None = None
    up_to: float | None = None

    def contains(self, temperature: float) -> bool:
        """Whether the (possibly wind-adjusted) temperature falls into the zone."""
        return (self.above is None or temperature > self.above) and (
            self.up_to is None or temperature <= self.up_to
        )


@dataclass(frozen=True, slots=True)
class GearItem:
    """One piece of the rider's own equipment."""

    id: str
    name: str
    region: BodyRegion
    short_name: str | None = None
    icon: str | None = None
    group: str | None = None
    """Items in the same group replace each other (e.g. different gloves)."""
    warmth: int = 0
    """Relative warmth within the group; the warmest recommended item wins."""
    temperature_zones: tuple[TemperatureZone, ...] = ()
    precipitation: dict[PrecipitationClass, Level] = field(default_factory=dict)
    """Level per wet precipitation class; missing classes mean ``Level.NONE``."""
    wet_road: Level = Level.NONE
    """Level when the road is estimated to be wet although no rain is expected."""
    note: str | None = None
    """Comfort note shown while the item is recommended."""
    enabled: bool = True
    waterproof: bool = False
    """While recommended, other items of its region are not needed for wet weather."""
    carriable: bool = True
    """Can be taken along for the return ride; otherwise worn on both rides."""

    @property
    def label(self) -> str:
        """Short display name."""
        return self.short_name or self.name

    @property
    def has_precipitation_rules(self) -> bool:
        """Whether the item reacts to precipitation at all."""
        return any(level > Level.NONE for level in self.precipitation.values())

    def precipitation_level(self, precipitation_class: PrecipitationClass) -> Level:
        """Configured level for a precipitation class."""
        return self.precipitation.get(precipitation_class, Level.NONE)


@dataclass(frozen=True, slots=True)
class Rules:
    """Calibratable thresholds. Defaults reproduce the reference implementation."""

    drizzle_mm_h: float = 0.1
    light_mm_h: float = 0.5
    moderate_mm_h: float = 2.5
    heavy_mm_h: float = 7.6
    likely_probability: float = 40
    """From this probability a forecast hour counts as precipitation expected."""
    possible_probability: float = 20
    """From this probability a forecast hour counts as precipitation possible."""
    wet_road_hours: float = 3
    wind_threshold_kmh: float = 25
    wind_correction_k: float = 3
    wind_regions: frozenset[BodyRegion] = frozenset({BodyRegion.HANDS, BodyRegion.HEAD_NECK})
    gust_warning_kmh: float = 50
    wind_warning_kmh: float = 39
    ice_max_temperature_c: float = 2
    ice_humidity_min: float = 90
    wet_gloves_max_temperature_c: float = 10
    max_data_age_min: float = 60

    def classify(self, intensity: float) -> PrecipitationClass:
        """Precipitation class of an hourly intensity in mm/h."""
        if intensity >= self.heavy_mm_h:
            return PrecipitationClass.HEAVY
        if intensity >= self.moderate_mm_h:
            return PrecipitationClass.MODERATE
        if intensity >= self.light_mm_h:
            return PrecipitationClass.LIGHT
        if intensity >= self.drizzle_mm_h:
            return PrecipitationClass.DRIZZLE
        return PrecipitationClass.DRY


@dataclass(frozen=True, slots=True)
class Schedule:
    """Commute schedule. Departure times are local wall-clock times."""

    outbound: time | None
    return_: time | None
    duration: timedelta = timedelta(minutes=30)
    commute_days: frozenset[int] = frozenset({1, 2, 3, 4, 5})
    """ISO weekdays (1 = Monday)."""


@dataclass(frozen=True, slots=True)
class AdvisorConfig:
    """Everything the engine needs besides weather and time."""

    rules: Rules
    inventory: tuple[GearItem, ...]

    @property
    def active_inventory(self) -> tuple[GearItem, ...]:
        """Enabled items in display order (body region, then configured order)."""
        enabled = [item for item in self.inventory if item.enabled]
        return tuple(sorted(enabled, key=lambda item: BODY_REGION_ORDER.index(item.region)))


# --------------------------------------------------------------------------
# Normalized weather input
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Problem:
    """A data-quality problem with optional parameters for display."""

    id: ProblemId
    params: dict[str, str | float | datetime | None] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CurrentWeather:
    """Current observation, only present while the source is fresh."""

    condition: str
    temperature: float | None
    wind_speed: float | None
    wind_gust: float | None
    humidity: float | None
    precipitation_type: str | None
    precipitating: bool


@dataclass(frozen=True, slots=True)
class ForecastHour:
    """One hourly forecast slot ``[start, start + 1 h)``."""

    start: datetime
    temperature: float | None = None
    precipitation: float | None = None
    probability: float | None = None
    wind_speed: float | None = None
    wind_gust: float | None = None
    humidity: float | None = None
    condition: str | None = None


@dataclass(frozen=True, slots=True)
class WeatherData:
    """Normalized weather input for one evaluation."""

    now: datetime
    reported_at: datetime | None
    stale: bool
    current: CurrentWeather | None
    hours: tuple[ForecastHour, ...]
    last_precipitation: datetime | None
    problems: tuple[Problem, ...] = ()


# --------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RideWindow:
    """A concrete ride ``[start, end)``; both ``None`` if no time is set."""

    kind: RideKind
    start: datetime | None
    end: datetime | None


@dataclass(frozen=True, slots=True)
class PrecipitationSummary:
    """Precipitation facts needed to describe a precipitation reason."""

    precipitation_class: PrecipitationClass
    intensity: float | None
    probability: float | None
    raining_now: bool = False


@dataclass(frozen=True, slots=True)
class Reason:
    """Why an item got a level; rendered to text by the presentation layer."""

    kind: ReasonKind
    level: Level
    temperature: float | None = None
    wind_speed: float | None = None
    effective_temperature: float | None = None
    precipitation: PrecipitationSummary | None = None
    wet_until: datetime | None = None
    items: tuple[str, ...] = ()
    """``WATERPROOF``: items made unnecessary by this waterproof item."""
    return_reasons: tuple[Reason, ...] = ()
    """``RETURN_RIDE``: the reasons of the return ride."""


@dataclass(frozen=True, slots=True)
class Alternative:
    """The item was downgraded because ``winner`` of its group is recommended."""

    winner: str
    warmer: bool


@dataclass(frozen=True, slots=True)
class ItemDecision:
    """Final decision for one item in one ride."""

    item_id: str
    level: Level
    reasons: tuple[Reason, ...]
    alternative: Alternative | None = None


@dataclass(frozen=True, slots=True)
class CarryDecision:
    """Item to take along for the return ride of the same day."""

    item_id: str
    level: Level
    decision: ItemDecision
    """The decision on the return ride this is based on."""
    warmer_on_return: bool = False
    """Lighter variant of an item worn anyway, because the return is warmer."""


@dataclass(frozen=True, slots=True)
class Hint:
    """A safety or comfort hint."""

    id: HintId
    category: HintCategory
    estimated: bool = False
    params: dict[str, str | float | datetime | None] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class HourTrace:
    """One row of the hourly trace shown for transparency."""

    time: datetime
    temperature: float | None
    precipitation: float | None
    probability: float | None
    wind_speed: float | None
    condition: str | None
    measured: bool


@dataclass(frozen=True, slots=True)
class WeatherSummary:
    """Weather facts of a ride window (°C, km/h, mm/h, %)."""

    temperature: float | None = None
    temperature_max: float | None = None
    temperature_wind_adjusted: float | None = None
    wind_speed: float | None = None
    wind_gust: float | None = None
    strong_wind: bool = False
    precipitation: PrecipitationStatus = PrecipitationStatus.UNKNOWN
    precipitation_class: PrecipitationClass | None = None
    precipitation_intensity: float | None = None
    precipitation_probability: float | None = None
    raining_now: bool = False
    wet_road: bool = False
    wet_road_estimated: bool = False
    last_precipitation: datetime | None = None
    humidity: float | None = None
    trace: tuple[HourTrace, ...] = ()


@dataclass(frozen=True, slots=True)
class ReturnSummary:
    """Short summary of the paired return ride shown with the outbound ride."""

    window: RideWindow
    status: Status
    temperature: float | None
    precipitation: PrecipitationStatus | None


@dataclass(frozen=True, slots=True)
class RideRecommendation:
    """Recommendation for one ride window."""

    window: RideWindow
    status: Status
    decisions: tuple[ItemDecision, ...]
    """Items with level > NONE, in display order."""
    hints: tuple[Hint, ...]
    weather: WeatherSummary
    problems: tuple[Problem, ...]
    forecast_hours: int
    reported_at: datetime | None
    carry: tuple[CarryDecision, ...] = ()
    return_ride: ReturnSummary | None = None

    def ids(self, level: Level) -> list[str]:
        """Item ids with exactly this level, in display order."""
        return [d.item_id for d in self.decisions if d.level == level]

    @property
    def recommended(self) -> list[str]:
        """Recommended item ids."""
        return self.ids(Level.RECOMMENDED)

    @property
    def optional(self) -> list[str]:
        """Optional item ids."""
        return self.ids(Level.OPTIONAL)

    def carry_ids(self, level: Level) -> list[str]:
        """Carry item ids with exactly this level."""
        return [c.item_id for c in self.carry if c.level == level]


@dataclass(frozen=True, slots=True)
class Evaluation:
    """Result of one evaluation run."""

    now: RideRecommendation
    outbound: RideRecommendation
    return_: RideRecommendation
    last_precipitation: datetime | None

    def ride(self, kind: RideKind) -> RideRecommendation:
        """Recommendation by ride kind."""
        return {RideKind.NOW: self.now, RideKind.OUTBOUND: self.outbound}.get(kind, self.return_)
