from __future__ import annotations

from src.enrichment.providers import spotify_provider as spotify_provider_module
from src.enrichment.providers.spotify_provider import SpotifyProvider

TOKEN_URL = "https://accounts.spotify.com/api/token"
SEARCH_URL = "https://api.spotify.com/v1/search"
DETAIL_URL = "https://api.spotify.com/v1/albums/abc123"

_UNSET = object()


def _make_provider(monkeypatch, settings=None, credentials=_UNSET):
    resolved = {"client_id": "test-id", "client_secret": "test-secret"} if credentials is _UNSET else credentials
    monkeypatch.setattr(spotify_provider_module.spotify_credentials, "load_credentials", lambda: resolved)
    return SpotifyProvider(settings=settings or {"providers": {"spotify": {"rate_limit_seconds": 0}}}, cache=None)


def _mock_token(requests_mock):
    requests_mock.post(TOKEN_URL, json={"access_token": "test-token", "expires_in": 3600})


def test_lookup_release_title_uses_search_hit_name(requests_mock, monkeypatch):
    _mock_token(requests_mock)
    requests_mock.get(SEARCH_URL, json={"albums": {"items": [{"id": "abc123", "name": "Shamitabh", "release_date": "2015-01-01"}]}})
    requests_mock.get(DETAIL_URL, json={"release_date": "2015-02-14", "label": "Some Label"})

    provider = _make_provider(monkeypatch)
    result = provider.lookup_release_title("Shamitabh", "Illayaraja")

    assert result is not None
    assert result.value == "Shamitabh"
    assert "Shamitabh" in result.evidence


def test_lookup_release_uses_album_detail_release_date(requests_mock, monkeypatch):
    _mock_token(requests_mock)
    requests_mock.get(SEARCH_URL, json={"albums": {"items": [{"id": "abc123", "name": "Shamitabh", "release_date": "2015-01-01"}]}})
    requests_mock.get(DETAIL_URL, json={"release_date": "2015-02-14", "label": "Some Label"})

    provider = _make_provider(monkeypatch)
    result = provider.lookup_release("Shamitabh", "Illayaraja")

    assert result is not None
    assert result.value == "2015-02-14"


def test_lookup_label_uses_album_detail_label(requests_mock, monkeypatch):
    _mock_token(requests_mock)
    requests_mock.get(SEARCH_URL, json={"albums": {"items": [{"id": "abc123", "name": "Shamitabh", "release_date": "2015-01-01"}]}})
    requests_mock.get(DETAIL_URL, json={"release_date": "2015-02-14", "label": "Some Label"})

    provider = _make_provider(monkeypatch)
    result = provider.lookup_label("Shamitabh", "Illayaraja")

    assert result is not None
    assert result.value == "Some Label"


def test_lookup_release_title_returns_none_without_results(requests_mock, monkeypatch):
    _mock_token(requests_mock)
    requests_mock.get(SEARCH_URL, json={"albums": {"items": []}})

    provider = _make_provider(monkeypatch)
    assert provider.lookup_release_title("Nonexistent Album", "Nobody") is None


def test_query_includes_composer_when_present(requests_mock, monkeypatch):
    _mock_token(requests_mock)
    requests_mock.get(SEARCH_URL, json={"albums": {"items": [{"id": "abc123", "name": "Shamitabh", "release_date": "2015-01-01"}]}})
    requests_mock.get(DETAIL_URL, json={"release_date": "2015-01-01", "label": "Some Label"})

    provider = _make_provider(monkeypatch)
    provider.lookup_release_title("Shamitabh", None, composer="Illayaraja")

    search_requests = [r for r in requests_mock.request_history if r.url.startswith(SEARCH_URL)]
    query = search_requests[0].qs["q"][0]
    assert "shamitabh" in query.lower()
    assert "illayaraja" in query.lower()


def test_query_omits_composer_when_absent(requests_mock, monkeypatch):
    _mock_token(requests_mock)
    requests_mock.get(SEARCH_URL, json={"albums": {"items": []}})

    provider = _make_provider(monkeypatch)
    provider.lookup_release_title("Shamitabh", None)

    query = requests_mock.request_history[-1].qs["q"][0]
    assert "shamitabh" in query.lower()
    assert "artist" not in query.lower()


def test_query_uses_market_for_language(requests_mock, monkeypatch):
    _mock_token(requests_mock)
    requests_mock.get(SEARCH_URL, json={"albums": {"items": []}})

    settings = {"providers": {"spotify": {"rate_limit_seconds": 0, "market_by_language": {"tamil": "IN"}}}}
    provider = _make_provider(monkeypatch, settings=settings)
    provider.lookup_release_title("Shamitabh", None, language="Tamil")

    market = requests_mock.request_history[-1].qs.get("market")
    assert market == ["in"]


def test_near_miss_below_similarity_threshold_is_rejected(requests_mock, monkeypatch):
    _mock_token(requests_mock)
    requests_mock.get(SEARCH_URL, json={"albums": {"items": [{"id": "abc123", "name": "A Completely Different Title", "release_date": "2015-01-01"}]}})

    provider = _make_provider(monkeypatch)
    assert provider.lookup_release_title("Shamitabh", "Illayaraja") is None


def test_disabled_without_credentials_returns_none(requests_mock, monkeypatch):
    provider = _make_provider(monkeypatch, credentials=None)
    assert provider.client_id == ""

    assert provider.enabled is False
    assert provider.lookup_release_title("Shamitabh", "Illayaraja") is None
    assert len(requests_mock.request_history) == 0
