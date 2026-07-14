from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Callable

CACHE_VERSION = 1


class ProviderCache:
    """JSON-file backed cache for provider lookups, mirroring scanner.py's
    `.scan_cache.json` convention. Keyed by `(provider_name, query)` so the
    same album is never looked up twice across runs, and label lookups stay
    album-level (never per track).
    """

    def __init__(self, cache_path: str | Path):
        self.cache_path = Path(cache_path)
        self._lock = threading.Lock()
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.cache_path.exists():
            return {"version": CACHE_VERSION, "entries": {}}
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if data.get("version") != CACHE_VERSION:
                return {"version": CACHE_VERSION, "entries": {}}
            data.setdefault("entries", {})
            return data
        except Exception:
            return {"version": CACHE_VERSION, "entries": {}}

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    @staticmethod
    def _key(provider_name: str, query: str) -> str:
        return f"{provider_name}::{query.strip().lower()}"

    def get(self, provider_name: str, query: str) -> dict[str, Any] | None:
        with self._lock:
            return self._data["entries"].get(self._key(provider_name, query))

    def set(self, provider_name: str, query: str, value: dict[str, Any] | None) -> None:
        with self._lock:
            self._data["entries"][self._key(provider_name, query)] = value
            self._save()

    def get_or_fetch(self, provider_name: str, query: str, fetch: Callable[[], dict[str, Any] | None]) -> dict[str, Any] | None:
        cached = self.get(provider_name, query)
        if cached is not None:
            return cached
        value = fetch()
        self.set(provider_name, query, value)
        return value
