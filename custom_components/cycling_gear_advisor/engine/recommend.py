"""Deterministic gear recommendation for ride windows.

This is a behaviour-preserving port of the reference Jinja macros
(``fahrrad_fahrt``, ``fahrrad_mitnehmen`` and ``fahrrad_auswertung``).
Intentional deviations are listed in ``docs/parity.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta

from .models import (
    WET_REASONS,
    AdvisorConfig,
    Alternative,
    BodyRegion,
    CarryDecision,
    Evaluation,
    GearItem,
    Hint,
    HintCategory,
    HintId,
    HourTrace,
    ItemDecision,
    Level,
    PrecipitationClass,
    PrecipitationStatus,
    PrecipitationSummary,
    Problem,
    ProblemId,
    Reason,
    ReasonKind,
    ReturnSummary,
    RideKind,
    RideRecommendation,
    RideWindow,
    Schedule,
    Status,
    WeatherData,
    WeatherSummary,
)
from .normalize import SNOW_CONDITIONS, SNOW_PRECIPITATION_TYPES, THUNDER_CONDITIONS
from .schedule import paired_return, ride_windows

HOUR = timedelta(hours=1)
FREEZING_C = 0.0


def round1(value: float | None) -> float | None:
    """One decimal, like Home Assistant's ``round(1)`` filter."""
    return round(value, 1) if value is not None else None


def round0(value: float | None) -> int | None:
    """Integer, like Home Assistant's ``round(0)`` filter (banker's rounding)."""
    return round(value) if value is not None else None


def _max(values: list[float]) -> float | None:
    return max(values) if values else None


def _min(values: list[float]) -> float | None:
    return min(values) if values else None


def _empty(window: RideWindow, weather: WeatherData) -> RideRecommendation:
    return RideRecommendation(
        window=window,
        status=Status.NO_TIME,
        decisions=(),
        hints=(),
        weather=WeatherSummary(),
        problems=(Problem(ProblemId.INVALID_TIME),),
        forecast_hours=0,
        reported_at=weather.reported_at,
    )


