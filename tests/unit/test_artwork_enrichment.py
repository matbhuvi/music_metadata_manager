from __future__ import annotations

import pytest

from src.enrichment.artwork_enrichment import (
    GOOD_ARTWORK,
    LOW_RES_ARTWORK,
    NO_ARTWORK,
    ArtworkEnrichmentStage,
    classify_artwork,
)
from src.interfaces.metadata_provider import ProviderResult
from tests.conftest import build_context, make_artwork
from tests.mocks.mock_providers import MockCoverArtArchiveProvider, MockDiscogsProvider, MockMusicBrainzProvider


@pytest.mark.parametrize(
    "width,height,source,expected",
    [
        (1200, 1200, "folder", GOOD_ARTWORK),
        (1000, 1000, "embedded", GOOD_ARTWORK),
        (800, 800, "folder", LOW_RES_ARTWORK),
        (500, 500, "embedded", LOW_RES_ARTWORK),
        (300, 300, "folder", NO_ARTWORK),
        (0, 0, "missing", NO_ARTWORK),
    ],
)
def test_classify_artwork_buckets(width, height, source, expected):
    artwork = make_artwork(source=source, width=width, height=height)
    assert classify_artwork(artwork) == expected


def test_embedded_artwork_is_never_classified_as_missing():
    artwork = make_artwork(source="embedded", width=600, height=600)
    assert classify_artwork(artwork) == LOW_RES_ARTWORK  # not NO_ARTWORK / "missing"


def test_stage_produces_no_change_for_good_artwork(album_factory):
    album = album_factory(artwork=make_artwork(width=1200, height=1200))
    context = build_context(report={"albums": [album]})
    assert ArtworkEnrichmentStage().analyze(album, context) == []


def test_stage_flags_low_res_artwork_with_no_providers_available(album_factory):
    album = album_factory(artwork=make_artwork(width=600, height=600))
    context = build_context(report={"albums": [album]})
    changes = ArtworkEnrichmentStage().analyze(album, context)
    assert len(changes) == 1
    assert changes[0].proposed_value is None  # nothing to chase with, never invents a value
    assert "LOW_RES_ARTWORK" in changes[0].reason


def test_stage_flags_missing_artwork_with_no_providers_available(album_factory):
    album = album_factory(artwork=make_artwork(source="missing", width=0, height=0))
    context = build_context(report={"albums": [album]})
    changes = ArtworkEnrichmentStage().analyze(album, context)
    assert len(changes) == 1
    assert "NO_ARTWORK" in changes[0].reason


def test_musicbrainz_and_cover_art_archive_chain_finds_replacement(album_factory):
    album = album_factory(artwork=make_artwork(source="missing", width=0, height=0), album="12B", artist="Harris Jayaraj")
    musicbrainz = MockMusicBrainzProvider(mbid="abc-123-mbid")
    cover_art_archive = MockCoverArtArchiveProvider(
        result=ProviderResult(value="https://coverartarchive.org/release/abc-123-mbid/front-1200.jpg", confidence=0.9, evidence="1200px thumbnail available")
    )
    context = build_context(report={"albums": [album]}, providers={"musicbrainz": musicbrainz, "cover_art_archive": cover_art_archive})

    changes = ArtworkEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].proposed_value == "https://coverartarchive.org/release/abc-123-mbid/front-1200.jpg"
    assert changes[0].source == "cover_art_archive"
    assert "mbid=abc-123-mbid" in changes[0].evidence
    assert musicbrainz.calls == [("lookup_release_mbid", "12B", "Harris Jayaraj")]
    assert cover_art_archive.calls == ["abc-123-mbid"]


def test_artwork_lookup_uses_structured_folder_album_title(album_factory):
    album = album_factory(
        album="HIStory",
        folder_name="1982 - Thriller",
        path="/music/English/Michael Jackson/1982 - Thriller",
        artist="Michael Jackson",
        artwork=make_artwork(width=600, height=522),
    )
    musicbrainz = MockMusicBrainzProvider(mbid="thriller-mbid")
    cover_art_archive = MockCoverArtArchiveProvider(
        result=ProviderResult(value="https://coverartarchive.org/release/thriller/front.jpg", confidence=0.9, evidence="1200px thumbnail available")
    )
    context = build_context(report={"albums": [album]}, providers={"musicbrainz": musicbrainz, "cover_art_archive": cover_art_archive})

    changes = ArtworkEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].proposed_value == "https://coverartarchive.org/release/thriller/front.jpg"
    assert musicbrainz.calls == [("lookup_release_mbid", "Thriller", "Michael Jackson")]


def test_discogs_used_when_cover_art_archive_has_nothing_for_the_mbid(album_factory):
    album = album_factory(artwork=make_artwork(source="missing", width=0, height=0))
    musicbrainz = MockMusicBrainzProvider(mbid="abc-123-mbid")
    cover_art_archive = MockCoverArtArchiveProvider(result=None)  # MBID resolved but CAA has no images on file
    discogs = MockDiscogsProvider(cover_art=ProviderResult(value="https://img.discogs.com/front.jpg", confidence=0.85, evidence="discogs.images: 1200x1200 type=primary"))
    context = build_context(
        report={"albums": [album]},
        providers={"musicbrainz": musicbrainz, "cover_art_archive": cover_art_archive, "discogs": discogs},
    )

    changes = ArtworkEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].proposed_value == "https://img.discogs.com/front.jpg"
    assert changes[0].source == "discogs"


def test_discogs_used_when_musicbrainz_has_no_mbid_at_all(album_factory):
    album = album_factory(artwork=make_artwork(source="missing", width=0, height=0))
    musicbrainz = MockMusicBrainzProvider(mbid=None)
    cover_art_archive = MockCoverArtArchiveProvider(result=None)
    discogs = MockDiscogsProvider(cover_art=ProviderResult(value="https://img.discogs.com/front.jpg", confidence=0.7, evidence="discogs.images: 600x600 type=primary"))
    context = build_context(
        report={"albums": [album]},
        providers={"musicbrainz": musicbrainz, "cover_art_archive": cover_art_archive, "discogs": discogs},
    )

    changes = ArtworkEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].source == "discogs"
    assert cover_art_archive.calls == []  # never called with an mbid since none was resolved


def test_no_replacement_found_anywhere_falls_back_to_manual_recommendation(album_factory):
    album = album_factory(artwork=make_artwork(source="missing", width=0, height=0))
    musicbrainz = MockMusicBrainzProvider(mbid=None)
    discogs = MockDiscogsProvider(cover_art=None)
    context = build_context(report={"albums": [album]}, providers={"musicbrainz": musicbrainz, "discogs": discogs})

    changes = ArtworkEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].proposed_value is None
    assert "Checked MusicBrainz/Cover Art Archive and Discogs" in changes[0].reason
