from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.models.metadata_change import MetadataChange


@dataclass
class EnrichmentResult:
    """Per-album enrichment output: every proposed change plus classifications
    that don't produce a MetadataChange (artwork quality bucket, duplicate
    status) but are still needed for the dashboard/review screen.
    """

    album_path: str
    album_name: str
    changes: list[MetadataChange] = field(default_factory=list)
    artwork_classification: str = "NO_ARTWORK"
    duplicate_classification: str = "UNIQUE"

    def to_dict(self) -> dict[str, Any]:
        return {
            "album_path": self.album_path,
            "album_name": self.album_name,
            "changes": [c.to_dict() for c in self.changes],
            "artwork_classification": self.artwork_classification,
            "duplicate_classification": self.duplicate_classification,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EnrichmentResult":
        return cls(
            album_path=data["album_path"],
            album_name=data.get("album_name", ""),
            changes=[MetadataChange.from_dict(c) for c in data.get("changes", [])],
            artwork_classification=data.get("artwork_classification", "NO_ARTWORK"),
            duplicate_classification=data.get("duplicate_classification", "UNIQUE"),
        )
