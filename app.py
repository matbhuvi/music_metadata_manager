from __future__ import annotations

import csv
import io
import threading
import uuid
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request

from scanner import album_tracks, scan_library, write_report_files
from src.enrichment import changeset_store, enrichment_pipeline, job_manager
from src.enrichment.providers.artwork_downloader import ArtworkDownloadError, download_image
from src.enrichment.providers.corporate_certs import bootstrap as bootstrap_corporate_certs
from src.enrichment.providers import spotify_credentials
from src.enrichment.providers.spotify_provider import SpotifyProvider
from src.interfaces.metadata_writer import MutagenMetadataWriter
from src.scanning import scan_store

bootstrap_corporate_certs()

app = Flask(__name__)
jobs = {}
jobs_lock = threading.Lock()

WRITABLE_FIELDS = {"album", "artist", "year", "label", "composer"}
ARTWORK_FIELD = "artwork"
metadata_writer = MutagenMetadataWriter()


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/scan")
def start_scan():
    root = request.json.get("root", "").strip() if request.json else ""
    use_cache = bool(request.json.get("use_cache", True)) if request.json else True
    calculate_dr = bool(request.json.get("calculate_dr", False)) if request.json else False
    workers = request.json.get("workers") if request.json else None
    duplicate_mode = request.json.get("duplicate_mode", "quick") if request.json else "quick"
    if not root:
        return jsonify({"error": "Music root folder is required."}), 400

    job_id = uuid.uuid4().hex
    with jobs_lock:
        jobs[job_id] = {
            "status": "running",
            "message": "Scanning library...",
            "progress": make_initial_scan_progress(root, workers, calculate_dr, duplicate_mode),
            "report": None,
            "files": None,
            "error": None,
        }

    thread = threading.Thread(target=run_scan, args=(job_id, root, use_cache, calculate_dr, workers, duplicate_mode), daemon=True)
    thread.start()
    return jsonify({"job_id": job_id})


