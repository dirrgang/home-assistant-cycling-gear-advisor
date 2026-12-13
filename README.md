# Cycling Gear Advisor for Home Assistant

[![Release](https://img.shields.io/github/v/release/dirrgang/home-assistant-cycling-gear-advisor)](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/releases/latest)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](#installation)
[![Home Assistant 2026.11+](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5?logo=homeassistant&logoColor=white)](#requirements)
[![Home Assistant validation](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/actions/workflows/validate.yml/badge.svg?branch=main)](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/actions/workflows/validate.yml)
[![CI](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/LICENSE)

**Which of your own cycling gear to wear or pack for your next ride, worked out from the
hourly weather forecast for the time you're actually on the bike.**

[Requirements](#requirements) · [Installation](#installation) · [Setup](#setup) ·
[Dashboard](#dashboard) · [FAQ](#faq)

<img width="1000" height="1194" alt="Example dashboard: departure times, temperature and weather for the next ride, the recommended gear as icons, and what to take along for the ride home" src="https://github.com/user-attachments/assets/3b71de85-6f72-4609-a23a-92488ee2139d" />

A weather card tells you it'll be 4 °C with light rain. It doesn't tell you whether that
means thick gloves or lobster mitts, or whether to pack rain trousers for the ride home.
Cycling Gear Advisor does, based on **your** gear and rules you can adjust: thin and
thick gloves replace each other, rain trousers come in addition to a jacket, and shoe
covers stay on while the road is still wet.

## Highlights

- **Your own gear:** you add the items you actually own, and the recommendations only
  use those. A starter profile for commuting in everyday clothes gets you going in a
  minute.
- **Your actual rides:** riding right now, your next ride to work and your next ride
  home, each based on the forecast for the hours you're on the road.
- **Pack for the way back:** on the way out you see what to take along if the ride home
  will be colder or wetter.
- **Reasons you can follow:** every item comes with a reason, and safety warnings (ice,
  thunderstorms, strong wind) are kept apart from comfort tips.
- **Honest about data:** a missing or outdated forecast is shown as such, never as
  "dry" or "calm". If the weather source stops working, Home Assistant tells you.
- **Private and predictable:** fixed rules you can adjust instead of AI, no account, no
  cloud service of its own, no telemetry.
- **English and German:** setup, gear names, reasons and hints are translated.

## Requirements

- Home Assistant **2026.11** or newer.
- A weather integration with an **hourly forecast**, for example Met.no, Open-Meteo,
  Tomorrow.io, DWD or Pirate Weather.
- Optional: a wind-gust sensor and a precipitation-type sensor (rain, snow, …) for more
  accurate hints.

> [!IMPORTANT]
> **Rules of thumb, not a safety system.** The recommendations apply your own rules to a
> forecast. They don't assess road conditions, and the absence of a warning doesn't mean
> the roads are safe. Official weather warnings and your own judgement come first.

## Installation

### With HACS (recommended)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=dirrgang&repository=home-assistant-cycling-gear-advisor&category=integration)

Cycling Gear Advisor isn't in the default HACS catalog yet, so it's added as a custom
repository.

1. Select the button above and confirm adding the repository. Or open **HACS**, select
   **⋮ → Custom repositories**, enter
   `https://github.com/dirrgang/home-assistant-cycling-gear-advisor` and choose
   **Integration**.
2. Open **Cycling Gear Advisor** in HACS and select **Download**.
3. Restart Home Assistant.

### Manual installation

Download the
[latest release](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/releases/latest),
copy the `custom_components/cycling_gear_advisor` folder into the `custom_components`
folder of your Home Assistant configuration, and restart Home Assistant.

## Setup

[![Open your Home Assistant instance and start setting up Cycling Gear Advisor.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=cycling_gear_advisor)

1. Go to **Settings → Devices & services → Add integration** and search for
   **Cycling Gear Advisor**.
2. Choose your weather entity and, if you have them, the gust and precipitation-type
   sensors.
3. Set your departure times, how long a ride takes and the days you commute.
4. Start with the **commuter starter profile** or with no gear at all.

**Your gear:** on the integration page, select **Add gear item**, or edit and delete
existing items. For each item you set the body region, the temperatures and kinds of
precipitation it's meant for, and which other items it replaces as a warmer or lighter
alternative. Items can also be marked as waterproof (waterproof boots make shoe covers
unnecessary) or as not carried along (shoes you wear both ways).

**Rules and ride settings:** select **Configure** to change the ride duration, commute
days and thresholds, or to export and import the whole configuration as YAML.

**Departure times:** change them any time with the two departure-time entities, for
example from the dashboard.

If the recommendations don't match how you feel on the bike, the
[calibration guide](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/configuration.md#calibration)
shows which setting to change.

## Dashboard

A ready-made dashboard section that uses only built-in cards is included (the screenshot
above):
[English](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/examples/dashboard-section.yaml) ·
[German](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/examples/dashboard-section.de.yaml).

It shows the departure times at the top and then the next ride: temperature, weather,
safety warnings, the recommended gear as icons and what to take along for the ride
home. The other rides and the reasons for each item are folded away below. Add it to a
*Sections* dashboard and set the two departure-time entities as described at the top
of the file.

## Entities

| Entity | What it shows |
| --- | --- |
| Recommendation now | Gear for riding right now, for the length of one ride |
| Recommendation outbound | Gear for the next ride to work, and what to take along for the ride home |
| Recommendation return | Gear for the next ride home |
| Outbound departure / Return departure | Your departure times, which you can change |
| Last observed precipitation | Diagnostic: when it last rained, for the wet-road estimate (disabled by default) |

The state of a recommendation sensor is the list of recommended items. Its attributes
contain the optional items, reasons, hints, weather values and data quality for your
own cards and automations; the
[entity reference](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/entities.md)
describes every attribute.

## FAQ

<details>
<summary><b>The recommendations don't match how warm or cold I feel.</b></summary>

That's expected at first: everyone feels the cold differently, and the starter profile
is only a starting point. Adjust the temperatures on your gear items, or the wind and
precipitation thresholds under **Configure**. The
[calibration guide](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/configuration.md#calibration)
explains which setting to change for which situation.

</details>

<details>
<summary><b>A ride shows "No hourly forecast yet".</b></summary>

The ride is further ahead than your weather provider's hourly forecast reaches, for
example Monday morning seen on Friday evening with a 24-hour forecast. The
recommendation appears as soon as the forecast covers the ride.

</details>

<details>
<summary><b>What's the difference between "recommended" and "optional"?</b></summary>

**Recommended** items should come along. **Optional** items are worth considering: you
set them as optional for this temperature, rain is possible but not expected, or a
warmer alternative from the same group is already recommended.

</details>

<details>
<summary><b>Does it know about holidays or days off?</b></summary>

No. Commute days are fixed weekdays. The **Recommendation now** sensor works on any day.

</details>

<details>
<summary><b>Does it consider my route or headwind?</b></summary>

No. It uses one weather source, hour by hour, and doesn't know your route or the wind
direction. Short showers between two forecast hours can be missed, and wet roads and
ice are estimates, not measurements.

</details>

<details>
<summary><b>Does it work with °F and mph?</b></summary>

Yes. Texts follow your Home Assistant unit system. The thresholds you set are metric
(°C, km/h, mm/h).

</details>

## Privacy

- The integration doesn't connect to the internet itself. It only reads the weather
  entity and sensors that are already in your Home Assistant.
- There's no account, no telemetry and no analytics. Your gear and settings are stored
  in Home Assistant.
- Diagnostics downloads contain your gear configuration, departure times and the entity
  ids you selected. Check them before sharing.

## Help and contributing

- **Something isn't working?**
  [Open an issue](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/issues/new/choose).
  Never post your location, routes, tokens or unchecked diagnostics.
- **Security issue?** Report it privately as described in
  [SECURITY.md](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/SECURITY.md).
- **How does it work?** See the
  [recommendation logic and limitations](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/recommendation-logic.md),
  the [configuration reference](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/configuration.md)
  and the design decisions ([ADR-001 … ADR-012](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/docs/decisions.md),
  [later records](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/tree/main/docs/decisions)).
- **What's new?** See the
  [changelog](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/CHANGELOG.md)
  and the [releases](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/releases).
- **Want to contribute?** See
  [CONTRIBUTING.md](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/CONTRIBUTING.md).

---

This is a community-maintained project, licensed under the
[MIT License](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/blob/main/LICENSE).
