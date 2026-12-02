"""Differential test: reference Jinja macros vs. the Python engine.

The reference implementation (``fahrrad_bekleidung.jinja``) is rendered with
Home Assistant's real template engine; the Python port gets the same synthetic
inputs and an equivalent configuration converted from the reference macros.
Both results are compared field by field.

The reference template is not part of this repository. Run with::

    CGA_REFERENCE_TEMPLATE=/path/to/fahrrad_bekleidung.jinja mise run parity

Known, intentional deviations (``docs/parity.md``) are excluded from the
generated inputs or mapped explicitly below.
"""

from __future__ import annotations

import json
import os
import random
import shutil
from collections import Counter
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template, async_load_custom_templates

from custom_components.cycling_gear_advisor.engine.config import import_document
from custom_components.cycling_gear_advisor.engine.models import Schedule
from custom_components.cycling_gear_advisor.engine.normalize import RawWeather, normalize
from custom_components.cycling_gear_advisor.engine.recommend import evaluate
from custom_components.cycling_gear_advisor.engine.render import Renderer
from scripts.reference_converter import convert, item_id, render_macros

REFERENCE = os.environ.get("CGA_REFERENCE_TEMPLATE")
pytestmark = pytest.mark.skipif(
    not REFERENCE or not Path(REFERENCE).is_file(),
    reason="set CGA_REFERENCE_TEMPLATE to the reference fahrrad_bekleidung.jinja",
)

TZ = ZoneInfo("Europe/Berlin")
SEED = 20261130
RANDOM_SCENARIOS = 600

STATUS = {
    "ok": "ok",
    "unsicher": "uncertain",
    "keine_daten": "no_data",
    "keine_prognose": "no_forecast",
    "keine_zeit": "no_time",
}
PRECIPITATION = {
    "trocken": "dry",
    "moeglich": "possible",
    "erwartet": "expected",
    "unbekannt": "unknown",
}
CLASSES = {
    "niesel": "drizzle",
    "leicht": "light",
    "maessig": "moderate",
    "stark": "heavy",
    None: None,
}
# The reference's glasses hint for the balaclava is dropped (docs/parity.md).
DROPPED_HINTS = {"brille"}
HINTS = {
    "schnee_eis": "snow_ice",
    "glaette_erhoeht": "ice_likely",
    "glaette_moeglich": "ice_possible",
    "gewitter": "thunderstorm",
    "starkregen": "heavy_rain",
    "sturmboeen": "strong_wind",
    "lueftung": "ventilation",
    "spritzwasser": "spray",
    "kalte_finger": "cold_hands",
    "handschuhe_naesse": "wet_gloves",
    "rueckfahrt_offen": "return_pending",
}
PROBLEMS = {
    "wetter_nicht_verfuegbar": "weather_unavailable",
    "wetter_veraltet": "weather_stale",
    "einheit_unbekannt": "unknown_unit",
    "vorhersage_fehlt": "forecast_missing",
    "ausserhalb_vorhersage": "outside_forecast",
    "vorhersage_unvollstaendig": "forecast_incomplete",
    "niederschlag_unbekannt": "precipitation_unknown",
    "wind_fehlt": "wind_missing",
    "aktuelle_werte_fehlen": "current_values_missing",
    "zeit_ungueltig": "invalid_time",
}
RIDES = {"jetzt": "now", "hinfahrt": "outbound", "rueckfahrt": "return"}
CONDITIONS = [
    "sunny",
    "cloudy",
    "partlycloudy",
    "rainy",
    "pouring",
    "lightning-rainy",
    "lightning",
    "snowy",
    "snowy-rainy",
    "hail",
    "fog",
    "windy",
    "clear-night",
]
PRECIPITATION_TYPES = ["none", "rain", "snow", "freezing_rain", "ice_pellets", "unknown"]
UNITS = {
    "temperature": ["°C", "°C", "°C", "°F", "K"],
    "wind": ["km/h", "km/h", "m/s", "mph", "kn", "ft/s"],
    "precipitation": ["mm", "mm", "mm", "cm", "in"],
}


def _maybe(rng: random.Random, value: Any, missing: float = 0.08) -> Any:
    return None if rng.random() < missing else value


