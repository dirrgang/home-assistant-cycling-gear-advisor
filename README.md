# Cycling Gear Advisor

A Home Assistant integration that tells cyclists **which of their own gear** to wear or
take along for the next rides – based on the hourly weather forecast for the actual
ride windows, deterministic rules you can calibrate, and transparent reasons.

<img width="1000" height="1194" alt="after-light-desktop" src="https://github.com/user-attachments/assets/3b71de85-6f72-4609-a23a-92488ee2139d" />

It is not a weather display and not generic advice like "dress warmly". It works on
**your** inventory: thin and thick gloves replace each other, rain trousers add to a
jacket, overshoes come along when the road is still wet.

## Features

- **Your inventory**, managed in the UI: one entry per gear item with body region,
  temperature zones, precipitation levels, alternative group and warmth. A starter
  profile for commuting in everyday clothes gets you going in a minute.
- **Three rides**: riding *now*, the next *outbound* and the next *return* ride on your
  commute days, each evaluated over the forecast hours that overlap the ride.
- **Carry recommendations**: what to pack on the way out for the ride home.
- **Levels**: *recommended*, *optional*, *not needed*; alternatives resolved to the
  warmest item that applies.
- **Rules**: temperature zones, wind correction for wind-sensitive body regions (no
  double counting of the riding airflow), precipitation intensity *and* probability,
  observed rain, an estimate for wet roads.
- **Hints**: safety (snow/ice, possible ice, thunderstorms, heavy rain, strong wind)
  separated from comfort (ventilation, spray, cold hands, wet gloves, item notes).
  Estimates are labelled as such.
- **Data quality**: missing, stale or partial data and unknown units are reported and
  never read as "calm" or "dry"; a weather source that stops working raises a repair
  issue.
- **Native entities**: recommendation sensors with a documented, stable attribute
  schema; departure times as `time` entities you can change from a dashboard.
- English and German; no cloud service besides your weather integration, no LLM.

## Requirements

- Home Assistant **2026.11** or newer.
- A weather entity that supports **hourly forecasts** (e.g. Met.no, Open-Meteo,
  Tomorrow.io, DWD, Pirate Weather). Optional: a wind-gust sensor and a
  precipitation-type sensor.

## Installation

### Home Assistant Marketplace / HACS (custom repository)

The integration is not in the default catalog yet.

- **Marketplace:** open
  `https://my.home-assistant.io/redirect/marketplace_repository/?owner=dirrgang&repository=home-assistant-cycling-gear-advisor&category=integration`
  and confirm adding it as a custom repository (requires a GitHub connection).
- **HACS:** HACS → ⋮ → *Custom repositories* → add
  `https://github.com/dirrgang/home-assistant-cycling-gear-advisor` with type
  *Integration*.

Then install *Cycling Gear Advisor* and restart Home Assistant.

### Manual

Copy `custom_components/cycling_gear_advisor` into the `custom_components` folder of
your configuration and restart Home Assistant.

## Setup

*Settings → Devices & services → Add integration → Cycling Gear Advisor*:

1. Choose the weather entity (and optional gust/precipitation-type sensors).
2. Set departure times, ride duration and commute days.
3. Pick the starter profile or start empty.

Afterwards:

- **Gear**: on the integration page, *Add gear item*, or edit/delete existing items.
- **Rules and ride settings**: *Configure* (options) – ride duration, commute days,
  thresholds, and YAML export/import of the whole configuration.
- **Departure times**: change the `time` entities (e.g. from the dashboard badges).

Details: [configuration](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/configuration.md) · [calibration](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/configuration.md#calibration)

## Entities

| Entity | Content |
| --- | --- |
| `sensor.<name>_recommendation_now` | Riding now (now … now + duration) |
| `sensor.<name>_recommendation_outbound` | Next outbound ride, incl. what to carry for the return |
| `sensor.<name>_recommendation_return` | Next return ride |
| `time.<name>_outbound_departure`, `time.<name>_return_departure` | Departure times |
| `sensor.<name>_last_observed_precipitation` | Diagnostic, disabled by default |

The state is the list of recommended items (or a status text); attributes contain ids,
reasons, hints, weather facts and data quality. Schema: [entities](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/entities.md).
Entity ids follow the Home Assistant language at creation time.

## Dashboard

[`examples/dashboard-section.yaml`](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/examples/dashboard-section.yaml)
(German: [`dashboard-section.de.yaml`](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/examples/dashboard-section.de.yaml))
is a section for a *Sections* dashboard using only native cards: a heading with the
departure times and a markdown card that shows the next ride on top – temperature,
weather, safety warnings, the recommended gear as an icon grid and what to take along
for the return ride – with the other rides folded below and reasons under *Details*.
The markdown card finds the sensors of your advisor in any language; set the two badge
entity ids as described at the top of the file.

## Limits

Recommendations are personal rules of thumb applied to a forecast. They do not assess
road safety; the absence of a warning does not mean roads are safe. Official weather
warnings and your own judgement take precedence. See
[recommendation logic](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/recommendation-logic.md#limitations) for details such as
hourly resolution, no route or wind direction, and metric thresholds.

## Documentation

- [Configuration and calibration](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/configuration.md)
- [Entities and attribute schema](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/entities.md)
- [Recommendation logic and limitations](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/recommendation-logic.md)
- [Architecture decisions](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/decisions.md)
- [Parity with the predecessor and migration](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/parity.md)
- [Contributing and development](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/CONTRIBUTING.md)

## License

[MIT](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/LICENSE)
