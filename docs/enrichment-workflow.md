# Enrichment Workflow

This describes the end-user flow through the UI, and what happens behind
each button.

## 1. Scan → Report (unchanged)

Run a scan as before. Once it completes, the existing report renders and the
Metadata Enrichment panel becomes visible below it.

## 2. Enrichment Analysis

Click **Analyze Metadata**. The browser sends the last scan's `job_id` to
`POST /api/enrichment/analyze`, which starts a background analysis job and
returns an enrichment `job_id`. The UI polls `GET /api/enrichment/<job_id>`
every 1.2 seconds (matching the existing scan-polling cadence) and renders:

- **Albums Analyzed** (`x / total`)
- **Recommendations Generated**
- **Current Stage** — one of: Album Analysis, Composer Analysis, Year
  Analysis, Label Analysis, Artwork Analysis, Artist Analysis, Duplicate
  Detection
- **Elapsed Time** / **Estimated Remaining Time**

When the job completes, the dashboard shows:

- Current Score / Projected Score / Improvement %
- Album Fixes, Composer Fixes, Year Fixes, Label Fixes, Artwork Fixes,
  Artist Fixes, Duplicates Found

Album Analysis is unlike Composer/Label Analysis: it validates the album
title against MusicBrainz/Discogs even when a value is already present
(rather than only alias-normalizing it), since folder-derived names can
carry typos that would otherwise never surface as a recommendation.

Nothing is written to any file at this stage — analysis is read-only.

### Artwork: don't give up after one lookup

When an album's existing artwork classifies as `LOW_RES_ARTWORK` or
`NO_ARTWORK`, the Artwork stage doesn't stop at flagging it — it actively
chases a replacement before falling back to a manual recommendation:

1. Search MusicBrainz for the album + artist to resolve a release MBID.
2. If an MBID is found, look up that MBID in the Cover Art Archive.
3. If the Cover Art Archive has nothing on file, search Discogs for the
   release and use its release images.

The first real image URL found becomes the change's `proposed_value`, with
`source` set to whichever provider supplied it (`cover_art_archive` or
`discogs`) and `evidence` recording the MBID/image metadata used. If all
three steps come up empty, the change falls back to `proposed_value: null`
with a reason noting all sources were checked — never a guessed value.

## 3. Review Changes

Click **Review Recommendations** to expand the review grid: Type, Album,
Current Value, Suggested Value, Reason, Source, Confidence, Approve. Use
**Filter by type** / **Filter by confidence** to narrow the list, and
**Approve All** / **Reject All** to bulk-toggle the currently filtered rows.
Approval state lives client-side until you click Apply — nothing is
persisted as "approved" on the server until then.

## 4. Apply Changes

Click **Apply Selected**. The browser posts the list of approved
`change_id`s to `POST /api/enrichment/apply`. The server:

1. Marks those changes `approved: true` in the stored changeset.
2. For each approved change with a concrete `proposed_value`:
   - **Tag fields** (`album`, `artist`, `year`, `label`, `composer`): writes
     the new value to every track file in that album via
     `MutagenMetadataWriter.write`, recording the previous value for
     rollback.
   - **`artwork`**: downloads the image at `proposed_value` once per album
     (`artwork_downloader.download_image` — validates it's a real,
     decodable image and enforces a size cap; never invents bytes), then
     embeds it into every track file via `MutagenMetadataWriter.write_artwork`
     (dispatches to ID3 `APIC`, FLAC `Picture`, or MP4 `covr` depending on
     the container), recording the previous embedded artwork bytes for
     rollback. If the download fails (network error, oversize, undecodable
     data), that change is skipped and reported in the response's
     `artwork_errors` list — it does not fail the rest of the apply call.
   - `duplicate_status` is still recommendation-only and never written.
3. Re-runs `scanner.scan_library` on the same root and returns the
   regenerated report, which re-renders using the existing `report.js`.

An `apply_id` is returned and kept client-side so **Revert Last Apply**
becomes available. Reverting an artwork change either restores the
previously embedded image or clears the artwork entirely, whichever was
true before Apply.

## 5. Regenerate Report

The regenerated report appears in a "Regenerated Report" section using the
same rendering code as the original scan report — no separate reporting
system was built for this.

## Rollback

Click **Revert Last Apply** (or call `POST /api/enrichment/revert` with the
`apply_id`) to restore every previous tag value recorded during Apply, then
regenerate the report again.

## Export

**Export JSON** / **Export CSV** call `GET /api/enrichment/export` to
download the full changeset (proposed and rejected alike) for offline
review or audit trail purposes.
