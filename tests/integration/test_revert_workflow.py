from __future__ import annotations

import app as app_module


def _seed_apply_job(apply_id, root, backups):
    app_module.job_manager.create_apply_job(apply_id, total=len(backups))
    app_module.job_manager.complete_apply_job(apply_id, root, backups, [], [], [], None)


def test_revert_restores_previous_values_and_regenerates_report(monkeypatch):
    client = app_module.app.test_client()

    _seed_apply_job(
        "apply-1",
        "/music",
        [
            {"album_path": "/music/Tamil/Album A", "track_path": "/music/Tamil/Album A/01.flac", "field": "composer", "previous_value": "Old Composer"},
            {"album_path": "/music/Tamil/Album A", "track_path": "/music/Tamil/Album A/02.flac", "field": "composer", "previous_value": None},
        ],
    )

    restored = []
    monkeypatch.setattr(app_module.metadata_writer, "write", lambda path, field, value: restored.append((path, field, value)))
    monkeypatch.setattr(app_module, "scan_library", lambda root, use_cache=True: {"root": root, "restored": True})

    response = client.post("/api/enrichment/revert", json={"apply_id": "apply-1"})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["report"] == {"root": "/music", "restored": True}
    assert restored == [
        ("/music/Tamil/Album A/01.flac", "composer", "Old Composer"),
        ("/music/Tamil/Album A/02.flac", "composer", ""),  # no previous value -> tag cleared to empty string
    ]
    assert app_module.job_manager.get_apply_job("apply-1")["reverted"] is True


def test_revert_restores_and_clears_artwork(monkeypatch):
    client = app_module.app.test_client()

    _seed_apply_job(
        "apply-artwork-1",
        "/music",
        [
            {
                "album_path": "/music/Tamil/Album C",
                "track_path": "/music/Tamil/Album C/01.flac",
                "field": "artwork",
                "previous_artwork": (b"old-jpeg-bytes", "image/jpeg"),
            },
            {
                "album_path": "/music/Tamil/Album C",
                "track_path": "/music/Tamil/Album C/02.flac",
                "field": "artwork",
                "previous_artwork": None,
            },
        ],
    )

    restored = []
    monkeypatch.setattr(app_module.metadata_writer, "write_artwork", lambda path, data, mime: restored.append((path, data, mime)))
    monkeypatch.setattr(app_module, "scan_library", lambda root, use_cache=True: {"root": root, "restored": True})

    response = client.post("/api/enrichment/revert", json={"apply_id": "apply-artwork-1"})

    assert response.status_code == 200
    assert restored == [
        ("/music/Tamil/Album C/01.flac", b"old-jpeg-bytes", "image/jpeg"),
        ("/music/Tamil/Album C/02.flac", None, None),  # no previous artwork -> cleared
    ]
    assert app_module.job_manager.get_apply_job("apply-artwork-1")["reverted"] is True


def test_revert_does_not_crash_when_one_track_restore_fails(monkeypatch):
    client = app_module.app.test_client()

    _seed_apply_job(
        "apply-partial-failure",
        "/music",
        [
            {"album_path": "/music/Tamil/Album A", "track_path": "/music/Tamil/Album A/01.aac", "field": "composer", "previous_value": "Old Composer"},
            {"album_path": "/music/Tamil/Album A", "track_path": "/music/Tamil/Album A/02.flac", "field": "composer", "previous_value": "Old Composer"},
        ],
    )

    def _write(path, field, value):
        if path.endswith("01.aac"):
            raise ValueError(f"Unsupported or unreadable audio file: {path}")

    monkeypatch.setattr(app_module.metadata_writer, "write", _write)
    monkeypatch.setattr(app_module, "scan_library", lambda root, use_cache=True: {"root": root})

    response = client.post("/api/enrichment/revert", json={"apply_id": "apply-partial-failure"})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["revert_errors"] == [{"track_path": "/music/Tamil/Album A/01.aac", "field": "composer", "error": "Unsupported or unreadable audio file: /music/Tamil/Album A/01.aac"}]
    assert app_module.job_manager.get_apply_job("apply-partial-failure")["reverted"] is True


def test_revert_rejects_already_reverted_apply_job():
    client = app_module.app.test_client()
    _seed_apply_job("apply-2", "/music", [])
    app_module.job_manager.mark_reverted("apply-2")

    response = client.post("/api/enrichment/revert", json={"apply_id": "apply-2"})

    assert response.status_code == 400


def test_revert_returns_404_for_unknown_apply_id():
    client = app_module.app.test_client()
    response = client.post("/api/enrichment/revert", json={"apply_id": "does-not-exist"})
    assert response.status_code == 404


def test_revert_requires_apply_id():
    client = app_module.app.test_client()
    response = client.post("/api/enrichment/revert", json={})
    assert response.status_code == 400
