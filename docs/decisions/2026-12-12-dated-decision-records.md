# Decisions as dated files instead of sequential ADR ids

- **Date:** 2026-12-12; source: [#40](https://github.com/dirrgang/home-assistant-cycling-gear-advisor/issues/40).
- **Context:** Decisions were appended to `docs/decisions.md` as the next `ADR-0xx`.
  Branches that are open at the same time – the normal case with coding agents –
  claim the same next id and append at the same end of the file. That causes merge
  conflicts and id collisions, and renumbering afterwards breaks references such as
  "see ADR-004".
- **Decision:** Every new decision is its own file
  `docs/decisions/YYYY-MM-DD-short-name.md`; the file name is the id
  ([format](README.md)). `docs/decisions.md` is frozen at ADR-012 and stays at its
  path, so existing references keep working. No hand-maintained index.
  `tests/test_decisions.py` checks file names, required fields, the date and that the
  frozen file gets no new ids.
- **Alternatives:** Moving ADR-001 … ADR-012 into individual files (rewrites history
  and changes link targets used in the README, without helping against conflicts);
  dates instead of numbers inside the single file (fixes id collisions, not the
  conflicts at the end of the file); `merge=union` in `.gitattributes` (only applies
  to local merges, not to merges on GitHub, and joins overlapping edits silently).
- **Rationale:** Separate files remove both causes of conflicts; the date in the name
  sorts them without maintenance. The record format stays close to the existing one.
- **Consequences:** Decisions live in two places: ADR-001 … ADR-012 in the frozen
  file, later ones in the directory. New references point to the file
  (`docs/decisions/<id>.md`).
