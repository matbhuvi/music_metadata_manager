from __future__ import annotations

import os
import time
from typing import Any

import requests

from src.enrichment.providers.cache import ProviderCache
from src.interfaces.metadata_provider import MetadataProvider, ProviderResult


class DiscogsProvider(MetadataProvider):
    """Read-only client for the Discogs REST API. Requires a personal access
    token (set via the DISCOGS_TOKEN environment variable, never hardcoded).
    If no token is configured, this provider reports itself disabled and
    every lookup returns None rather than an unauthenticated guess.
    """

    def __init__(self, settings: dict[str, Any], cache: ProviderCache | None = None):
        provider_settings = settings.get("providers", {}).get("discogs", {})
        self.base_url = provider_settings.get("base_url", "https://api.discogs.com")
        self.user_agent = provider_settings.get("user_agent", "MetadataAuditor/1.0")
        self.timeout = provider_settings.get("timeout_seconds", 8)
        self.rate_limit_seconds = provider_settings.get("rate_limit_seconds", 1.0)
        token_env_var = provider_settings.get("token_env_var", "DISCOGS_TOKEN")
        self.token = os.environ.get(token_env_var, "")
        self.enabled = provider_settings.get("enabled", True) and bool(self.token)
        self.cache = cache
        self._last_request_at = 0.0

    @property
    def name(self) -> str:
        return "discogs"

    def lookup_release(self, album: str, artist: str | None, year: str | None = None) -> ProviderResult | None:
        data = self._release_data(album, artist)
        if not data or not data.get("year"):
            return None
        return ProviderResult(
            value=str(data["year"]),
            confidence=0.85,
            evidence=f"discogs.year={data['year']}",
            raw=data,
        )

    def lookup_label(self, album: str, artist: str | None) -> ProviderResult | None:
        data = self._release_data(album, artist)
        if not data or not data.get("label"):
            return None
        return ProviderResult(
            value=data["label"],
            confidence=0.8,
            evidence=f"discogs.label={data['label']}",
            raw=data,
        )

    def lookup_composer_credit(self, album: str, artist: str | None) -> ProviderResult | None:
        data = self._release_data(album, artist)
        if not data or not data.get("composer"):
            return None
        return ProviderResult(
            value=data["composer"],
            confidence=0.8,
            evidence=f"discogs.extraartists.role=Composer:{data['composer']}",
            raw=data,
        )

    def lookup_release_title(self, album: str, artist: str | None) -> ProviderResult | None:
        """Used to validate an album's name — including when a tag already
        exists — the same way lookup_composer_credit/lookup_label do NOT,
        since folder/tag names can carry typos that alias-normalization
        alone can't catch."""
        data = self._release_data(album, artist)
        if not data or not data.get("title"):
            return None
        return ProviderResult(
            value=data["title"],
            confidence=0.8,
            evidence=f"discogs.title={data['title']}",
            raw=data,
        )

    def lookup_cover_art(self, album: str, artist: str | None) -> ProviderResult | None:
        """Step 3 of the artwork chase: only reached when MusicBrainz couldn't
        resolve an MBID (or Cover Art Archive had nothing for it). Uses
        Discogs' own release images, which report real width/height, so
        confidence reflects a resolution we actually know rather than a guess.
        """
        data = self._release_data(album, artist)
        if not data or not data.get("images"):
            return None
        images = data["images"]
        primary = [img for img in images if img.get("type") == "primary"] or images
        best = max(primary, key=lambda img: (img.get("width") or 0) * (img.get("height") or 0))
        if not best.get("uri"):
            return None
        width, height = best.get("width") or 0, best.get("height") or 0
        confidence = 0.85 if width >= 1000 and height >= 1000 else 0.7 if width and height else 0.5
        return ProviderResult(
            value=best["uri"],
            confidence=confidence,
            evidence=f"discogs.images: {width}x{height} type={best.get('type', 'unknown')}",
            raw=best,
        )

    def _release_data(self, album: str, artist: str | None) -> dict[str, Any] | None:
        if not self.enabled or not album:
            return None
        query = f"release:{album}|artist:{artist or ''}"
        if self.cache:
            return self.cache.get_or_fetch(self.name, query, lambda: self._fetch_release(album, artist))
        return self._fetch_release(album, artist)

    def _fetch_release(self, album: str, artist: str | None) -> dict[str, Any] | None:
        self._respect_rate_limit()
        params = {"release_title": album, "token": self.token, "per_page": 1}
        if artist:
            params["artist"] = artist
        try:
            response = requests.get(
                f"{self.base_url}/database/search",
                params=params,
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return None

        results = payload.get("results") or []
        if not results:
            return None
        result = results[0]
        labels = result.get("label") or []
        release_id = result.get("id")
        detail = self._fetch_release_detail(release_id) if release_id else {}
        return {
            "year": result.get("year"),
            "label": labels[0] if labels else None,
            "composer": detail.get("composer"),
            "title": detail.get("title") or result.get("title"),
            "images": detail.get("images", []),
            "id": release_id,
        }

    def _fetch_release_detail(self, release_id: int) -> dict[str, Any]:
        self._respect_rate_limit()
        try:
            response = requests.get(
                f"{self.base_url}/releases/{release_id}",
                params={"token": self.token},
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return {}
        composer = None
        for credit in payload.get("extraartists", []):
            if credit.get("role", "").strip().lower() == "composer":
                composer = credit.get("name")
                break
        return {"composer": composer, "title": payload.get("title"), "images": payload.get("images", [])}

    def _respect_rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - elapsed)
        self._last_request_at = time.monotonic()
