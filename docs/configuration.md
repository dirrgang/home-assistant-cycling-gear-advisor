# Configuration

Everything is configured in the Home Assistant UI. The configuration has four parts:

| Part | Where | Stored in |
| --- | --- | --- |
| Weather sources | Setup, later *Reconfigure* | config entry `data` |
| Ride duration, commute days, rule thresholds | *Configure* (options) | config entry `options` |
| Gear inventory | *Add gear item* / edit / delete on the integration page | one config subentry per item |
| Departure times | `time` entities | integration storage (`.storage/cycling_gear_advisor.<entry_id>`) |

Several advisors (e.g. two riders, or two routes with different weather entities) can
be set up independently.

## Weather sources

| Field | Notes |
| --- | --- |
| Weather entity | Required; must support hourly forecasts. Current condition, temperature, wind, gusts (if provided) and humidity are read from its state; the hourly forecast via `weather.get_forecasts`. |
| Wind gust sensor | Optional sensor with a speed unit. Takes precedence over gusts of the weather entity. |
| Precipitation type sensor | Optional. Recognized values: `none`, `dry`, `rain`, `drizzle`, `snow`, `sleet`, `freezing_rain`, `freezing_drizzle`, `ice_pellets`, `hail`, `graupel`, `mixed` (case-insensitive). Other values are reported as a data problem and ignored. |

Units of the weather entity are converted: °C/°F/K, km/h, m/s, mph, kn, ft/s and
Beaufort, mm/cm/in (current values in the units of its state, the forecast in the
units the entity currently converts to, so a change of the unit system is safe).
Internally and in attributes everything is °C, km/h, mm/h and %; thresholds and
temperature zones are entered in these units as well. Reasons and hints are shown in
the Home Assistant unit system (°F, mph, in/h for US customary).

If the weather entity no longer exists (removed or renamed) or provides no hourly
forecast for over an hour, a repair issue appears under *Settings → System → Repairs*
(*Weather entity not found* is an error, *No hourly forecast* a warning). Its fix
opens the weather source form; saving reloads the advisor. The issue disappears by
itself once the source works again. Shorter gaps, e.g. while Home Assistant starts,
only show up as data-quality problems in the recommendation attributes.

## Ride settings

| Option | Default | Notes |
| --- | --- | --- |
| Departure times | 07:30, 17:00 | Initial values; afterwards the `time` entities are authoritative. |
| Ride duration | 30 min | Window = departure … departure + duration. |
| Commute days | Mon–Fri | ISO weekdays. Holidays and vacations are not considered. |

## Gear items

Each item is a subentry with these fields (stored with the keys in brackets):

| Field | Meaning |
| --- | --- |
| Name (`name`), short name (`short_name`), icon (`icon`) | Display only. The id (`id`) is derived from the name when the item is created and never changes. *Rename* in the item's ⋮ menu changes the name as well (up to 100 characters); the short name stays. |
| Body region (`region`) | `hands`, `head_neck`, `torso`, `legs`, `feet`, `other`. Display order, wind correction and hand-related hints use it. |
| Enabled (`enabled`) | Disabled items are ignored without losing their rules. |
| Note (`note`) | Optional comfort hint shown while the item is recommended (e.g. "charge the batteries"). |
| Temperature zones (`temperature`) | List of `{level, above, up_to}` (°C); the form lists each zone with level and bounds, e.g. *Recommended · above 0 °C · up to 5 °C*. A zone applies when `above < T ≤ up_to`; an empty bound is open. On a shared boundary the colder zone wins. Overlapping zones: the stronger level wins. |
| Precipitation levels (`precipitation`) | Level per class `drizzle`, `light`, `moderate`, `heavy`. |
| Wet road (`wet_road`) | Level when the road is estimated to be wet but no rain is expected (e.g. shoe covers). |
| Alternative group (`group`), warmth (`warmth`) | Items in the same group replace each other; at most one is recommended – the warmest one that applies – the others become optional alternatives. Items without a group add to others. |
| Waterproof (`waterproof`) | Default off. While the item is recommended, other items of its body region are not recommended merely because of precipitation or a wet road (e.g. no shoe covers over waterproof boots); its reason names them. A temperature-based level of those items stays. Waterproof gloves also suppress the wet-gloves hint. |
| Can be carried (`carriable`) | Default on. Turn it off for items that are not taken along, such as shoes: on the outbound ride the item gets the stronger level of the outbound and the return ride, and it never appears in the carry lists. |

Levels are `none`, `optional` and `recommended`.

### Starter profile "commuter"

Derived from the calibrated predecessor implementation for a 20–30 minute commute at
moderate pace on top of everyday clothes. It is a starting point, not a general
recommendation.

| Item (id) | Group/warmth | > 15 °C | 10–15 | 5–10 | 0–5 | ≤ 0 | Precipitation (drizzle/light/moderate/heavy) | Wet road |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Thin gloves (`gloves_thin`) | gloves/1 | optional | recommended | – | – | – | – | – |
| Thick gloves (`gloves_thick`) | gloves/2 | – | – | recommended | optional | – | – | – |
| Lobster mitts (`gloves_lobster`) | gloves/3 | – | – | optional | recommended | recommended | – | – |
| Neck gaiter (`neck_gaiter`) | head/1 | – | optional | recommended | optional | – | – | – |
| Balaclava (`balaclava`) | head/2 | – | – | optional | recommended | recommended | – | – |
| Helmet cover (`helmet_cover`) | – | – | – | – | – | – | opt/opt/rec/rec | – |
| Rain jacket (`rain_jacket`) | – | – | optional | recommended | recommended | recommended | rec/rec/rec/rec | – |
| Rain trousers (`rain_trousers`) | – | – | – | – | optional | recommended | opt/rec/rec/rec | – |
| Shoe covers (`shoe_covers`) | – | – | – | – | – | – | opt/rec/rec/rec | recommended |