def evaluate_ride(
    config: AdvisorConfig,
    weather: WeatherData,
    window: RideWindow,
    *,
    return_decisions: Mapping[str, ItemDecision] | None = None,
) -> RideRecommendation:
    """Recommendation for one ride window.

    ``return_decisions`` (outbound ride only): decisions of the paired return
    ride; items that cannot be carried are worn for it already on the way out.
    """
    if window.start is None or window.end is None:
        return _empty(window, weather)
    rules = config.rules
    start, end = window.start, window.end
    is_now = window.kind is RideKind.NOW
    current = weather.current if is_now else None
    hours = [h for h in weather.hours if start - HOUR < h.start < end]
    raining = current is not None and current.precipitating

    temperatures: list[float] = []
    winds: list[float] = []
    gusts: list[float] = []
    humidities: list[float] = []
    amounts: list[float] = []
    probabilities: list[float] = []
    trace: list[HourTrace] = []
    expected = PrecipitationClass.DRY
    possible = PrecipitationClass.DRY
    unknown = snow = thunder = False

    if current is not None:
        for target, value in (
            (temperatures, current.temperature),
            (winds, current.wind_speed),
            (gusts, current.wind_gust),
            (humidities, current.humidity),
        ):
            if value is not None:
                target.append(value)
        trace.append(
            HourTrace(
                weather.now,
                round1(current.temperature),
                None,
                None,
                round0(current.wind_speed),
                current.condition,
                measured=True,
            )
        )
        snow = (
            current.condition in SNOW_CONDITIONS
            or current.precipitation_type in SNOW_PRECIPITATION_TYPES
        )
        thunder = current.condition in THUNDER_CONDITIONS
        if raining:
            expected = (
                PrecipitationClass.HEAVY
                if current.condition == "pouring"
                else PrecipitationClass.DRIZZLE
            )

    for hour in hours:
        for target, value in (
            (temperatures, hour.temperature),
            (winds, hour.wind_speed),
            (gusts, hour.wind_gust),
            (humidities, hour.humidity),
            (amounts, hour.precipitation),
            (probabilities, hour.probability),
        ):
            if value is not None:
                target.append(value)
        snow = snow or hour.condition in SNOW_CONDITIONS
        thunder = thunder or hour.condition in THUNDER_CONDITIONS
        amount, probability = hour.precipitation, hour.probability
        klass = rules.classify(amount) if amount is not None else None
        if raining and hour.start <= weather.now < hour.start + HOUR:
            # It is raining right now: the running hour counts regardless of probability.
            expected = max(expected, klass or PrecipitationClass.DRIZZLE)
        elif klass is None:
            if probability is None or probability >= rules.possible_probability:
                unknown = True
        elif probability is None:
            expected = max(expected, klass)
        elif probability >= rules.likely_probability:
            expected = max(expected, klass, PrecipitationClass.DRIZZLE)
        elif probability >= rules.possible_probability:
            possible = max(possible, klass, PrecipitationClass.DRIZZLE)
        trace.append(
            HourTrace(
                hour.start,
                round1(hour.temperature),
                round1(amount),
                round0(probability),
                round0(hour.wind_speed),
                hour.condition,
                measured=False,
            )
        )

    covered = (
        bool(hours)
        and hours[0].start <= start
        and hours[-1].start + HOUR >= end
        and len(hours) >= round((hours[-1].start - hours[0].start) / HOUR + 1)
    )
    problems = list(weather.problems)
    if not hours and not is_now and weather.hours:
        problems.append(
            Problem(ProblemId.OUTSIDE_FORECAST, {"until": weather.hours[-1].start + HOUR})
        )
    elif hours and not covered:
        problems.append(Problem(ProblemId.FORECAST_INCOMPLETE))
    if unknown:
        problems.append(Problem(ProblemId.PRECIPITATION_UNKNOWN))

    temperature = _min(temperatures)
    wind = _max(winds)
    gust = _max(gusts)
    humidity = _max(humidities)
    strong_wind = wind is not None and wind >= rules.wind_threshold_kmh
    if temperature is not None and wind is None:
        problems.append(Problem(ProblemId.WIND_MISSING))

    if expected > PrecipitationClass.DRY:
        status_precipitation = PrecipitationStatus.EXPECTED
    elif possible > PrecipitationClass.DRY:
        status_precipitation = PrecipitationStatus.POSSIBLE
    elif unknown or (not hours and not raining):
        status_precipitation = PrecipitationStatus.UNKNOWN
    else:
        status_precipitation = PrecipitationStatus.DRY
    shown_class = expected if expected > PrecipitationClass.DRY else possible
    intensity = _max(amounts)
    probability_max = _max(probabilities)

    # Wet road: an estimate from precipitation shortly before the start.
    wet_window = timedelta(hours=rules.wet_road_hours)
    forecast_rain_end: datetime | None = None
    for hour in weather.hours:
        hour_end = hour.start + HOUR
        if (
            start - wet_window <= hour_end <= start
            and hour.precipitation is not None
            and hour.precipitation >= rules.drizzle_mm_h
            and (hour.probability is None or hour.probability >= rules.likely_probability)
        ):
            forecast_rain_end = hour_end
    observed = weather.last_precipitation
    candidates = [t for t in (forecast_rain_end, observed) if t is not None and t <= start]
    rain_end = max(candidates) if candidates else None
    wet_estimated = rain_end is not None and start - rain_end <= wet_window
    wet_road = expected > PrecipitationClass.DRY or wet_estimated

    items = config.active_inventory
    raw = [
        _decide_item(
            item,
            config,
            temperature=temperature,
            wind=wind,
            strong_wind=strong_wind,
            expected=PrecipitationSummary(expected, intensity, probability_max, raining),
            possible=PrecipitationSummary(possible, intensity, probability_max),
            precipitation_unknown=status_precipitation is PrecipitationStatus.UNKNOWN,
            wet_estimated=wet_estimated and expected == PrecipitationClass.DRY,
            rain_end=rain_end,
        )
        for item in items
    ]
    if return_decisions:
        raw = [
            _wear_for_return(item, decision, return_decisions.get(item.id))
            for item, decision in zip(items, raw, strict=True)
        ]
    decisions = _apply_waterproof(items, _resolve_alternatives(items, raw))

    hints = _hints(
        config,
        items,
        decisions,
        temperature=temperature,
        wind=wind,
        gust=gust,
        humidity=humidity,
        expected=expected,
        possible=possible,
        precipitation=status_precipitation,
        wet_road=wet_road,
        wet_estimated=wet_estimated,
        rain_end=rain_end,
        snow=snow,
        thunder=thunder,
    )

    if temperature is None and not is_now and not hours:
        status = Status.NO_FORECAST
    elif temperature is None:
        status = Status.NO_DATA
    elif problems or (is_now and current is None) or not covered:
        status = Status.UNCERTAIN
    else:
        status = Status.OK
    if is_now and current is None and temperature is not None:
        problems.append(Problem(ProblemId.CURRENT_VALUES_MISSING))
    if not status.has_recommendation:
        decisions, hints = (), ()

    summary = WeatherSummary(
        temperature=round1(temperature),
        temperature_max=round1(_max(temperatures)),
        temperature_wind_adjusted=(
            round1(temperature - rules.wind_correction_k)
            if temperature is not None and strong_wind
            else None
        ),
        wind_speed=round0(wind),
        wind_gust=round0(gust),
        strong_wind=strong_wind,
        precipitation=status_precipitation,
        precipitation_class=shown_class if shown_class > PrecipitationClass.DRY else None,
        precipitation_intensity=round1(intensity),
        precipitation_probability=round0(probability_max),
        raining_now=raining,
        wet_road=wet_road,
        wet_road_estimated=wet_estimated and expected == PrecipitationClass.DRY,
        last_precipitation=rain_end,
        humidity=round0(humidity),
        trace=tuple(trace),
    )
    return RideRecommendation(
        window=window,
        status=status,
        decisions=decisions,
        hints=hints,
        weather=summary,
        problems=tuple(problems),
        forecast_hours=len(hours),
        reported_at=weather.reported_at,
    )


