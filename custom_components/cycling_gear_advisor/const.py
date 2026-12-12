"""Constants for Cycling Gear Advisor."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "cycling_gear_advisor"
LOGGER = logging.getLogger(__package__)
PLATFORMS: Final = [Platform.SENSOR, Platform.TIME]

DEFAULT_NAME: Final = "Cycling Gear Advisor"
# Config entry version: increase MINOR for compatible additions (with a step in
# async_migrate_entry), the major version for breaking changes of stored data.
CONFIG_VERSION: Final = 1
CONFIG_MINOR_VERSION: Final = 2
# Regular refreshes run on the wall-clock quarter hours, like the reference's
# `time_pattern` trigger with `minutes: /15`, so the "now" window moves with the clock.
REFRESH_MINUTES: Final = (0, 15, 30, 45)
# Shorter interval while the weather entity has no forecast yet (e.g. right after start).
FORECAST_RETRY_INTERVAL: Final = timedelta(minutes=2)
STORAGE_VERSION: Final = 1
# A missing weather entity or hourly forecast becomes a repair issue only after this
# delay, so startup and short provider outages do not raise one.
SOURCE_ISSUE_DELAY: Final = timedelta(hours=1)
# Repair issue translation keys (one issue per entry, see coordinator).
ISSUE_WEATHER_MISSING: Final = "weather_entity_missing"
ISSUE_NO_HOURLY_FORECAST: Final = "no_hourly_forecast"

# Config entry data (the weather sources).
CONF_WEATHER_ENTITY: Final = "weather_entity"
CONF_GUST_ENTITY: Final = "wind_gust_entity"
CONF_PRECIPITATION_TYPE_ENTITY: Final = "precipitation_type_entity"

# Config entry options (schedule and rule sections, see engine.config).
CONF_DURATION: Final = "ride_duration_min"
CONF_COMMUTE_DAYS: Final = "commute_days"
CONF_OUTBOUND_TIME: Final = "outbound_time"
CONF_RETURN_TIME: Final = "return_time"
CONF_PROFILE: Final = "profile"

DEFAULT_DURATION: Final = 30
DEFAULT_COMMUTE_DAYS: Final = [1, 2, 3, 4, 5]
DEFAULT_OUTBOUND_TIME: Final = "07:30:00"
DEFAULT_RETURN_TIME: Final = "17:00:00"

SUBENTRY_GEAR: Final = "gear_item"

# Entity keys (also translation keys).
KEY_NOW: Final = "recommendation_now"
KEY_OUTBOUND: Final = "recommendation_outbound"
KEY_RETURN: Final = "recommendation_return"
KEY_LAST_PRECIPITATION: Final = "last_precipitation"
KEY_OUTBOUND_DEPARTURE: Final = "outbound_departure"
KEY_RETURN_DEPARTURE: Final = "return_departure"
