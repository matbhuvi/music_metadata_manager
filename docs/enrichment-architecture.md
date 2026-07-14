# Enrichment Architecture

## Overview

The Enrichment Analysis feature extends the existing Scan → Report pipeline
without changing it:

```
Scan → Report
        ↓
  Enrichment Analysis   (src/enrichment/enrichment_pipeline.py)
        ↓
  Review Changes        (review grid UI, GET /api/enrichment/<job_id>)
        ↓
  Apply Changes         (POST /api/enrichment/apply — writes tags via mutagen)
        ↓
  Regenerate Report     (re-invokes scanner.scan_library on the same root)
```

Enrichment never re-implements scanning, tag reading, or report generation.
It consumes the report dict that `scanner.build_report` already produces and
only adds recommendations on top.

## Layers

```
src/
├── interfaces/            # Abstract contracts — no business logic
│   ├── enrichment_stage.py    EnrichmentStage ABC + EnrichmentContext
│   ├── metadata_provider.py   MetadataProvider ABC + ProviderResult
│   └── metadata_writer.py     MetadataWriter ABC + MutagenMetadataWriter
├── models/                 # Plain dataclasses, mirroring TrackInfo's style
│   ├── metadata_change.py     MetadataChange (field/current/proposed/...)
│   ├── enrichment_result.py   EnrichmentResult (per-album changes)
│   └── enrichment_summary.py  EnrichmentSummary (dashboard counts/scores)
└── enrichment/             # Concrete implementation
    ├── enrichment_pipeline.py  Orchestrates all stages, in order, with progress
    ├── album_enrichment.py     Stage: album title validated against providers, even if present
    ├── composer_enrichment.py  Stage: composer priority chain
    ├── year_enrichment.py      Stage: year priority chain + normalization
    ├── label_enrichment.py     Stage: label priority chain (album-level)
    ├── artwork_enrichment.py   Stage: artwork classification + replacement chase
    ├── artist_normalization.py Stage: artist joiner formatting only
    ├── duplicate_detection.py  Stage: EXACT/LIKELY/UNIQUE classification
    ├── alias_loader.py         Loads config/*.json alias mappings
    ├── scoring.py               Current/projected score, matching scanner weights
    ├── job_manager.py           In-memory job dicts, mirrors app.py's `jobs`
    ├── changeset_store.py       Persists analysis results to enrichment_data/
    └── providers/
        ├── musicbrainz_provider.py   Real MusicBrainz REST client
        ├── cover_art_archive.py      Real Cover Art Archive client (keyed by MBID)
        ├── discogs_provider.py       Real Discogs REST client (needs DISCOGS_TOKEN)
        ├── artwork_downloader.py     Downloads + validates a replacement image for Apply
        └── cache.py                  JSON-file provider response cache
```

## Data flow for one `analyze` run

1. `app.py`'s `/api/enrichment/analyze` route resolves a report dict (either
   passed inline or fetched from a completed scan job in `jobs`).
2. A background thread runs `enrichment_pipeline.run_enrichment(report, ...)`.
3. `run_enrichment` builds an `EnrichmentContext` (report + provider clients +
   alias config + settings) and runs each `EnrichmentStage` across every
   album, in this fixed order: Album → Composer → Year → Label → Artwork →
   Artist → Duplicate Detection. This order matches the required "Stages"
   list shown in progress tracking.
4. Each stage returns zero or more `MetadataChange` objects — it never
   mutates the album dict's real fields (only two transient private keys,
   `_enrichment_artwork_classification` and `_enrichment_duplicate_classification`,
   are set and immediately consumed/popped by the pipeline).
5. Results are grouped into one `EnrichmentResult` per album and an overall
   `EnrichmentSummary` (fix counts + current/projected score).
6. `changeset_store.save_job` persists everything to
   `enrichment_data/<job_id>.json` so `/apply`, `/export`, and future
   `/revert` calls don't need to re-analyze.

## Why every recommendation is traceable

Every `MetadataChange` carries `source`, `confidence`, and `evidence` by
construction — the dataclass has no way to omit them. Stages only ever read
from six allowed inputs: existing tags, folder hierarchy, filenames,
embedded artwork (via `scanner.find_artwork`), MusicBrainz/Discogs API
responses, and `config/*.json` alias files. None of the stages compute a
proposed value from thin air; when no allowed source yields a value, the
stage returns no change for that field.

## Album is validated even when a tag is already present

Every other field-level stage (composer, label) trusts a non-empty existing
tag and only alias-normalizes it — it never re-derives the value from
MusicBrainz/Discogs when something is already there. `AlbumEnrichmentStage`
is the one exception: `scanner.scan_album` already falls back to the folder
name whenever the album tag is empty, so `album["album"]` can silently be a
typo'd folder name (e.g. `"Shamitaab"` for the canonical `"Shamitabh"`) that
looks like a real tag to every downstream stage. Album enrichment always
asks MusicBrainz (then Discogs) for the release's canonical title — even
when a value is already present — and only falls through to trusting the
folder name as a last resort when neither provider matches at all. This is
the one stage that makes a live provider call for every album on every
analysis run, even for a fully-populated library; the shared per-album
`ProviderCache` (keyed by album+artist) keeps repeat analyses of the same
library fast, but a first-time run pays that lookup cost once per album.

## Reused vs. new

| Concern | Reused from `scanner.py` | New in this feature |
|---|---|---|
| Album/track shape | `build_report`, `scan_album` dicts | — |
| Tag reading | `TAG_KEYS`, `read_tags` | `MutagenMetadataWriter` (writing) |
| Artwork detection | `find_artwork`, `embedded_artwork` | Classification buckets + replacement chase + embed/write-back |
| Duplicate detection | `report["duplicates"]` (checksum/album identity) | Similarity-based `LIKELY_DUPLICATE` |
| Scoring weights | `score_album`'s point table | `scoring.py`'s current/projected split |
| Job concurrency pattern | `jobs`/`jobs_lock`/`threading.Thread` | `job_manager.py`'s parallel dicts |
| Report regeneration | `scan_library`, `write_report_files` | — (called again after Apply/Revert) |
