from __future__ import annotations

from src.enrichment.providers.discogs_provider import DiscogsProvider

SEARCH_URL = "https://api.discogs.com/database/search"
RELEASE_URL = "https://api.discogs.com/releases/123"


def _make_provider(monkeypatch):
    monkeypatch.setenv("DISCOGS_TOKEN", "test-token")
    return DiscogsProvider(settings={"providers": {"discogs": {"rate_limit_seconds": 0}}}, cache=None)


def test_lookup_release_title_uses_release_detail_title(requests_mock, monkeypatch):
    requests_mock.get(SEARCH_URL, json={"results": [{"id": 123, "year": 2015, "label": ["Some Label"]}]})
    requests_mock.get(RELEASE_URL, json={"title": "Shamitabh", "extraartists": [], "images": []})

    provider = _make_provider(monkeypatch)
    result = provider.lookup_release_title("Shamitaab", "Illayaraja")

    assert result is not None
    assert result.value == "Shamitabh"
    assert result.confidence == 0.8
    assert "Shamitabh" in result.evidence


def test_lookup_release_title_returns_none_without_results(requests_mock, monkeypatch):
    requests_mock.get(SEARCH_URL, json={"results": []})

    provider = _make_provider(monkeypatch)
    assert provider.lookup_release_title("Nonexistent Album", "Nobody") is None


def test_disabled_without_token_returns_none(requests_mock, monkeypatch):
    monkeypatch.delenv("DISCOGS_TOKEN", raising=False)
    provider = DiscogsProvider(settings={"providers": {"discogs": {"rate_limit_seconds": 0}}}, cache=None)

    assert provider.lookup_release_title("Shamitaab", "Illayaraja") is None
