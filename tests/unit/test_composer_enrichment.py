from __future__ import annotations

from src.enrichment import alias_loader
from src.enrichment.composer_enrichment import ComposerEnrichmentStage
from src.interfaces.metadata_provider import ProviderResult
from tests.conftest import build_context
from tests.mocks.mock_providers import MockDiscogsProvider, MockMusicBrainzProvider


def setup_function(_):
    alias_loader.reset_cache()


def test_existing_valid_composer_is_never_overwritten(album_factory):
    album = album_factory(composer="A. R. Rahman")
    context = build_context(report={"root": "/music", "albums": [album]})
    changes = ComposerEnrichmentStage().analyze(album, context)
    assert changes == []


def test_existing_alias_is_normalized(album_factory):
    album = album_factory(composer="AR Rahman")
    context = build_context(report={"root": "/music", "albums": [album]})
    changes = ComposerEnrichmentStage().analyze(album, context)
    assert len(changes) == 1
    change = changes[0]
    assert change.field == "composer"
    assert change.current_value == "AR Rahman"
    assert change.proposed_value == "A. R. Rahman"
    assert change.source == "alias_mapping"
    assert change.confidence == 0.95
    assert change.approved is False


def test_folder_hierarchy_used_when_composer_missing_and_no_provider_match(tmp_path, album_factory):
    """Folder hierarchy is now a last-resort fallback (lower confidence),
    only used when no provider is available/matches — never trusted above
    an independently-verified provider result."""
    root = tmp_path / "MusicLibrary"
    album_dir = root / "Tamil" / "Harris Jeyaraj"
    album_dir.mkdir(parents=True)
    album = album_factory(composer="", album="12B", path=str(album_dir))
    context = build_context(report={"root": str(root), "albums": [album]})

    changes = ComposerEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    change = changes[0]
    assert change.source == "folder_hierarchy"
    assert change.confidence == 0.5
    assert change.proposed_value == "Harris Jayaraj"  # alias-normalized
    assert "folder path" in change.evidence
    assert "last resort" in change.reason


def test_musicbrainz_takes_priority_over_a_typo_d_folder_name(tmp_path, album_factory):
    """Reproduces the real bug that motivated deprioritizing folder names:
    a folder named 'Illayaraja' (transliteration typo) must not win over a
    correct MusicBrainz composer credit, even though it used to (folder
    hierarchy was previously checked before providers)."""
    root = tmp_path / "MusicLibrary"
    album_dir = root / "Hindi" / "Illayaraja"
    album_dir.mkdir(parents=True)
    album = album_factory(composer="", album="Shamitaab", path=str(album_dir))
    musicbrainz = MockMusicBrainzProvider(composer=ProviderResult(value="Ilaiyaraaja", confidence=0.85, evidence="relation=composer:Ilaiyaraaja"))
    context = build_context(report={"root": str(root), "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = ComposerEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].source == "musicbrainz"
    assert changes[0].proposed_value == "Ilaiyaraaja"
    assert musicbrainz.calls  # provider was actually consulted before the folder was ever considered


def test_no_signal_yields_no_change_when_album_matches_folder(tmp_path, album_factory):
    root = tmp_path / "MusicLibrary"
    album_dir = root / "Tamil" / "Some Album"
    album_dir.mkdir(parents=True)
    album = album_factory(composer="", album="Some Album", path=str(album_dir))
    context = build_context(report={"root": str(root), "albums": [album]})

    changes = ComposerEnrichmentStage().analyze(album, context)

    assert changes == []


def test_musicbrainz_credit_used_as_fallback(tmp_path, album_factory):
    root = tmp_path / "MusicLibrary"
    album_dir = root / "Tamil" / "Some Album"
    album_dir.mkdir(parents=True)
    album = album_factory(composer="", album="Some Album", path=str(album_dir))
    musicbrainz = MockMusicBrainzProvider(composer=ProviderResult(value="Ilaiyaraaja", confidence=0.85, evidence="relation=composer:Ilaiyaraaja"))
    context = build_context(report={"root": str(root), "albums": [album]}, providers={"musicbrainz": musicbrainz})

    changes = ComposerEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].source == "musicbrainz"
    assert changes[0].proposed_value == "Ilaiyaraaja"
    assert musicbrainz.calls  # provider was actually consulted


def test_discogs_credit_used_when_musicbrainz_has_nothing(tmp_path, album_factory):
    root = tmp_path / "MusicLibrary"
    album_dir = root / "Tamil" / "Some Album"
    album_dir.mkdir(parents=True)
    album = album_factory(composer="", album="Some Album", path=str(album_dir))
    musicbrainz = MockMusicBrainzProvider(composer=None)
    discogs = MockDiscogsProvider(composer=ProviderResult(value="D. Imman", confidence=0.8, evidence="discogs.extraartists.role=Composer:D. Imman"))
    context = build_context(
        report={"root": str(root), "albums": [album]},
        providers={"musicbrainz": musicbrainz, "discogs": discogs},
    )

    changes = ComposerEnrichmentStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].source == "discogs"
    assert changes[0].proposed_value == "D. Imman"
