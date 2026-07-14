from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.interfaces.enrichment_stage import EnrichmentContext, EnrichmentStage
from src.models.metadata_change import MetadataChange

CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "artist_normalization.json"

_DEFAULT_CONFIG = {
    "separators": [" & ", " and ", ", ", "; ", " / ", " with "],
    "canonical_joiner": " & ",
    "canonical_list_separator": ", ",
    "canonical_final_joiner": " & ",
}


def load_normalization_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return dict(_DEFAULT_CONFIG)
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def split_artist_names(value: str, separators: list[str]) -> list[str]:
    pattern = "|".join(re.escape(sep) for sep in sorted(separators, key=len, reverse=True))
    parts = [p.strip() for p in re.split(pattern, value) if p.strip()]
    return parts


def normalize_artist_formatting(value: str, config: dict[str, Any] | None = None) -> str:
    """Rewrites only the JOINER formatting between multiple artist names into
    a canonical form. Never modifies the names/spelling themselves."""
    config = config or load_normalization_config()
    if not value:
        return value
    names = split_artist_names(value, config["separators"])
    if len(names) <= 1:
        return value.strip()
    if len(names) == 2:
        return config["canonical_joiner"].join(names)
    head = config["canonical_list_separator"].join(names[:-1])
    return f"{head}{config['canonical_final_joiner']}{names[-1]}"


class ArtistNormalizationStage(EnrichmentStage):
    """Normalizes multi-artist joiner formatting (e.g. "KK and Mahalakshmi
    Iyer" -> "KK & Mahalakshmi Iyer"). Formatting-only — never modifies the
    artist names themselves, and never proposes a change for single-artist
    values or values already in canonical form.
    """

    @property
    def name(self) -> str:
        return "Artist Analysis"

    def analyze(self, album: dict[str, Any], context: EnrichmentContext) -> list[MetadataChange]:
        current = (album.get("artist") or "").strip()
        if not current:
            return []
        config = context.aliases.get("artist_normalization") or load_normalization_config()
        canonical = normalize_artist_formatting(current, config)
        if canonical == current:
            return []
        return [
            MetadataChange(
                field="artist",
                current_value=current,
                proposed_value=canonical,
                reason="Normalized multi-artist joiner formatting",
                confidence=0.9,
                source="artist_normalization",
                evidence=f"raw value: '{current}'",
                album_path=album.get("path", ""),
                album_name=album.get("album", ""),
            )
        ]
