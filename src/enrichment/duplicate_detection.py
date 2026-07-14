from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from src.interfaces.enrichment_stage import EnrichmentContext, EnrichmentStage
from src.models.metadata_change import MetadataChange

EXACT_DUPLICATE = "EXACT_DUPLICATE"
LIKELY_DUPLICATE = "LIKELY_DUPLICATE"
UNIQUE = "UNIQUE"

DEFAULT_SIMILARITY_THRESHOLD = 0.85


class DuplicateDetectionStage(EnrichmentStage):
    """Classifies each album as EXACT_DUPLICATE, LIKELY_DUPLICATE, or UNIQUE.
    Reuses scanner.py's already-computed report["duplicates"] (checksum and
    album-identity indexes) for exact matches, and adds album-name/folder
    similarity for near-duplicates. Recommendation-only — no files are ever
    deleted or modified by this stage.
    """

    @property
    def name(self) -> str:
        return "Duplicate Detection"

    def analyze(self, album: dict[str, Any], context: EnrichmentContext) -> list[MetadataChange]:
        duplicates = context.report.get("duplicates", {})
        classification, evidence = classify_duplicate(album, duplicates, context.report.get("albums", []), context.settings)
        album["_enrichment_duplicate_classification"] = classification
        if classification == UNIQUE:
            return []
        return [
            MetadataChange(
                field="duplicate_status",
                current_value=UNIQUE,
                proposed_value=classification,
                reason="Potential duplicate detected — review before any manual removal",
                confidence=1.0 if classification == EXACT_DUPLICATE else 0.75,
                source="checksum_index" if classification == EXACT_DUPLICATE else "album_similarity",
                evidence=evidence,
                album_path=album.get("path", ""),
                album_name=album.get("album", ""),
            )
        ]


def classify_duplicate(
    album: dict[str, Any],
    duplicates: dict[str, Any],
    all_albums: list[dict[str, Any]],
    settings: dict[str, Any] | None = None,
) -> tuple[str, str]:
    album_dupes = duplicates.get("album_duplicates", [])
    for group in album_dupes:
        paths = [item.get("path") for item in group.get("items", [])]
        if album.get("path") in paths and len(paths) > 1:
            return EXACT_DUPLICATE, f"checksum/identity match with {len(paths) - 1} other album(s): {group.get('album')}"

    threshold = (settings or {}).get("duplicate_thresholds", {}).get("album_similarity_likely", DEFAULT_SIMILARITY_THRESHOLD)
    album_name = (album.get("album") or "").strip().lower()
    folder_name = (album.get("folder_name") or "").strip().lower()
    if not album_name and not folder_name:
        return UNIQUE, ""

    for other in all_albums:
        if other.get("path") == album.get("path"):
            continue
        other_name = (other.get("album") or "").strip().lower()
        other_folder = (other.get("folder_name") or "").strip().lower()
        name_similarity = SequenceMatcher(None, album_name, other_name).ratio() if album_name and other_name else 0
        folder_similarity = SequenceMatcher(None, folder_name, other_folder).ratio() if folder_name and other_folder else 0
        similarity = max(name_similarity, folder_similarity)
        if similarity >= threshold:
            return LIKELY_DUPLICATE, f"similarity={similarity:.2f} with album '{other.get('album')}' at {other.get('path')}"

    return UNIQUE, ""