def _decide_item(
    item: GearItem,
    config: AdvisorConfig,
    *,
    temperature: float | None,
    wind: float | None,
    strong_wind: bool,
    expected: PrecipitationSummary,
    possible: PrecipitationSummary,
    precipitation_unknown: bool,
    wet_estimated: bool,
    rain_end: datetime | None,
) -> ItemDecision:
    """Level of a single item before resolving alternatives."""
    rules = config.rules
    reasons: list[Reason] = []
    if temperature is not None and item.temperature_zones:
        adjusted = strong_wind and item.region in rules.wind_regions
        effective = temperature - rules.wind_correction_k if adjusted else temperature
        for zone in item.temperature_zones:
            if zone.level > Level.NONE and zone.contains(effective):
                reasons.append(
                    Reason(
                        ReasonKind.TEMPERATURE,
                        zone.level,
                        temperature=temperature,
                        wind_speed=wind if adjusted else None,
                        effective_temperature=effective if adjusted else None,
                    )
                )
    if expected.precipitation_class > PrecipitationClass.DRY:
        level = item.precipitation_level(expected.precipitation_class)
        if level > Level.NONE:
            reasons.append(Reason(ReasonKind.PRECIPITATION_EXPECTED, level, precipitation=expected))
    if (
        possible.precipitation_class > PrecipitationClass.DRY
        and item.precipitation_level(possible.precipitation_class) > Level.OPTIONAL
    ):
        # "Possible" weakens the matrix by one level.
        reasons.append(
            Reason(ReasonKind.PRECIPITATION_POSSIBLE, Level.OPTIONAL, precipitation=possible)
        )
    if (
        precipitation_unknown
        and item.precipitation_level(PrecipitationClass.LIGHT) > Level.OPTIONAL
    ):
        reasons.append(Reason(ReasonKind.PRECIPITATION_UNKNOWN, Level.OPTIONAL))
    if wet_estimated and item.wet_road > Level.NONE:
        reasons.append(Reason(ReasonKind.WET_ROAD, item.wet_road, wet_until=rain_end))
    reasons.sort(key=lambda reason: reason.level, reverse=True)  # stable
    level = max((reason.level for reason in reasons), default=Level.NONE)
    return ItemDecision(item.id, Level(level), tuple(reasons))


def _wear_for_return(
    item: GearItem, decision: ItemDecision, back: ItemDecision | None
) -> ItemDecision:
    """A not carriable item gets the stronger level of the outbound and return ride."""
    if item.carriable or back is None or back.level <= decision.level:
        return decision
    reason = Reason(ReasonKind.RETURN_RIDE, back.level, return_reasons=back.reasons)
    reasons = sorted((*decision.reasons, reason), key=lambda r: r.level, reverse=True)
    return ItemDecision(item.id, back.level, tuple(reasons))


def _without_wet_reasons(decision: ItemDecision) -> ItemDecision | None:
    """The decision without precipitation and wet-road reasons.

    Returns the decision unchanged if its level does not drop, and ``None`` if
    nothing else justifies the item.
    """
    reasons = tuple(r for r in decision.reasons if r.kind not in WET_REASONS)
    level = min(max((r.level for r in reasons), default=Level.NONE), decision.level)
    if level == decision.level:
        return decision
    if level == Level.NONE:
        return None
    return replace(decision, level=Level(level), reasons=reasons)