def get_scan_job(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
    if job:
        return job
    stored = scan_store.load_job(job_id)
    if not stored:
        return None
    return {
        "status": "complete",
        "message": "Scan complete.",
        "progress": None,
        "report": stored["report"],
        "files": stored["files"],
        "error": None,
    }


@app.get("/api/scan/<job_id>")
def get_scan(job_id):
    job = get_scan_job(job_id)
    if not job:
        return jsonify({"error": "Unknown scan job."}), 404
    return jsonify(job)


def run_scan(job_id: str, root: str, use_cache: bool, calculate_dr: bool, workers, duplicate_mode: str):
    try:
        def update_progress(progress):
            with jobs_lock:
                if job_id in jobs:
                    jobs[job_id]["progress"] = progress
                    jobs[job_id]["message"] = "Scanning library..."

        report = scan_library(
            root,
            progress_callback=update_progress,
            use_cache=use_cache,
            calculate_dr=calculate_dr,
            workers=workers,
            duplicate_mode=duplicate_mode,
        )
        files = write_report_files(report, Path(__file__).parent / "reports")
        with jobs_lock:
            jobs[job_id].update({"status": "complete", "message": "Scan complete.", "report": report, "files": files, "error": None})
        scan_store.save_job(job_id, root, report, files)
    except Exception as exc:
        with jobs_lock:
            jobs[job_id].update({"status": "error", "message": "Scan failed.", "report": None, "files": None, "error": str(exc)})


def make_initial_scan_progress(root: str, workers, calculate_dr: bool, duplicate_mode: str) -> dict:
    return {
        "albums_processed": 0,
        "total_albums": 0,
        "tracks_processed": 0,
        "total_tracks": 0,
        "current_album": f"Starting scan: {root}",
        "current_track": "",
        "elapsed_seconds": 0,
        "estimated_remaining_seconds": None,
        "percent": 0,
        "cache_hits": 0,
        "cache_misses": 0,
        "workers": workers,
        "calculate_dr": calculate_dr,
        "duplicate_mode": duplicate_mode,
    }


@app.post("/api/enrichment/analyze")
def start_enrichment_analysis():
    body = request.json or {}
    report = body.get("report")
    scan_job_id = body.get("scan_job_id")
    if not report and scan_job_id:
        scan_job = get_scan_job(scan_job_id)
        if not scan_job or not scan_job.get("report"):
            return jsonify({"error": "Unknown or incomplete scan job."}), 404
        report = scan_job["report"]
    if not report:
        return jsonify({"error": "Provide either 'report' or a completed 'scan_job_id'."}), 400

    job_id = uuid.uuid4().hex
    job_manager.create_analysis_job(job_id)
    thread = threading.Thread(target=run_enrichment_analysis, args=(job_id, report), daemon=True)
    thread.start()
    return jsonify({"job_id": job_id})


@app.get("/api/enrichment/<job_id>")
def get_enrichment_analysis(job_id):
    job = job_manager.get_analysis_job(job_id)
    if not job:
        stored = changeset_store.load_job(job_id)
        if not stored:
            return jsonify({"error": "Unknown enrichment job."}), 404
        job = {
            "status": "complete",
            "message": "Analysis complete.",
            "progress": None,
            "results": stored["results"],
            "summary": stored["summary"],
            "error": None,
        }
    return jsonify(job)


@app.post("/api/enrichment/apply")
def apply_enrichment_changes():
    body = request.json or {}
    job_id = body.get("job_id", "")
    change_ids = list(body.get("change_ids", []))
    if not job_id or not change_ids:
        return jsonify({"error": "'job_id' and a non-empty 'change_ids' list are required."}), 400

    stored = changeset_store.load_job(job_id)
    if not stored:
        return jsonify({"error": "Unknown enrichment analysis job."}), 404

    changeset_store.set_approved(job_id, set(change_ids), True)
    changes_to_apply = [c for c in changeset_store.approved_changes(job_id) if c.change_id in set(change_ids)]
    root = stored.get("root", "")

    apply_id = uuid.uuid4().hex
    job_manager.create_apply_job(apply_id, total=len(changes_to_apply))
    thread = threading.Thread(target=run_apply, args=(apply_id, root, changes_to_apply), daemon=True)
    thread.start()
    return jsonify({"apply_id": apply_id})


def run_apply(apply_id: str, root: str, changes_to_apply: list):
    try:
        settings = enrichment_pipeline.load_settings()
        backups = []
        applied = []
        artwork_errors = []
        write_errors = []
        for index, change in enumerate(changes_to_apply):
            if not change.proposed_value:
                job_manager.update_apply_progress(apply_id, index + 1, change.album_name)
                continue

            if change.field == ARTWORK_FIELD:
                try:
                    image_bytes, mime_type = download_image(change.proposed_value, settings)
                except ArtworkDownloadError as exc:
                    artwork_errors.append({"album_path": change.album_path, "album_name": change.album_name, "error": str(exc)})
                    job_manager.update_apply_progress(apply_id, index + 1, change.album_name)
                    continue
                wrote_any = False
                for track in album_tracks(Path(change.album_path)):
                    try:
                        previous_artwork = metadata_writer.write_artwork(str(track), image_bytes, mime_type)
                    except Exception as exc:
                        write_errors.append({"track_path": str(track), "field": change.field, "error": str(exc)})
                        continue
                    wrote_any = True
                    backups.append(
                        {
                            "album_path": change.album_path,
                            "track_path": str(track),
                            "field": change.field,
                            "previous_artwork": previous_artwork,
                        }
                    )
                if wrote_any:
                    applied.append(change.to_dict())
                job_manager.update_apply_progress(apply_id, index + 1, change.album_name)
                continue

            if change.field not in WRITABLE_FIELDS:
                job_manager.update_apply_progress(apply_id, index + 1, change.album_name)
                continue
            wrote_any = False
            for track in album_tracks(Path(change.album_path)):
                try:
                    previous_value = metadata_writer.write(str(track), change.field, change.proposed_value)
                except Exception as exc:
                    write_errors.append({"track_path": str(track), "field": change.field, "error": str(exc)})
                    continue
                wrote_any = True
                backups.append(
                    {
                        "album_path": change.album_path,
                        "track_path": str(track),
                        "field": change.field,
                        "previous_value": previous_value,
                    }
                )
            if wrote_any:
                applied.append(change.to_dict())
            job_manager.update_apply_progress(apply_id, index + 1, change.album_name)

        regenerated_report = None
        if root:
            job_manager.update_apply_progress(apply_id, len(changes_to_apply), "", message="Regenerating report...")
            regenerated_report = scan_library(root, use_cache=True)

        job_manager.complete_apply_job(apply_id, root, backups, applied, artwork_errors, write_errors, regenerated_report)
    except Exception as exc:
        job_manager.fail_apply_job(apply_id, f"Apply failed: {exc}")


@app.get("/api/enrichment/apply/<apply_id>")
def get_apply_status(apply_id):
    job = job_manager.get_apply_job(apply_id)
    if not job:
        return jsonify({"error": "Unknown apply job."}), 404
    return jsonify(job)


@app.post("/api/enrichment/revert")
def revert_enrichment_changes():
    body = request.json or {}
    apply_id = body.get("apply_id", "")
    if not apply_id:
        return jsonify({"error": "'apply_id' is required."}), 400

    apply_job = job_manager.get_apply_job(apply_id)
    if not apply_job:
        return jsonify({"error": "Unknown apply job."}), 404
    if apply_job.get("reverted"):
        return jsonify({"error": "This apply job was already reverted."}), 400

    try:
        revert_errors = []
        for backup in apply_job.get("backups", []):
            try:
                if backup["field"] == ARTWORK_FIELD:
                    previous_artwork = backup.get("previous_artwork")
                    image_bytes, mime_type = previous_artwork if previous_artwork else (None, None)
                    metadata_writer.write_artwork(backup["track_path"], image_bytes, mime_type)
                else:
                    restored_value = backup.get("previous_value") or ""
                    metadata_writer.write(backup["track_path"], backup["field"], restored_value)
            except Exception as exc:
                revert_errors.append({"track_path": backup["track_path"], "field": backup["field"], "error": str(exc)})
        job_manager.mark_reverted(apply_id)

        regenerated_report = None
        root = apply_job.get("root", "")
        if root:
            regenerated_report = scan_library(root, use_cache=True)

        return jsonify({"apply_id": apply_id, "revert_errors": revert_errors, "report": regenerated_report})
    except Exception as exc:
        return jsonify({"error": f"Revert failed: {exc}"}), 500


@app.get("/api/enrichment/export")
def export_enrichment_changes():
    job_id = request.args.get("job_id", "")
    export_format = request.args.get("format", "json").lower()
    stored = changeset_store.load_job(job_id)
    if not stored:
        return jsonify({"error": "Unknown enrichment analysis job."}), 404

    if export_format == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["album_name", "album_path", "field", "current_value", "proposed_value", "reason", "confidence", "source", "evidence", "approved"])
        for result in stored.get("results", []):
            for change in result.get("changes", []):
                writer.writerow(
                    [
                        result.get("album_name", ""),
                        result.get("album_path", ""),
                        change.get("field", ""),
                        change.get("current_value", ""),
                        change.get("proposed_value", ""),
                        change.get("reason", ""),
                        change.get("confidence", ""),
                        change.get("source", ""),
                        change.get("evidence", ""),
                        change.get("approved", False),
                    ]
                )
        return Response(
            buffer.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename=enrichment_{job_id}.csv"},
        )

    return jsonify(stored)


