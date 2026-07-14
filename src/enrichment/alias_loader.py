from __future__ import annotations

import json
import threading
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"

_lock = threading.Lock()
_cache: dict[str, dict[str, str]] = {}


def _load_alias_file(filename: str) -> dict[str, str]:
    with _lock:
        if filename in _cache:
            return _cache[filename]
        path = CONFIG_DIR / filename
        if not path.exists():
            _cache[filename] = {}
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        mapping = {
            key.strip().lower(): value
            for key, value in raw.items()
            if not key.startswith("_")
        }
        _cache[filename] = mapping
        return mapping


def resolve_composer_alias(name: str) -> str | None:
    """Return the canonical composer spelling for `name`, or None if `name`
    is not a known alias (i.e. it should be left untouched)."""
    if not name:
        return None
    mapping = _load_alias_file("composer_aliases.json")
    canonical = mapping.get(name.strip().lower())
    if canonical and canonical.strip().lower() != name.strip().lower():
        return canonical
    return None


def resolve_label_alias(name: str) -> str | None:
    """Return the canonical label spelling for `name`, or None if `name`
    is not a known alias."""
    if not name:
        return None
    mapping = _load_alias_file("label_aliases.json")
    canonical = mapping.get(name.strip().lower())
    if canonical and canonical.strip().lower() != name.strip().lower():
        return canonical
    return None


def reset_cache() -> None:
    """Test helper: clear the in-memory alias cache so tests can point at
    fixture config files without cross-test leakage."""
    with _lock:
        _cache.clear()
