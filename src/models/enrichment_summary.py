from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class EnrichmentSummary:
    """Aggregated counts and scoring shown on the Enrichment Dashboard."""

    albums_analyzed: int = 0
    album_fixes: int = 0
    composer_fixes: int = 0
    year_fixes: int = 0
    label_fixes: int = 0
    artwork_fixes: int = 0
    artist_fixes: int = 0
    duplicates_found: int = 0
    current_score: float = 0.0
    projected_score: float = 0.0
    improvement_percent: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "albums_analyzed": self.albums_analyzed,
            "album_fixes": self.album_fixes,
            "composer_fixes": self.composer_fixes,
            "year_fixes": self.year_fixes,
            "label_fixes": self.label_fixes,
            "artwork_fixes": self.artwork_fixes,
            "artist_fixes": self.artist_fixes,
            "duplicates_found": self.duplicates_found,
            "current_score": self.current_score,
            "projected_score": self.projected_score,
            "improvement_percent": self.improvement_percent,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EnrichmentSummary":
        return cls(**{k: data.get(k, 0) for k in cls.__dataclass_fields__})