def _scenario(rng: random.Random) -> dict[str, Any]:
    """One synthetic input set (shared by both implementations)."""
    base = datetime(2026, 10, 20, tzinfo=TZ) + timedelta(days=rng.randint(0, 175))
    now = base.replace(hour=rng.randint(0, 23), minute=rng.choice([0, 7, 15, 30, 44, 59]))
    temp_unit = rng.choice(UNITS["temperature"])
    wind_unit = rng.choice(UNITS["wind"])
    rain_unit = rng.choice(UNITS["precipitation"])
    if rng.random() < 0.03:
        wind_unit = "Furlong"  # unknown unit; Beaufort is a known deviation
    base_temp = rng.uniform(-12, 28)

    def temp(c: float) -> float:
        return {"°C": c, "°F": c * 9 / 5 + 32, "K": c + 273.15}[temp_unit]

    def speed(kmh: float) -> float:
        factor = {"km/h": 1, "m/s": 3.6, "mph": 1.609344, "kn": 1.852, "ft/s": 1.09728}
        return kmh / factor.get(wind_unit, 1)

    def amount(mm: float) -> float:
        return mm / {"mm": 1, "cm": 10, "in": 25.4}[rain_unit]

    wet_spell = rng.random() < 0.5
    forecast = []
    start = now.replace(minute=0).astimezone(UTC) + timedelta(hours=rng.choice([0, 0, 0, -1, 1, 3]))
    for i in range(rng.choice([24, 24, 24, 12, 48, 0, 6])):
        if rng.random() < 0.03:
            continue  # gap in the forecast
        t = base_temp + rng.uniform(-4, 4)
        mm = rng.choice([0, 0, 0, 0.05, 0.1, 0.3, 0.5, 1.2, 2.5, 4, 7.6, 12]) if wet_spell else 0
        slot: dict[str, Any] = {
            "datetime": (start + timedelta(hours=i)).isoformat(),
            "temperature": _maybe(rng, round(temp(t), 2), 0.03),
            "precipitation": _maybe(rng, round(amount(mm), 3), 0.06),
            "precipitation_probability": _maybe(
                rng, rng.choice([0, 5, 10, 19, 20, 30, 39, 40, 60, 80, 100]), 0.08
            ),
            "wind_speed": _maybe(rng, round(speed(rng.uniform(0, 55)), 2), 0.05),
            "humidity": _maybe(rng, rng.choice([50, 70, 89, 90, 95]), 0.05),
            "condition": rng.choice(CONDITIONS),
        }
        if rng.random() < 0.3:
            slot["wind_gust_speed"] = round(speed(rng.uniform(10, 80)), 2)
        forecast.append(slot)

    condition = rng.choice([*CONDITIONS, "unavailable"]) if rng.random() < 0.95 else "unknown"
    reported = now - timedelta(minutes=rng.choice([0, 5, 30, 59, 61, 120]))
    outbound = rng.choice([time(6, 0), time(7, 30), time(8, 0), time(9, 15), None])
    return_ = rng.choice([time(16, 0), time(17, 0), time(17, 45), time(18, 30), None])
    last_precipitation = rng.choice(
        [
            None,
            now - timedelta(minutes=30),
            now - timedelta(hours=2),
            now - timedelta(hours=5),
            now + timedelta(hours=1),
        ]
    )
    gust_value = rng.choice(["unknown", "unavailable", 5, 12.5, 15, 20])
    return {
        "now": now,
        "condition": condition,
        "reported_at": _maybe(rng, reported, 0.03),
        "attributes": {
            "temperature": _maybe(rng, round(temp(base_temp), 2), 0.05),
            "temperature_unit": temp_unit,
            "wind_speed": _maybe(rng, round(speed(rng.uniform(0, 50)), 2), 0.05),
            "wind_speed_unit": wind_unit,
            "humidity": _maybe(rng, rng.choice([60, 85, 90, 97]), 0.05),
            "precipitation_unit": rain_unit,
        },
        "gust": (gust_value, rng.choice(["m/s", "km/h"])),
        "precipitation_type": rng.choice(PRECIPITATION_TYPES),
        "forecast": forecast if rng.random() > 0.03 else None,
        "outbound": outbound,
        "return": return_,
        "last_precipitation": last_precipitation,
    }


