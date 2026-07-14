from __future__ import annotations

import time
from typing import Any

import requests

from src.enrichment.providers.cache import ProviderCache
from src.interfaces.metadata_provider import MetadataProvider, ProviderResult

# MusicBrainz's Lucene search does exact-phrase matching by default, so a
# folder/tag spelling that differs at all from the canonical title/artist
# (transliteration, a dropped letter, etc.) returns zero hits even when the
# release exists. Fuzzy-matching each word (`~`) tolerates that, but is also
# more permissive, so a minimum relevance score is required before trusting
# the top hit rather than treating a low-confidence guess as a real match.
MIN_RELEASE_SCORE = 80
_LUCENE_SPECIAL_CHARS = set('+-&|!(){}[]^"~*?:\\/')


def _escape_lucene_term(word: str) -> str:
    return "".join(f"\\{ch}" if ch in _LUCENE_SPECIAL_CHARS else ch for ch in word)


def _fuzzy_field_query(text: str) -> str:
    """Builds a per-word fuzzy Lucene clause, e.g. `(Shamitaab~ Ilayaraja~)`,
    so search tolerates spelling/transliteration differences from the
    canonical MusicBrainz title/artist."""
    terms = " ".join(f"{_escape_lucene_term(word)}~" for word in text.split() if word)
    return f"({terms})"


class MusicBrainzProvider(MetadataProvider):
    """Read-only client for the public MusicBrainz REST API (no API key
    required, but a descriptive User-Agent and rate limiting are mandatory
    per MusicBrainz's usage policy). Every ProviderResult's `evidence` is the
    literal field taken from the API response, never a paraphrase.
    """

    def __init__(self, settings: dict[str, Any], cache: ProviderCache | None = None):
        provider_settings = settings.get("providers", {}).get("musicbrainz", {})
        self.enabled = provider_settings.get("enabled", True)
        self.base_url = provider_settings.get("base_url", "https://musicbrainz.org/ws/2")
        self.user_agent = provider_settings.get("user_agent", "MetadataAuditor/1.0")
        self.timeout = provider_settings.get("timeout_seconds", 8)
        self.rate_limit_seconds = provider_settings.get("rate_limit_seconds", 1.0)
        self.cache = cache
        self._last_request_at = 0.0

    @property
    def name(self) -> str:
        return "musicbrainz"

    def lookup_release(self, album: str, artist: str | None, year: str | None = None) -> ProviderResult | None:
        data = self._release_data(album, artist)
        if not data:
            return None
        release_date = data.get("date")
        if not release_date:
            return None
        return ProviderResult(
            value=release_date,
            confidence=0.9,
            evidence=f"release-date={release_date}",
            raw=data,
        )

    def lookup_composer_credit(self, album: str, artist: str | None) -> ProviderResult | None:
        data = self._release_data(album, artist)
        if not data:
            return None
        composer = data.get("composer")
        if not composer:
            return None
        return ProviderResult(
            value=composer,
            confidence=0.85,
            evidence=f"relation=composer:{composer}",
            raw=data,
        )

    def lookup_label(self, album: str, artist: str | None) -> ProviderResult | None:
        data = self._release_data(album, artist)
        if not data:
            return None
        label = data.get("label")
        if not label:
            return None
        return ProviderResult(
            value=label,
            confidence=0.85,
            evidence=f"label-info={label}",
            raw=data,
        )

    def lookup_release_mbid(self, album: str, artist: str | None) -> str | None:
        """Step 1 of the artwork chase: resolve a release MBID by searching
        artist + album title, so ArtworkEnrichmentStage can hand it to
        CoverArtArchiveProvider. Returns None rather than a guessed MBID
        when nothing matches."""
        data = self._release_data(album, artist)
        return data.get("id") if data else None

    def lookup_release_title(self, album: str, artist: str | None) -> ProviderResult | None:
        """Used to validate an album's name — including when a tag already
        exists, since folder/tag names can carry transliteration typos that
        alias-normalization alone can't catch. Confidence is the search's
        own relevance score (already gated at >= MIN_RELEASE_SCORE), not a
        fixed guess, so a borderline match is visibly less certain than an
        exact one."""
        data = self._release_data(album, artist)
        if not data or not data.get("title"):
            return None
        score = data.get("score", MIN_RELEASE_SCORE)
        return ProviderResult(
            value=data["title"],
            confidence=round(min(score, 100) / 100.0, 2),
            evidence=f"release-title={data['title']} (relevance score={score})",
            raw=data,
        )

    def _release_data(self, album: str, artist: str | None) -> dict[str, Any] | None:
        if not self.enabled or not album:
            return None
        query = f"release:{album}|artist:{artist or ''}"
        if self.cache:
            return self.cache.get_or_fetch(self.name, query, lambda: self._fetch_release(album, artist))
        return self._fetch_release(album, artist)

    def _fetch_release(self, album: str, artist: str | None) -> dict[str, Any] | None:
        release = None
        if artist:
            # Try the precise combined search first — best precision when
            # the file's artist tag matches what MusicBrainz indexes as the
            # release's credited artist.
            release = self._search_releases(f"release:{_fuzzy_field_query(album)} AND artist:{_fuzzy_field_query(artist)}")
        if release is None:
            # Film soundtracks are commonly tagged with the composer as
            # "artist" (e.g. "Illayaraja"), while MusicBrainz credits the
            # release itself to "Various Artists" or the film's singers —
            # the combined query above then finds nothing even though the
            # release exists. Falling back to album-title-only search (still
            # gated by MIN_RELEASE_SCORE) recovers those cases.
            release = self._search_releases(f"release:{_fuzzy_field_query(album)}")
        if release is None:
            return None

        label_info = (release.get("label-info") or [{}])[0]
        label = (label_info.get("label") or {}).get("name")
        composer = None
        for credit in release.get("artist-credit", []):
            if isinstance(credit, dict) and (credit.get("artist") or {}).get("disambiguation", "").lower() == "composer":
                composer = credit["artist"].get("name")
                break
        return {
            "date": release.get("date"),
            "label": label,
            "composer": composer,
            "title": release.get("title"),
            "score": release.get("score", MIN_RELEASE_SCORE),
            "id": release.get("id"),
        }

    def _search_releases(self, query: str) -> dict[str, Any] | None:
        self._respect_rate_limit()
        try:
            response = requests.get(
                f"{self.base_url}/release/",
                params={"query": query, "fmt": "json", "limit": 5, "inc": "labels+artist-credits"},
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return None

        releases = payload.get("releases") or []
        if not releases or releases[0].get("score", 0) < MIN_RELEASE_SCORE:
            return None
        return releases[0]

    def _respect_rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - elapsed)
        self._last_request_at = time.monotonic()
