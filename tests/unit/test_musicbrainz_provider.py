from __future__ import annotations

from src.enrichment.providers.musicbrainz_provider import MusicBrainzProvider

SEARCH_URL = "https://musicbrainz.org/ws/2/release/"


def _make_provider():
    return MusicBrainzProvider(settings={"providers": {"musicbrainz": {"rate_limit_seconds": 0}}}, cache=None)


def test_fuzzy_query_recovers_a_misspelled_folder_name(requests_mock):
    """Reproduces the real bug: a folder named 'Shamitaab' / 'Ilayaraja'
    (transliteration typos) against MusicBrainz's canonical 'Shamitabh' /
    'Ilaiyaraaja'. An exact-phrase search returns nothing; fuzzy search
    (what MusicBrainzProvider now sends) finds it with a high score."""
    requests_mock.get(
        SEARCH_URL,
        json={
            "count": 1,
            "releases": [
                {
                    "id": "5cfbc293-c38d-462a-85bd-aab960e6d294",
                    "score": 100,
                    "title": "Shamitabh",
                    "date": "2015-01-16",
                    "artist-credit": [{"artist": {"name": "Ilaiyaraaja", "disambiguation": ""}}],
                }
            ],
        },
    )

    provider = _make_provider()
    mbid = provider.lookup_release_mbid("Shamitaab", "Ilayaraja")

    assert mbid == "5cfbc293-c38d-462a-85bd-aab960e6d294"
    sent_query = requests_mock.last_request.qs["query"][0]
    assert "shamitaab~" in sent_query
    assert "ilayaraja~" in sent_query


def test_low_relevance_score_is_rejected_instead_of_guessed(requests_mock):
    """A fuzzy search can return a plausible-looking but wrong top hit for
    an unrelated album when there's little to disambiguate on. Below
    MIN_RELEASE_SCORE, MusicBrainzProvider must return None rather than
    hand back a low-confidence guess as if it were a real match."""
    requests_mock.get(
        SEARCH_URL,
        json={"count": 1, "releases": [{"id": "wrong-mbid", "score": 45, "title": "Unrelated Album"}]},
    )

    provider = _make_provider()
    assert provider.lookup_release_mbid("Some Album", "Some Artist") is None


def test_no_results_returns_none(requests_mock):
    requests_mock.get(SEARCH_URL, json={"count": 0, "releases": []})

    provider = _make_provider()
    assert provider.lookup_release_mbid("Nonexistent Album", "Nobody") is None


def test_falls_back_to_release_only_search_when_combined_query_finds_nothing(requests_mock):
    """Reproduces the real bug found on a live library: the file's artist
    tag is 'Illayaraja' (the composer), but MusicBrainz doesn't credit the
    'Shamitabh' release to that name (film soundtracks are often credited to
    'Various Artists' or the singers instead) — so release+artist AND search
    finds nothing, even though release-title-only search finds it cleanly."""

    def _respond(request, _context):
        query = request.qs.get("query", [""])[0]
        if "artist" in query:
            return {"count": 0, "releases": []}
        return {
            "count": 1,
            "releases": [{"id": "5cfbc293-c38d-462a-85bd-aab960e6d294", "score": 100, "title": "Shamitabh", "date": "2015-01-16"}],
        }

    requests_mock.get(SEARCH_URL, json=_respond)

    provider = _make_provider()
    mbid = provider.lookup_release_mbid("Shamitaab", "Illayaraja")

    assert mbid == "5cfbc293-c38d-462a-85bd-aab960e6d294"
    assert requests_mock.call_count == 2


def test_combined_search_succeeds_without_needing_fallback(requests_mock):
    requests_mock.get(SEARCH_URL, json={"count": 1, "releases": [{"id": "mbid-1", "score": 100, "title": "Album"}]})

    provider = _make_provider()
    assert provider.lookup_release_mbid("Album", "Artist") == "mbid-1"
    assert requests_mock.call_count == 1


def test_query_escapes_lucene_special_characters(requests_mock):
    requests_mock.get(SEARCH_URL, json={"count": 0, "releases": []})

    provider = _make_provider()
    provider.lookup_release_mbid("Rock & Roll (Live)", None)

    sent_query = requests_mock.last_request.qs["query"][0]
    assert "&" not in sent_query.replace("\\&", "")  # the raw & must be escaped, not left bare


def test_lookup_release_title_returns_canonical_title_with_relevance_confidence(requests_mock):
    """This is what lets AlbumEnrichmentStage validate an *existing* album
    tag, not just fill in a missing one — confidence tracks the search's own
    relevance score rather than a fixed guess."""
    requests_mock.get(
        SEARCH_URL,
        json={"count": 1, "releases": [{"id": "5cfbc293-c38d-462a-85bd-aab960e6d294", "score": 85, "title": "Shamitabh"}]},
    )

    provider = _make_provider()
    result = provider.lookup_release_title("Shamitaab", "Illayaraja")

    assert result is not None
    assert result.value == "Shamitabh"
    assert result.confidence == 0.85
    assert "Shamitabh" in result.evidence


def test_lookup_release_title_returns_none_when_no_match(requests_mock):
    requests_mock.get(SEARCH_URL, json={"count": 0, "releases": []})

    provider = _make_provider()
    assert provider.lookup_release_title("Nonexistent Album", "Nobody") is None
