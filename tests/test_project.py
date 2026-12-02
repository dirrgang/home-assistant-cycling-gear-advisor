"""Structural guarantees: engine isolation, translations, catalogs and metadata."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

import pytest

from custom_components.cycling_gear_advisor.engine import messages
from custom_components.cycling_gear_advisor.engine.models import HintId, ProblemId

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components" / "cycling_gear_advisor"
ENGINE = INTEGRATION / "engine"
TRANSLATIONS = INTEGRATION / "translations"


def _keys(data: Any, prefix: str = "") -> set[str]:
    if not isinstance(data, dict):
        return {prefix}
    result: set[str] = set()
    for key, value in data.items():
        result |= _keys(value, f"{prefix}.{key}" if prefix else key)
    return result


def _placeholders(text: str) -> set[str]:
    return set(re.findall(r"{(\w+)}", text))


@pytest.mark.parametrize("path", sorted(ENGINE.glob("*.py")), ids=lambda p: p.name)
def test_engine_does_not_import_home_assistant(path: Path) -> None:
    """The engine only uses the standard library and itself."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relative import within the engine
                continue
            modules = [node.module or ""]
        else:
            continue
        for module in modules:
            assert not module.startswith(("homeassistant", "custom_components")), module


def test_translations_have_same_structure() -> None:
    """German covers exactly the English keys with the same placeholders."""
    en = json.loads((TRANSLATIONS / "en.json").read_text(encoding="utf-8"))
    de = json.loads((TRANSLATIONS / "de.json").read_text(encoding="utf-8"))
    assert _keys(en) == _keys(de)

    def walk(a: Any, b: Any, path: str) -> None:
        if isinstance(a, dict):
            for key in a:
                walk(a[key], b[key], f"{path}.{key}")
        else:
            assert _placeholders(a) == _placeholders(b), path

    walk(en, de, "")


def test_config_errors_are_translated() -> None:
    """Every ConfigError key raised by the engine has a translation in the options flow."""
    en = json.loads((TRANSLATIONS / "en.json").read_text(encoding="utf-8"))
    source = (ENGINE / "config.py").read_text(encoding="utf-8")
    keys = set(re.findall(r'ConfigError\(\s*"(\w+)"', source))
    assert keys
    assert keys <= set(en["options"]["error"]), keys - set(en["options"]["error"])
    subentry_errors = set(en["config_subentries"]["gear_item"]["error"])
    item_keys = {"invalid_id", "invalid_region", "invalid_level", "invalid_number"}
    item_keys |= {"invalid_zone", "invalid_text", "missing_name", "text_too_long"}
    assert item_keys <= subentry_errors


def test_message_catalogs_are_complete() -> None:
    """All languages have the same message keys and placeholders."""
    for language, catalog in messages.CATALOGS.items():
        assert set(catalog) == set(messages.EN), language
        for key, text in catalog.items():
            assert _placeholders(text) == _placeholders(messages.EN[key]), (language, key)
    hint_keys = {k.removeprefix("hint.") for k in messages.EN if k.startswith("hint.")}
    assert {h.value for h in HintId} - {"strong_wind"} <= hint_keys
    problem_keys = {k.removeprefix("problem.") for k in messages.EN if k.startswith("problem.")}
    assert {p.value for p in ProblemId} == problem_keys


def test_language_fallback() -> None:
    """Unsupported languages fall back to English; regional variants use the base."""
    assert messages.base_language("de-CH") == "de"
    assert messages.base_language("fr") == "en"
    assert messages.base_language(None) == "en"
    assert messages.Messages("de").number(-2.25) == "−2,2"
    assert messages.Messages("en").number(-2.25) == "−2.2"
    assert messages.Messages("en").number(3.0) == "3"


def test_manifest_and_hacs_metadata() -> None:
    """Versions agree and required keys exist."""
    manifest = json.loads((INTEGRATION / "manifest.json").read_text(encoding="utf-8"))
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "([^"]+)"', pyproject, re.MULTILINE)
    assert version is not None
    assert manifest["version"] == version.group(1)
    for key in ("domain", "name", "codeowners", "documentation", "issue_tracker", "iot_class"):
        assert manifest[key], key
    assert hacs["name"] == manifest["name"]
    minimum = ".".join(hacs["homeassistant"].split(".")[:2])
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"Home Assistant **{minimum}** or newer" in readme
    assert (INTEGRATION / "brand" / "icon.png").is_file()
