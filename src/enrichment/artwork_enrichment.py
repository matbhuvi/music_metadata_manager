from __future__ import annotations

from typing import Any

from src.enrichment.album_enrichment import AlbumEnrichmentStage
from src.interfaces.enrichment_stage import EnrichmentContext, EnrichmentStage
from src.models.metadata_change import MetadataChange

GOOD_ARTWORK = "GOOD_ARTWORK"
LOW_RES_ARTWORK = "LOW_RES_ARTWORK"
NO_ARTWORK = "NO_ARTWORK"

DEFAULT_GOOD_MIN = 1000
DEFAULT_LOW_RES_MIN = 500


class ArtworkEnrichmentStage(EnrichmentStage):
    """Classifies existing artwork (already detected by scanner.find_artwork,
    covering both folder images and embedded artwork) into three buckets.
    Embedded artwork is never classified as missing — only its resolution
    determines the bucket, matching scanner.py's artwork dict shape
    ({"source": "folder"|"embedded"|"missing", "width", "height", "path"}).

    When existing artwork isn't GOOD_ARTWORK, this stage doesn't stop at
    flagging it — it actively chases a replacement through three allowed
    sources, in order, before giving up:

      1. MusicBrainz release search (artist + album title) -> release MBID
      2. Cover Art Archive lookup by that MBID -> front cover image
      3. Discogs release search -> its own release images (real width/height)

    Every proposed_value is a concrete image URL returned by one of these
    APIs — nothing is ever fabricated. Only when all three come up empty
    does the change fall back to a manual-replacement recommendation with
    proposed_value=None.
    """

    @property
    def name(self) -> str:
        return "Artwork Analysis"

    def analyze(self, album: dict[str, Any], context: EnrichmentContext) -> list[MetadataChange]:
        thresholds = context.settings.get("artwork_thresholds", {})
        good_min_w = thresholds.get("good_min_width", DEFAULT_GOOD_MIN)
        good_min_h = thresholds.get("good_min_height", DEFAULT_GOOD_MIN)
        low_res_min_w = thresholds.get("low_res_min_width", DEFAULT_LOW_RES_MIN)
        low_res_min_h = thresholds.get("low_res_min_height", DEFAULT_LOW_RES_MIN)

        artwork = album.get("artwork") or {"source": "missing", "width": 0, "height": 0, "path": ""}
        classification = classify_artwork(artwork, good_min_w, good_min_h, low_res_min_w, low_res_min_h)
        album["_enrichment_artwork_classification"] = classification

        if classification == GOOD_ARTWORK:
            return []

        current_value = f"{artwork.get('width')}x{artwork.get('height')}" if artwork.get("width") else None
        replacement, trail = self._find_replacement_artwork(album, context)
        if replacement:
            value, source, confidence, evidence = replacement
            return [
                MetadataChange(
                    field="artwork",
                    current_value=current_value,
                    proposed_value=value,
                    reason=f"Existing artwork classified {classification} — found a replacement via {source}",
                    confidence=confidence,
                    source=source,
                    evidence=evidence,
                    album_path=album.get("path", ""),
                    album_name=album.get("album", ""),
                )
            ]

        diagnostic = "; ".join(trail) if trail else "no providers were available to check"
        evidence = f"source={artwork.get('source')}, resolution={artwork.get('width')}x{artwork.get('height')}; chase: {diagnostic}"
        reason = "No artwork detected (embedded or folder image)" if classification == NO_ARTWORK else "Artwork resolution below recommended minimum"
        return [
            MetadataChange(
                field="artwork",
                current_value=current_value,
                proposed_value=None,
                reason=f"{reason} — classified {classification}. Checked MusicBrainz/Cover Art Archive and Discogs; none had a usable replacement image.",
                confidence=1.0,
                source="embedded_artwork" if artwork.get("source") == "embedded" else "folder_scan",
                evidence=evidence,
                album_path=album.get("path", ""),
                album_name=album.get("album", ""),
            )
        ]

    @staticmethod
    def _find_replacement_artwork(
        album: dict[str, Any], context: EnrichmentContext
    ) -> tuple[tuple[str, str, float, str] | None, list[str]]:
        """Returns (replacement_or_None, diagnostic_trail). The trail records
        what was actually tried at each step (MBID resolved? which provider
        had nothing?) so a failed chase is debuggable from the exported
        evidence instead of a single opaque "nothing found" message."""
        album_name = AlbumEnrichmentStage.resolved_album_title(album)
        artist = album.get("artist")
        trail: list[str] = []

        musicbrainz = context.providers.get("musicbrainz")
        cover_art_archive = context.providers.get("cover_art_archive")
        if musicbrainz is not None and hasattr(musicbrainz, "lookup_release_mbid"):
            mbid = musicbrainz.lookup_release_mbid(album_name, artist)
            if mbid:
                trail.append(f"MusicBrainz resolved mbid={mbid} for '{album_name}' / '{artist or ''}'")
                if cover_art_archive is not None:
                    result = cover_art_archive.lookup_by_release_mbid(mbid)
                    if result:
                        return (result.value, "cover_art_archive", result.confidence, f"mbid={mbid}; {result.evidence}"), trail
                    trail.append(f"Cover Art Archive has no images for mbid={mbid}")
                else:
                    trail.append("Cover Art Archive provider unavailable")
            else:
                trail.append(f"MusicBrainz search found no release matching '{album_name}' / '{artist or ''}'")
        else:
            trail.append("MusicBrainz provider unavailable")

        discogs = context.providers.get("discogs")
        if discogs is not None and hasattr(discogs, "lookup_cover_art"):
            result = discogs.lookup_cover_art(album_name, artist)
            if result:
                return (result.value, "discogs", result.confidence, result.evidence), trail
            trail.append(f"Discogs search found no usable image for '{album_name}' / '{artist or ''}'")
        else:
            trail.append("Discogs provider unavailable (missing/invalid DISCOGS_TOKEN?)")

        return None, trail


def classify_artwork(
    artwork: dict[str, Any],
    good_min_w: int = DEFAULT_GOOD_MIN,
    good_min_h: int = DEFAULT_GOOD_MIN,
    low_res_min_w: int = DEFAULT_LOW_RES_MIN,
    low_res_min_h: int = DEFAULT_LOW_RES_MIN,
) -> str:
    width = artwork.get("width") or 0
    height = artwork.get("height") or 0
    if artwork.get("source") == "missing" or not width or not height:
        return NO_ARTWORK
    if width >= good_min_w and height >= good_min_h:
        return GOOD_ARTWORK
    if width >= low_res_min_w and height >= low_res_min_h:
        return LOW_RES_ARTWORK
    return NO_ARTWORK
