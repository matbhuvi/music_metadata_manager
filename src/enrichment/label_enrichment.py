from __future__ import annotations

from typing import Any

from src.enrichment import alias_loader
from src.interfaces.enrichment_stage import EnrichmentContext, EnrichmentStage
from src.models.metadata_change import MetadataChange


class LabelEnrichmentStage(EnrichmentStage):
    """Label enrichment. Priority order:

    1. Existing label tag (only alias-normalized, never overwritten)
    2. Spotify label (tried first among providers — same rationale as
       AlbumEnrichmentStage)
    3. MusicBrainz label
    4. Discogs label
    5. Local cache (already consulted transparently by the provider clients
       via ProviderCache.get_or_fetch — a cache hit surfaces here with
       source == the original provider name, since the cache only stores
       provider responses, never a distinct value of its own)

    Album-level only: this stage is invoked once per album by the pipeline,
    never once per track.
    """

    @property
    def name(self) -> str:
        return "Label Analysis"

    def analyze(self, album: dict[str, Any], context: EnrichmentContext) -> list[MetadataChange]:
        current = (album.get("label") or "").strip()

        if current:
            canonical = alias_loader.resolve_label_alias(current)
            if canonical:
                return [self._change(album, current, canonical, "alias_mapping", 0.95, f"alias_mapping: '{current}' -> '{canonical}'", "Normalized to canonical label spelling via alias mapping")]
            return []

        spotify = context.providers.get("spotify")
        if spotify is not None:
            result = spotify.lookup_label(album.get("album", ""), album.get("artist"), composer=album.get("composer"), language=album.get("language"))
            if result:
                canonical = alias_loader.resolve_label_alias(result.value) or result.value
                return [self._change(album, current or None, canonical, "spotify", result.confidence, result.evidence, "Derived from Spotify album label")]

        musicbrainz = context.providers.get("musicbrainz")
        if musicbrainz is not None:
            result = musicbrainz.lookup_label(album.get("album", ""), album.get("artist"))
            if result:
                canonical = alias_loader.resolve_label_alias(result.value) or result.value
                return [self._change(album, current or None, canonical, "musicbrainz", result.confidence, result.evidence, "Derived from MusicBrainz label-info")]

        discogs = context.providers.get("discogs")
        if discogs is not None:
            result = discogs.lookup_label(album.get("album", ""), album.get("artist"))
            if result:
                canonical = alias_loader.resolve_label_alias(result.value) or result.value
                return [self._change(album, current or None, canonical, "discogs", result.confidence, result.evidence, "Derived from Discogs release label")]

        return []

    @staticmethod
    def _change(album, current, proposed, source, confidence, evidence, reason) -> MetadataChange:
        return MetadataChange(
            field="label",
            current_value=current,
            proposed_value=proposed,
            reason=reason,
            confidence=confidence,
            source=source,
            evidence=evidence,
            album_path=album.get("path", ""),
            album_name=album.get("album", ""),
        )