@app.get("/api/settings/spotify")
def get_spotify_settings():
    credentials = spotify_credentials.load_credentials()
    return jsonify({"configured": credentials is not None, "client_id": (credentials or {}).get("client_id", "")})


@app.post("/api/settings/spotify")
def save_spotify_settings():
    body = request.json or {}
    client_id = (body.get("client_id") or "").strip()
    client_secret = body.get("client_secret")
    if not client_id:
        return jsonify({"error": "'client_id' is required."}), 400
    spotify_credentials.save_credentials(client_id, client_secret)
    return jsonify({"ok": True})


@app.post("/api/settings/spotify/test")
def test_spotify_settings():
    if not spotify_credentials.has_credentials():
        return jsonify({"ok": False, "error": "No Spotify credentials saved yet."})
    provider = SpotifyProvider(enrichment_pipeline.load_settings(), cache=None)
    if not provider.enabled:
        return jsonify({"ok": False, "error": "Saved credentials look incomplete."})
    token = provider._get_access_token()
    if not token:
        return jsonify({"ok": False, "error": "Could not authenticate with Spotify — check the Client ID/Secret."})
    return jsonify({"ok": True})


def run_enrichment_analysis(job_id: str, report: dict):
    try:
        def update_progress(progress):
            job_manager.update_analysis_progress(job_id, progress)

        results, summary = enrichment_pipeline.run_enrichment(report, progress_callback=update_progress)
        changeset_store.save_job(job_id, report.get("root", ""), results, summary)
        job_manager.complete_analysis_job(job_id, [r.to_dict() for r in results], summary.to_dict())
    except Exception as exc:
        job_manager.fail_analysis_job(job_id, str(exc))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5088, debug=True, use_reloader=False)
