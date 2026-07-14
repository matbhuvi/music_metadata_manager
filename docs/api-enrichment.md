# Enrichment API Reference

All endpoints are added to `app.py` alongside the existing `/api/scan`
routes and follow the same conventions: JSON request/response bodies,
in-memory job tracking, background threads for long-running work.

## `POST /api/enrichment/analyze`

Starts an enrichment analysis job against an existing report.

**Request body** (one of):
```json
{"scan_job_id": "a1b2c3d4..."}
```
```json
{"report": { /* full report dict, e.g. from a completed /api/scan job */ }}
```

**Response `200`:**
```json
{"job_id": "e5f6a7b8..."}
```

**Response `400`:** neither `report` nor `scan_job_id` provided.
**Response `404`:** `scan_job_id` refers to an unknown or incomplete scan.

## `GET /api/enrichment/<job_id>`

Returns the current status of an analysis job.

**Response `200`:**
```json
{
  "status": "running",
  "message": "Running Composer Analysis...",
  "progress": {
    "albums_analyzed": 12,
    "total_albums": 40,
    "recommendations_generated": 18,
    "current_stage": "Composer Analysis",
    "elapsed_seconds": 4,
    "estimated_remaining_seconds": 9,
    "percent": 30.0
  },
  "results": null,
  "summary": null,
  "error": null
}
```

When `status` is `"complete"`, `results` is a list of per-album objects:
```json
{
  "album_path": "/music/Tamil/Harris Jeyaraj/12B",
  "album_name": "12B",
  "artwork_classification": "GOOD_ARTWORK",
  "duplicate_classification": "UNIQUE",
  "changes": [
    {
      "change_id": "c1d2e3f4...",
      "field": "composer",
      "current_value": "",
      "proposed_value": "Harris Jayaraj",
      "reason": "Derived from MusicBrainz artist-credit relation",
      "confidence": 0.85,
      "source": "musicbrainz",
      "evidence": "relation=composer:Harris Jayaraj",
      "approved": false
    }
  ]
}
```
Composer's priority order is: existing tag (never overwritten) →
MusicBrainz → Discogs → folder hierarchy (e.g. `Tamil/Harris Jeyaraj/12B`,
confidence 0.5) as a last resort only — folder/tag names in a real library
can carry transliteration typos, so a provider match is always preferred
over trusting the folder structure.

and `summary` matches `EnrichmentSummary.to_dict()` (albums_analyzed,
album_fixes, composer_fixes, year_fixes, label_fixes, artwork_fixes,
artist_fixes, duplicates_found, current_score, projected_score,
improvement_percent).

Album's priority order differs from composer/label: existing tag/folder
name is validated against MusicBrainz → Discogs on every analysis (never
just trusted because a value is already present), and only falls back to
the raw folder name (confidence 0.5) when neither provider matches at all.
A `field: "album"` change with `source: "musicbrainz"` or `"discogs"` means
the existing value differed from the provider's canonical release title —
e.g. current_value `"Shamitaab"` → proposed_value `"Shamitabh"`.

For `artwork` changes specifically, `source` may be `"cover_art_archive"` or
`"discogs"` (not just a classification label) when a replacement image was
actually found via the MusicBrainz → Cover Art Archive → Discogs chase; in
that case `proposed_value` is a real image URL and `evidence` records the
MBID or Discogs image metadata used. If the chase found nothing,
`proposed_value` is `null` and `source` stays a plain classification note.

**Response `404`:** unknown `job_id`.

## `POST /api/enrichment/apply`

Applies approved changes: writes tags, backs up previous values, and
regenerates the report.

**Request body:**
```json
{"job_id": "e5f6a7b8...", "change_ids": ["c1d2e3f4...", "..."]}
```

**Response `200`:**
```json
{
  "apply_id": "f1e2d3c4...",
  "applied_changes": [ /* MetadataChange dicts actually written */ ],
  "artwork_errors": [
    {"album_path": "/music/Tamil/Album C", "album_name": "Album C", "error": "Could not download artwork from ...: ..."}
  ],
  "write_errors": [
    {"track_path": "/music/Tamil/Album C/02.aac", "field": "composer", "error": "Unsupported or unreadable audio file: ..."}
  ],
  "report": { /* regenerated report dict, or null if the root was empty */ }
}
```

Changes with a writable field (`album`, `artist`, `year`, `label`,
`composer`) and a non-null `proposed_value` are written directly.
`artwork` changes with a non-null `proposed_value` (a real image URL found
by the artwork chase) are downloaded and embedded into every track file in
the album; if the download fails, the change is skipped and an entry is
added to `artwork_errors` instead of failing the whole request.
`duplicate_status` recommendations remain informational only and are never
written.

Every individual track write (tag or artwork) is isolated — a single
unsupported, corrupted, or locked file never aborts the request. Its
failure is recorded in `write_errors` instead, and every other track/change
in the same batch is still applied. A change only appears in
`applied_changes` if at least one of its tracks was written successfully.
Only a genuinely unexpected failure outside the per-track loop (e.g. the
post-apply report regeneration itself failing) returns **`500`** with
`{"error": "Apply failed: ..."}` — this endpoint never returns a non-JSON
body.

**Response `400`:** missing `job_id` or empty `change_ids`.
**Response `404`:** unknown `job_id`.

## `POST /api/enrichment/revert`

Restores every tag value backed up by a previous Apply call.

**Request body:**
```json
{"apply_id": "f1e2d3c4..."}
```

**Response `200`:**
```json
{"apply_id": "f1e2d3c4...", "revert_errors": [], "report": { /* regenerated report */ }}
```

Like Apply, each backed-up track's restore is isolated — a single failure
is recorded in `revert_errors` (`{"track_path", "field", "error"}`) rather
than aborting the rest of the restore. Only an unexpected failure outside
that loop returns `500` with `{"error": "Revert failed: ..."}`.

**Response `400`:** missing `apply_id`, or that apply job was already
reverted.
**Response `404`:** unknown `apply_id`.

## `GET /api/enrichment/export`

Exports a stored changeset for offline review.

**Query params:** `job_id` (required), `format` = `json` (default) or `csv`.

**Response `200`:** `application/json` (full changeset) or `text/csv`
(one row per change: album_name, album_path, field, current_value,
proposed_value, reason, confidence, source, evidence, approved).

**Response `404`:** unknown `job_id`.
