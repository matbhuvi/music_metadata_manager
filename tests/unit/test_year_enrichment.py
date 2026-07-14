from __future__ import annotations

from src.enrichment.year_enrichment import YearEnrichmentStage
from src.interfaces.metadata_provider import ProviderResult
from tests.conftest import build_context
from tests.mocks.mock_providers import MockDiscogsProvider, MockMusicBrainzProvider


def test_existing_year_is_never_overwritten(album_factory):
    album = album_factory(year="1999")
    context = build_context(report={"root": "/music", "albums": [album]})
    assert YearEnrichmentStage().analyze(album, context) == []


def test_musicbrainz_release_date_is_normalized_to_year(album_factory):
    album = album_factory(year=None)
    musicbrainz = MockMusicBrainzProvider(release=ProviderResult(value="2001-09-28", confidence=0.9, evidence="release-date=2001-09-28"))
    context = build_context(report={"root": "/music", "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = YearEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].proposed_value == "2001"
    assert changes[0].source == "musicbrainz"
    assert changes[0].evidence == "release-date=2001-09-28"


def test_folder_naming_convention_used_when_no_provider_hit(album_factory):
    album = album_factory(year=None, folder_name="Kadhal Kondein (2003)")
    context = build_context(report={"root": "/music", "albums": [album]})

    changes = YearEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].proposed_value == "2003"
    assert changes[0].source == "folder_naming"


def test_filename_pattern_used_as_last_resort(album_factory):
    album = album_factory(year=None, folder_name="Kadhal Kondein", tracks=[{"name": "Song - 2003", "path": "/x"}])
    context = build_context(report={"root": "/music", "albums": [album]})

    changes = YearEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].proposed_value == "2003"
    assert changes[0].source == "filename_pattern"


def test_conflicting_sources_pick_dominant_value_and_require_approval(album_factory):
    album = album_factory(year=None, folder_name="Album (2005)")
    musicbrainz = MockMusicBrainzProvider(release=ProviderResult(value="2001", confidence=0.9, evidence="release-date=2001"))
    discogs = MockDiscogsProvider(release=ProviderResult(value="2001", confidence=0.85, evidence="discogs.year=2001"))
    context = build_context(
        report={"root": "/music", "albums": [album]},
        providers={"musicbrainz": musicbrainz, "discogs": discogs},
    )

    changes = YearEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    change = changes[0]
    assert change.proposed_value == "2001"  # dominant: two sources agree on 2001 vs one folder vote for 2005
    assert change.approved is False
    assert "disagree" in change.reason
