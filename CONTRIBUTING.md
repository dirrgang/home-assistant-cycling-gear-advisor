# Contributing

1. Install [mise](https://mise.jdx.dev/) and run `mise run setup` in a Linux or WSL
   checkout (Home Assistant's test harness does not run on native Windows).
2. Make focused changes with type annotations; keep the engine free of Home Assistant
   imports.
3. Run `mise run check` (Ruff, strict mypy, pytest with the coverage floor from
   `pyproject.toml`) and `mise run hooks` (the Git hooks CI runs: a guard against
   committing Home Assistant storage, secrets, logs or diagnostics downloads, private
   key detection, file checks and zizmor for workflows). `mise run fix` applies
   formatting. `mise run hassfest` validates the integration with Docker.
4. Add tests for behaviour changes and update the documentation in `docs/`.

## Issues and pull requests

Open work is tracked in GitHub issues with the labels from
[`.github/labels.yml`](.github/labels.yml); the rules are in [AGENTS.md](AGENTS.md).
Work on a branch and open a pull request using the template. Pull requests are
squash-merged and the PR title becomes the commit on `main`, so give it a
[Conventional Commits](https://www.conventionalcommits.org/) title such as
`fix(engine): …` or `feat(config-flow)!: …`.

## Tests

- `tests/engine/` – pure Python, synthetic scenarios (`tests/engine/scenario.py`).
- `tests/integration/` – config entries, flows, entities and the dashboard example
  against Home Assistant (`pytest-homeassistant-custom-component`) with a fake weather
  entity and a frozen clock.
- `tests/differential/` – compares with the reference Jinja implementation; see
  [docs/parity.md](docs/parity.md).

The pinned test harness may lag behind the newest Home Assistant release; the version
in `uv.lock` is the tested one.

### Smoke test

`mise run smoke` installs the integration from the working tree into an isolated Home
Assistant container with synthetic data and checks setup, entities, options and
gear-item forms, translations, the example dashboard card, restart persistence and
removal (`scripts/smoke/`). It needs Docker and pulls the pinned image; set `HA_IMAGE`
to test another release. Run it before a release and after Home Assistant updates –
the pinned test harness may lag behind the current Home Assistant release.

## Privacy

Tests and issues use synthetic data only. Do not commit or post locations, routes,
personal weather history, entity ids of a real installation, tokens or unreviewed
diagnostics.

## Releases

Bump `version` in `pyproject.toml` and `manifest.json` together (a test checks this),
tag `vX.Y.Z` and publish a GitHub release; the Marketplace/HACS reads the release tag.
