from __future__ import annotations

import re
from typing import Any

from src.interfaces.enrichment_stage import EnrichmentContext, EnrichmentStage
from src.models.metadata_change import MetadataChange

FOLDER_NAMING_CONFIDENCE = 0.5
STRUCTURED_FOLDER_CONFIDENCE = 0.9
YEAR_PREFIX_RE = re.compile(r"^\s*(?:\(?\d{4}\)?\s*[-_. ]+)(?P<title>.+?)\s*$")


class AlbumEnrichmentStage(EnrichmentStage):
    """Album title enrichment. Unlike composer/label (which only
    alias-normalize an existing tag and never re-derive it), an existing
    album value is NOT trusted blindly here — scanner.py already falls back
    to the folder name when the tag is empty, so `album["album"]` can be a
    typo'd folder name (e.g. "Shamitaab" for canonical "Shamitabh") that
    looks like a real tag. Priority order:

    1. Spotify canonical album name — searched using language + album title
       + composer (degrading to title-only when composer/language aren't
       available), tried first since MusicBrainz's fuzzy search misses many
       of this library's soundtracks. Checked even when a value is already
       present, since that's the only way to catch a typo.
    2. MusicBrainz canonical release title.
    3. Discogs canonical release title.
    4. Folder name, only when nothing above yields a value at all (e.g. a
       genuinely empty tag with no folder fallback applied yet) — last
       resort, confidence 0.5, for the same transliteration-typo reasons
       folder hierarchy was demoted for composer.
    """

    @property
    def name(self) -> str:
        return "Album Analysis"

    def analyze(self, album: dict[str, Any], context: EnrichmentContext) -> list[MetadataChange]:
        current = (album.get("album") or "").strip()
        folder_title, folder_evidence = self._structured_folder_title(album)
        if folder_title and self._differs(current, folder_title):
            reason = "Existing album tag conflicts with structured album folder name"
            return [self._change(album, current, folder_title, "folder_naming", STRUCTURED_FOLDER_CONFIDENCE, folder_evidence, reason)]
        if folder_title and current:
            return []

        search_text = folder_title or current or (album.get("folder_name") or "").strip()
        if not search_text:
            return []

        spotify = context.providers.get("spotify")
        if spotify is not None and hasattr(spotify, "lookup_release_title"):
            result = spotify.lookup_release_title(search_text, album.get("artist"), composer=album.get("composer"), language=album.get("language"))
            if result and self._differs(current, result.value):
                return [self._change(album, current, result.value, "spotify", result.confidence, result.evidence, self._reason(current))]

        musicbrainz = context.providers.get("musicbrainz")
        if musicbrainz is not None and hasattr(musicbrainz, "lookup_release_title"):
            result = musicbrainz.lookup_release_title(search_text, album.get("artist"))
            if result and self._differs(current, result.value):
                return [self._change(album, current, result.value, "musicbrainz", result.confidence, result.evidence, self._reason(current))]

        discogs = context.providers.get("discogs")
        if discogs is not None and hasattr(discogs, "lookup_release_title"):
            result = discogs.lookup_release_title(search_text, album.get("artist"))
            if result and self._differs(current, result.value):
                return [self._change(album, current, result.value, "discogs", result.confidence, result.evidence, self._reason(current))]

        if not current:
            folder_name = (album.get("folder_name") or "").strip()
            if folder_name:
                reason = "Derived from folder name (last resort — no MusicBrainz/Discogs match; folder names may contain typos, verify before applying)"
                return [self._change(album, None, folder_name, "folder_naming", FOLDER_NAMING_CONFIDENCE, f"folder name: '{folder_name}'", reason)]

        return []

    @staticmethod
    def _structured_folder_title(album: dict[str, Any]) -> tuple[str | None, str]:
        folder_name = (album.get("folder_name") or "").strip()
        match = YEAR_PREFIX_RE.match(folder_name)
        if not match:
            return None, ""
        title = match.group("title").strip(" -_.")
        if not title:
            return None, ""
        return title, f"folder name: '{folder_name}'"

    @staticmethod
    def resolved_album_title(album: dict[str, Any]) -> str:
        folder_title, _ = AlbumEnrichmentStage._structured_folder_title(album)
        return folder_title or (album.get("album") or "")

    @staticmethod
    def _differs(current: str, proposed: str | None) -> bool:
        if not proposed:
            return False
        return current.strip().lower() != proposed.strip().lower()

    @staticmethod
    def _reason(current: str) -> str:
        if current:
            return "Existing album value differs from provider's canonical release title — may be a folder-name or tag typo"
        return "Derived from provider's canonical release title"

    @staticmethod
    def _change(album, current, proposed, source, confidence, evidence, reason) -> MetadataChange:
        return MetadataChange(
            field="album",
            current_value=current or None,
            proposed_value=proposed,
            reason=reason,
            confidence=confidence,
            source=source,
            evidence=evidence,
            album_path=album.get("path", ""),
            album_name=album.get("album", ""),
        )