def _grid() -> list[dict[str, Any]]:
    """Targeted inputs around thresholds (constant weather, Tuesday 06:30)."""
    rng = random.Random(SEED)
    result = []
    now = datetime(2026, 12, 1, 6, 30, tzinfo=TZ)
    for temp in [
        -6,
        -5,
        -0.1,
        0,
        0.1,
        1.9,
        2,
        2.1,
        4.9,
        5,
        5.1,
        7,
        9.9,
        10,
        10.1,
        12,
        15,
        15.1,
        18,
    ]:
        for wind, mm, prob, condition in [
            (10, 0, 0, "cloudy"),
            (24.9, 0, 0, "cloudy"),
            (25, 0, 0, "windy"),
            (39, 0.3, 60, "rainy"),
            (10, 1, 70, "rainy"),
            (10, 4, 30, "cloudy"),
            (10, 10, 90, "pouring"),
            (10, None, None, "cloudy"),
            (10, 0, 60, "snowy"),
        ]:
            start = now.replace(minute=0).astimezone(UTC)
            forecast = [
                {
                    "datetime": (start + timedelta(hours=i)).isoformat(),
                    "temperature": temp,
                    "precipitation": mm,
                    "precipitation_probability": prob,
                    "wind_speed": wind,
                    "humidity": 92,
                    "condition": condition,
                }
                for i in range(24)
            ]
            result.append(
                {
                    "now": now,
                    "condition": condition,
                    "reported_at": now,
                    "attributes": {
                        "temperature": temp,
                        "temperature_unit": "°C",
                        "wind_speed": wind,
                        "wind_speed_unit": "km/h",
                        "humidity": 92,
                        "precipitation_unit": "mm",
                    },
                    "gust": (rng.choice(["unknown", 15]), "m/s"),
                    "precipitation_type": "rain" if mm else "none",
                    "forecast": forecast,
                    "outbound": time(8, 0),
                    "return": time(17, 0),
                    "last_precipitation": None,
                }
            )
    return result


def _reference_input(s: dict[str, Any]) -> dict[str, Any]:
    def hhmm(value: time | None) -> str:
        return value.strftime("%H:%M:%S") if value else "unknown"

    attributes = s["attributes"]
    return {
        "jetzt": s["now"].isoformat(),
        "hinfahrt": hhmm(s["outbound"]),
        "rueckfahrt": hhmm(s["return"]),
        "wetter": {
            "zustand": s["condition"],
            "gemeldet": s["reported_at"].isoformat() if s["reported_at"] else None,
            "temperatur": attributes["temperature"],
            "temperatur_einheit": attributes["temperature_unit"],
            "wind": attributes["wind_speed"],
            "wind_einheit": attributes["wind_speed_unit"],
            "feuchte": attributes["humidity"],
            "niederschlag_einheit": attributes["precipitation_unit"],
        },
        "boeen": {"wert": str(s["gust"][0]), "einheit": s["gust"][1]},
        "niederschlagsart": s["precipitation_type"],
        "vorhersage": s["forecast"],
        "letzter_niederschlag": (
            s["last_precipitation"].isoformat() if s["last_precipitation"] else "unknown"
        ),
    }


def _normalize_reference(ride: str, r: dict[str, Any]) -> dict[str, Any]:
    """Reference result in the new vocabulary."""
    w = r.get("wetter") or {}
    result: dict[str, Any] = {
        "status": STATUS[r["status"]],
        "state": r["zusammenfassung"],
        "window": {"start": r["zeitraum"]["start"], "end": r["zeitraum"]["ende"]},
        "recommended": [item_id(i) for i in r["empfohlen"]],
        "optional": [item_id(i) for i in r["optional"]],
        "reasons": {item_id(i): t for i, t in r["gruende"].items()},
        "hints": [
            (
                HINTS[h["id"]],
                h["kategorie"].replace("sicherheit", "safety").replace("komfort", "comfort"),
            )
            for h in r["hinweise"]
            if h["id"] not in DROPPED_HINTS
        ],
        "problems": [(PROBLEMS[p["id"]], p["text"]) for p in r["daten"]["probleme"]],
        "forecast_hours": r["daten"]["stunden"],
        "weather": {}
        if not w
        else {
            "temperature": w["temperatur"],
            "temperature_max": w["temperatur_max"],
            "temperature_wind_adjusted": w["temperatur_wind"],
            "wind_speed": w["wind_kmh"],
            "wind_gust": w["boeen_kmh"],
            "strong_wind": w["starker_wind"],
            "precipitation": PRECIPITATION[w["niederschlag"]],
            "precipitation_class": CLASSES[w["niederschlag_klasse"]],
            "precipitation_intensity": w["niederschlag_mm_h"],
            "precipitation_probability": w["niederschlag_wahrscheinlichkeit"],
            "wet_road": w["nasse_fahrbahn"],
            "wet_road_estimated": w["nasse_fahrbahn_geschaetzt"],
            "last_precipitation": w["letzter_niederschlag"],
            "humidity": w["feuchte"],
        },
        "trace": [
            (
                v["zeit"],
                v["temperatur"],
                v["niederschlag"],
                v["wahrscheinlichkeit"],
                v["wind"],
                v["zustand"],
                v["messung"],
            )
            for v in w.get("verlauf", [])
        ],
    }
    if ride == "outbound":
        back = r["rueckfahrt"]
        result |= {
            "carry": [item_id(i) for i in r["mitnehmen"]],
            "carry_optional": [item_id(i) for i in r["mitnehmen_optional"]],
            "carry_reasons": {item_id(i): t for i, t in r["gruende_mitnehmen"].items()},
            "return_ride": {
                "start": back["start"],
                "end": back["ende"],
                "status": STATUS[back["status"]],
                "temperature": back["temperatur"],
                "precipitation": PRECIPITATION.get(back["niederschlag"]),
            },
        }
    return result