def _apply_waterproof(
    items: tuple[GearItem, ...], decisions: tuple[ItemDecision, ...]
) -> tuple[ItemDecision, ...]:
    """A recommended waterproof item makes wet-weather items of its region unnecessary."""
    by_id = {item.id: item for item in items}
    sealed_ids = [
        d.item_id for d in decisions if d.level == Level.RECOMMENDED and by_id[d.item_id].waterproof
    ]
    sealed: dict[BodyRegion, str] = {}
    for item_id in sealed_ids:
        sealed.setdefault(by_id[item_id].region, item_id)
    replaced: dict[str, list[str]] = {}
    result: list[ItemDecision] = []
    for decision in decisions:
        winner = sealed.get(by_id[decision.item_id].region)
        if winner is None or decision.item_id in sealed_ids:
            result.append(decision)
            continue
        dry = _without_wet_reasons(decision)
        if dry is not decision:
            replaced.setdefault(winner, []).append(decision.item_id)
        if dry is not None:
            result.append(dry)
    return tuple(
        replace(
            d,
            reasons=(
                *d.reasons,
                Reason(ReasonKind.WATERPROOF, d.level, items=tuple(replaced[d.item_id])),
            ),
        )
        if d.item_id in replaced
        else d
        for d in result
    )


def _resolve_alternatives(
    items: tuple[GearItem, ...], raw: list[ItemDecision]
) -> tuple[ItemDecision, ...]:
    """At most one recommended item per group: the warmest; the others become optional."""
    by_id = {item.id: item for item in items}
    result: list[ItemDecision] = []
    for item, decision in zip(items, raw, strict=True):
        if decision.level == Level.NONE:
            continue
        if item.group:
            winners = sorted(
                (
                    other
                    for other in raw
                    if by_id[other.item_id].group == item.group and other.level == Level.RECOMMENDED
                ),
                key=lambda other: by_id[other.item_id].warmth,
            )
            if winners and winners[-1].item_id != item.id:
                winner = by_id[winners[-1].item_id]
                decision = replace(
                    decision,
                    level=Level.OPTIONAL,
                    alternative=Alternative(winner.id, warmer=item.warmth > winner.warmth),
                )
        result.append(decision)
    return tuple(result)


def _hints(
    config: AdvisorConfig,
    items: tuple[GearItem, ...],
    decisions: tuple[ItemDecision, ...],
    *,
    temperature: float | None,
    wind: float | None,
    gust: float | None,
    humidity: float | None,
    expected: PrecipitationClass,
    possible: PrecipitationClass,
    precipitation: PrecipitationStatus,
    wet_road: bool,
    wet_estimated: bool,
    rain_end: datetime | None,
    snow: bool,
    thunder: bool,
) -> tuple[Hint, ...]:
    """Safety hints first, then comfort hints."""
    rules = config.rules
    by_id = {item.id: item for item in items}
    recommended = [by_id[d.item_id] for d in decisions if d.level == Level.RECOMMENDED]
    optional = [by_id[d.item_id] for d in decisions if d.level == Level.OPTIONAL]
    safety = HintCategory.SAFETY
    comfort = HintCategory.COMFORT
    hints: list[Hint] = []

    damp = (
        expected > PrecipitationClass.DRY
        or possible > PrecipitationClass.DRY
        or wet_road
        or (
            temperature is not None
            and temperature <= FREEZING_C
            and humidity is not None
            and humidity >= rules.ice_humidity_min
        )
    )
    if temperature is not None:
        if snow:
            hints.append(Hint(HintId.SNOW_ICE, safety))
        elif temperature <= rules.ice_max_temperature_c and damp:
            hints.append(Hint(HintId.ICE_LIKELY, safety, True, {"temperature": temperature}))
        elif temperature <= rules.ice_max_temperature_c:
            hints.append(Hint(HintId.ICE_POSSIBLE, safety, True, {"temperature": temperature}))
    if thunder:
        hints.append(Hint(HintId.THUNDERSTORM, safety))
    if expected == PrecipitationClass.HEAVY:
        hints.append(Hint(HintId.HEAVY_RAIN, safety))
    if (gust is not None and gust >= rules.gust_warning_kmh) or (
        wind is not None and wind >= rules.wind_warning_kmh
    ):
        hints.append(Hint(HintId.STRONG_WIND, safety, params={"gust": gust, "wind": wind}))

    if precipitation is PrecipitationStatus.DRY:
        # Rain gear worn as a cold-weather layer while it stays dry.
        worn_dry = [
            d.item_id
            for d in decisions
            if d.level == Level.RECOMMENDED
            and by_id[d.item_id].has_precipitation_rules
            and any(
                r.kind is ReasonKind.TEMPERATURE and r.level == Level.RECOMMENDED for r in d.reasons
            )
        ]
        if worn_dry:
            hints.append(Hint(HintId.VENTILATION, comfort, params={"items": ",".join(worn_dry)}))
    if wet_estimated and expected == PrecipitationClass.DRY:
        hints.append(Hint(HintId.SPRAY, comfort, True, {"until": rain_end}))
    hints.extend(
        Hint(HintId.ITEM_NOTE, comfort, params={"item": item.id, "note": item.note})
        for item in recommended
        if item.note
    )
    hands = [item for item in recommended if item.region is BodyRegion.HANDS]
    warmer = [
        other
        for item in hands
        if item.group
        for other in optional
        if other.group == item.group and other.warmth > item.warmth
    ]
    if warmer:
        warmest = sorted(warmer, key=lambda item: item.warmth)[-1]
        hints.append(Hint(HintId.COLD_HANDS, comfort, params={"item": warmest.id}))
    if (
        expected > PrecipitationClass.DRY
        and temperature is not None
        and temperature <= rules.wet_gloves_max_temperature_c
        and hands
        and not any(item.waterproof for item in hands)
    ):
        hints.append(Hint(HintId.WET_GLOVES, comfort))
    return tuple(hints)


