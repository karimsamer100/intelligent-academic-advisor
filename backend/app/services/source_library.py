"""Original text behind a citation, read from the tracked academic dataset.

Nothing is generated here: a rule gives its stored source text, and a document
chunk gives the stored chunk text.  An unknown id gives no text, never a guess.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_RULE_FILES = (
    ("academic_rules.json", "rule_id", "source_text"),
    ("prerequisites.json", "prerequisite_rule_id", "source_text"),
    ("corequisites.json", "corequisite_rule_id", "source_text"),
    ("program_requirements.json", "requirement_id", "selection_rule_text"),
)


def _load(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


class SourceLibrary:
    def __init__(self, dataset_root: Path) -> None:
        folder = Path(dataset_root) / "normalized"
        self._titles = {
            str(item.get("source_id")): _title(str(item.get("file_name") or ""))
            for item in _load(folder / "source_registry.json")
        }
        self._rules: dict[str, dict[str, Any]] = {}
        for name, key, text_key in _RULE_FILES:
            for item in _load(folder / name):
                if item.get(key) and item.get(text_key):
                    self._rules[str(item[key])] = {
                        "text": str(item[text_key]).strip(),
                        "source_id": item.get("source_id"),
                        "page": item.get("source_page"),
                        # "R23:CAIE:CSE482" -> "CSE482"; None for a general rule.
                        "course_code": str(item.get("course_id") or "").rsplit(":", 1)[-1] or None,
                    }
        digest = hashlib.sha256()
        for path in sorted(folder.glob("*.json")):
            digest.update(path.name.encode())
            # Line endings differ between Windows and Linux checkouts.
            digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
        self.data_version = digest.hexdigest()[:10]

    def title(self, source_id: str | None) -> str | None:
        return self._titles.get(source_id or "") or None

    def rule(self, rule_id: str) -> dict[str, Any] | None:
        return self._rules.get(rule_id)


def _title(file_name: str) -> str:
    return file_name.rsplit(".", 1)[0] if "." in file_name else file_name


@lru_cache(maxsize=4)
def get_source_library(dataset_root: str) -> SourceLibrary:
    return SourceLibrary(Path(dataset_root))


__all__ = ["SourceLibrary", "get_source_library"]
