from __future__ import annotations

from src.enrichment import alias_loader
from src.enrichment.label_enrichment import LabelEnrichmentStage
from src.interfaces.metadata_provider import ProviderResult
from tests.conftest import build_context
from tests.mocks.mock_providers import MockDiscogsProvider, MockMusicBrainzProvider


def setup_function(_):
    alias_loader.reset_cache()


def test_existing_valid_label_is_never_overwritten(album_factory):
    album = album_factory(label="Sony Music Entertainment India")
    context = build_context(report={"root": "/music", "albums": [album]})
    assert LabelEnrichmentStage().analyze(album, context) == []


def test_existing_label_alias_is_normalized(album_factory):
    album = album_factory(label="Sony Music")
    context = build_context(report={"root": "/music", "albums": [album]})
    changes = LabelEnrichmentStage().analyze(album, context)
    assert len(changes) == 1
    assert changes[0].proposed_value == "Sony Music Entertainment India"
    assert changes[0].source == "alias_mapping"


def test_musicbrainz_label_used_when_missing(album_factory):
    album = album_factory(label=None)
    musicbrainz = MockMusicBrainzProvider(label=ProviderResult(value="Think Music India", confidence=0.85, evidence="label-info=Think Music India"))
    context = build_context(report={"root": "/music", "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = LabelEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].proposed_value == "Think Music"  # alias-normalized
    assert changes[0].source == "musicbrainz"


def test_discogs_label_used_when_musicbrainz_has_nothing(album_factory):
    album = album_factory(label=None)
    musicbrainz = MockMusicBrainzProvider(label=None)
    discogs = MockDiscogsProvider(label=ProviderResult(value="Tips Music", confidence=0.8, evidence="discogs.label=Tips Music"))
    context = build_context(
        report={"root": "/music", "albums": [album]},
        providers={"musicbrainz": musicbrainz, "discogs": discogs},
    )

    changes = LabelEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].source == "discogs"
    assert changes[0].proposed_value == "Tips Industries"  # alias-normalized
