# Parity with the predecessor and migration

The functional reference is the Jinja implementation in the author's private Home
Assistant configuration (template macros `custom_templates/fahrrad_bekleidung.jinja`,
package `packages/fahrrad_bekleidung.yaml`, decision DEC-042 there), at commit
`bc54e7e` of its feature branch – on 2026-11-30 the change was not merged yet and its
branch contained the current main branch, so that commit is the authoritative state.
The reference files are not part of this repository.

## Reference tests

| Reference test class | Kind | Here |
| --- | --- | --- |
| `TemperaturTests`, `WindTests`, `NiederschlagTests`, `HinweisTests`, `ZeitraumTests`, `DatenqualitaetTests` | Functional requirements | Ported 1:1 to `tests/engine/test_reference_behaviour.py` (German profile, so the German texts are asserted). |
| `KonsistenzTests` | Functional (sweep −15…30 °C) / configuration completeness | Sweep ported; completeness adapted to the starter profile. |
| `PackageTests` | Home Assistant package (triggers, `continue_on_error`, unique ids, no `initial:`) | Replaced by integration tests (`tests/integration/test_setup.py`): triggers, persistence, failed forecast. |
| `KartenTests` | Dashboard card in strict mode | Replaced by `tests/integration/test_dashboard_example.py`. |
| Template emulation (`environment()`) | Jinja-specific | Not needed; the differential test uses Home Assistant's real template engine. |
| Entity ids of the private installation, location, item names | Personal configuration | Not adopted; the weather provider (there: Tomorrow.io) is a configurable choice. |

## Differential test

`tests/differential/test_reference_parity.py` renders `fahrrad_auswertung` with Home
Assistant's template engine (the HA version locked by the test harness in `uv.lock`;
the last full run with the reference used 2026.10.4) and compares, per
ride: status, state text, window, recommended/optional items, German reason texts,
hint ids and categories, problem ids and texts, all weather values, the hourly trace,
carry lists and texts, the return summary and the remembered precipitation. Inputs:
171 threshold grid cases plus 600 seeded random scenarios (units, gaps, stale data,
missing values, DST period, all conditions). The configuration is converted from the
reference macros with `scripts/reference_converter.py`.

Result on 2026-11-30: **771 scenarios × 3 rides, 0 mismatches**; every status, hint
and problem id occurs. Run it with:

```bash
CGA_REFERENCE_TEMPLATE=/path/to/custom_templates/fahrrad_bekleidung.jinja mise run parity
```

## Intentional deviations

Each is covered by a test in `tests/engine/test_edge_cases.py` unless noted.

| Deviation | Reason |
| --- | --- |
| Item-specific hints are generalized: *ventilation* for rain gear worn for temperature while dry (was: rain jacket), *cold hands* for hand items with a warmer optional alternative (was: thick gloves + lobster), *wet gloves* for any recommended hand item. | Inventory is user-defined; for the reference inventory the triggers are identical (differential test). |
| No glasses hint for the balaclava: neither the commuter profile nor the reference converter set an item note. Item notes remain available for own items (`item_note`). | Everyday knowledge for glasses wearers and hardly actionable; it only added noise (`test_comfort_hints_only_when_needed`, `test_item_note_of_a_user_item`). |
| Wet-road level per item (was: shoe covers only). | Generalization; identical for the reference inventory. |
| Ice hints say "estimate"; the ventilation hint names the items. | Requirement to mark estimates; generic inventory. |
| Beaufort is converted (HA's formula) instead of being an unknown unit. | Home Assistant allows Beaufort for weather entities. |
| Forecast values are read in the units the weather entity converts them to when requested (its own unit choice, else the unit system), not in the units of its state. | After a change of the unit system the state keeps the old units until the weather integration writes it again; reading °F as °C gave wrong recommendations (`test_forecast_units_differ_from_state_units`, `test_unit_system_change_before_weather_update`). |
| Unknown precipitation-type values are reported as a problem (`unknown_precipitation_type`) instead of being ignored silently. | Unknown data must not look like "dry". |
| Gusts fall back to the weather entity's `wind_gust_speed` when no gust sensor is configured or it is unavailable. | Tomorrow.io is no longer required. |
| Booleans are not accepted as numbers. | Input hardening (HA's `is_number` accepts `true` as 1). |
| The paired return ride is on the next day when the return time is not after the departure. | Night shifts; identical for day commutes. |
| The state is cut to 255 characters with "…". | A longer state would be rejected by Home Assistant. |
| English ids and attribute names (`recommended` instead of `empfohlen`, …). | Language-independent schema. |
| Texts follow the Home Assistant unit system (°F, mph, in/h for US customary); attribute values stay metric. | Readable texts for imperial users; identical for metric (`test_us_customary_texts`). |

## Migration from the template implementation

This is a guide for a later, separate change of the productive configuration; nothing
has been changed there.

1. Install the integration and add an entry named e.g. "Fahrrad" with the same weather
   entity, the gust sensor and the precipitation-type sensor; choose the empty profile.
2. Convert the calibrated macros and import them (*Configure → Import configuration*):

   ```bash
   uv run python scripts/reference_converter.py /config/custom_templates/fahrrad_bekleidung.jinja
   ```

3. Set the departure times from `input_datetime.fahrrad_hinfahrt` / `_rueckfahrt` on the
   new `time` entities.
4. Run both implementations in parallel for a few days and compare the sensors.
5. Replace the dashboard section with `examples/dashboard-section.de.yaml` (badges
   `time.fahrrad_abfahrt_hinfahrt` / `_ruckfahrt`) – then remove `packages/fahrrad_bekleidung.yaml`,
   `custom_templates/fahrrad_bekleidung.jinja`, reload, and delete the orphaned entities.

| Reference | Integration (German entity ids for an entry named "Fahrrad") |
| --- | --- |
| `sensor.fahrrad_bekleidung_jetzt` | `sensor.fahrrad_empfehlung_jetzt` |
| `sensor.fahrrad_bekleidung_hinfahrt` | `sensor.fahrrad_empfehlung_hinfahrt` |
| `sensor.fahrrad_bekleidung_rueckfahrt` | `sensor.fahrrad_empfehlung_ruckfahrt` |
| `sensor.fahrrad_letzter_niederschlag` | `sensor.fahrrad_zuletzt_beobachteter_niederschlag` (disabled by default) |
| `input_datetime.fahrrad_hinfahrt` / `_rueckfahrt` | `time.fahrrad_abfahrt_hinfahrt` / `time.fahrrad_abfahrt_ruckfahrt` |
| Attributes `empfohlen`, `optional`, `mitnehmen`, `mitnehmen_optional`, `gruende`, `gruende_mitnehmen`, `rueckfahrt`, `hinweise`, `wetter`, `daten` | `recommended`, `optional`, `carry`, `carry_optional`, `reasons[].text`, `carry_reasons[].text`, `return_ride`, `hints`, `weather`, `problems`/`data` |
| Status `unsicher`, `keine_daten`, `keine_prognose`, `keine_zeit` | `uncertain`, `no_data`, `no_forecast`, `no_time` |

Item ids are mapped by the converter (`handschuhe_duenn` → `gloves_thin`, …, `buff` →
`neck_gaiter`); the remembered precipitation starts empty.
