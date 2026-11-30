"""Starter profiles.

The commuter profile is derived from the empirically calibrated reference
implementation (everyday clothes as the base layer, 20–30 minute commute at a
moderate pace). It is a starting point to calibrate, not a general rule.
Names are created in the user's language when the profile is applied; the
stable item ids are language independent.
"""

from __future__ import annotations

from .models import BodyRegion, GearItem, Level, PrecipitationClass, TemperatureZone

PROFILE_COMMUTER = "commuter"
PROFILE_EMPTY = "empty"
PROFILES = (PROFILE_COMMUTER, PROFILE_EMPTY)

REC = Level.RECOMMENDED
OPT = Level.OPTIONAL
D, L, M, H = (
    PrecipitationClass.DRIZZLE,
    PrecipitationClass.LIGHT,
    PrecipitationClass.MODERATE,
    PrecipitationClass.HEAVY,
)

# id -> (en name, en short, de name, de short)
_NAMES: dict[str, tuple[str, str, str, str]] = {
    "gloves_thin": ("Thin gloves", "Thin gloves", "Dünne Handschuhe", "Dünne Handschuhe"),
    "gloves_thick": ("Thick gloves", "Thick gloves", "Dicke Handschuhe", "Dicke Handschuhe"),
    "gloves_lobster": ("Lobster mitts", "Lobster", "Lobster-Handschuhe", "Lobster"),
    "neck_gaiter": ("Neck gaiter", "Neck gaiter", "Schlauchschal", "Schlauchschal"),
    "balaclava": ("Balaclava", "Balaclava", "Balaclava", "Balaclava"),
    "helmet_cover": ("Helmet cover", "Helmet cover", "Helmüberzieher", "Helmüberzieher"),
    "rain_jacket": ("Rain jacket", "Rain jacket", "Regenjacke", "Regenjacke"),
    "rain_trousers": ("Rain trousers", "Rain trousers", "Regenhose", "Regenhose"),
    "shoe_covers": ("Shoe covers", "Shoe covers", "Schuhüberzieher", "Schuhüberzieher"),
}
_NOTES: dict[str, tuple[str, str]] = {
    "balaclava": (
        "Glasses may fog up – direct your breath downwards",
        "Brille kann beschlagen – Atemluft nach unten lenken",
    ),
}


def _item(
    item_id: str,
    language: str,
    region: BodyRegion,
    icon: str,
    *,
    group: str | None = None,
    warmth: int = 0,
    zones: tuple[TemperatureZone, ...] = (),
    precipitation: dict[PrecipitationClass, Level] | None = None,
    wet_road: Level = Level.NONE,
) -> GearItem:
    en_name, en_short, de_name, de_short = _NAMES[item_id]
    german = language == "de"
    note = _NOTES.get(item_id)
    return GearItem(
        id=item_id,
        name=de_name if german else en_name,
        short_name=de_short if german else en_short,
        icon=icon,
        region=region,
        group=group,
        warmth=warmth,
        temperature_zones=zones,
        precipitation=precipitation or {},
        wet_road=wet_road,
        note=(note[1] if german else note[0]) if note else None,
    )


def commuter_profile(language: str) -> tuple[GearItem, ...]:
    """Commuter gear on top of everyday clothes (reference calibration)."""
    z = TemperatureZone
    return (
        _item(
            "gloves_thin",
            language,
            BodyRegion.HANDS,
            "mdi:hand-back-left-outline",
            group="gloves",
            warmth=1,
            zones=(z(OPT, 15, None), z(REC, 10, 15)),
        ),
        _item(
            "gloves_thick",
            language,
            BodyRegion.HANDS,
            "mdi:hand-back-left",
            group="gloves",
            warmth=2,
            zones=(z(REC, 5, 10), z(OPT, 0, 5)),
        ),
        _item(
            "gloves_lobster",
            language,
            BodyRegion.HANDS,
            "mdi:hand-back-left",
            group="gloves",
            warmth=3,
            zones=(z(OPT, 5, 10), z(REC, None, 5)),
        ),
        _item(
            "neck_gaiter",
            language,
            BodyRegion.HEAD_NECK,
            "mdi:head-outline",
            group="head",
            warmth=1,
            zones=(z(OPT, 10, 15), z(REC, 5, 10), z(OPT, 0, 5)),
        ),
        _item(
            "balaclava",
            language,
            BodyRegion.HEAD_NECK,
            "mdi:head-snowflake-outline",
            group="head",
            warmth=2,
            zones=(z(OPT, 5, 10), z(REC, None, 5)),
        ),
        _item(
            "helmet_cover",
            language,
            BodyRegion.HEAD_NECK,
            "mdi:racing-helmet",
            precipitation={D: OPT, L: OPT, M: REC, H: REC},
        ),
        _item(
            "rain_jacket",
            language,
            BodyRegion.TORSO,
            "mdi:tshirt-crew-outline",
            zones=(z(OPT, 10, 15), z(REC, None, 10)),
            precipitation={D: REC, L: REC, M: REC, H: REC},
        ),
        _item(
            "rain_trousers",
            language,
            BodyRegion.LEGS,
            "mdi:human-male",
            zones=(z(OPT, 0, 5), z(REC, None, 0)),
            precipitation={D: OPT, L: REC, M: REC, H: REC},
        ),
        _item(
            "shoe_covers",
            language,
            BodyRegion.FEET,
            "mdi:shoe-sneaker",
            precipitation={D: OPT, L: REC, M: REC, H: REC},
            wet_road=REC,
        ),
    )


def profile(profile_id: str, language: str) -> tuple[GearItem, ...]:
    """Items of a starter profile in the given language (``en`` fallback)."""
    if profile_id == PROFILE_COMMUTER:
        return commuter_profile(language)
    if profile_id == PROFILE_EMPTY:
        return ()
    raise ValueError(f"unknown profile {profile_id!r}")
