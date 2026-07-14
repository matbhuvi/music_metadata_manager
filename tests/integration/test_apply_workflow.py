from __future__ import annotations

import time
from pathlib import Path

import app as app_module
from src.enrichment import changeset_store
from src.enrichment.providers.artwork_downloader import ArtworkDownloadError
from src.models.enrichment_result import EnrichmentResult
from src.models.enrichment_summary import EnrichmentSummary
from src.models.metadata_change import MetadataChange


def _apply_and_wait(client, job_id, change_ids):
    """The apply endpoint runs in a background thread and returns immediately
    with just an apply_id — poll the status endpoint until the thread finishes."""
    response = client.post("/api/enrichment/apply", json={"job_id": job_id, "change_ids": change_ids})
    assert response.status_code == 200
    apply_id = response.get_json()["apply_id"]

    deadline = time.monotonic() + 5
    job = None
    while time.monotonic() < deadline:
        job = app_module.job_manager.get_apply_job(apply_id)
        if job["status"] in ("complete", "error"):
            return apply_id, job
        time.sleep(0.01)
    raise AssertionError(f"apply job {apply_id} did not finish in time: {job}")


def _seed_job(tmp_path, job_id):
    album_path = str(tmp_path / "Tamil" / "Album A")
    change = MetadataChange(
        field="composer",
        current_value=None,
        proposed_value="A. R. Rahman",
        reason="Derived from folder hierarchy",
        confidence=0.99,
        source="folder_hierarchy",
        evidence="folder path: Tamil/A. R. Rahman/Album A",
        album_path=album_path,
        album_name="Album A",
    )
    result = EnrichmentResult(album_path=album_path, album_name="Album A", changes=[change])
    summary = EnrichmentSummary(albums_analyzed=1, composer_fixes=1)
    changeset_store.save_job(job_id, str(tmp_path), [result], summary)
    return change


def _seed_artwork_job(tmp_path, job_id):
    album_path = str(tmp_path / "Tamil" / "Album C")
    change = MetadataChange(
        field="artwork",
        current_value=None,
        proposed_value="https://coverartarchive.org/release/abc-123-mbid/front-1200.jpg",
        reason="Found via Cover Art Archive",
        confidence=0.75,
        source="cover_art_archive",
        evidence="mbid=abc-123-mbid; 1200px thumbnail available",
        album_path=album_path,
        album_name="Album C",
    )
    result = EnrichmentResult(album_path=album_path, album_name="Album C", changes=[change])
    changeset_store.save_job(job_id, str(tmp_path), [result], EnrichmentSummary(albums_analyzed=1, artwork_fixes=1))
    return change


def test_apply_writes_approved_changes_and_regenerates_report(tmp_path, monkeypatch):
    client = app_module.app.test_client()
    change = _seed_job(tmp_path, "job-apply-1")

    written = []
    monkeypatch.setattr(app_module, "album_tracks", lambda album_dir: [Path(str(album_dir)) / "01 Track.flac"])
    monkeypatch.setattr(app_module.metadata_writer, "write", lambda path, field, value: (written.append((path, field, value)), None)[1])
    monkeypatch.setattr(app_module, "scan_library", lambda root, use_cache=True: {"root": root, "regenerated": True})

    apply_id, job = _apply_and_wait(client, "job-apply-1", [change.change_id])

    assert job["status"] == "complete"
    assert job["report"] == {"root": str(tmp_path), "regenerated": True}
    assert len(job["applied_changes"]) == 1
    assert written == [(str(Path(change.album_path) / "01 Track.flac"), "composer", "A. R. Rahman")]
    assert job["backups"][0]["field"] == "composer"


def test_apply_skips_changes_without_a_proposed_value(tmp_path, monkeypatch):
    client = app_module.app.test_client()
    album_path = str(tmp_path / "Tamil" / "Album B")
    no_value_change = MetadataChange(
        field="artwork", current_value=None, proposed_value=None, reason="No artwork", confidence=1.0, source="folder_scan", evidence="", album_path=album_path, album_name="Album B",
    )
    result = EnrichmentResult(album_path=album_path, album_name="Album B", changes=[no_value_change])
    changeset_store.save_job("job-apply-2", str(tmp_path), [result], EnrichmentSummary())

    monkeypatch.setattr(app_module, "scan_library", lambda root, use_cache=True: {"root": root})

    apply_id, job = _apply_and_wait(client, "job-apply-2", [no_value_change.change_id])

    assert job["status"] == "complete"
    assert job["applied_changes"] == []


def test_apply_requires_job_id_and_change_ids():
    client = app_module.app.test_client()
    response = client.post("/api/enrichment/apply", json={"job_id": "", "change_ids": []})
    assert response.status_code == 400