def _normalize_port(ride: str, state: str, a: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": a["status"],
        "state": state,
        "window": a["window"],
        "recommended": a["recommended"],
        "optional": a["optional"],
        "reasons": {i: v["text"] for i, v in a["reasons"].items()},
        "hints": [(h["id"], h["category"]) for h in a["hints"]],
        "problems": [(p["id"], p["text"]) for p in a["problems"]],
        "forecast_hours": a["data"]["forecast_hours"],
        "weather": a["weather"],
        "trace": [
            (
                v["time"],
                v["temperature"],
                v["precipitation"],
                v["probability"],
                v["wind_speed"],
                v["condition"],
                v["measured"],
            )
            for v in a["forecast"]
        ],
    }
    if ride == "outbound":
        result |= {
            "carry": a["carry"],
            "carry_optional": a["carry_optional"],
            "carry_reasons": {i: v["text"] for i, v in a["carry_reasons"].items()},
            "return_ride": a["return_ride"],
        }
    return result


@pytest.fixture
async def reference(hass: HomeAssistant, tmp_path: Path):
    """Render function for the reference macros in Home Assistant's template engine."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    templates = Path(hass.config.path("custom_templates"))
    templates.mkdir(parents=True, exist_ok=True)
    shutil.copy(REFERENCE or "", templates / "fahrrad_bekleidung.jinja")
    await async_load_custom_templates(hass)
    template = Template(
        "{%- from 'fahrrad_bekleidung.jinja' import fahrrad_auswertung -%}"
        "{{ fahrrad_auswertung(roh) }}",
        hass,
    )

    def render(roh: dict[str, Any]) -> dict[str, Any]:
        return json.loads(template.async_render({"roh": roh}, parse_result=False))

    return render


async def test_reference_parity(reference) -> None:
    """Identical functional results for grid and random inputs."""
    document = import_document(convert(*render_macros(Path(REFERENCE or ""))))
    config = document.config
    assert document.schedule is not None
    rng = random.Random(SEED)
    scenarios = _grid() + [_scenario(rng) for _ in range(RANDOM_SCENARIOS)]
    renderer = Renderer(config, "de", TZ)
    mismatches: list[str] = []
    seen: Counter[str] = Counter()
    for index, scenario in enumerate(scenarios):
        expected = reference(_reference_input(scenario))
        raw = RawWeather(
            now=scenario["now"],
            condition=scenario["condition"],
            reported_at=scenario["reported_at"],
            attributes=scenario["attributes"],
            forecast=scenario["forecast"],
            gust_value=scenario["gust"][0],
            gust_unit=scenario["gust"][1],
            precipitation_type=scenario["precipitation_type"],
            last_precipitation=scenario["last_precipitation"],
        )
        schedule = Schedule(
            scenario["outbound"],
            scenario["return"],
            document.schedule.duration,
            document.schedule.commute_days,
        )
        evaluation = evaluate(config, schedule, normalize(raw, config.rules))
        for ref_name, ride in RIDES.items():
            port = evaluation.ride(ride)  # type: ignore[arg-type]
            got = _normalize_port(ride, renderer.summary(port), renderer.attributes(port))
            want = _normalize_reference(ride, expected[ref_name])
            seen.update([f"status:{want['status']}", *(f"hint:{h}" for h, _ in want["hints"])])
            seen.update(f"problem:{p}" for p, _ in want["problems"])
            seen.update(f"carry:{ride}" for _ in want.get("carry", []))
            for key in want:
                if got[key] != want[key]:
                    mismatches.append(f"#{index} {ride}.{key}: port={got[key]!r} ref={want[key]!r}")
        last = evaluation.last_precipitation
        if (last.astimezone(TZ).isoformat() if last else None) != expected["letzter_niederschlag"]:
            mismatches.append(f"#{index} last_precipitation")
    by_field = Counter(m.split(" ")[1].split(":")[0] for m in mismatches)
    total = len(scenarios)
    print(f"compared {total} scenarios x 3 rides, {len(mismatches)} mismatches {dict(by_field)}")
    print(dict(sorted(seen.items())))
    assert not mismatches, "\n".join(mismatches[:15])
    # The generated inputs must exercise every status, hint and problem.
    expected_keys = {f"status:{s}" for s in STATUS.values()}
    expected_keys |= {f"hint:{h}" for h in HINTS.values()}
    expected_keys |= {f"problem:{p}" for p in PROBLEMS.values()} | {"carry:outbound"}
    assert expected_keys <= set(seen), sorted(expected_keys - set(seen))
