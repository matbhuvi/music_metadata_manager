#!/usr/bin/env python3
"""Manual diagnostic tool — not part of the pytest suite (it needs real
filesystem access to a music root and real network access to MusicBrainz/
Cover Art Archive/Discogs, so it isn't hermetic enough to run in CI).

Scans one album under a given music root and reports what the artwork
enrichment chase (MusicBrainz -> Cover Art Archive -> Discogs) finds for
it — the exact same code path app.py's /api/enrichment/analyze route runs,
just against a single album with full diagnostic output.

Usage:
    python3 scripts/validate_artwork_chase.py "/path/to/Music Root" --album "Shamitaab"
    python3 scripts/validate_artwork_chase.py "/path/to/Music Root"   # picks the first album found
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scanner import scan_library
from src.enrichment.artwork_enrichment import ArtworkEnrichmentStage, classify_artwork
from src.enrichment.enrichment_pipeline import build_context
from src.enrichment.providers.corporate_certs import bootstrap as bootstrap_corporate_certs

bootstrap_corporate_certs()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", help="Music library root to scan")
    parser.add_argument("--album", default="", help="Substring to match against the album name/folder path (case-insensitive). Picks the first match.")
    parser.add_argument("--no-cache", action="store_true", help="Ignore scanner.py's on-disk scan cache")
    args = parser.parse_args()

    print(f"Scanning {args.root} ...")
    report = scan_library(args.root, use_cache=not args.no_cache)
    albums = report.get("albums", [])
    if not albums:
        print("No albums found under that root.")
        return 1

    if args.album:
        needle = args.album.lower()
        matches = [a for a in albums if needle in (a.get("album") or "").lower() or needle in (a.get("path") or "").lower()]
        if not matches:
            print(f"No album matched '{args.album}'. Albums found under this root:")
            for a in albums:
                print(f"  - {a.get('album')!r}  ({a.get('path')})")
            return 1
    else:
        matches = albums[:1]

    album = matches[0]
    print(f"\nAlbum: {album.get('album')!r}   Artist: {album.get('artist')!r}")
    print(f"Path: {album.get('path')}")
    print(f"Existing artwork: {album.get('artwork')}")
    print(f"Classification: {classify_artwork(album.get('artwork') or {})}")

    context = build_context(report=report)
    changes = ArtworkEnrichmentStage().analyze(album, context)

    if not changes:
        print("\nExisting artwork is already GOOD_ARTWORK — nothing to chase.")
        return 0

    change = changes[0]
    print("\n--- Artwork chase result ---")
    print(json.dumps(change.to_dict(), indent=2, default=str))

    if change.proposed_value:
        print(f"\nFOUND a replacement image via '{change.source}':\n  {change.proposed_value}")
    else:
        print("\nNo replacement found. See 'evidence' above for the diagnostic trail (which step failed and why).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
