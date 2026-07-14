from __future__ import annotations

from pathlib import Path
from typing import Any

from src.enrichment import alias_loader
from src.interfaces.enrichment_stage import EnrichmentContext, EnrichmentStage
from src.models.metadata_change import MetadataChange

FOLDER_HIERARCHY_CONFIDENCE = 0.5


class ComposerEnrichmentStage(EnrichmentStage):
    """Composer is the highest-priority enrichment field. Priority order:

    1. Existing composer tag (never overwritten — only alias-normalized)
    2. MusicBrainz artist-credit "composer" relation
    3. Discogs credits
    4. Folder hierarchy (language/composer/album nesting), confidence 0.5 —
       a last resort only, since folder/tag naming in a real library can
       carry transliteration typos (e.g. "Illayaraja" for "Ilaiyaraaja"), so
       it's no longer trusted above independently-verified provider data.
    5. Composer alias mapping (applied on top of whichever value above was found)
    """

    @property
    def name(self) -> str:
        return "Composer Analysis"

    def analyze(self, album: dict[str, Any], context: EnrichmentContext) -> list[MetadataChange]:
        current = (album.get("composer") or "").strip()

        if current:
            canonical = alias_loader.resolve_composer_alias(current)
            if canonical:
                return [self._change(album, current, canonical, "alias_mapping", 0.95, f"alias_mapping: '{current}' -> '{canonical}'", "Normalized to canonical composer spelling via alias mapping")]
            return []

        musicbrainz = context.providers.get("musicbrainz")
        if musicbrainz is not None and hasattr(musicbrainz, "lookup_composer_credit"):
            result = musicbrainz.lookup_composer_credit(album.get("album", ""), album.get("artist"))
            if result:
                canonical = alias_loader.resolve_composer_alias(result.value) or result.value
                return [self._change(album, current or None, canonical, "musicbrainz", result.confidence, result.evidence, "Derived from MusicBrainz artist-credit relation")]

        discogs = context.providers.get("discogs")
        if discogs is not None and hasattr(discogs, "lookup_composer_credit"):
            result = discogs.lookup_composer_credit(album.get("album", ""), album.get("artist"))
            if result:
                canonical = alias_loader.resolve_composer_alias(result.value) or result.value
                return [self._change(album, current or None, canonical, "discogs", result.confidence, result.evidence, "Derived from Discogs release credits")]

        folder_value, folder_evidence = self._composer_from_folder(album, context)
        if folder_value:
            canonical = alias_loader.resolve_composer_alias(folder_value) or folder_value
            reason = "Derived from folder hierarchy (last resort — no MusicBrainz/Discogs match; folder names may contain transliteration typos, verify before applying)"
            return [self._change(album, current or None, canonical, "folder_hierarchy", FOLDER_HIERARCHY_CONFIDENCE, folder_evidence, reason)]

        return []

    @staticmethod
    def _composer_from_folder(album: dict[str, Any], context: EnrichmentContext) -> tuple[str | None, str]:
        root = context.report.get("root")
        if not root or not album.get("path"):
            return None, ""
        try:
            relative = Path(album["path"]).resolve().relative_to(Path(root).resolve())
        except ValueError:
            return None, ""
        parts = relative.parts
        if len(parts) >= 3:
            composer_folder = parts[1]
            return composer_folder, f"folder path: {relative.as_posix()}"
        if len(parts) == 2:
            folder_name = parts[1]
            album_title = (album.get("album") or "").strip().lower()
            if album_title and album_title != folder_name.strip().lower():
                return folder_name, f"folder path: {relative.as_posix()} (album title '{album.get('album')}' differs from folder name)"
        return None, ""

    @staticmethod
    def _change(album, current, proposed, source, confidence, evidence, reason) -> MetadataChange:
        return MetadataChange(
            field="composer",
            current_value=current,
            proposed_value=proposed,
            reason=reason,
            confidence=confidence,
            source=source,
            evidence=evidence,
            album_path=album.get("path", ""),
            album_name=album.get("album", ""),
        )
