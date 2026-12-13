"""Coordinator: collects weather data, runs the engine and renders the results.

There is no polling of an external API. The coordinator re-evaluates
* at every quarter hour of the clock (the "now" window moves, forecasts change),
* when the weather condition or the precipitation type changes state
  (attribute-only updates are ignored, as in the reference implementation),
* when a ride ends (the next outbound/return ride becomes current),
* when a departure time, the options or the gear inventory change,
* once Home Assistant has started (weather integrations may load later),
* additionally every 2 minutes while the hourly forecast is still missing.

A weather entity that is missing or provides no hourly forecast for longer than
``SOURCE_ISSUE_DELAY`` raises a repair issue; it is removed once the source works.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time
from typing import Any

from homeassistant.components.weather.const import (
    ATTR_WEATHER_PRECIPITATION_UNIT,
    ATTR_WEATHER_TEMPERATURE_UNIT,
    ATTR_WEATHER_WIND_SPEED_UNIT,
    SERVICE_GET_FORECASTS,
    VALID_UNITS,
)
from homeassistant.components.weather.const import (
    DOMAIN as WEATHER_DOMAIN,
)
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfSpeed
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from .const import (
    CONF_GUST_ENTITY,
    CONF_OUTBOUND_TIME,
    CONF_PRECIPITATION_TYPE_ENTITY,
    CONF_RETURN_TIME,
    CONF_WEATHER_ENTITY,
    DEFAULT_OUTBOUND_TIME,
    DEFAULT_RETURN_TIME,
    DOMAIN,
    FORECAST_RETRY_INTERVAL,
    ISSUE_NO_HOURLY_FORECAST,
    ISSUE_WEATHER_MISSING,
    LOGGER,
    REFRESH_MINUTES,
    SOURCE_ISSUE_DELAY,
    STORAGE_VERSION,
)
from .engine.config import ConfigError, parse_time, schedule_from
from .engine.messages import UnitSystem
from .engine.models import Evaluation, RideKind
from .engine.normalize import RawWeather, normalize, parse_datetime
from .engine.recommend import evaluate
from .engine.render import Renderer
from .settings import advisor_config, commute_days, duration_min

type AdvisorConfigEntry = ConfigEntry[AdvisorCoordinator]


@dataclass(frozen=True, slots=True)
class RenderedRide:
    """Entity state and attributes of one ride."""

    state: str
    attributes: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AdvisorData:
    """Coordinator data."""

    evaluation: Evaluation
    rides: dict[RideKind, RenderedRide]


def storage_key(entry_id: str) -> str:
    """Storage key of an entry."""
    return f"{DOMAIN}.{entry_id}"


def source_issue_id(entry_id: str) -> str:
    """Id of the repair issue for the weather source of an entry."""
    return f"weather_source_{entry_id}"


class AdvisorCoordinator(DataUpdateCoordinator[AdvisorData]):
    """Evaluates the configured rides."""

    config_entry: AdvisorConfigEntry

    def __init__(self, hass: HomeAssistant, entry: AdvisorConfigEntry) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            # Regular refreshes follow the clock (async_start_listeners); the interval
            # is only used while the hourly forecast is missing.
            update_interval=None,
        )
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, storage_key(entry.entry_id)
        )
        self.outbound: time | None = parse_time(
            entry.options.get(CONF_OUTBOUND_TIME, DEFAULT_OUTBOUND_TIME)
        )
        self.return_: time | None = parse_time(
            entry.options.get(CONF_RETURN_TIME, DEFAULT_RETURN_TIME)
        )
        self.last_precipitation: datetime | None = None
        self._unsub_boundary: CALLBACK_TYPE | None = None
        self._forecast_error_logged = False
        self._source_problem_since: datetime | None = None
        self._settings = self._settings_snapshot()

    # ------------------------------------------------------------ lifecycle

    async def async_load(self) -> None:
        """Restore persistent state (departure times, last observed precipitation)."""
        stored = await self._store.async_load() or {}
        if "outbound" in stored:
            self.outbound = parse_time(stored["outbound"])
        if "return" in stored:
            self.return_ = parse_time(stored["return"])
        self.last_precipitation = parse_datetime(stored.get("last_precipitation"))

    @callback
    def async_start_listeners(self) -> None:
        """Listen to weather state changes and configuration changes."""
        entry = self.config_entry
        sources = [
            entity_id
            for entity_id in (
                entry.data[CONF_WEATHER_ENTITY],
                entry.data.get(CONF_PRECIPITATION_TYPE_ENTITY),
            )
            if entity_id
        ]
        entry.async_on_unload(
            async_track_state_change_event(self.hass, sources, self._async_source_changed)
        )
        entry.async_on_unload(
            async_dispatcher_connect(
                self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._async_entry_changed
            )
        )
        entry.async_on_unload(
            async_track_time_change(
                self.hass, self._async_quarter_hour, minute=REFRESH_MINUTES, second=0
            )
        )
        entry.async_on_unload(self._cancel_boundary)
        if self.hass.state is not CoreState.running:
            entry.async_on_unload(async_at_started(self.hass, self._async_started))

    async def _async_started(self, _hass: HomeAssistant) -> None:
        """Re-evaluate once all integrations have loaded after a restart."""
        await self.async_request_refresh()

    @callback
    def _async_quarter_hour(self, _now: datetime) -> None:
        self.hass.async_create_task(self.async_request_refresh(), eager_start=True)

    @callback
    def _async_source_changed(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if old is None or new is None or old.state != new.state:
            self.hass.async_create_task(self.async_request_refresh(), eager_start=True)

    def _settings_snapshot(self) -> tuple[Any, ...]:
        entry = self.config_entry
        return (
            dict(entry.options),
            [(s.subentry_id, s.title, dict(s.data)) for s in entry.subentries.values()],
        )

    @callback
    def _async_entry_changed(self, change: ConfigEntryChange, entry: ConfigEntry) -> None:
        """Re-evaluate when options or gear items change (not on state changes)."""
        if change is not ConfigEntryChange.UPDATED or entry.entry_id != self.config_entry.entry_id:
            return
        settings = self._settings_snapshot()
        if settings != self._settings:
            self._settings = settings
            self.hass.async_create_task(self.async_request_refresh(), eager_start=True)

    @callback
    def _cancel_boundary(self) -> None:
        if self._unsub_boundary is not None:
            self._unsub_boundary()
            self._unsub_boundary = None

    @callback
    def _schedule_boundary(self, evaluation: Evaluation) -> None:
        """Refresh right after the earliest ride end so the next ride becomes current."""
        self._cancel_boundary()
        now = dt_util.utcnow()
        ends = [
            ride.window.end
            for ride in (evaluation.outbound, evaluation.return_)
            if ride.window.end is not None and ride.window.end > now
        ]
        if ends:
            self._unsub_boundary = async_track_point_in_utc_time(
                self.hass, self._async_boundary_reached, min(ends)
            )

    @callback
    def _async_boundary_reached(self, _now: datetime) -> None:
        self._unsub_boundary = None
        self.hass.async_create_task(self.async_request_refresh(), eager_start=True)

    # --------------------------------------------------------------- state

    async def async_set_departure(self, kind: RideKind, value: time) -> None:
        """Change a departure time (from the time entities) and re-evaluate."""
        if kind is RideKind.OUTBOUND:
            self.outbound = value
        else:
            self.return_ = value
        self._async_save()
        await self.async_refresh()

    @callback
    def _async_save(self) -> None:
        def data() -> dict[str, Any]:
            return {
                "outbound": self.outbound.isoformat() if self.outbound else None,
                "return": self.return_.isoformat() if self.return_ else None,
                "last_precipitation": (
                    self.last_precipitation.isoformat() if self.last_precipitation else None
                ),
            }

        self._store.async_delay_save(data, 1)

    async def async_remove_store(self) -> None:
        """Delete persistent state (entry removed)."""
        await self._store.async_remove()

    # -------------------------------------------------------------- update

    async def _async_forecast(self, entity_id: str) -> list[Any] | None:
        """Hourly forecast via the official action (uses the provider's cache)."""
        try:
            response = await self.hass.services.async_call(
                WEATHER_DOMAIN,
                SERVICE_GET_FORECASTS,
                {"type": "hourly"},
                target={"entity_id": entity_id},
                blocking=True,
                return_response=True,
            )
        except HomeAssistantError as err:
            if not self._forecast_error_logged:
                LOGGER.warning("Hourly forecast of %s unavailable: %s", entity_id, err)
                self._forecast_error_logged = True
            return None
        self._forecast_error_logged = False
        result = (response or {}).get(entity_id)
        forecast = result.get("forecast") if isinstance(result, dict) else None
        return list(forecast) if isinstance(forecast, list) else None

    @callback
    def _forecast_units(self, entity_id: str) -> dict[str, str]:
        """Units the weather entity converts its forecast to when it is requested.

        Same rule as ``WeatherEntity``: a unit chosen for the entity, else the default
        of the unit system. The state may still carry older units until the weather
        integration writes it again (e.g. right after a change of the unit system).
        """
        system = self.hass.config.units
        units = {
            ATTR_WEATHER_TEMPERATURE_UNIT: system.temperature_unit,
            ATTR_WEATHER_WIND_SPEED_UNIT: (
                UnitOfSpeed.MILES_PER_HOUR
                if system is US_CUSTOMARY_SYSTEM
                else UnitOfSpeed.KILOMETERS_PER_HOUR
            ),
            ATTR_WEATHER_PRECIPITATION_UNIT: system.accumulated_precipitation_unit,
        }
        entry = er.async_get(self.hass).async_get(entity_id)
        options: Mapping[str, Any] = (
            entry.options.get(WEATHER_DOMAIN, {}) if entry is not None else {}
        )
        for key in units:
            if (unit := options.get(key)) and unit in VALID_UNITS[key]:
                units[key] = unit
        return {key: str(unit) for key, unit in units.items()}

    async def _async_raw_weather(self, now: datetime) -> RawWeather:
        data = self.config_entry.data
        weather_id: str = data[CONF_WEATHER_ENTITY]
        weather = self.hass.states.get(weather_id)
        gust_value: Any = None
        gust_unit: str | None = None
        gust_id = data.get(CONF_GUST_ENTITY)
        if gust_id and (gust := self.hass.states.get(gust_id)):
            gust_value = gust.state
            gust_unit = gust.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        precipitation_type: str | None = None
        type_id = data.get(CONF_PRECIPITATION_TYPE_ENTITY)
        if type_id and (type_state := self.hass.states.get(type_id)):
            precipitation_type = type_state.state
        forecast = await self._async_forecast(weather_id) if weather is not None else None
        return RawWeather(
            now=now,
            condition=weather.state if weather else None,
            reported_at=weather.last_reported if weather else None,
            attributes=dict(weather.attributes) if weather else {},
            forecast=forecast,
            forecast_units=self._forecast_units(weather_id) if forecast is not None else None,
            gust_value=gust_value,
            gust_unit=gust_unit,
            precipitation_type=precipitation_type,
            last_precipitation=self.last_precipitation,
        )

    @callback
    def _async_update_source_issue(self, raw: RawWeather) -> None:
        """Raise or clear the repair issue for a missing weather entity or forecast."""
        entry = self.config_entry
        weather_id: str = entry.data[CONF_WEATHER_ENTITY]
        issue_id = source_issue_id(entry.entry_id)
        if self.hass.states.get(weather_id) is None:
            key, severity = ISSUE_WEATHER_MISSING, ir.IssueSeverity.ERROR
        elif not raw.forecast:
            key, severity = ISSUE_NO_HOURLY_FORECAST, ir.IssueSeverity.WARNING
        else:
            self._source_problem_since = None
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        if self._source_problem_since is None:
            self._source_problem_since = raw.now
        if raw.now - self._source_problem_since < SOURCE_ISSUE_DELAY:
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            data={"entry_id": entry.entry_id},
            is_fixable=True,
            severity=severity,
            translation_key=key,
            translation_placeholders={"name": entry.title, "entity_id": weather_id},
        )

    async def _async_update_data(self) -> AdvisorData:
        entry = self.config_entry
        try:
            config = advisor_config(entry)
            schedule = schedule_from(
                self.outbound,
                self.return_,
                duration_min(entry.options),
                commute_days(entry.options),
            )
        except ConfigError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="invalid_configuration",
                translation_placeholders={"error": str(err)},
            ) from err
        now = dt_util.now().replace(microsecond=0)
        raw = await self._async_raw_weather(now)
        self._async_update_source_issue(raw)
        weather = normalize(raw, config.rules)
        evaluation = evaluate(config, schedule, weather)
        self.update_interval = None if weather.hours else FORECAST_RETRY_INTERVAL
        if evaluation.last_precipitation != self.last_precipitation:
            self.last_precipitation = evaluation.last_precipitation
            self._async_save()
        self._schedule_boundary(evaluation)
        units = (
            UnitSystem.US_CUSTOMARY
            if self.hass.config.units is US_CUSTOMARY_SYSTEM
            else UnitSystem.METRIC
        )
        renderer = Renderer(
            config, self.hass.config.language, dt_util.get_default_time_zone(), units
        )
        rides = {
            kind: RenderedRide(
                renderer.summary(evaluation.ride(kind)),
                renderer.attributes(evaluation.ride(kind)),
            )
            for kind in RideKind
        }
        return AdvisorData(evaluation, rides)
