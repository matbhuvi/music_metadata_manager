from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.models.enrichment_result import EnrichmentResult
from src.models.enrichment_summary import EnrichmentSummary
from src.models.metadata_change import MetadataChange

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "enrichment_data"


def _job_path(job_id: str) -> Path:
    return DATA_DIR / f"{job_id}.json"


def save_job(job_id: str, root: str, results: list[EnrichmentResult], summary: EnrichmentSummary) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "job_id": job_id,
        "root": root,
        "results": [r.to_dict() for r in results],
        "summary": summary.to_dict(),
    }
    _job_path(job_id).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_job(job_id: str) -> dict[str, Any] | None:
    path = _job_path(job_id)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_results(job_id: str) -> list[EnrichmentResult]:
    data = load_job(job_id)
    if not data:
        return []
    return [EnrichmentResult.from_dict(r) for r in data.get("results", [])]


def find_change(job_id: str, change_id: str) -> tuple[EnrichmentResult, MetadataChange] | tuple[None, None]:
    for result in load_results(job_id):
        for change in result.changes:
            if change.change_id == change_id:
                return result, change
    return None, None


def set_approved(job_id: str, change_ids: set[str], approved: bool = True) -> list[EnrichmentResult]:
    data = load_job(job_id)
    if not data:
        return []
    results = [EnrichmentResult.from_dict(r) for r in data.get("results", [])]
    for result in results:
        for change in result.changes:
            if change.change_id in change_ids:
                change.approved = approved
    data["results"] = [r.to_dict() for r in results]
    _job_path(job_id).write_text(json.dumps(data, indent=2), encoding="utf-8")
    return results


def approved_changes(job_id: str) -> list[MetadataChange]:
    return [c for r in load_results(job_id) for c in r.changes if c.approved]
