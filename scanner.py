from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import os
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf
from mutagen import File as MutagenFile
from mutagen.flac import Picture
from mutagen.id3 import APIC
from PIL import Image


AUDIO_EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".mp4", ".aac", ".alac", ".dsf"}
KNOWN_AUDIO_EXTENSIONS = AUDIO_EXTENSIONS | {".aif", ".aiff", ".ape", ".wv", ".ogg", ".opus", ".wma", ".dff"}
ARTWORK_NAMES = ("cover", "folder", "front", "album", "artwork")
ARTWORK_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
CACHE_VERSION = 1
DISC_FOLDER_RE = re.compile(r"^(?:disc|disk|cd|dvd)\s*[-_. ]*\d+\b", re.IGNORECASE)


TAG_KEYS = {
    "album": ("album", "talb", "\xa9alb"),
    "artist": ("artist", "albumartist", "album_artist", "trackartist", "tpe1", "\xa9art", "aart"),
    "year": ("date", "year", "originaldate", "tdrc", "\xa9day"),
    "label": ("organization", "label", "publisher", "recordlabel", "tpublisher", "tpub"),
    "composer": ("composer", "tcom", "\xa9wrt"),
    "dynamic_range": ("dynamic range", "dynamic_range", "dr", "replaygain_album_dynamic_range"),
}


@dataclass
class TrackInfo:
    path: str
    name: str
    extension: str
    size: int
    checksum: str
    tags: dict[str, str] = field(default_factory=dict)
    dr: float | None = None
    error: str = ""