Ranges are `above < T ≤ up_to` (e.g. "5–10" is 5 < T ≤ 10). The profile sets no notes.

### Example: shoes instead of shoe covers

For a commute in everyday shoes, add the shoes as alternatives of one group and turn
off *Can be carried* for both. The bounds are a starting point for calibration:

| Item | Group/warmth | Temperature | Precipitation (light/moderate/heavy) | Waterproof |
| --- | --- | --- | --- | --- |
| Leather shoes | shoes/1 | recommended above 5 °C | – | no |
| Waterproof winter boots | shoes/2 | recommended up to 5 °C | recommended | yes |

The boots then win in the cold and in rain, and shoe covers drop out while the boots
are recommended. If the return ride is colder or wet, the boots are already chosen for
the way out. Without precipitation levels on the boots, mild rain gives leather shoes
plus shoe covers instead.

## Rule thresholds (options)

| Section | Option | Default | Meaning |
| --- | --- | --- | --- |
| Precipitation | `drizzle_mm_h`, `light_mm_h`, `moderate_mm_h`, `heavy_mm_h` | 0.1, 0.5, 2.5, 7.6 | Lower bounds of the hourly classes (must increase). |
| | `likely_probability` | 40 % | From here an hour counts as precipitation *expected* (at least drizzle). |
| | `possible_probability` | 20 % | From here as *possible*: precipitation levels are weakened by one step. |
| Wind | `threshold_kmh` | 25 | Mean wind from which the correction applies. |
| | `correction_k` | 3 K | Decision temperature is lowered by this for wind-sensitive regions. |
| | `regions` | hands, head_neck | Wind-sensitive body regions. |
| | `gust_warning_kmh`, `warning_kmh` | 50, 39 | Safety hint for gusts / mean wind. |
| Road | `wet_road_hours` | 3 h | Road counts as wet this long after expected or observed precipitation. |
| | `ice_max_temperature_c` | 2 °C | Ice hints up to this temperature. |
| | `ice_humidity_min` | 90 % | At or below 0 °C this humidity counts as moist for the ice hint. |
| | `wet_gloves_max_temperature_c` | 10 °C | Wet-gloves hint when rain is expected up to this temperature. |
| Data | `max_age_min` | 60 min | Older current values are ignored; the recommendation becomes *uncertain*. |

## Import and export

*Configure → Export configuration* shows a YAML document; *Import configuration*
replaces ride duration, commute days, rules and **all** gear items with a pasted
document (YAML or JSON). Departure times are not part of it. Example:

```yaml
version: 1
schedule:
  duration_min: 25
  commute_days: [1, 2, 3, 4, 5]
rules:
  precipitation: {drizzle_mm_h: 0.1, light_mm_h: 0.5, moderate_mm_h: 2.5, heavy_mm_h: 7.6,
                  likely_probability: 40, possible_probability: 20}
  wind: {threshold_kmh: 25, correction_k: 3, regions: [hands, head_neck],
         gust_warning_kmh: 50, warning_kmh: 39}
  road: {wet_road_hours: 3, ice_max_temperature_c: 2, ice_humidity_min: 90,
         wet_gloves_max_temperature_c: 10}
  data: {max_age_min: 60}
inventory:
  - id: rain_cape
    name: Rain cape
    short_name: Cape
    icon: mdi:weather-pouring
    region: torso
    group: null
    warmth: 0
    temperature: [{level: optional, up_to: 8}]
    precipitation: {drizzle: optional, light: recommended, moderate: recommended, heavy: recommended}
    wet_road: none
    note: null
    enabled: true
    waterproof: false
    carriable: true
```

The document is validated completely before anything is changed; errors name the
offending field.

## Versioning and migration

- The config entry has version **1.2** (1.2 added `waterproof` and `carriable` to the
  gear items; the migration stores their defaults). Compatible additions increase the minor
  version and get a step in `async_migrate_entry`; breaking changes increase the major
  version. A configuration from a newer major version is refused (downgrade) instead
  of being guessed.
- The import/export document has its own `version` (currently 1). Fields added later
  with a default may be missing; older documents still import.
- The attribute schema of the entities has `schema_version` (currently 1), see
  [entities](entities.md).

## Calibration

1. After a ride, note what was too cold, too warm or wet.
2. Compare with the recommendation in the history: the sensors record `window`,
   `weather`, `recommended`, `optional`, `reasons` and `hints`.
3. Shift the relevant temperature zone of the item by 1–2 K, or adjust a threshold
   in the options. Change one thing at a time and observe a few rides.
4. Keep a backup with *Export configuration*.

## Removal

Delete the integration entry under *Settings → Devices & services*. Its entities,
device, gear items and stored departure times are removed with it. Remove the
dashboard section manually; uninstall the files via Marketplace/HACS or delete
`custom_components/cycling_gear_advisor`.
