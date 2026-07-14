from __future__ import annotations

import time
from typing import Any

import requests

from src.enrichment.providers.cache import ProviderCache
from src.interfaces.metadata_provider import ProviderResult


class CoverArtArchiveProvider:
    """Read-only client for the Cover Art Archive (coverartarchive.org).

    Unlike MusicBrainzProvider/DiscogsProvider, this is keyed by a
    MusicBrainz release MBID rather than an artist/album text query — it is
    always step 2 of the artwork chase, called only after
    MusicBrainzProvider.lookup_release_mbid resolves an MBID for the album.
    No API key required. Never invents a size: confidence is derived from
    which thumbnail sizes the Cover Art Archive actually reports for the
    front image, not guessed.
    """

    def __init__(self, settings: dict[str, Any], cache: ProviderCache | None = None):
        provider_settings = settings.get("providers", {}).get("cover_art_archive", {})
        self.enabled = provider_settings.get("enabled", True)
        self.base_url = provider_settings.get("base_url", "https://coverartarchive.org")
        self.user_agent = provider_settings.get("user_agent", "MetadataAuditor/1.0")
        self.timeout = provider_settings.get("timeout_seconds", 8)
        self.rate_limit_seconds = provider_settings.get("rate_limit_seconds", 1.0)
        self.cache = cache
        self._last_request_at = 0.0

    @property
    def name(self) -> str:
        return "cover_art_archive"

    def lookup_by_release_mbid(self, mbid: str) -> ProviderResult | None:
        if not self.enabled or not mbid:
            return None
        if self.cache:
            data = self.cache.get_or_fetch(self.name, mbid, lambda: self._fetch(mbid))
        else:
            data = self._fetch(mbid)
        if not data:
            return None
        return ProviderResult(
            value=data["url"],
            confidence=data["confidence"],
            evidence=f"coverartarchive.org/release/{mbid}: {data['size_hint']}",
            raw=data,
        )

    def _fetch(self, mbid: str) -> dict[str, Any] | None:
        self._respect_rate_limit()
        try:
            response = requests.get(
                f"{self.base_url}/release/{mbid}",
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout,
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return None

        images = payload.get("images") or []
        if not images:
            return None
        front = next((img for img in images if img.get("front")), images[0])
        thumbnails = front.get("thumbnails") or {}

        if "1200" in thumbnails:
            return {"url": thumbnails["1200"], "confidence": 0.9, "size_hint": "1200px thumbnail available (>=1200 on the long edge)"}
        if "500" in thumbnails:
            return {"url": thumbnails["500"], "confidence": 0.75, "size_hint": "500px thumbnail available (>=500 on the long edge)"}
        if front.get("image"):
            return {"url": front["image"], "confidence": 0.6, "size_hint": "original image returned, exact resolution unconfirmed"}
        return None

    def _respect_rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - elapsed)
        self._last_request_at = time.monotonic()
