from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


VALID_FIELDS = ("album", "artist", "year", "label", "composer", "artwork")


@dataclass
class MetadataChange:
    """A single traceable metadata recommendation for one album.

    Every change must be traceable to a source (see field `source`) and carry
    the raw evidence that produced it. Nothing here is invented — enrichment
    stages only populate this from tags, folder hierarchy, filenames,
    embedded artwork, MusicBrainz, Discogs, the local cache, or alias files.
    """

    field: str
    current_value: str | None
    proposed_value: str | None
    reason: str
    confidence: float
    source: str
    evidence: str
    album_path: str = ""
    album_name: str = ""
    change_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    approved: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "change_id": self.change_id,
            "album_path": self.album_path,
            "album_name": self.album_name,
            "field": self.field,
            "current_value": self.current_value,
            "proposed_value": self.proposed_value,
            "reason": self.reason,
            "confidence": self.confidence,
            "source": self.source,
            "evidence": self.evidence,
            "approved": self.approved,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MetadataChange":
        return cls(
            field=data["field"],
            current_value=data.get("current_value"),
            proposed_value=data.get("proposed_value"),
            reason=data.get("reason", ""),
            confidence=data.get("confidence", 0.0),
            source=data.get("source", ""),
            evidence=data.get("evidence", ""),
            album_path=data.get("album_path", ""),
            album_name=data.get("album_name", ""),
            change_id=data.get("change_id") or uuid.uuid4().hex,
            approved=bool(data.get("approved", False)),
        )