def scan_library(
    root_folder: str,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    use_cache: bool = True,
    calculate_dr: bool = False,
    workers: int | None = None,
    duplicate_mode: str = "quick",
) -> dict[str, Any]:
    root = Path(root_folder).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Music root folder does not exist or is not a folder: {root}")

    started = datetime.now()
    cache_path = Path(__file__).parent / ".scan_cache.json"
    cache = load_cache(cache_path) if use_cache else {"tracks": {}}
    workers = clamp_workers(workers)
    duplicate_mode = normalize_duplicate_mode(duplicate_mode)
    albums = []
    duplicate_checksum_index: dict[str, list[dict[str, str]]] = defaultdict(list)
    album_identity_index: dict[str, list[dict[str, str]]] = defaultdict(list)
    progress = {
        "albums_processed": 0,
        "total_albums": 0,
        "tracks_processed": 0,
        "total_tracks": 0,
        "current_album": "Building file inventory...",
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
    emit_progress(progress_callback, progress, started)

    def update_inventory_progress(snapshot: dict[str, Any]) -> None:
        progress["current_album"] = (
            f"Building file inventory: {snapshot['total_folders']:,} folders, "
            f"{snapshot['total_files']:,} files, {snapshot['supported_audio_files']:,} audio files"
        )
        emit_progress(progress_callback, progress, started)

    inventory = inventory_library(root, progress_callback=update_inventory_progress)
    album_dirs = inventory["album_dirs"]
    total_tracks = sum(len(album_tracks(album_dir)) for album_dir in album_dirs)
    progress["total_albums"] = len(album_dirs)
    progress["total_tracks"] = total_tracks
    progress["current_album"] = "Inventory complete"
    emit_progress(progress_callback, progress, started)

    for album_dir in album_dirs:
        progress["current_album"] = album_dir.name
        progress["current_track"] = ""
        emit_progress(progress_callback, progress, started)
        album = scan_album(root, album_dir, cache, progress, progress_callback, started, use_cache, calculate_dr, workers, duplicate_mode)
        albums.append(album)
        progress["albums_processed"] += 1
        for track in album["tracks"]:
            duplicate_checksum_index[track["checksum"]].append(
                {"album": album["album"], "year": album["year"] or "", "track": track["name"], "path": track["path"]}
            )
        album_identity_index[album["duplicate_key"]].append(
            {"album": album["album"], "year": album["year"] or "", "path": album["path"]}
        )
        emit_progress(progress_callback, progress, started)

    if use_cache:
        save_cache(cache_path, cache)
    duplicates = build_duplicates(duplicate_checksum_index, album_identity_index)
    report = build_report(root, albums, duplicates, started)
    report["inventory"] = serialize_inventory(inventory)
    report["cache"] = {"enabled": use_cache, "hits": progress["cache_hits"], "misses": progress["cache_misses"]}
    report["scan_options"] = {"calculate_dr": calculate_dr, "workers": workers, "duplicate_mode": duplicate_mode}
    return report


def iter_album_dirs(root: Path):
    yield from discover_album_dirs(root)


def discover_album_dirs(root: Path) -> list[Path]:
    album_dirs: list[Path] = []
    for language_dir in sorted([p for p in root.iterdir() if p.is_dir()], key=lambda p: p.name.lower()):
        album_dirs.extend(_discover_album_dirs_below(language_dir))
    return album_dirs


def _discover_album_dirs_below(folder: Path) -> list[Path]:
    children = sorted([p for p in folder.iterdir() if p.is_dir()], key=lambda p: p.name.lower())
    if has_direct_audio(folder):
        return [folder]

    audio_children = [child for child in children if has_audio_descendant(child)]
    if audio_children and all(is_disc_folder(child) for child in audio_children):
        return [folder]

    album_dirs: list[Path] = []
    for child in audio_children:
        album_dirs.extend(_discover_album_dirs_below(child))
    return album_dirs


def has_direct_audio(folder: Path) -> bool:
    return any(child.is_file() and child.suffix.lower() in AUDIO_EXTENSIONS for child in folder.iterdir())


def has_audio_descendant(folder: Path) -> bool:
    return any(child.is_file() and child.suffix.lower() in AUDIO_EXTENSIONS for child in folder.rglob("*"))


def is_disc_folder(folder: Path) -> bool:
    return bool(DISC_FOLDER_RE.match(folder.name.strip()))


def album_tracks(album_dir: Path) -> list[Path]:
    return [p for p in sorted(album_dir.rglob("*"), key=lambda p: natural_key(str(p.relative_to(album_dir)))) if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS]


def scan_album(
    root: Path,
    album_dir: Path,
    cache: dict[str, Any],
    progress: dict[str, Any],
    progress_callback: Callable[[dict[str, Any]], None] | None,
    started: datetime,
    use_cache: bool,
    calculate_dr: bool,
    workers: int,
    duplicate_mode: str,
) -> dict[str, Any]:
    track_paths = album_tracks(album_dir)
    tracks_by_path = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {executor.submit(scan_track, path, cache, use_cache, calculate_dr, duplicate_mode): path for path in track_paths}
        for future in as_completed(future_map):
            path = future_map[future]
            progress["current_track"] = path.name
            try:
                track = future.result()
            except Exception as exc:
                track = error_track(path, exc, duplicate_mode)
            if track.tags.pop("_cache_hit", "") == "1":
                progress["cache_hits"] += 1
            else:
                progress["cache_misses"] += 1
            tracks_by_path[path] = track
            progress["tracks_processed"] += 1
            emit_progress(progress_callback, progress, started)
    tracks = [tracks_by_path[path] for path in track_paths]
    tag_values = aggregate_tags(tracks)
    language_folder = album_dir.relative_to(root).parts[0]
    language = "Tamil" if language_folder.lower() == "oriental" else language_folder
    artwork = find_artwork(album_dir, tracks)

    album_name = tag_values.get("album") or album_dir.name
    year = normalize_year(tag_values.get("year"))
    dr = tag_values.get("dynamic_range")
    dr_value = parse_float(dr) if dr else average([t.dr for t in tracks if t.dr is not None])
    fields = {
        "album": album_name,
        "artist": tag_values.get("artist"),
        "year": year,
        "label": tag_values.get("label"),
        "composer": tag_values.get("composer"),
        "cover_art": artwork["width"] >= 1000 and artwork["height"] >= 1000,
        "dynamic_range": dr_value,
    }
    missing = missing_fields(fields)
    score = score_album(fields)
    track_names = "|".join(t.name.lower() for t in tracks)
    duplicate_key = fingerprint_text(album_name, year or "", track_names)

    return {
        "album": album_name,
        "folder_name": album_dir.name,
        "path": str(album_dir),
        "language": language,
        "artist": fields["artist"],
        "year": year,
        "label": fields["label"],
        "composer": fields["composer"],
        "dynamic_range": round(dr_value, 2) if dr_value is not None else None,
        "artwork": artwork,
        "score": score,
        "missing": missing,
        "tracks": [t.__dict__ for t in tracks],
        "track_count": len(tracks),
        "duplicate_key": duplicate_key,
    }


def scan_track(
    path: Path,
    cache: dict[str, Any] | None = None,
    use_cache: bool = True,
    calculate_dr: bool = False,
    duplicate_mode: str = "quick",
) -> TrackInfo:
    cache_key = str(path.resolve())
    stat = path.stat()
    signature = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    if use_cache and cache is not None:
        cached = cache.get("tracks", {}).get(cache_key)
        if cached and cached.get("signature") == signature:
            cached_options = cached.get("options", {})
            cached_track = cached.get("track", {})
            if calculate_dr and cached_track.get("dr") is None and not cached_options.get("calculate_dr"):
                cached = None
            if cached and cached_options.get("duplicate_mode") != duplicate_mode:
                cached = None
        if cached and cached.get("signature") == signature:
            data = cached["track"].copy()
            data["tags"] = data.get("tags", {}).copy()
            data["tags"]["_cache_hit"] = "1"
            return TrackInfo(**data)

    error = ""
    try:
        tags = read_tags(path)
    except Exception as exc:
        tags = {}
        error = str(exc)
    dr = parse_float(first_tag(tags, TAG_KEYS["dynamic_range"]))
    if dr is None and calculate_dr:
        try:
            dr = calculate_dynamic_range(path)
        except Exception as exc:
            error = join_error(error, exc)
    track = TrackInfo(
        path=str(path),
        name=path.stem,
        extension=path.suffix.lower().lstrip("."),
        size=stat.st_size,
        checksum=file_fingerprint(path, duplicate_mode),
        tags={field: first_tag(tags, keys) or "" for field, keys in TAG_KEYS.items()},
        dr=dr,
        error=error,
    )
    if use_cache and cache is not None:
        cache.setdefault("tracks", {})[cache_key] = {
            "signature": signature,
            "options": {"calculate_dr": calculate_dr, "duplicate_mode": duplicate_mode},
            "track": track.__dict__,
        }
    return track


def read_tags(path: Path) -> dict[str, str]:
    audio = MutagenFile(path)
    values: dict[str, str] = {}
    if audio is None or not audio.tags:
        return values
    for key, value in audio.tags.items():
        clean_key = str(key).lower()
        if isinstance(value, list):
            text = "; ".join(str(v) for v in value if not isinstance(v, APIC))
        else:
            text = str(value)
        if text:
            values[clean_key] = text
    return values


def aggregate_tags(tracks: list[TrackInfo]) -> dict[str, str]:
    result = {}
    for field in TAG_KEYS:
        values = [t.tags.get(field, "").strip() for t in tracks if t.tags.get(field, "").strip()]
        if values:
            result[field] = Counter(values).most_common(1)[0][0]
    return result


def find_artwork(album_dir: Path, tracks: list[TrackInfo]) -> dict[str, Any]:
    for image_path in sorted(album_dir.iterdir(), key=lambda p: p.name.lower()):
        if image_path.suffix.lower() in ARTWORK_EXTENSIONS and image_path.stem.lower() in ARTWORK_NAMES:
            size = image_size(image_path.read_bytes())
            if size:
                return {"source": "folder", "path": str(image_path), "width": size[0], "height": size[1]}

    for track in tracks:
        art = embedded_artwork(Path(track.path))
        if art:
            return art
    return {"source": "missing", "path": "", "width": 0, "height": 0}


def embedded_artwork(path: Path) -> dict[str, Any] | None:
    try:
        audio = MutagenFile(path)
    except Exception:
        return None
    if audio is None:
        return None
    pictures = []
    if hasattr(audio, "pictures"):
        pictures.extend(audio.pictures)
    if audio.tags:
        for value in audio.tags.values():
            values = value if isinstance(value, list) else [value]
            for item in values:
                if isinstance(item, APIC):
                    size = image_size(item.data)
                    if size:
                        return {"source": "embedded", "path": str(path), "width": size[0], "height": size[1]}
                if isinstance(item, Picture):
                    pictures.append(item)
    for picture in pictures:
        size = image_size(picture.data)
        if size:
            return {"source": "embedded", "path": str(path), "width": size[0], "height": size[1]}
    return None


def image_size(data: bytes) -> tuple[int, int] | None:
    try:
        with Image.open(BytesIO(data)) as img:
            return img.size
    except Exception:
        return None


def calculate_dynamic_range(path: Path) -> float | None:
    data, _ = sf.read(path, always_2d=True, frames=-1)
    if data.size == 0:
        return None
    data = data.astype(np.float64)
    peak = np.max(np.abs(data))
    rms = math.sqrt(float(np.mean(np.square(data))))
    if peak <= 0 or rms <= 0:
        return None
    return round(20 * math.log10(peak / rms), 2)


def build_report(root: Path, albums: list[dict[str, Any]], duplicates: dict[str, Any], started: datetime) -> dict[str, Any]:
    total_albums = len(albums)
    total_tracks = sum(a["track_count"] for a in albums)
    completeness = completeness_dashboard(albums)
    overall_score = round(average([a["score"] for a in albums]) or 0)

    return {
        "root": str(root),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "duration_seconds": round((datetime.now() - started).total_seconds(), 2),
        "summary": {
            "total_albums": total_albums,
            "total_tracks": total_tracks,
            "albums_with_cover_art": percent(count_present(albums, "cover_art"), total_albums),
            "albums_with_composer": percent(count_present(albums, "composer"), total_albums),
            "albums_with_label": percent(count_present(albums, "label"), total_albums),
            "albums_with_release_year": percent(count_present(albums, "year"), total_albums),
            "albums_with_dynamic_range": percent(count_present(albums, "dynamic_range"), total_albums),
            "overall_metadata_score": overall_score,
        },
        "completeness": completeness,
        "best_albums": sorted(albums, key=lambda a: (-a["score"], a["album"].lower()))[:20],
        "attention_albums": sorted([a for a in albums if a["score"] < 100], key=lambda a: (a["score"], a["album"].lower()))[:50],
        "missing": build_missing_sections(albums),
        "track_errors": build_track_errors(albums),
        "language_counts": Counter(a["language"] for a in albums).most_common(),
        "composer_counts": Counter(a["composer"] for a in albums if a["composer"]).most_common(50),
        "duplicates": duplicates,
        "artwork_quality": artwork_quality(albums),
        "year_distribution": year_distribution(albums),
        "albums": sorted(albums, key=lambda a: (a["language"].lower(), str(a["year"]), a["album"].lower())),
    }


def completeness_dashboard(albums):
    total = len(albums)
    fields = [
        ("Album Name", "album"),
        ("Track Artist(s)", "artist"),
        ("Release Year", "year"),
        ("Label", "label"),
        ("Composer", "composer"),
        ("Cover Art", "cover_art"),
        ("DR", "dynamic_range"),
    ]
    rows = []
    for label, key in fields:
        complete = count_present(albums, key)
        rows.append({"field": label, "complete": complete, "missing": total - complete, "complete_percent": percent(complete, total)})
    return rows


def build_missing_sections(albums):
    return {
        "composer": [{"album": a["album"], "year": a["year"]} for a in albums if not a["composer"]],
        "label": [{"album": a["album"], "year": a["year"]} for a in albums if not a["label"]],
        "artwork": [
            {"album": a["album"], "resolution": art_resolution(a["artwork"])}
            for a in albums
            if not a["artwork"]["width"] or a["artwork"]["width"] < 1000 or a["artwork"]["height"] < 1000
        ],
    }


def build_track_errors(albums):
    rows = []
    for album in albums:
        for track in album["tracks"]:
            if track.get("error"):
                rows.append({"album": album["album"], "track": track["name"], "path": track["path"], "error": track["error"]})
    return rows


def build_duplicates(checksum_index, album_identity_index):
    checksum_dupes = [{"checksum": k, "items": v} for k, v in checksum_index.items() if len(v) > 1]
    album_dupes = [{"duplicate_count": len(v), "items": v, "album": v[0]["album"]} for v in album_identity_index.values() if len(v) > 1]
    return {"checksum_duplicates": checksum_dupes, "album_duplicates": album_dupes}


def artwork_quality(albums):
    buckets = Counter()
    for album in albums:
        art = album["artwork"]
        width = art["width"]
        height = art["height"]
        if not width or not height:
            buckets["Missing"] += 1
        elif width >= 1500 and height >= 1500:
            buckets[">=1500x1500"] += 1
        elif width >= 1000 and height >= 1000:
            buckets["1000-1499"] += 1
        else:
            buckets["<1000x1000"] += 1
    return [{"resolution": k, "albums": buckets[k]} for k in (">=1500x1500", "1000-1499", "<1000x1000", "Missing")]


def year_distribution(albums):
    buckets = Counter()
    for album in albums:
        year = normalize_year(album["year"])
        if not year:
            buckets["Unknown"] += 1
        else:
            buckets[f"{int(year) // 10 * 10}s"] += 1
    return [{"decade": k, "albums": buckets[k]} for k in sorted(buckets, key=lambda v: 9999 if v == "Unknown" else int(v[:4]))]


def inventory_library(root: Path, progress_callback: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    total_files = 0
    total_folders = 0
    supported_audio_files = 0
    unsupported_audio_files = 0
    supported_by_extension = Counter()
    unsupported_by_extension = Counter()
    album_dirs = []
    skipped_language_folders = []
    last_progress_at = datetime.now()

    language_dirs = sorted([p for p in root.iterdir() if p.is_dir()], key=lambda p: p.name.lower())
    for folder in root.rglob("*"):
        if folder.is_dir():
            total_folders += 1
        elif folder.is_file():
            total_files += 1
            suffix = folder.suffix.lower()
            if suffix in AUDIO_EXTENSIONS:
                supported_audio_files += 1
                supported_by_extension[suffix or "(none)"] += 1
            elif suffix in KNOWN_AUDIO_EXTENSIONS:
                unsupported_audio_files += 1
                unsupported_by_extension[suffix or "(none)"] += 1
        if progress_callback and (total_files + total_folders) % 250 == 0:
            now = datetime.now()
            if (now - last_progress_at).total_seconds() >= 1:
                progress_callback(
                    {
                        "total_files": total_files,
                        "total_folders": total_folders,
                        "supported_audio_files": supported_audio_files,
                        "unsupported_audio_files": unsupported_audio_files,
                    }
                )
                last_progress_at = now

    for language_dir in language_dirs:
        language_album_dirs = _discover_album_dirs_below(language_dir)
        album_dirs.extend(language_album_dirs)
        if not language_album_dirs:
            skipped_language_folders.append(str(language_dir))

    if progress_callback:
        progress_callback(
            {
                "total_files": total_files,
                "total_folders": total_folders,
                "supported_audio_files": supported_audio_files,
                "unsupported_audio_files": unsupported_audio_files,
            }
        )

    return {
        "total_files": total_files,
        "total_folders": total_folders,
        "supported_audio_files": supported_audio_files,
        "unsupported_audio_files": unsupported_audio_files,
        "supported_by_extension": supported_by_extension,
        "unsupported_by_extension": unsupported_by_extension,
        "album_dirs": album_dirs,
        "skipped_language_folders": skipped_language_folders,
    }


def serialize_inventory(inventory: dict[str, Any]) -> dict[str, Any]:
    return {
        "total_files": inventory["total_files"],
        "total_folders": inventory["total_folders"],
        "supported_audio_files": inventory["supported_audio_files"],
        "unsupported_audio_files": inventory["unsupported_audio_files"],
        "supported_by_extension": inventory["supported_by_extension"].most_common(),
        "unsupported_by_extension": inventory["unsupported_by_extension"].most_common(),
        "album_candidates": len(inventory["album_dirs"]),
        "skipped_language_folders": inventory["skipped_language_folders"],
    }


def missing_fields(fields):
    missing = []
    labels = {"artist": "Track Artist(s)", "year": "Release Year", "label": "Label", "composer": "Composer", "cover_art": "Cover Art"}
    for key, label in labels.items():
        if not fields.get(key):
            missing.append(label)
    if not fields.get("album"):
        missing.append("Album Name")
    return missing


def error_track(path: Path, exc: Exception, duplicate_mode: str) -> TrackInfo:
    stat = path.stat()
    return TrackInfo(
        path=str(path),
        name=path.stem,
        extension=path.suffix.lower().lstrip("."),
        size=stat.st_size,
        checksum=file_fingerprint(path, duplicate_mode),
        tags={field: "" for field in TAG_KEYS},
        dr=None,
        error=str(exc),
    )


def join_error(existing: str, exc: Exception) -> str:
    message = str(exc)
    if not existing:
        return message
    if message in existing:
        return existing
    return f"{existing}; {message}"


def score_album(fields):
    points = {"album": 20, "artist": 20, "year": 15, "label": 15, "composer": 20, "cover_art": 10}
    return sum(value for key, value in points.items() if fields.get(key))


def count_present(albums, key):
    if key == "cover_art":
        return sum(1 for a in albums if a["artwork"]["width"] >= 1000 and a["artwork"]["height"] >= 1000)
    return sum(1 for a in albums if a.get(key))


def percent(value, total):
    return round((value / total * 100), 1) if total else 0


def first_tag(tags, keys):
    for key in keys:
        value = tags.get(key.lower())
        if value:
            return value
    return None


def normalize_year(value):
    if not value:
        return None
    match = re.search(r"(19|20)\d{2}", str(value))
    return match.group(0) if match else None


def parse_float(value):
    if value is None:
        return None
    match = re.search(r"\d+(?:\.\d+)?", str(value))
    return float(match.group(0)) if match else None


def average(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def file_fingerprint(path: Path, duplicate_mode: str, block_size: int = 1024 * 1024) -> str:
    if duplicate_mode == "off":
        stat = path.stat()
        return fingerprint_text(str(path.resolve()), str(stat.st_size), str(stat.st_mtime_ns))
    if duplicate_mode == "quick":
        return quick_file_fingerprint(path)
    return file_checksum(path, block_size)


def quick_file_fingerprint(path: Path, chunk_size: int = 128 * 1024) -> str:
    stat = path.stat()
    digest = hashlib.sha256()
    digest.update(str(stat.st_size).encode("ascii"))
    if stat.st_size == 0:
        return digest.hexdigest()

    offsets = [0]
    if stat.st_size > chunk_size * 2:
        offsets.append(max(0, stat.st_size // 2 - chunk_size // 2))
    if stat.st_size > chunk_size:
        offsets.append(max(0, stat.st_size - chunk_size))

    with path.open("rb") as handle:
        for offset in sorted(set(offsets)):
            handle.seek(offset)
            digest.update(str(offset).encode("ascii"))
            digest.update(handle.read(chunk_size))
    return digest.hexdigest()


def file_checksum(path: Path, block_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(block_size), b""):
            digest.update(block)
    return digest.hexdigest()


def fingerprint_text(*parts):
    return hashlib.sha1("||".join(parts).encode("utf-8", errors="ignore")).hexdigest()


def natural_key(text):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


def art_resolution(art):
    return "None" if not art["width"] else f"{art['width']}x{art['height']}"


def emit_progress(progress_callback, progress, started):
    if not progress_callback:
        return
    elapsed = max((datetime.now() - started).total_seconds(), 0.01)
    total_units = progress["total_albums"] + progress["total_tracks"]
    completed_units = progress["albums_processed"] + progress["tracks_processed"]
    percent_done = (completed_units / total_units * 100) if total_units else 100
    eta = None
    if completed_units > 0 and completed_units < total_units:
        eta = int((elapsed / completed_units) * (total_units - completed_units))
    snapshot = progress.copy()
    snapshot["elapsed_seconds"] = int(elapsed)
    snapshot["estimated_remaining_seconds"] = eta
    snapshot["percent"] = round(percent_done, 1)
    progress_callback(snapshot)


def load_cache(cache_path: Path) -> dict[str, Any]:
    if not cache_path.exists():
        return {"version": CACHE_VERSION, "tracks": {}}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if data.get("version") != CACHE_VERSION:
            return {"version": CACHE_VERSION, "tracks": {}}
        data.setdefault("tracks", {})
        return data
    except Exception:
        return {"version": CACHE_VERSION, "tracks": {}}


def save_cache(cache_path: Path, cache: dict[str, Any]):
    cache["version"] = CACHE_VERSION
    cache_path.write_text(json.dumps(cache), encoding="utf-8")


def clamp_workers(workers: int | None) -> int:
    default = min(8, max(2, (os.cpu_count() or 4) // 2))
    try:
        value = int(workers or default)
    except (TypeError, ValueError):
        value = default
    return max(1, min(16, value))


def normalize_duplicate_mode(value: str | None) -> str:
    value = (value or "quick").lower()
    if value not in {"off", "quick", "full"}:
        return "quick"
    return value


def write_report_files(report: dict[str, Any], output_dir: Path) -> dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = output_dir / f"metadata_report_{stamp}.json"
    html_path = output_dir / f"metadata_report_{stamp}.html"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    html_path.write_text(render_standalone_html(report), encoding="utf-8")
    return {"json": str(json_path), "html": str(html_path)}


def render_standalone_html(report: dict[str, Any]) -> str:
    payload = base64.b64encode(json.dumps(report).encode("utf-8")).decode("ascii")
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Music Metadata Report</title>
  <link rel="stylesheet" href="../static/styles.css">
</head>
<body>
  <div id="report" data-report="{payload}"></div>
  <script src="../static/report.js"></script>
</body>
</html>
"""
