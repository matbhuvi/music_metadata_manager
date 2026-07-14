from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class ProviderResult:
    """A single value returned by an external metadata provider, always
    carrying the evidence and confidence needed to build a MetadataChange.
    `raw` is the untouched provider response fragment for auditing/caching.
    """

    value: str
    confidence: float
    evidence: str
    raw: dict[str, Any] | None = None


class MetadataProvider(ABC):
    """Read-only lookup interface implemented by MusicBrainz/Discogs clients
    (and by test mocks). Implementations must never fabricate a result —
    return None when the provider has no matching data.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Short lowercase identifier used as `source`, e.g. 'musicbrainz'."""

    @abstractmethod
    def lookup_release(self, album: str, artist: str | None, year: str | None = None) -> ProviderResult | None:
        """Look up release-level metadata (year, composer credits) for an album."""

    @abstractmethod
    def lookup_label(self, album: str, artist: str | None) -> ProviderResult | None:
        """Look up the record label for an album. Album-level only — callers
        must not invoke this per track."""
