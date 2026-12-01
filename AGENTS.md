# Instructions for coding agents

Cycling Gear Advisor is a Home Assistant custom integration that recommends a rider's
own gear for concrete ride windows. Read `README.md` and the relevant file in `docs/`
before substantive changes.

## Layout

- `custom_components/cycling_gear_advisor/engine/` – Home Assistant independent core
  (models, config format, normalization, schedule, recommendation, messages, rendering).
  Never import `homeassistant` here; `tests/test_project.py` enforces it.
- `custom_components/cycling_gear_advisor/*.py` – HA layer: setup/migration
  (`__init__.py`), `coordinator.py`, flows (`config_flow.py`), entities, diagnostics.
- `tests/engine/` – engine tests incl. the port of the reference suite;
  `tests/integration/` – HA tests with a fake weather entity; `tests/differential/` –
  parity test against the reference macros (skipped without `CGA_REFERENCE_TEMPLATE`).
- `examples/` – dashboard example (tested in strict template mode).
- `scripts/` – reference converter, icon generator.

## Commands

- `mise run setup` – install pinned tools, sync the locked environment, Git hooks.
- `mise run check` – Ruff, strict mypy, pytest with coverage (run before committing).
- `mise run hooks` – Git hooks on all files (private-data guard, zizmor), also in CI.
- `mise run fix` – apply Ruff fixes and formatting.
- `mise run hassfest` – official hassfest image via Docker.
- `mise run parity` – differential test (needs `CGA_REFERENCE_TEMPLATE`).

## Rules

- Behaviour changes need tests. A deliberate deviation from the reference behaviour
  goes into the table in `docs/parity.md` with a test.
- Keep ids, option keys and attribute names stable; schema changes need a version bump
  (`CONFIG_MINOR_VERSION`/migration step, export `version`, or `schema_version`) and
  documentation in `docs/configuration.md` / `docs/entities.md`.
- New user-facing texts: `translations/en.json` and `de.json` (fixed strings) or
  `engine/messages.py` (runtime texts) – always both languages.
- Do not use config entry update listeners (see ADR-004).
- Canonical documentation: user docs in `docs/`, decisions in `docs/decisions.md`.
  GitHub issues are the backlog; do not keep TODO lists in the repository.
- Tests must not use the network, a real Home Assistant instance or personal data.
  Never commit private configuration, locations, entity ids of real installations,
  tokens or weather histories.
