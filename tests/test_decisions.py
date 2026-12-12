"""Decision records: one dated file per decision, frozen numbered log."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs" / "decisions"
FROZEN_LOG = ROOT / "docs" / "decisions.md"
LAST_NUMBERED = 12  # docs/decisions.md is frozen after ADR-012.
NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
FIELD = re.compile(r"^- \*\*([^:*]+):\*\*")
FIELDS = ("Date", "Context", "Decision", "Alternatives", "Rationale", "Consequences")


def _records() -> list[Path]:
    return sorted(path for path in FOLDER.glob("*.md") if path.name != "README.md")


def check_name(name: str) -> str:
    """Return the date of a record file name or raise ``ValueError``."""
    match = NAME.match(name)
    if match is None:
        raise ValueError(f"{name}: expected YYYY-MM-DD-short-name.md")
    return match.group(1)


def check_record(name: str, text: str) -> None:
    """Raise ``ValueError`` unless a record has a title and all fields in order."""
    date = check_name(name)
    lines = text.splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError(f"{name}: missing '# ' title line")
    found = tuple(m.group(1) for line in lines if (m := FIELD.match(line)))
    if found != FIELDS:
        raise ValueError(f"{name}: fields {found}, expected {FIELDS}")
    if not re.search(r"^- \*\*Date:\*\* " + re.escape(date) + r"\b", text, re.MULTILINE):
        raise ValueError(f"{name}: date does not match the file name")


def check_frozen_log(text: str) -> None:
    """Raise ``ValueError`` on duplicate ids or ids above the frozen maximum."""
    numbers = [int(n) for n in re.findall(r"^## ADR-(\d{3})\b", text, re.MULTILINE)]
    if len(numbers) != len(set(numbers)):
        raise ValueError("duplicate ADR id")
    if max(numbers) > LAST_NUMBERED:
        raise ValueError("new decisions belong in docs/decisions/")


def test_folder_has_readme_and_records() -> None:
    """The format description and at least one record exist."""
    assert (FOLDER / "README.md").is_file()
    assert _records()


def test_records_are_well_formed() -> None:
    """Every file follows the name pattern, field order and date rule."""
    for path in FOLDER.iterdir():
        if path.name != "README.md":
            check_record(path.name, path.read_text(encoding="utf-8"))


def test_frozen_log_has_no_new_ids() -> None:
    """The numbered log keeps ADR-001 … ADR-012 and gains no new ids."""
    check_frozen_log(FROZEN_LOG.read_text(encoding="utf-8"))


GOOD = "# T\n\n- **Date:** 2026-12-12; source: #1.\n" + "".join(
    f"- **{field}:** x\n" for field in FIELDS[1:]
)


@pytest.mark.parametrize(
    ("name", "text", "error"),
    [
        ("2026-12-12_bad_name.md", GOOD, "expected YYYY"),
        ("adr-013.md", GOOD, "expected YYYY"),
        ("2026-12-12-x.md", GOOD.replace("# T", "T"), "title"),
        ("2026-12-12-x.md", GOOD.replace("- **Rationale:** x\n", ""), "fields"),
        ("2026-12-12-x.md", GOOD.replace("Alternatives", "Options"), "fields"),
        ("2026-12-11-x.md", GOOD, "date does not match"),
    ],
)
def test_checker_rejects_bad_records(name: str, text: str, error: str) -> None:
    """Counter-check: the record checker fails for each kind of violation."""
    with pytest.raises(ValueError, match=error):
        check_record(name, text)


def test_checker_accepts_good_record() -> None:
    """A minimal valid record passes."""
    check_record("2026-12-12-x.md", GOOD)


def test_checker_rejects_adr_013() -> None:
    """Counter-check: a new ADR-013 in the frozen file fails."""
    text = FROZEN_LOG.read_text(encoding="utf-8") + "\n## ADR-013 · New\n"
    with pytest.raises(ValueError, match="belong in docs/decisions"):
        check_frozen_log(text)