def test_apply_returns_404_for_unknown_job():
    client = app_module.app.test_client()
    response = client.post("/api/enrichment/apply", json={"job_id": "does-not-exist", "change_ids": ["x"]})
    assert response.status_code == 404


def test_apply_downloads_and_embeds_artwork(tmp_path, monkeypatch):
    client = app_module.app.test_client()
    change = _seed_artwork_job(tmp_path, "job-apply-artwork-1")

    written = []
    monkeypatch.setattr(app_module, "album_tracks", lambda album_dir: [Path(str(album_dir)) / "01 Track.flac"])
    monkeypatch.setattr(app_module, "download_image", lambda url, settings: (b"real-jpeg-bytes", "image/jpeg"))
    monkeypatch.setattr(app_module.metadata_writer, "write_artwork", lambda path, data, mime: (written.append((path, data, mime)), None)[1])
    monkeypatch.setattr(app_module, "scan_library", lambda root, use_cache=True: {"root": root, "regenerated": True})

    apply_id, job = _apply_and_wait(client, "job-apply-artwork-1", [change.change_id])

    assert job["status"] == "complete"
    assert len(job["applied_changes"]) == 1
    assert job["artwork_errors"] == []
    assert written == [(str(Path(change.album_path) / "01 Track.flac"), b"real-jpeg-bytes", "image/jpeg")]
    assert job["backups"][0]["field"] == "artwork"
    assert job["backups"][0]["previous_artwork"] is None


def test_apply_records_artwork_download_failure_without_crashing(tmp_path, monkeypatch):
    client = app_module.app.test_client()
    change = _seed_artwork_job(tmp_path, "job-apply-artwork-2")

    def _fail_download(url, settings):
        raise ArtworkDownloadError(f"Could not download artwork from {url}: boom")

    monkeypatch.setattr(app_module, "album_tracks", lambda album_dir: [Path(str(album_dir)) / "01 Track.flac"])
    monkeypatch.setattr(app_module, "download_image", _fail_download)
    monkeypatch.setattr(app_module, "scan_library", lambda root, use_cache=True: {"root": root})

    apply_id, job = _apply_and_wait(client, "job-apply-artwork-2", [change.change_id])

    assert job["status"] == "complete"
    assert job["applied_changes"] == []
    assert len(job["artwork_errors"]) == 1
    assert job["artwork_errors"][0]["album_path"] == change.album_path
    assert "boom" in job["artwork_errors"][0]["error"]
    assert job["backups"] == []


def test_apply_does_not_crash_when_one_track_write_fails(tmp_path, monkeypatch):
    """Reproduces the real bug: a single unsupported/corrupted file among an
    album's tracks used to raise an uncaught exception, which Flask turned
    into an HTML error page — the frontend's response.json() call then blew
    up with 'Unexpected token <'. Every track write must be isolated so one
    bad file doesn't take down the whole apply request."""
    client = app_module.app.test_client()
    change = _seed_job(tmp_path, "job-apply-partial-failure")

    good_track = Path(change.album_path) / "01 Track.flac"
    bad_track = Path(change.album_path) / "02 Track.aac"
    monkeypatch.setattr(app_module, "album_tracks", lambda album_dir: [bad_track, good_track])

    def _write(path, field, value):
        if path == str(bad_track):
            raise ValueError(f"Unsupported or unreadable audio file: {path}")
        return None

    monkeypatch.setattr(app_module.metadata_writer, "write", _write)
    monkeypatch.setattr(app_module, "scan_library", lambda root, use_cache=True: {"root": root})

    apply_id, job = _apply_and_wait(client, "job-apply-partial-failure", [change.change_id])

    assert job["status"] == "complete"
    assert len(job["applied_changes"]) == 1  # the good track's write still counts as applied
    assert job["write_errors"] == [{"track_path": str(bad_track), "field": "composer", "error": "Unsupported or unreadable audio file: " + str(bad_track)}]
    assert len(job["backups"]) == 1
    assert job["backups"][0]["track_path"] == str(good_track)


def test_apply_returns_json_error_instead_of_crashing_on_unexpected_failure(tmp_path, monkeypatch):
    client = app_module.app.test_client()
    change = _seed_job(tmp_path, "job-apply-hard-failure")

    def _boom(root, use_cache=True):
        raise RuntimeError("disk unavailable")

    monkeypatch.setattr(app_module, "album_tracks", lambda album_dir: [Path(str(album_dir)) / "01 Track.flac"])
    monkeypatch.setattr(app_module.metadata_writer, "write", lambda path, field, value: None)
    monkeypatch.setattr(app_module, "scan_library", _boom)

    apply_id, job = _apply_and_wait(client, "job-apply-hard-failure", [change.change_id])

    assert job["status"] == "error"
    assert "disk unavailable" in job["error"]
