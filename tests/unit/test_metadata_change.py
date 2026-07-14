from __future__ import annotations

from src.models.enrichment_result import EnrichmentResult
from src.models.metadata_change import MetadataChange


def test_metadata_change_round_trips_through_dict():
    change = MetadataChange(
        field="year",
        current_value="",
        proposed_value="2001",
        reason="Derived from MusicBrainz",
        confidence=0.99,
        source="musicbrainz",
        evidence="release-date=2001-09-28",
        album_path="/music/Tamil/Album",
        album_name="Album",
    )
    restored = MetadataChange.from_dict(change.to_dict())
    assert restored == change


def test_metadata_change_defaults_to_unapproved():
    change = MetadataChange(field="composer", current_value=None, proposed_value="X", reason="r", confidence=0.9, source="s", evidence="e")
    assert change.approved is False
    assert change.change_id  # auto-generated


def test_enrichment_result_round_trips_through_dict():
    change = MetadataChange(field="composer", current_value=None, proposed_value="X", reason="r", confidence=0.9, source="s", evidence="e")
    result = EnrichmentResult(album_path="/music/A", album_name="A", changes=[change], artwork_classification="GOOD_ARTWORK", duplicate_classification="UNIQUE")
    restored = EnrichmentResult.from_dict(result.to_dict())
    assert restored.album_path == result.album_path
    assert len(restored.changes) == 1
    assert restored.changes[0].proposed_value == "X"