def carry_for_return(
    config: AdvisorConfig, outbound: RideRecommendation, paired: RideRecommendation
) -> tuple[tuple[CarryDecision, ...], tuple[Hint, ...]]:
    """Items to take along on the outbound ride for the return ride of the same day."""
    if not outbound.status.has_recommendation:
        return (), ()
    if not paired.status.has_recommendation:
        return (), (Hint(HintId.RETURN_PENDING, HintCategory.COMFORT),)
    items = config.active_inventory
    by_id = {item.id: item for item in items}
    out_levels = {d.item_id: d.level for d in outbound.decisions}
    back = {d.item_id: d for d in paired.decisions}
    worn = [by_id[i] for i in outbound.recommended]
    sealed = {w.region for w in worn if w.waterproof}
    carry: list[CarryDecision] = []
    for item in items:
        decision = back.get(item.id)
        if decision is None or not item.carriable:
            continue
        if item.region in sealed and item not in worn:
            # A waterproof item worn anyway makes wet-weather items unnecessary.
            decision = _without_wet_reasons(decision)
            if decision is None:
                continue
        level_out = out_levels.get(item.id, Level.NONE)
        group_worn = bool(item.group) and any(w.group == item.group for w in worn)
        warmer_worn = bool(item.group) and any(
            w.group == item.group and w.warmth > item.warmth for w in worn
        )
        if decision.level == Level.RECOMMENDED and level_out < Level.RECOMMENDED:
            if warmer_worn:
                carry.append(
                    CarryDecision(item.id, Level.OPTIONAL, decision, warmer_on_return=True)
                )
            else:
                carry.append(CarryDecision(item.id, Level.RECOMMENDED, decision))
        elif decision.level == Level.OPTIONAL and level_out == Level.NONE and not group_worn:
            carry.append(CarryDecision(item.id, Level.OPTIONAL, decision))
    return tuple(carry), ()


def evaluate(config: AdvisorConfig, schedule: Schedule, weather: WeatherData) -> Evaluation:
    """Evaluate riding now, the next outbound ride and the next return ride."""
    now_window, outbound_window, return_window = ride_windows(weather.now, schedule)
    now = evaluate_ride(config, weather, now_window)
    return_ = evaluate_ride(config, weather, return_window)

    pair_window = paired_return(outbound_window, schedule)
    if pair_window.start is not None and pair_window.start == return_window.start:
        paired = return_
    else:
        paired = evaluate_ride(config, weather, pair_window)
    outbound = evaluate_ride(
        config,
        weather,
        outbound_window,
        return_decisions=(
            {d.item_id: d for d in paired.decisions} if paired.status.has_recommendation else None
        ),
    )
    carry, extra_hints = carry_for_return(config, outbound, paired)
    outbound = replace(
        outbound,
        carry=carry,
        hints=outbound.hints + extra_hints,
        return_ride=ReturnSummary(
            window=pair_window,
            status=paired.status,
            temperature=paired.weather.temperature,
            precipitation=paired.weather.precipitation if paired.status != Status.NO_TIME else None,
        ),
    )
    return Evaluation(
        now=now,
        outbound=outbound,
        return_=return_,
        last_precipitation=weather.last_precipitation,
    )
