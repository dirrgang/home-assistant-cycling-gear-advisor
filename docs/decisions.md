# Architecture decisions

> **Frozen at ADR-012.** New decisions are separate files in
> [`decisions/`](decisions/README.md); see
> [2026-12-12-dated-decision-records](decisions/2026-12-12-dated-decision-records.md).
> The records below stay unchanged and keep their ids.

Short records of decisions that shape the code. Newest last; superseded decisions
stay with a note.

## ADR-001 · Custom integration with a Home Assistant independent engine

- **Context:** The predecessor (private configuration, decision DEC-042 there) used
  Jinja macros, a template package and input helpers. It worked, but configuration
  meant editing macro files, it could not be shared, and tests needed an emulated
  template environment.
- **Decision:** A config-flow based custom integration. All recommendation logic is
  plain, typed Python in `engine/` (dataclasses, enums) that receives time, weather,
  inventory and rules as arguments and never imports Home Assistant (enforced by
  `tests/test_project.py`). The HA layer collects inputs, runs the engine and exposes
  entities.
- **Consequences:** Behaviour is testable without Home Assistant; the HA layer stays
  thin. No runtime requirements, no rule engine.

## ADR-002 · Related projects evaluated, none reused

Checked on 2026-11-30 (starting from DEC-042):

| Project | State | Why not used |
| --- | --- | --- |
| [Athletic Layer](https://github.com/HAEdwin/homeassistant-athletic_layer) | Active (v1.6.2, Nov 2026), no license | Generic running clothing instead of an own inventory, fixed thresholds, feels-like temperature plus activity correction (double counting of airflow), own Open-Meteo requests. |
| [Weather Equipment Guide Card](https://github.com/hheimbuerger/lovelace-weather-equipment-guide-card) | Proof of concept (Dec 2024), MIT | Frontend card with simple temperature/probability rules only; no ride windows, alternatives or carry logic. |
| [hass-weather-clothing](https://github.com/duncanvanzyl/hass-weather-clothing) | Unmaintained since 2023, no license | Reads the forecast attribute removed in HA 2024.3. |

No code was taken from these projects.

## ADR-003 · Gear items as config subentries, bulk changes via YAML

- **Context:** Inventories have about 5–20 items with nested rules; a single options
  form would be unmanageable.
- **Decision:** One config subentry per item (add/edit forms, native delete), with
  form sections for temperature zones (object selector list), precipitation levels and
  alternatives. Options hold ride settings and thresholds in collapsible sections.
  A validated YAML/JSON export/import covers backups, sharing and migration.
- **Consequences:** Native UI without a custom frontend. Item ids are derived from the
  name once and stay stable.

## ADR-004 · Coordinator with event-driven refresh and no update listener

- **Decision:** A `DataUpdateCoordinator` (15 min interval, 2 min while no forecast is
  available) also refreshes on weather condition/precipitation-type state changes,
  once after Home Assistant has started, at the end of the next ride, on
  departure time changes and on `config_entry_changed` signals that actually change
  options or subentries. It reads options and subentries on every refresh, so option
  and gear changes need no reload. The entry registers **no update listener**:
  Home Assistant forbids subentry reconfigure reloads with update listeners and turns
  the corresponding reconfigure warning into an error in 2026.12.
- **Consequences:** Gear and option changes apply within the debouncer cooldown
  (≤ 10 s); reconfiguring the weather sources reloads the entry.
- **Note (2026-12-12):** The regular refresh runs at the quarter hours of the clock
  instead of 15 minutes after the previous refresh, as in the reference; otherwise the
  "now" window still contained the past hour for up to 15 minutes after a full hour.

## ADR-005 · Hourly forecast via `weather.get_forecasts`, no daily fallback

- **Decision:** Use the official action with `type: hourly` (the provider's cached
  forecast; no own API access). Weather entities without hourly forecasts are rejected
  in the config flow; rides outside the hourly horizon report `no_forecast`.
- **Rationale:** Daily minima/maxima do not describe a 30-minute ride window.

## ADR-006 · Departure times as `time` entities with coordinator-owned persistence

- **Decision:** Two `time` entities; values live in the coordinator and are stored with
  the last observed precipitation in a per-entry `Store`. The config flow only sets
  initial values.
- **Rationale:** Changing a departure time is an everyday action and must not require
  reconfiguration. A single store avoids ordering problems between entity restore and
  the first refresh, and is deleted with the entry.

## ADR-007 · Localization

- **Decision:** Fixed strings (flows, entity names, selector options, exception) use
  Home Assistant translation files (`translations/en.json`, `de.json`). Reasons, hints,
  problems and state texts are composed at runtime from parameters; they are rendered
  in the Home Assistant language from Python catalogs (`engine/messages.py`), with
  English fallback. Every text has a machine-readable id/code next to it.
- **Rationale:** HA translations cannot express parameterized runtime texts for
  attributes, and unknown top-level keys in translation files fail hassfest.

## ADR-008 · Metric units and a versioned attribute schema

- **Decision:** The engine, thresholds and attributes use °C, km/h, mm/h and %;
  weather units are converted on input. Attributes carry `schema_version: 1`. Bulky or
  volatile attributes (`forecast`, `data`, `gear`, `schema_version`) are excluded from
  the recorder.
- **Consequences:** Users of imperial units see metric values in attributes and
  thresholds (documented limitation). Texts (reasons, hints) are converted for display
  only: with the US customary unit system they show °F, mph and in/h (rendered in
  `engine/messages.py`; the attribute values and the schema version are unchanged).

## ADR-009 · Behaviour parity verified by differential testing

- **Decision:** The reference test suite is ported; additionally a differential test
  renders the original macros with Home Assistant's real template engine and compares
  all functional outputs with the engine for 771 deterministic synthetic scenarios.
  The reference is not part of this repository; the test runs when
  `CGA_REFERENCE_TEMPLATE` points to it. Intentional deviations: [parity](parity.md).

## ADR-010 · Distribution and validation

- **Decision:** One integration per repository in `custom_components/cycling_gear_advisor`,
  `hacs.json`, brand images in the integration's `brand/` folder (supported since HA
  2026.3), manifest `categories` (`weather_alerts`, `vehicles_transport.bikes_scooters`).
  CI runs Ruff, strict mypy and pytest via `mise run check`, plus hassfest and the HACS
  action. Since HA 2026.11 the Marketplace (built-in HACS) installs custom repositories
  via a link.
- **Minimum version 2026.11** (since 2026-12-02, before the first release): the gear-item
  form uses the selector field translations with `overview_label` (new in 2026.11) to
  list temperature zones with their bounds. The pytest harness (`pytest-homeassistant`)
  runs on 2026.11 or newer; the smoke test runs against 2026.11.
- **Open:** Inclusion in the default catalog requires a public repository, releases and
  a review by the catalog maintainers.

## ADR-011 · Multiple independent entries

- **Decision:** Allowed (no single-instance restriction). Each entry has its own
  weather source, schedule, inventory and storage; there is no shared state.

## ADR-012 · Repair issue for the weather source

- **Context:** A removed or renamed weather entity, or one that stops providing hourly
  forecasts, only showed up as `no_data`/`no_forecast` in the attributes.
- **Decision:** The coordinator raises one fixable issue per entry
  (`weather_source_<entry_id>`; translation key `weather_entity_missing` or
  `no_hourly_forecast`) once the problem has lasted for an hour, and deletes it as soon
  as a refresh gets a forecast again, or when the entry is unloaded or removed. The
  fix flow shows the reconfigure form (shared schema and validation), updates the
  entry data and reloads it.
- **Rationale:** The delay keeps startup and short provider outages out of the repairs
  list (they stay visible as data-quality problems). A form in the repair flow is
  self-contained; handing over to the reconfigure flow via `next_flow` is not used by
  any core repair flow yet.
