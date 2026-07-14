from __future__ import annotations

from src.enrichment.duplicate_detection import (
    EXACT_DUPLICATE,
    LIKELY_DUPLICATE,
    UNIQUE,
    DuplicateDetectionStage,
    classify_duplicate,
)
from tests.conftest import build_context


def test_exact_duplicate_via_album_duplicates_index(album_factory):
    album_a = album_factory(path="/music/Tamil/Album A", album="Album A")
    album_b = album_factory(path="/music/Tamil/Album A Copy", album="Album A")
    duplicates = {
        "album_duplicates": [
            {"album": "Album A", "duplicate_count": 2, "items": [{"path": album_a["path"]}, {"path": album_b["path"]}]}
        ],
        "checksum_duplicates": [],
    }

    classification, evidence = classify_duplicate(album_a, duplicates, [album_a, album_b])

    assert classification == EXACT_DUPLICATE
    assert "checksum/identity match" in evidence


def test_likely_duplicate_via_name_similarity(album_factory):
    album_a = album_factory(path="/music/Tamil/Kadhal Kondein", album="Kadhal Kondein")
    album_b = album_factory(path="/music/Tamil/Kadhal Kondain", album="Kadhal Kondain")
    duplicates = {"album_duplicates": [], "checksum_duplicates": []}

    classification, evidence = classify_duplicate(album_a, duplicates, [album_a, album_b])

    assert classification == LIKELY_DUPLICATE
    assert "similarity=" in evidence


def test_unique_album_has_no_match(album_factory):
    album_a = album_factory(path="/music/Tamil/Kadhal Kondein", album="Kadhal Kondein", folder_name="Kadhal Kondein")
    album_b = album_factory(path="/music/Tamil/Completely Different", album="Completely Different", folder_name="Completely Different")
    duplicates = {"album_duplicates": [], "checksum_duplicates": []}

    classification, evidence = classify_duplicate(album_a, duplicates, [album_a, album_b])

    assert classification == UNIQUE
    assert evidence == ""


def test_stage_produces_no_change_for_unique(album_factory):
    album = album_factory()
    context = build_context(report={"duplicates": {"album_duplicates": [], "checksum_duplicates": []}, "albums": [album]})
    assert DuplicateDetectionStage().analyze(album, context) == []


def test_stage_produces_change_for_exact_duplicate(album_factory):
    album_a = album_factory(path="/music/Tamil/Album A", album="Album A")
    album_b = album_factory(path="/music/Tamil/Album A Copy", album="Album A")
    duplicates = {
        "album_duplicates": [
            {"album": "Album A", "duplicate_count": 2, "items": [{"path": album_a["path"]}, {"path": album_b["path"]}]}
        ],
        "checksum_duplicates": [],
    }
    context = build_context(report={"duplicates": duplicates, "albums": [album_a, album_b]})

    changes = DuplicateDetectionStage().analyze(album_a, context)

    assert len(changes) == 1
    assert changes[0].proposed_value == EXACT_DUPLICATE
    assert changes[0].confidence == 1.0
