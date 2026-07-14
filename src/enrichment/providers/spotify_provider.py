from __future__ import annotations

import difflib
import time
from typing import Any

import requests

from src.enrichment.providers import spotify_credentials
from src.enrichment.providers.cache import ProviderCache
from src.interfaces.metadata_provider import MetadataProvider, ProviderResult


class SpotifyProvider(MetadataProvider):
    """Read-only client for the Spotify Web API's album search, used as a
    higher-recall fuzzy matcher than MusicBrainz for this library's Tamil/
    Telugu film soundtracks. Authenticates via the Client Credentials flow
    (app-only, no user login) using credentials saved through the
    Configuration tab (`spotify_credentials.py`) — never hardcoded, and
    disabled entirely when no credentials are saved.
    """

    def __init__(self, settings: dict[str, Any], cache: ProviderCache | None = None):
        provider_settings = settings.get("providers", {}).get("spotify", {})
        self.base_url = provider_settings.get("base_url", "https://api.spotify.com")
        self.auth_url = provider_settings.get("auth_url", "https://accounts.spotify.com/api/token")
        self.timeout = provider_settings.get("timeout_seconds", 8)
        self.rate_limit_seconds = provider_settings.get("rate_limit_seconds", 0.2)
        self.min_match_similarity = provider_settings.get("min_match_similarity", 0.6)
        self.market_by_language = provider_settings.get("market_by_language", {})

        credentials = spotify_credentials.load_credentials()
        self.client_id = credentials.get("client_id", "") if credentials else ""
        self.client_secret = credentials.get("client_secret", "") if credentials else ""
        self.enabled = provider_settings.get("enabled", True) and bool(self.client_id and self.client_secret)

        self.cache = cache
        self._last_request_at = 0.0
        self._access_token: str | None = None
        self._token_expiry = 0.0

    @property
    def name(self) -> str:
        return "spotify"

    def lookup_release(
        self, album: str, artist: str | None = None, year: str | None = None, composer: str | None = None, language: str | None = None
    ) -> ProviderResult | None:
        data = self._release_data(album, composer=composer, language=language)
        if not data or not data.get("date"):
            return None
        return ProviderResult(
            value=data["date"],
            confidence=self._confidence(data),
            evidence=f"spotify.release_date={data['date']} (title similarity={data.get('similarity', 0):.2f})",
            raw=data,
        )

    def lookup_label(
        self, album: str, artist: str | None = None, composer: str | None = None, language: str | None = None
    ) -> ProviderResult | None:
        data = self._release_data(album, composer=composer, language=language)
        if not data or not data.get("label"):
            return None
        return ProviderResult(
            value=data["label"],
            confidence=self._confidence(data),
            evidence=f"spotify.label={data['label']} (title similarity={data.get('similarity', 0):.2f})",
            raw=data,
        )

    def lookup_release_title(
        self, album: str, artist: str | None = None, composer: str | None = None, language: str | None = None
    ) -> ProviderResult | None:
        """Used to validate/correct an album's title — the fuzzy-search step
        MusicBrainz is unreliable for on this library's soundtracks. Confidence
        is the title-similarity ratio, gated at `min_match_similarity` before
        the top hit is trusted at all."""
        data = self._release_data(album, composer=composer, language=language)
        if not data or not data.get("title"):
            return None
        return ProviderResult(
            value=data["title"],
            confidence=self._confidence(data),
            evidence=f"spotify.album_name={data['title']} (title similarity={data.get('similarity', 0):.2f})",
            raw=data,
        )

    def _confidence(self, data: dict[str, Any]) -> float:
        similarity = data.get("similarity") or 0.0
        return round(min(similarity, 0.97), 2)

    def _release_data(self, album: str, composer: str | None = None, language: str | None = None) -> dict[str, Any] | None:
        if not self.enabled or not album:
            return None
        cache_query = f"album:{album}|composer:{composer or ''}|language:{language or ''}"
        if self.cache:
            return self.cache.get_or_fetch(self.name, cache_query, lambda: self._fetch_release(album, composer, language))
        return self._fetch_release(album, composer, language)

    def _fetch_release(self, album: str, composer: str | None, language: str | None) -> dict[str, Any] | None:
        market = self._market_for_language(language)

        hit = self._search_albums(album, self._build_query(album, composer), market)
        if hit is None and composer:
            # Composer-as-artist can still miss (e.g. Spotify credits the
            # release to "Various Artists") — retry with title alone, same
            # degrade-gracefully rationale as MusicBrainz's own fallback.
            hit = self._search_albums(album, self._build_query(album, None), market)
        if hit is None:
            return None

        detail = self._fetch_album_detail(hit["id"])
        return {
            "title": hit.get("name"),
            "date": detail.get("release_date") or hit.get("release_date"),
            "label": detail.get("label"),
            "id": hit.get("id"),
            "similarity": hit.get("_similarity"),
        }

    @staticmethod
    def _build_query(album: str, composer: str | None) -> str:
        parts = [f'album:"{album}"']
        if composer:
            parts.append(f'artist:"{composer}"')
        return " ".join(parts)

    def _market_for_language(self, language: str | None) -> str | None:
        if not language:
            return None
        return self.market_by_language.get(language.strip().lower())

    def _search_albums(self, album_title: str, query: str, market: str | None) -> dict[str, Any] | None:
        token = self._get_access_token()
        if not token:
            return None
        self._respect_rate_limit()
        params: dict[str, Any] = {"q": query, "type": "album", "limit": 5}
        if market:
            params["market"] = market
        try:
            response = requests.get(
                f"{self.base_url}/v1/search",
                params=params,
                headers={"Authorization": f"Bearer {token}"},
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return None

        items = (payload.get("albums") or {}).get("items") or []
        if not items:
            return None

        best = max(items, key=lambda item: self._similarity(album_title, item.get("name", "")))
        similarity = self._similarity(album_title, best.get("name", ""))
        if similarity < self.min_match_similarity:
            return None
        best["_similarity"] = similarity
        return best

    def _fetch_album_detail(self, album_id: str) -> dict[str, Any]:
        token = self._get_access_token()
        if not token:
            return {}
        self._respect_rate_limit()
        try:
            response = requests.get(
                f"{self.base_url}/v1/albums/{album_id}",
                headers={"Authorization": f"Bearer {token}"},
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return {}
        return {"release_date": payload.get("release_date"), "label": payload.get("label")}

    @staticmethod
    def _similarity(a: str, b: str) -> float:
        return difflib.SequenceMatcher(None, (a or "").strip().lower(), (b or "").strip().lower()).ratio()

    def _get_access_token(self) -> str | None:
        if not self.enabled:
            return None
        if self._access_token and time.monotonic() < self._token_expiry:
            return self._access_token
        try:
            response = requests.post(
                self.auth_url,
                data={"grant_type": "client_credentials"},
                auth=(self.client_id, self.client_secret),
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return None

        token = payload.get("access_token")
        if not token:
            return None
        expires_in = payload.get("expires_in", 3600)
        self._access_token = token
        self._token_expiry = time.monotonic() + max(expires_in - 30, 0)
        return token

    def _respect_rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - elapsed)
        self._last_request_at = time.monotonic()
