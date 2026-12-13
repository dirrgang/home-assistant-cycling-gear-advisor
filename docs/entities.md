# Entities and attribute schema

Each advisor (config entry) creates one service device with these entities. Entity
ids are derived from the translated names (English shown) and the entry name.

| Entity | Type | Notes |
| --- | --- | --- |
| `sensor.<name>_recommendation_now` | sensor | Window now … now + ride duration; uses current values and forecast. |
| `sensor.<name>_recommendation_outbound` | sensor | Next outbound ride on a commute day; stays current until the ride ends. Includes the carry list for the return ride of that day. |
| `sensor.<name>_recommendation_return` | sensor | Next return ride on a commute day. |
| `time.<name>_outbound_departure` | time | Departure time; changing it re-evaluates immediately. Persisted. |
| `time.<name>_return_departure` | time | Same for the return ride. |
| `sensor.<name>_last_observed_precipitation` | sensor (timestamp, diagnostic, disabled by default) | Memory for the wet-road estimate. Persisted across restarts. |

## State

Display names of the recommended items, comma-separated, at most 255 characters (cut
with "…"). Otherwise a status text: *No additional gear*, *No hourly forecast yet*,
*No weather data* or *No valid departure time* (in the Home Assistant language). Use
the `status` attribute in automations, not the state text.

## Attributes (schema version 1)

Keys and ids are English and stable; `text` values are in the Home Assistant language
and unit system (°F, mph, in/h with US customary units). Numeric values are always
°C, km/h, mm/h and %, regardless of the unit system. Times are ISO 8601 in local time.

| Attribute | Type | Content |
| --- | --- | --- |
| `schema_version` | int | `1` |
| `ride` | str | `now`, `outbound`, `return` |
| `status` | str | `ok`; `uncertain` (data stale, incomplete, partly missing or unknown units – recommendation shown but marked); `no_data`; `no_forecast` (ride outside the forecast horizon); `no_time`. Gear lists are empty unless `ok` or `uncertain`. |
| `window` | `{start, end}` | Evaluated ride window. |
| `recommended`, `optional` | list[str] | Item ids in display order (body region, then configuration order). |
| `carry`, `carry_optional` | list[str] | *Outbound only*: take along for the return ride of the same day. |
| `return_ride` | `{start, end, status, temperature, precipitation}` | *Outbound only*: summary of that return ride. |
| `gear` | `{id: {name, short_name, icon, region}}` | Display data of all ids listed above. |
| `reasons` | `{id: {text, codes}}` | Why an item is recommended or optional. `codes` ⊆ `temperature`, `precipitation_expected`, `precipitation_possible`, `precipitation_unknown`, `wet_road`, `return_ride` (not carriable item worn for the return ride), `waterproof` (waterproof item that makes the listed items unnecessary), `alternative_warmer`, `alternative_lighter`. |
| `carry_reasons` | `{id: {text, codes}}` | *Outbound only*: reasons from the return ride, plus `warmer_on_return` for a lighter variant of an item worn anyway. |
| `hints` | list of `{id, category, estimated, item, text}` | `category` is `safety` or `comfort`; safety hints come first. `item` is set for item-related hints. |
| `weather` | object | See below; empty for `no_time`. |
| `problems` | list of `{id, text}` | Data-quality problems, see below. |
| `forecast` | list of `{time, temperature, precipitation, probability, wind_speed, condition, measured}` | Hourly trace of the window (`measured` = current observation). Not recorded. |
| `data` | `{weather_updated, forecast_hours}` | Last report of the weather entity, number of forecast hours used. Not recorded. |

`gear`, `forecast`, `data` and `schema_version` are excluded from the recorder to keep
the database small; everything needed for calibration stays in the history.

### `weather`

| Key | Meaning |
| --- | --- |
| `temperature`, `temperature_max` | Lowest/highest temperature in the window (decisions use the lowest). |
| `temperature_wind_adjusted` | Lowest temperature minus the wind correction, if the wind threshold is reached. |
| `wind_speed`, `wind_gust`, `strong_wind` | Highest mean wind and gust in the window; whether the wind threshold is reached. |
| `precipitation` | `dry`, `possible`, `expected`, `unknown`. |
| `precipitation_class` | `drizzle`, `light`, `moderate`, `heavy` or `null`. |
| `precipitation_intensity`, `precipitation_probability` | Highest values in the window. |
| `wet_road`, `wet_road_estimated` | Road wet (rain expected or estimated); estimate only (no rain expected). |
| `last_precipitation` | End of the most recent relevant precipitation before the ride. |
| `humidity` | Highest humidity in the window. |

### Hint ids

| Category | Id | When |
| --- | --- | --- |
| safety | `snow_ice` | Snow, sleet, hail or freezing precipitation in the window. |
| safety | `ice_likely` | T ≤ ice threshold and moist (precipitation, wet road, or ≤ 0 °C with high humidity). Estimate. |
| safety | `ice_possible` | T ≤ ice threshold otherwise. Estimate. |
| safety | `thunderstorm` | Thunderstorm condition. |
| safety | `heavy_rain` | Heavy rain expected. |
| safety | `strong_wind` | Gusts or mean wind above the warning thresholds. |
| comfort | `ventilation` | Rain gear recommended for temperature while it stays dry. |
| comfort | `spray` | Road estimated wet without rain. Estimate. |
| comfort | `item_note` | The note of a recommended item. |
| comfort | `cold_hands` | Hand item recommended and a warmer alternative is optional. |
| comfort | `wet_gloves` | Rain expected, cold enough, hand item recommended and none of them waterproof. |
| comfort | `return_pending` | *Outbound only*: the return ride cannot be assessed yet. |

### Problem ids

`weather_unavailable`, `weather_stale`, `unknown_unit`, `forecast_missing`,
`outside_forecast`, `forecast_incomplete`, `precipitation_unknown`, `wind_missing`,
`current_values_missing`, `unknown_precipitation_type`, `invalid_time`.

## Updates

Recommendations are recalculated at every quarter hour of the clock (:00, :15, :30,
:45; additionally every 2 minutes while the weather entity provides no forecast yet),
when the weather condition or the precipitation type changes state (attribute-only
updates wait for the next quarter hour), right after a ride
ends, once Home Assistant has finished starting, and when departure times, options or
gear items change.
Only the hourly forecast of the weather integration is used; it is requested via
`weather.get_forecasts`, which normally serves the integration's cached forecast.
A weather entity that is missing or provides no hourly forecast for over an hour also
raises a repair issue (see [configuration](configuration.md#weather-sources)).

## Using the attributes

Template examples:

```jinja
{# names of the items to carry for the way home #}
{% set a = states.sensor.cycling_gear_advisor_recommendation_outbound.attributes %}
{% for id in a.carry %}{{ a.gear[id].name }}{{ ', ' if not loop.last }}{% endfor %}

{# any safety hint for the next outbound ride? #}
{{ state_attr('sensor.cycling_gear_advisor_recommendation_outbound', 'hints')
   | selectattr('category', 'eq', 'safety') | list | count > 0 }}
```

A notification automation could trigger at a fixed time before departure and send
`states('sensor.…_recommendation_outbound')` plus the carry list; the integration
itself never sends notifications.
