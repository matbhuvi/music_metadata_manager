from __future__ import annotations

from src.enrichment import scoring
from src.models.metadata_change import MetadataChange
from tests.conftest import make_artwork


def test_current_album_score_full_marks(album_factory):
    album = album_factory(artwork=make_artwork(width=1200, height=1200))
    assert scoring.current_album_score(album) == 100  # 20+20+15+15+20+10


def test_current_album_score_missing_fields(album_factory):
    album = album_factory(composer=None, label=None, artwork=make_artwork(source="missing", width=0, height=0))
    assert scoring.current_album_score(album) == 20 + 20 + 15  # album + artist + year only


def test_projected_score_counts_only_changes_with_proposed_value(album_factory):
    album = album_factory(composer=None, label=None, artwork=make_artwork(source="missing", width=0, height=0))
    changes = [
        MetadataChange(field="composer", current_value=None, proposed_value="A. R. Rahman", reason="", confidence=0.99, source="folder_hierarchy", evidence=""),
        MetadataChange(field="artwork", current_value=None, proposed_value=None, reason="", confidence=1.0, source="folder_scan", evidence=""),
    ]
    projected = scoring.projected_album_score(album, changes)
    # composer change (proposed_value set) counts; artwork change (proposed_value None) does not
    assert projected == 20 + 20 + 15 + 20  # album + artist + year + composer, no label/artwork


def test_build_summary_counts_and_improvement():
    changes = [
        MetadataChange(field="composer", current_value=None, proposed_value="X", reason="", confidence=0.99, source="folder_hierarchy", evidence=""),
        MetadataChange(field="year", current_value=None, proposed_value="2001", reason="", confidence=0.9, source="musicbrainz", evidence=""),
    ]
    summary = scoring.build_summary(albums_analyzed=2, all_changes=changes, current_total=100.0, projected_total=150.0, duplicates_found=1)

    assert summary.albums_analyzed == 2
    assert summary.composer_fixes == 1
    assert summary.year_fixes == 1
    assert summary.duplicates_found == 1
    assert summary.current_score == 100.0
    assert summary.projected_score == 150.0
    assert summary.improvement_percent == 50.0


def test_build_summary_handles_zero_current_score():
    summary = scoring.build_summary(albums_analyzed=1, all_changes=[], current_total=0.0, projected_total=0.0, duplicates_found=0)
    assert summary.improvement_percent == 0.0
