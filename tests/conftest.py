from __future__ import annotations

import pytest

from src.interfaces.enrichment_stage import EnrichmentContext


def make_artwork(source="folder", width=1200, height=1200, path="/music/Tamil/Test Album/cover.jpg"):
    return {"source": source, "path": path, "width": width, "height": height}


def make_album(**overrides):
    album = {
        "album": "Test Album",
        "folder_name": "Test Album",
        "path": "/music/Tamil/Test Album",
        "language": "Tamil",
        "artist": "Test Artist",
        "year": "2001",
        "label": "Test Label",
        "composer": "Test Composer",
        "dynamic_range": None,
        "artwork": make_artwork(),
        "score": 100,
        "missing": [],
        "tracks": [],
        "track_count": 0,
        "duplicate_key": "fixed-duplicate-key",
    }
    album.update(overrides)
    return album


def make_report(albums=None, root="/music", duplicates=None):
    albums = albums if albums is not None else [make_album()]
    return {
        "root": root,
        "generated_at": "2026-01-01T00:00:00",
        "duration_seconds": 1.0,
        "summary": {
            "total_albums": len(albums),
            "total_tracks": sum(a.get("track_count", 0) for a in albums),
            "overall_metadata_score": round(sum(a.get("score", 0) for a in albums) / len(albums)) if albums else 0,
        },
        "completeness": [],
        "best_albums": albums[:20],
        "attention_albums": [a for a in albums if a.get("score", 0) < 100],
        "missing": {"composer": [], "label": [], "artwork": []},
        "track_errors": [],
        "language_counts": [],
        "composer_counts": [],
        "duplicates": duplicates or {"checksum_duplicates": [], "album_duplicates": []},
        "artwork_quality": [],
        "year_distribution": [],
        "albums": albums,
    }


@pytest.fixture
def album_factory():
    return make_album


@pytest.fixture
def report_factory():
    return make_report


@pytest.fixture
def empty_context():
    return EnrichmentContext(report=make_report(), providers={}, aliases={}, settings={})


def build_context(report, providers=None, aliases=None, settings=None):
    return EnrichmentContext(report=report, providers=providers or {}, aliases=aliases or {}, settings=settings or {})


@pytest.fixture
def context_factory():
    return build_context
