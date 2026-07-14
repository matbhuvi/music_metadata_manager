from __future__ import annotations

from src.interfaces.metadata_provider import MetadataProvider, ProviderResult


class MockMusicBrainzProvider(MetadataProvider):
    """Test double with fully canned responses — never touches the network.
    Pass `release=ProviderResult(...)`, `label=ProviderResult(...)`,
    `composer=ProviderResult(...)`, and/or `mbid="..."` to control what each
    lookup returns.
    """

    def __init__(
        self,
        release: ProviderResult | None = None,
        label: ProviderResult | None = None,
        composer: ProviderResult | None = None,
        mbid: str | None = None,
        title: ProviderResult | None = None,
    ):
        self._release = release
        self._label = label
        self._composer = composer
        self._mbid = mbid
        self._title = title
        self.calls: list[tuple[str, str, str | None]] = []

    @property
    def name(self) -> str:
        return "musicbrainz"

    def lookup_release(self, album: str, artist: str | None, year: str | None = None) -> ProviderResult | None:
        self.calls.append(("lookup_release", album, artist))
        return self._release

    def lookup_label(self, album: str, artist: str | None) -> ProviderResult | None:
        self.calls.append(("lookup_label", album, artist))
        return self._label

    def lookup_composer_credit(self, album: str, artist: str | None) -> ProviderResult | None:
        self.calls.append(("lookup_composer_credit", album, artist))
        return self._composer

    def lookup_release_mbid(self, album: str, artist: str | None) -> str | None:
        self.calls.append(("lookup_release_mbid", album, artist))
        return self._mbid

    def lookup_release_title(self, album: str, artist: str | None) -> ProviderResult | None:
        self.calls.append(("lookup_release_title", album, artist))
        return self._title


class MockDiscogsProvider(MetadataProvider):
    """Test double with fully canned responses — never touches the network."""

    def __init__(
        self,
        release: ProviderResult | None = None,
        label: ProviderResult | None = None,
        composer: ProviderResult | None = None,
        cover_art: ProviderResult | None = None,
        title: ProviderResult | None = None,
    ):
        self._release = release
        self._label = label
        self._composer = composer
        self._cover_art = cover_art
        self._title = title
        self.calls: list[tuple[str, str, str | None]] = []

    @property
    def name(self) -> str:
        return "discogs"

    def lookup_release(self, album: str, artist: str | None, year: str | None = None) -> ProviderResult | None:
        self.calls.append(("lookup_release", album, artist))
        return self._release

    def lookup_label(self, album: str, artist: str | None) -> ProviderResult | None:
        self.calls.append(("lookup_label", album, artist))
        return self._label

    def lookup_composer_credit(self, album: str, artist: str | None) -> ProviderResult | None:
        self.calls.append(("lookup_composer_credit", album, artist))
        return self._composer

    def lookup_cover_art(self, album: str, artist: str | None) -> ProviderResult | None:
        self.calls.append(("lookup_cover_art", album, artist))
        return self._cover_art

    def lookup_release_title(self, album: str, artist: str | None) -> ProviderResult | None:
        self.calls.append(("lookup_release_title", album, artist))
        return self._title


class MockCoverArtArchiveProvider:
    """Test double for CoverArtArchiveProvider — never touches the network.
    Pass `result=ProviderResult(...)` to simulate a hit, or leave as None to
    simulate the MBID having no cover art on file.
    """

    def __init__(self, result: ProviderResult | None = None):
        self._result = result
        self.calls: list[str] = []

    @property
    def name(self) -> str:
        return "cover_art_archive"

    def lookup_by_release_mbid(self, mbid: str) -> ProviderResult | None:
        self.calls.append(mbid)
        return self._result
