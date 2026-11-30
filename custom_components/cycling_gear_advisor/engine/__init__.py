"""Home Assistant independent core of Cycling Gear Advisor.

Modules:
    models     domain model (configuration, normalized weather, results)
    config     versioned, validated configuration format and import/export
    profiles   starter profiles
    normalize  unit normalization of raw weather data
    schedule   ride windows (time zones, DST, commute days)
    recommend  deterministic recommendation logic
    messages   English/German message catalogs for dynamic texts
    render     entity state and attribute schema

Nothing in this package imports Home Assistant (enforced by a test).
"""
