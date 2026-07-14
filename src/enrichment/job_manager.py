from __future__ import annotations

import threading
from typing import Any

# Mirrors app.py's `jobs`/`jobs_lock` in-memory pattern used for scan jobs.
# Kept as a separate dict (rather than sharing `jobs`) so enrichment analysis
# jobs and scan jobs never collide on job_id and can be inspected/cleared
# independently.
analysis_jobs: dict[str, dict[str, Any]] = {}
analysis_jobs_lock = threading.Lock()

# Tracks each `apply` call so `/api/enrichment/revert` can restore the exact
# previous tag values that were overwritten.
apply_jobs: dict[str, dict[str, Any]] = {}
apply_jobs_lock = threading.Lock()


def create_analysis_job(job_id: str) -> None:
    with analysis_jobs_lock:
        analysis_jobs[job_id] = {
            "status": "running",
            "message": "Analyzing metadata...",
            "progress": None,
            "results": None,
            "summary": None,
            "error": None,
        }


def update_analysis_progress(job_id: str, progress: dict[str, Any]) -> None:
    with analysis_jobs_lock:
        if job_id in analysis_jobs:
            analysis_jobs[job_id]["progress"] = progress
            stage = progress.get("current_stage", "analysis")
            album = progress.get("current_album", "")
            analysis_jobs[job_id]["message"] = f"Running {stage} on '{album}'..." if album else f"Running {stage}..."


def complete_analysis_job(job_id: str, results: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    with analysis_jobs_lock:
        if job_id in analysis_jobs:
            analysis_jobs[job_id].update(
                {"status": "complete", "message": "Analysis complete.", "results": results, "summary": summary, "error": None}
            )


def fail_analysis_job(job_id: str, error: str) -> None:
    with analysis_jobs_lock:
        if job_id in analysis_jobs:
            analysis_jobs[job_id].update({"status": "error", "message": "Analysis failed.", "error": error})


def get_analysis_job(job_id: str) -> dict[str, Any] | None:
    with analysis_jobs_lock:
        return analysis_jobs.get(job_id)


def create_apply_job(apply_id: str, total: int) -> None:
    with apply_jobs_lock:
        apply_jobs[apply_id] = {
            "status": "running",
            "message": "Applying changes...",
            "progress": {"applied": 0, "total": total, "current_album": ""},
            "root": None,
            "backups": [],
            "reverted": False,
            "applied_changes": None,
            "artwork_errors": None,
            "write_errors": None,
            "report": None,
            "error": None,
        }


def update_apply_progress(apply_id: str, applied: int, current_album: str, message: str | None = None) -> None:
    with apply_jobs_lock:
        if apply_id in apply_jobs:
            job = apply_jobs[apply_id]
            job["progress"] = {"applied": applied, "total": job["progress"]["total"], "current_album": current_album}
            job["message"] = message or f"Applying change {applied} of {job['progress']['total']}..."


def complete_apply_job(
    apply_id: str,
    root: str,
    backups: list[dict[str, Any]],
    applied_changes: list[dict[str, Any]],
    artwork_errors: list[dict[str, Any]],
    write_errors: list[dict[str, Any]],
    report: dict[str, Any] | None,
) -> None:
    with apply_jobs_lock:
        if apply_id in apply_jobs:
            job = apply_jobs[apply_id]
            job.update(
                {
                    "status": "complete",
                    "message": "Apply complete.",
                    "root": root,
                    "backups": backups,
                    "applied_changes": applied_changes,
                    "artwork_errors": artwork_errors,
                    "write_errors": write_errors,
                    "report": report,
                    "error": None,
                }
            )


def fail_apply_job(apply_id: str, error: str) -> None:
    with apply_jobs_lock:
        if apply_id in apply_jobs:
            apply_jobs[apply_id].update({"status": "error", "message": "Apply failed.", "error": error})


def get_apply_job(apply_id: str) -> dict[str, Any] | None:
    with apply_jobs_lock:
        return apply_jobs.get(apply_id)


def mark_reverted(apply_id: str) -> None:
    with apply_jobs_lock:
        if apply_id in apply_jobs:
            apply_jobs[apply_id]["reverted"] = True
