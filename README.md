# Indian Movie Music Metadata Auditor

A local browser app for auditing album-level metadata in a music library organized mostly as:

```text
Root / Language / Album / tracks
Root / Oriental / Album / tracks
```

`Oriental` is reported as `Tamil`.

## Run

Windows PowerShell:

```powershell
cd E:\Mathan\Code\metadata_auditor_export
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

macOS/Linux:

```bash
cd /path/to/metadata_auditor_export
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5088>, enter the music root folder, and start the scan.

During a scan, the UI shows albums processed, tracks processed, the current album/track, elapsed time, an imperfect ETA, cache reuse counts, worker count, and a progress bar.

## Notes

- `tgt_certs` is optional. On an office Mac where the internal package is installed, the app automatically uses it so `requests` trusts the corporate TLS proxy. On a personal Windows PC, do not install it; the app falls back to normal certifi certificate verification. To force-disable the office cert bootstrap, set `METADATA_AUDITOR_USE_TGT_CERTS=0` before running `python app.py`.
- Supported extensions: `.wav`, `.flac`, `.mp3`, `.m4a`, `.mp4`, `.aac`, `.alac`, `.dsf`.
- Metadata is reported only; files are not modified.
- Dynamic Range is read from existing tags first. Calculating missing DR by decoding audio is optional and disabled by default because it is slow on large libraries.
- Track scanning runs concurrently. Use the worker count in the UI to tune speed versus disk/CPU load.
- Duplicate scanning defaults to a quick fingerprint that reads only small chunks of each file. Use full checksum only when you need exact byte-for-byte duplicate detection and can afford the slower scan.
- The cache option stores per-file scan results in `.scan_cache.json` and reuses them when file size and modified time are unchanged.
- Reports are saved under `reports/` as HTML and JSON.
