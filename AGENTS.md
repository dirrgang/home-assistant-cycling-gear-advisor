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
- `mise run smoke` – install and check the integration in an isolated Home Assistant
  container (Docker); never against a real instance.

## Work tracking

- **GitHub issues are the backlog** for bugs, features, maintenance, research and
  verification. Search open and closed issues and PRs before creating one; do not
  create duplicates or ceremonial tickets – a small, self-contained fix can be
  explained in its PR alone.
- An issue states the problem or evidence, the goal, the scope and observable
  acceptance criteria. Distinguish confirmed defects from hypotheses.
- Before working on an issue, read its discussion and linked PRs. Record findings,
  changed scope and handoff information in the issue; the PR description records the
  delivered change and its verification. Keep implementation, release and real-world
  verification distinct; close an issue only when its acceptance criteria are met.
- No local TODO lists, worklogs or status files. If GitHub is unavailable, keep a
  temporary handoff outside the repository and transfer it later.

## Labels

Set labels when creating an issue and review them whenever it is updated: exactly one
`type:`, at least one `area:`, at most one `priority:` and one `size:`. Meanings live
in [`.github/labels.yml`](.github/labels.yml), which the `Labels` workflow applies on
push to `main` (it never deletes labels). Add or rename labels only there, by pull
request.

- `needs:owner-input`: assign the maintainer and state the required decision, approval
  or action at the top of the issue under "Needed from the maintainer".
- `needs:evidence`: name the missing observation or documentation.
- `status:blocked`: record the blocker as a GitHub dependency or name the external
  reason; `status:deferred`: state why. Without `status:` an issue is ready.
- Remove a label, its section and the assignment as soon as the reason is gone.

## Branches and pull requests

- Work on a branch `<agent>/<issue>-<topic>` (e.g. `claude/12-repair-issue`) and merge
  by pull request; do not push to `main`. A ruleset enforces this: squash merge only,
  required checks `test`, `hassfest`, `hacs` and `Validate PR title` on an up-to-date
  branch, no force pushes or deletion of `main`.
- PRs are squash-merged; the PR title becomes the commit and must follow Conventional
  Commits (`feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`, `chore`,
  `style`, `revert`). Use the pull-request template.
- A requested change does not authorize merging, publishing the repository, releases
  or changes to a real Home Assistant instance.

## Rules

- Behaviour changes need tests. A deliberate deviation from the reference behaviour
  goes into the table in `docs/parity.md` with a test.
- Keep ids, option keys and attribute names stable; schema changes need a version bump
  (`CONFIG_MINOR_VERSION`/migration step, export `version`, or `schema_version`) and
  documentation in `docs/configuration.md` / `docs/entities.md`.
- New user-facing texts: `translations/en.json` and `de.json` (fixed strings) or
  `engine/messages.py` (runtime texts) – always both languages.
- Do not use config entry update listeners (see ADR-004).
- Canonical documentation: user docs in `docs/`; new decisions as one dated file each in
  `docs/decisions/` ([format](docs/decisions/README.md)). `docs/decisions.md` is frozen at
  ADR-012; references to its ids stay valid.
- Tests must not use the network, a real Home Assistant instance or personal data.
  Never commit private configuration, locations, entity ids of real installations,
  tokens or weather histories.
