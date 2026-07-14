from __future__ import annotations

from typing import Any

from src.models.metadata_change import MetadataChange
from src.models.enrichment_summary import EnrichmentSummary

# Mirrors scanner.score_album's weights exactly (album/artist/year/label/
# composer/cover_art) — enrichment never redefines its own scoring model.
DEFAULT_SCORE_WEIGHTS = {
    "album": 20,
    "artist": 20,
    "year": 15,
    "label": 15,
    "composer": 20,
    "artwork": 10,
}

# MetadataChange.field values that map onto score_weights keys.
_FIELD_TO_WEIGHT_KEY = {
    "album": "album",
    "artist": "artist",
    "year": "year",
    "label": "label",
    "composer": "composer",
    "artwork": "artwork",
}


def current_album_score(album: dict[str, Any], weights: dict[str, int] | None = None) -> int:
    """Delegates to the same field-presence logic as scanner.score_album,
    just generalized to the enrichment weight table (artwork instead of
    cover_art) so the two scores stay numerically identical when weights match.
    """
    weights = weights or DEFAULT_SCORE_WEIGHTS
    artwork = album.get("artwork") or {}
    has_artwork = bool(artwork.get("width")) and artwork.get("width", 0) >= 1000 and artwork.get("height", 0) >= 1000
    present = {
        "album": bool(album.get("album")),
        "artist": bool(album.get("artist")),
        "year": bool(album.get("year")),
        "label": bool(album.get("label")),
        "composer": bool(album.get("composer")),
        "artwork": has_artwork,
    }
    return sum(weight for field, weight in weights.items() if present.get(field))


def projected_album_score(album: dict[str, Any], changes: list[MetadataChange], weights: dict[str, int] | None = None) -> int:
    """Applies every APPLICABLE approved-eligible change (i.e. one with a
    concrete, non-null proposed_value — artwork-missing recommendations with
    no replacement image never count toward the projection since nothing
    would actually be written).
    """
    weights = weights or DEFAULT_SCORE_WEIGHTS
    artwork = album.get("artwork") or {}
    projected_fields = {
        "album": bool(album.get("album")),
        "artist": bool(album.get("artist")),
        "year": bool(album.get("year")),
        "label": bool(album.get("label")),
        "composer": bool(album.get("composer")),
        "artwork": bool(artwork.get("width")) and artwork.get("width", 0) >= 1000 and artwork.get("height", 0) >= 1000,
    }

    for change in changes:
        weight_key = _FIELD_TO_WEIGHT_KEY.get(change.field)
        if weight_key and change.proposed_value:
            projected_fields[weight_key] = True

    return sum(weight for field, weight in weights.items() if projected_fields.get(field))


def build_summary(
    albums_analyzed: int,
    all_changes: list[MetadataChange],
    current_total: float,
    projected_total: float,
    duplicates_found: int,
) -> EnrichmentSummary:
    def count(field: str) -> int:
        return sum(1 for c in all_changes if c.field == field)

    improvement = 0.0
    if current_total:
        improvement = round(((projected_total - current_total) / current_total) * 100, 1)
    elif projected_total:
        improvement = 100.0

    return EnrichmentSummary(
        albums_analyzed=albums_analyzed,
        album_fixes=count("album"),
        composer_fixes=count("composer"),
        year_fixes=count("year"),
        label_fixes=count("label"),
        artwork_fixes=count("artwork"),
        artist_fixes=count("artist"),
        duplicates_found=duplicates_found,
        current_score=round(current_total, 1),
        projected_score=round(projected_total, 1),
        improvement_percent=improvement,
    )
