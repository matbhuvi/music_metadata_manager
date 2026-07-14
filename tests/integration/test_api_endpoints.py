from __future__ import annotations

import time

import pytest

import app as app_module
from src.enrichment import enrichment_pipeline
from tests.conftest import make_report


@pytest.fixture(autouse=True)
def no_live_providers(monkeypatch):
    """These tests exercise the Flask route/job-tracking plumbing, not
    provider correctness — AlbumEnrichmentStage now consults MusicBrainz to
    validate even an already-populated album tag, so without this the real
    provider clients would attempt live network calls during every test."""
    real_load_settings = enrichment_pipeline.load_settings

    def disabled_settings():
        settings = real_load_settings()
        settings.setdefault("providers", {}).setdefault("musicbrainz", {})["enabled"] = False
        settings.setdefault("providers", {}).setdefault("discogs", {})["enabled"] = False
        return settings

    monkeypatch.setattr(enrichment_pipeline, "load_settings", disabled_settings)


def test_analyze_requires_report_or_scan_job_id():
    client = app_module.app.test_client()
    response = client.post("/api/enrichment/analyze", json={})
    assert response.status_code == 400


def test_analyze_rejects_unknown_scan_job_id():
    client = app_module.app.test_client()
    response = client.post("/api/enrichment/analyze", json={"scan_job_id": "does-not-exist"})
    assert response.status_code == 404


def test_get_enrichment_job_returns_404_for_unknown_id():
    client = app_module.app.test_client()
    response = client.get("/api/enrichment/does-not-exist")
    assert response.status_code == 404


def test_analyze_with_inline_report_runs_end_to_end():
    client = app_module.app.test_client()
    report = make_report(albums=[
        {
            "album": "Test Album",
            "folder_name": "Test Album",
            "path": "/music/Tamil/Test Album",
            "language": "Tamil",
            "artist": "KK and Mahalakshmi Iyer",
            "year": "2001",
            "label": "Sony Music",
            "composer": "AR Rahman",
            "artwork": {"source": "folder", "path": "", "width": 1200, "height": 1200},
            "score": 100,
            "missing": [],
            "tracks": [],
            "track_count": 0,
            "duplicate_key": "k",
        }
    ])

    start_response = client.post("/api/enrichment/analyze", json={"report": report})
    assert start_response.status_code == 200
    job_id = start_response.get_json()["job_id"]

    job = None
    for _ in range(50):
        job = client.get(f"/api/enrichment/{job_id}").get_json()
        if job["status"] in ("complete", "error"):
            break
        time.sleep(0.05)

    assert job["status"] == "complete", job
    assert job["summary"]["albums_analyzed"] == 1
    fields = {c["field"] for r in job["results"] for c in r["changes"]}
    assert "composer" in fields  # alias-normalized AR Rahman -> A. R. Rahman
    assert "artist" in fields  # normalized "and" joiner


def test_export_returns_404_for_unknown_job():
    client = app_module.app.test_client()
    response = client.get("/api/enrichment/export?job_id=does-not-exist")
    assert response.status_code == 404


def test_export_json_and_csv_after_analysis():
    client = app_module.app.test_client()
    # Every field is already populated so no stage needs to consult a live
    # MusicBrainz/Discogs provider — this test only exercises alias
    # normalization and artwork classification, never the network.
    report = make_report(albums=[
        {
            "album": "Export Album",
            "folder_name": "Export Album",
            "path": "/music/Tamil/Export Album",
            "language": "Tamil",
            "artist": "Solo Artist",
            "year": "1998",
            "label": "Saregama",
            "composer": "AR Rahman",
            "artwork": {"source": "missing", "path": "", "width": 0, "height": 0},
            "score": 40,
            "missing": ["Cover Art"],
            "tracks": [],
            "track_count": 0,
            "duplicate_key": "k2",
        }
    ])
    job_id = client.post("/api/enrichment/analyze", json={"report": report}).get_json()["job_id"]

    job = None
    for _ in range(50):
        job = client.get(f"/api/enrichment/{job_id}").get_json()
        if job["status"] in ("complete", "error"):
            break
        time.sleep(0.05)
    assert job["status"] == "complete", job

    json_response = client.get(f"/api/enrichment/export?job_id={job_id}&format=json")
    assert json_response.status_code == 200
    assert json_response.get_json()["job_id"] == job_id

    csv_response = client.get(f"/api/enrichment/export?job_id={job_id}&format=csv")
    assert csv_response.status_code == 200
    assert csv_response.mimetype == "text/csv"
    assert b"album_name" in csv_response.data
