#!/usr/bin/env python3
"""Manual diagnostic — checks raw network reachability to the enrichment
providers from wherever you run it, with exceptions surfaced instead of
swallowed (musicbrainz_provider.py/discogs_provider.py/cover_art_archive.py
all catch broad Exceptions and return None on failure, which is correct
production behavior but hides *why* a lookup failed while debugging).

Usage:
    python3 scripts/check_provider_connectivity.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.enrichment.providers.corporate_certs import bootstrap as bootstrap_corporate_certs

bootstrap_corporate_certs()


def check(name: str, method, *args, **kwargs) -> None:
    print(f"--- {name} ---")
    try:
        result = method(*args, **kwargs)
        print(result)
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}")
    print()


def musicbrainz_search():
    response = requests.get(
        "https://musicbrainz.org/ws/2/release/",
        params={"query": "release:(shamitaab~) AND artist:(illayaraja~)", "fmt": "json", "limit": 5},
        headers={"User-Agent": "MetadataAuditor/1.0"},
        timeout=8,
    )
    response.raise_for_status()
    payload = response.json()
    return f"status={response.status_code} count={payload.get('count')} top={[(r.get('score'), r.get('title')) for r in payload.get('releases', [])[:2]]}"


def musicbrainz_release_only_search():
    response = requests.get(
        "https://musicbrainz.org/ws/2/release/",
        params={"query": "release:(shamitaab~)", "fmt": "json", "limit": 5},
        headers={"User-Agent": "MetadataAuditor/1.0"},
        timeout=8,
    )
    response.raise_for_status()
    payload = response.json()
    return f"status={response.status_code} count={payload.get('count')} top={[(r.get('score'), r.get('title')) for r in payload.get('releases', [])[:2]]}"


def cover_art_archive_fetch():
    response = requests.get(
        "https://coverartarchive.org/release/5cfbc293-c38d-462a-85bd-aab960e6d294",
        headers={"User-Agent": "MetadataAuditor/1.0"},
        timeout=8,
    )
    response.raise_for_status()
    payload = response.json()
    return f"status={response.status_code} images={len(payload.get('images', []))}"


def discogs_token_status():
    token = os.environ.get("DISCOGS_TOKEN", "")
    return f"DISCOGS_TOKEN is {'set (length ' + str(len(token)) + ')' if token else 'NOT set — DiscogsProvider is disabled and every lookup returns None'}"


if __name__ == "__main__":
    check("MusicBrainz: combined release+artist fuzzy search", musicbrainz_search)
    check("MusicBrainz: release-only fuzzy search (fallback)", musicbrainz_release_only_search)
    check("Cover Art Archive: fetch by known-good MBID", cover_art_archive_fetch)
    check("Discogs: token status", discogs_token_status)
