from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from src.enrichment import scoring
from src.enrichment.album_enrichment import AlbumEnrichmentStage
from src.enrichment.artist_normalization import ArtistNormalizationStage, load_normalization_config
from src.enrichment.artwork_enrichment import ArtworkEnrichmentStage
from src.enrichment.composer_enrichment import ComposerEnrichmentStage
from src.enrichment.duplicate_detection import DuplicateDetectionStage, UNIQUE
from src.enrichment.label_enrichment import LabelEnrichmentStage
from src.enrichment.providers.cache import ProviderCache
from src.enrichment.providers.cover_art_archive import CoverArtArchiveProvider
from src.enrichment.providers.discogs_provider import DiscogsProvider
from src.enrichment.providers.musicbrainz_provider import MusicBrainzProvider
from src.enrichment.providers.spotify_provider import SpotifyProvider
from src.enrichment.year_enrichment import YearEnrichmentStage
from src.interfaces.enrichment_stage import EnrichmentContext
from src.models.enrichment_result import EnrichmentResult
from src.models.enrichment_summary import EnrichmentSummary

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SETTINGS_PATH = REPO_ROOT / "config" / "enrichment_settings.json"

# Fixed execution order, matching the required "Stages" progress list.
STAGE_CLASSES = [
    AlbumEnrichmentStage,
    ComposerEnrichmentStage,
    YearEnrichmentStage,
    LabelEnrichmentStage,
    ArtworkEnrichmentStage,
    ArtistNormalizationStage,
    DuplicateDetectionStage,
]


def load_settings() -> dict[str, Any]:
    if not SETTINGS_PATH.exists():
        return {}
    return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))


def build_context(report: dict[str, Any], settings: dict[str, Any] | None = None, providers: dict[str, Any] | None = None) -> EnrichmentContext:
    settings = settings if settings is not None else load_settings()
    if providers is None:
        cache_path = Path(settings.get("cache", {}).get("provider_cache_path", "enrichment_data/.provider_cache.json"))
        if not cache_path.is_absolute():
            cache_path = REPO_ROOT / cache_path
        cache = ProviderCache(cache_path)
        providers = {
            "spotify": SpotifyProvider(settings, cache=cache),
            "musicbrainz": MusicBrainzProvider(settings, cache=cache),
            "discogs": DiscogsProvider(settings, cache=cache),
            "cover_art_archive": CoverArtArchiveProvider(settings, cache=cache),
        }
    return EnrichmentContext(
        report=report,
        providers=providers,
        aliases={"artist_normalization": load_normalization_config()},
        settings=settings,
    )


def run_enrichment(
    report: dict[str, Any],
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    context: EnrichmentContext | None = None,
) -> tuple[list[EnrichmentResult], EnrichmentSummary]:
    """Runs every enrichment stage, in order, across every album in `report`.
    Stages never mutate the input report — each stage returns
    recommendations that are collected into one EnrichmentResult per album.
    """
    started = datetime.now()
    context = context or build_context(report)
    albums = report.get("albums", [])
    stages = [cls() for cls in STAGE_CLASSES]

    results_by_path: dict[str, EnrichmentResult] = {
        album.get("path", f"unknown-{i}"): EnrichmentResult(album_path=album.get("path", ""), album_name=album.get("album", ""))
        for i, album in enumerate(albums)
    }

    total_units = len(albums) * len(stages)
    completed_units = 0
    recommendations_generated = 0

    for stage in stages:
        for album in albums:
            changes = stage.analyze(album, context)
            result = results_by_path[album.get("path", "")]
            result.changes.extend(changes)
            recommendations_generated += len(changes)

            artwork_classification = album.pop("_enrichment_artwork_classification", None)
            if artwork_classification:
                result.artwork_classification = artwork_classification
            duplicate_classification = album.pop("_enrichment_duplicate_classification", None)
            if duplicate_classification:
                result.duplicate_classification = duplicate_classification

            completed_units += 1
            current_album_name = album.get("album") or album.get("folder_name") or ""
            _emit_progress(progress_callback, started, stage.name, current_album_name, completed_units, total_units, len(albums), recommendations_generated)

    results = list(results_by_path.values())
    summary = _build_summary(albums, results)
    return results, summary


def _build_summary(albums: list[dict[str, Any]], results: list[EnrichmentResult]) -> EnrichmentSummary:
    all_changes = [c for r in results for c in r.changes]
    results_by_path = {r.album_path: r for r in results}

    current_total = 0.0
    projected_total = 0.0
    duplicates_found = 0

    for album in albums:
        result = results_by_path.get(album.get("path", ""))
        changes = result.changes if result else []
        current_total += scoring.current_album_score(album)
        projected_total += scoring.projected_album_score(album, changes)
        if result and result.duplicate_classification != UNIQUE:
            duplicates_found += 1

    return scoring.build_summary(
        albums_analyzed=len(albums),
        all_changes=all_changes,
        current_total=current_total,
        projected_total=projected_total,
        duplicates_found=duplicates_found,
    )


def _emit_progress(
    progress_callback: Callable[[dict[str, Any]], None] | None,
    started: datetime,
    current_stage: str,
    current_album: str,
    completed_units: int,
    total_units: int,
    total_albums: int,
    recommendations_generated: int,
) -> None:
    if not progress_callback:
        return
    elapsed = max((datetime.now() - started).total_seconds(), 0.01)
    percent = (completed_units / total_units * 100) if total_units else 100
    eta = None
    if 0 < completed_units < total_units:
        eta = int((elapsed / completed_units) * (total_units - completed_units))
    albums_analyzed = min(total_albums, (completed_units + len(STAGE_CLASSES) - 1) // max(len(STAGE_CLASSES), 1)) if total_units else total_albums
    progress_callback(
        {
            "albums_analyzed": albums_analyzed,
            "total_albums": total_albums,
            "current_album": current_album,
            "recommendations_generated": recommendations_generated,
            "current_stage": current_stage,
            "elapsed_seconds": int(elapsed),
            "estimated_remaining_seconds": eta,
            "percent": round(percent, 1),
        }
    )
