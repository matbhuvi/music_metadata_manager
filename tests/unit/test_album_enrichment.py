from __future__ import annotations

from src.enrichment.album_enrichment import AlbumEnrichmentStage
from src.interfaces.metadata_provider import ProviderResult
from tests.conftest import build_context
from tests.mocks.mock_providers import MockDiscogsProvider, MockMusicBrainzProvider


def test_existing_album_matching_provider_title_is_not_changed(album_factory):
    album = album_factory(album="Shamitabh")
    musicbrainz = MockMusicBrainzProvider(title=ProviderResult(value="Shamitabh", confidence=0.9, evidence="release-title=Shamitabh (relevance score=100)"))
    context = build_context(report={"root": "/music", "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert changes == []
    assert musicbrainz.calls  # existing value IS validated against the provider, not blindly trusted


def test_existing_album_typo_is_corrected_by_musicbrainz():
    """Reproduces the real bug: a folder-derived tag 'Shamitaab' (typo) must
    be flagged and corrected once MusicBrainz's canonical title is known,
    even though a value was already present."""
    album = {"album": "Shamitaab", "folder_name": "Shamitaab", "path": "/music/Hindi/Illayaraja/Shamitaab", "artist": "Illayaraja"}
    musicbrainz = MockMusicBrainzProvider(title=ProviderResult(value="Shamitabh", confidence=0.85, evidence="release-title=Shamitabh (relevance score=85)"))
    context = build_context(report={"root": "/music", "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    change = changes[0]
    assert change.field == "album"
    assert change.current_value == "Shamitaab"
    assert change.proposed_value == "Shamitabh"
    assert change.source == "musicbrainz"
    assert change.confidence == 0.85
    assert "differs from provider" in change.reason


def test_structured_folder_title_corrects_stale_album_tag_before_provider_lookup():
    album = {
        "album": "HIStory",
        "folder_name": "1982 - Thriller",
        "path": "/music/English/Michael Jackson/1982 - Thriller",
        "artist": "Michael Jackson",
    }
    musicbrainz = MockMusicBrainzProvider(title=ProviderResult(value="Tourist History", confidence=0.64, evidence="bad fuzzy match"))
    context = build_context(report={"root": "/music", "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    change = changes[0]
    assert change.current_value == "HIStory"
    assert change.proposed_value == "Thriller"
    assert change.source == "folder_naming"
    assert change.confidence == 0.9
    assert "structured album folder" in change.reason
    assert musicbrainz.calls == []


def test_structured_folder_title_matching_current_skips_provider_fuzzy_change():
    album = {
        "album": "HIStory",
        "folder_name": "1995 - History",
        "path": "/music/English/Michael Jackson/1995 - History",
        "artist": "Michael Jackson",
    }
    musicbrainz = MockMusicBrainzProvider(title=ProviderResult(value="Tourist History", confidence=0.64, evidence="bad fuzzy match"))
    context = build_context(report={"root": "/music", "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert changes == []
    assert musicbrainz.calls == []


def test_discogs_used_when_musicbrainz_has_no_title():
    album = {"album": "Shamitaab", "folder_name": "Shamitaab", "path": "/music/Hindi/Illayaraja/Shamitaab", "artist": "Illayaraja"}
    musicbrainz = MockMusicBrainzProvider(title=None)
    discogs = MockDiscogsProvider(title=ProviderResult(value="Shamitabh", confidence=0.8, evidence="discogs.title=Shamitabh"))
    context = build_context(
        report={"root": "/music", "albums": [album]},
        providers={"musicbrainz": musicbrainz, "discogs": discogs},
    )

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].source == "discogs"
    assert changes[0].proposed_value == "Shamitabh"


def test_missing_album_derived_from_provider():
    album = {"album": "", "folder_name": "Shamitaab", "path": "/music/Hindi/Illayaraja/Shamitaab", "artist": "Illayaraja"}
    musicbrainz = MockMusicBrainzProvider(title=ProviderResult(value="Shamitabh", confidence=0.85, evidence="release-title=Shamitabh (relevance score=85)"))
    context = build_context(report={"root": "/music", "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    change = changes[0]
    assert change.current_value is None
    assert change.proposed_value == "Shamitabh"
    assert change.source == "musicbrainz"


def test_missing_album_falls_back_to_folder_name_as_last_resort():
    album = {"album": "", "folder_name": "Some Album", "path": "/music/Tamil/Some Album", "artist": "Some Artist"}
    context = build_context(report={"root": "/music", "albums": [album]}, providers={})

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    change = changes[0]
    assert change.source == "folder_naming"
    assert change.confidence == 0.5
    assert change.proposed_value == "Some Album"
    assert "last resort" in change.reason


def test_no_signal_yields_no_change(album_factory):
    album = album_factory(album="Test Album")
    context = build_context(report={"root": "/music", "albums": [album]}, providers={})

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert changes == []


def test_case_and_whitespace_insensitive_match_yields_no_change(album_factory):
    album = album_factory(album="  shamitabh  ")
    musicbrainz = MockMusicBrainzProvider(title=ProviderResult(value="Shamitabh", confidence=0.9, evidence="release-title=Shamitabh"))
    context = build_context(report={"root": "/music", "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = AlbumEnrichmentStage().analyze(album, context)

    assert changes == []
