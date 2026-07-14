from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

from scanner import normalize_year
from src.interfaces.enrichment_stage import EnrichmentContext, EnrichmentStage
from src.models.metadata_change import MetadataChange

FOLDER_YEAR_PATTERN = re.compile(r"(19|20)\d{2}")


class YearEnrichmentStage(EnrichmentStage):
    """Release year enrichment. Priority order:

    1. Existing YEAR tag / existing album year (already resolved into
       album["year"] by scanner.py's aggregate_tags + normalize_year — treated
       as already-final and never overwritten by itself)
    2. Spotify release year, MusicBrainz release year, Discogs release year
       (all collected as candidates — see `_dominant` below — rather than
       first-wins, so agreeing sources reinforce the same value)
    3. Folder naming convention (e.g. "Album Name (2001)")
    4. Filename pattern (e.g. track "Song - 2001.mp3")

    Values are always normalized to YYYY (scanner.normalize_year already
    strips full dates like 2001-09-28 -> 2001). When sources disagree, the
    dominant value is proposed but still requires approval.
    """

    @property
    def name(self) -> str:
        return "Year Analysis"

    def analyze(self, album: dict[str, Any], context: EnrichmentContext) -> list[MetadataChange]:
        current = normalize_year(album.get("year"))
        if current:
            return []

        candidates: list[tuple[str, float, str, str]] = []  # (value, confidence, source, evidence)

        spotify = context.providers.get("spotify")
        if spotify is not None:
            result = spotify.lookup_release(album.get("album", ""), album.get("artist"), composer=album.get("composer"), language=album.get("language"))
            if result:
                year = normalize_year(result.value)
                if year:
                    candidates.append((year, result.confidence, "spotify", result.evidence))

        musicbrainz = context.providers.get("musicbrainz")
        if musicbrainz is not None:
            result = musicbrainz.lookup_release(album.get("album", ""), album.get("artist"))
            if result:
                year = normalize_year(result.value)
                if year:
                    candidates.append((year, result.confidence, "musicbrainz", result.evidence))

        discogs = context.providers.get("discogs")
        if discogs is not None:
            result = discogs.lookup_release(album.get("album", ""), album.get("artist"))
            if result:
                year = normalize_year(result.value)
                if year:
                    candidates.append((year, result.confidence, "discogs", result.evidence))

        folder_year, folder_evidence = self._year_from_folder(album)
        if folder_year:
            candidates.append((folder_year, 0.6, "folder_naming", folder_evidence))

        filename_year, filename_evidence = self._year_from_filenames(album)
        if filename_year:
            candidates.append((filename_year, 0.5, "filename_pattern", filename_evidence))

        if not candidates:
            return []

        dominant_value, evidence_summary = self._dominant(candidates)
        best = max((c for c in candidates if c[0] == dominant_value), key=lambda c: c[1])

        reason = "Derived from source metadata"
        if len({c[0] for c in candidates}) > 1:
            reason = f"Multiple sources disagree ({evidence_summary}); dominant value selected — requires approval"

        return [
            MetadataChange(
                field="year",
                current_value=current,
                proposed_value=dominant_value,
                reason=reason,
                confidence=best[1],
                source=best[2],
                evidence=best[3],
                album_path=album.get("path", ""),
                album_name=album.get("album", ""),
            )
        ]

    @staticmethod
    def _year_from_folder(album: dict[str, Any]) -> tuple[str | None, str]:
        folder_name = album.get("folder_name", "")
        match = FOLDER_YEAR_PATTERN.search(folder_name)
        if match:
            return match.group(0), f"folder name: '{folder_name}'"
        return None, ""

    @staticmethod
    def _year_from_filenames(album: dict[str, Any]) -> tuple[str | None, str]:
        for track in album.get("tracks", []):
            name = track.get("name", "")
            match = FOLDER_YEAR_PATTERN.search(name)
            if match:
                return match.group(0), f"filename: '{name}'"
        return None, ""

    @staticmethod
    def _dominant(candidates: list[tuple[str, float, str, str]]) -> tuple[str, str]:
        counts = Counter(c[0] for c in candidates)
        dominant_value, _ = counts.most_common(1)[0]
        summary = ", ".join(f"{source}={value}" for value, _, source, _ in candidates)
        return dominant_value, summary
