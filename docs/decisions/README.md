# Decision records

Accepted decisions that shape the code, with context, alternatives and rationale –
**one file per decision**. Open trade-offs and progress belong in the GitHub issue, not
here. ADR-001 … ADR-012 stay frozen in [`../decisions.md`](../decisions.md) and keep
being referenced by their ids.

## File name and id

`YYYY-MM-DD-short-name.md`: the date of the decision, then a short name of lowercase
letters, digits and hyphens (e.g. `2026-12-12-dated-decision-records.md`). The file
name without `.md` is the id. The directory listing is therefore chronological, and
parallel branches add different files instead of editing the same one. There is
deliberately no index; it would be a shared file again.

## Content

```markdown
# <Title>

- **Date:** YYYY-MM-DD; source: <issue/PR>.
- **Context:** …
- **Decision:** …
- **Alternatives:** …
- **Rationale:** …
- **Consequences:** …
```

All six fields are required, in this order. The date under **Date** matches the file
name. A record that supersedes or amends an earlier decision names it (`ADR-0xx` or
the file name) with a link under **Date**. A superseded record is not rewritten; the
new file replaces it. `tests/test_decisions.py` checks the file names, the fields and
their order, the date and that the frozen file gets no new ids.
