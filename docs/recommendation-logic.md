# Recommendation logic

The logic is deterministic: the same weather, time and configuration always give the
same result. It lives in `custom_components/cycling_gear_advisor/engine/` and does not
depend on Home Assistant.

## Data

- **Current values** (temperature, wind, gusts, humidity, condition, precipitation
  type) are used only for the *now* ride and only while the weather entity reported
  within `max_age_min`.
- **Hourly forecast**: each slot covers `[start, start + 1 h)`. A ride uses all slots
  that overlap its window – never daily minima or maxima. A window is *covered* when
  contiguous slots span it completely; otherwise the result is `uncertain`.
- Missing values stay missing. Missing precipitation (unless the probability is below
  the "possible" threshold) makes precipitation `unknown`, not `dry`.

## Per ride

1. **Weather of the window**: lowest temperature `T`, highest mean wind `W`, gust,
   humidity, precipitation intensity and probability.
2. **Precipitation** per hour: class by intensity; with probability ≥ *likely* the hour
   is *expected* (at least drizzle), ≥ *possible* it is *possible*, below that it does
   not count. Without probability the intensity alone counts. While it is raining now
   (condition or precipitation type), the running hour counts as expected regardless
   of probability; `pouring` counts as heavy.
3. **Wet road (estimate)**: precipitation (expected or without probability, ≥ drizzle)
   that ended at most `wet_road_hours` before the start, from the forecast or from the
   last *observed* precipitation (persisted across restarts).
4. **Per item** – the strongest applicable level wins:
   - temperature zones with `T`, or `T − correction` if `W ≥ threshold` and the item's
     region is wind-sensitive (no wind chill on top: the zones already include the
     airflow of riding);
   - precipitation *expected*: the item's level for that class;
   - precipitation *possible*: *optional* if the item's level for that class is
     *recommended*;
   - precipitation *unknown*: *optional* for items recommended at light rain;
   - wet road (estimate, no rain expected): the item's wet-road level.
   - outbound ride, item not *carriable*: the item's level on the paired return ride,
     if that ride has a usable status (the item is worn for both rides).
5. **Alternatives**: per group, only the warmest *recommended* item stays recommended;
   the others become optional ("warmer/lighter alternative to …").
   **Waterproof**: if a *waterproof* item is recommended, the other items of its body
   region lose their precipitation and wet-road reasons; an item whose level drops is
   named in the waterproof item's reason.
6. **Hints** (see [entities](entities.md#hint-ids)).
7. **Status**: `no_forecast` for a future ride without any forecast slot,
   `no_data` without any temperature, `uncertain` if any problem was found or the window
   is not fully covered, otherwise `ok`.

## Carry for the return ride

Evaluated on the outbound ride for the return ride of the same day (next day if the
return time is not after the departure). If both rides have a usable status:

- recommended on the return, not recommended on the way out → **carry**, unless a
  warmer item of the same group is worn anyway, then **carry optional** ("warmer
  return ride");
- optional on the return, not used on the way out and nothing of its group worn →
  **carry optional**.

Otherwise the outbound ride gets the hint `return_pending`.

Items that are not carriable are never carried (they were already chosen for the way
out). If a waterproof item is worn on the way out, other items of its body region are
not carried for precipitation or a wet road.

## Limitations

- One weather source, hourly resolution: short showers are smoothed; forecast gusts
  are used when the provider supplies them.
- No route and no direction: head- and tailwind are not distinguished.
- Commute days do not know holidays or vacations.
- Wet roads and ice are estimates without road sensors; before the first observed
  precipitation after setup only the forecast counts.
- Waterproofness is only known if an item is marked *waterproof*; otherwise wet gloves
  are only a hint.
- Thresholds and attribute values are metric (°C, km/h, mm/h) regardless of the Home
  Assistant unit system; the weather entity's units are converted on input and texts
  are shown in the unit system. With US customary units Home Assistant rounds forecast
  precipitation to 0.01 in, so drizzle below about 0.13 mm/h arrives as 0 (only its
  probability counts) unless the weather entity is set to millimetres.
- Rides beyond the provider's hourly horizon (e.g. Monday morning seen on Friday
  evening with a 24 h forecast) get `no_forecast`.
- The rules are personal rules of thumb, not a thermophysiological model. They do not
  assess road safety, and the absence of a warning does not mean that roads are safe.
  Follow official weather warnings.
