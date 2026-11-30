"""Convert the reference Jinja configuration into an import document.

The predecessor of this integration kept configuration, inventory and rules
in ``custom_templates/fahrrad_bekleidung.jinja`` (macros
``fahrrad_konfiguration()`` and ``fahrrad_ausruestung()``, both returning JSON).
This script renders those two macros and prints a YAML document that can be
pasted into the integration's options ("Import configuration").

Usage::

    uv run python scripts/reference_converter.py path/to/fahrrad_bekleidung.jinja

The ``convert`` function is also used by the differential parity test.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

# Stable ids of the reference inventory and their counterparts here.
ITEM_IDS: dict[str, str] = {
    "handschuhe_duenn": "gloves_thin",
    "handschuhe_dick": "gloves_thick",
    "handschuhe_lobster": "gloves_lobster",
    "buff": "neck_gaiter",
    "balaclava": "balaclava",
    "helmueberzieher": "helmet_cover",
    "regenjacke": "rain_jacket",
    "regenhose": "rain_trousers",
    "schuhueberzieher": "shoe_covers",
}
REGIONS: dict[str, str] = {
    "haende": "hands",
    "kopf_hals": "head_neck",
    "oberkoerper": "torso",
    "beine": "legs",
    "fuesse": "feet",
}
LEVELS: dict[str, str] = {"empfohlen": "recommended", "optional": "optional", "nicht": "none"}
CLASSES = ("drizzle", "light", "moderate", "heavy")
# Hints that the reference hard-coded for specific items become item notes.
NOTES: dict[str, str] = {"balaclava": "Brille kann beschlagen – Atemluft nach unten lenken"}
GROUPS: dict[str, str] = {"handschuhe": "gloves", "kopf": "head"}


def item_id(reference_id: str) -> str:
    """New id for a reference id (unknown ids are kept)."""
    return ITEM_IDS.get(reference_id, reference_id)


def convert(konfiguration: dict[str, Any], ausruestung: dict[str, Any]) -> dict[str, Any]:
    """Import document (``engine.config`` format) from the two reference macros."""
    k = konfiguration
    n = k["niederschlag"]
    wind = k["wind"]
    inventory = []
    for ref_id, gi in ausruestung["gegenstaende"].items():
        zones = [
            {
                "level": LEVELS[stufe],
                **({"above": above} if above is not None else {}),
                **({"up_to": up_to} if up_to is not None else {}),
            }
            for stufe, above, up_to in k["temperatur"].get(ref_id, [])
        ]
        rain = k["regen"].get(ref_id)
        precipitation = (
            {klass: LEVELS[level] for klass, level in zip(CLASSES, rain, strict=True)}
            if rain
            else dict.fromkeys(CLASSES, "none")
        )
        wet_road = (
            LEVELS[k["nasse_fahrbahn"]["schuhueberzieher"]]
            if ref_id == "schuhueberzieher"
            else "none"
        )
        inventory.append(
            {
                "id": item_id(ref_id),
                "name": gi["name"],
                "short_name": gi.get("kurz"),
                "icon": gi.get("icon"),
                "region": REGIONS[gi["bereich"]],
                "group": GROUPS.get(gi["gruppe"], gi["gruppe"]) if gi.get("gruppe") else None,
                "warmth": gi.get("waerme", 0),
                "temperature": zones,
                "precipitation": precipitation,
                "wet_road": wet_road,
                "note": NOTES.get(ref_id),
                "enabled": True,
            }
        )
    return {
        "version": 1,
        "schedule": {
            "duration_min": k["fahrtdauer_min"],
            "commute_days": list(k["arbeitstage"]),
        },
        "rules": {
            "precipitation": {
                "drizzle_mm_h": n["niesel_mm_h"],
                "light_mm_h": n["leicht_mm_h"],
                "moderate_mm_h": n["maessig_mm_h"],
                "heavy_mm_h": n["stark_mm_h"],
                "likely_probability": n["wahrscheinlich_ab"],
                "possible_probability": n["moeglich_ab"],
            },
            "wind": {
                "threshold_kmh": wind["grenze_kmh"],
                "correction_k": wind["korrektur_k"],
                "gust_warning_kmh": wind["boeen_warnung_kmh"],
                "warning_kmh": wind["mittel_warnung_kmh"],
                "regions": [REGIONS[r] for r in wind["bereiche"]],
            },
            "road": {
                "wet_road_hours": k["nasse_fahrbahn"]["stunden"],
                "ice_max_temperature_c": k["glaette"]["bis_c"],
                "ice_humidity_min": k["glaette"]["feuchte_ab"],
                "wet_gloves_max_temperature_c": k["naesse_handschuhe_bis_c"],
            },
            "data": {"max_age_min": k["max_datenalter_min"]},
        },
        "inventory": inventory,
    }


def _unused(*_args: Any, **_kwargs: Any) -> Any:
    raise NotImplementedError("only the configuration macros are rendered")


def render_macros(template: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Render the two configuration macros with plain Jinja2 (they use no HA functions)."""
    from jinja2 import Environment, FileSystemLoader

    env = Environment(loader=FileSystemLoader(template.parent), autoescape=False)
    env.filters["to_json"] = lambda value: json.dumps(value, ensure_ascii=False)
    env.filters["from_json"] = json.loads
    # Filters of other macros must exist to compile the file; they are never called here.
    for name in ("is_number", "timestamp_local", "timestamp_custom"):
        env.filters[name] = _unused
    module = env.get_template(template.name).module
    return (
        json.loads(str(module.fahrrad_konfiguration())),  # type: ignore[attr-defined]
        json.loads(str(module.fahrrad_ausruestung())),  # type: ignore[attr-defined]
    )


def main() -> None:
    """Print the converted document as YAML."""
    import yaml

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("template", type=Path, help="path to fahrrad_bekleidung.jinja")
    args = parser.parse_args()
    document = convert(*render_macros(args.template))
    print(yaml.safe_dump(document, allow_unicode=True, sort_keys=False))


if __name__ == "__main__":
    main()
