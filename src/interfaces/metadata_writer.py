from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from mutagen import File as MutagenFile
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, TALB, TCOM, TDRC, TPE1, TPUB
from mutagen.mp4 import MP4, MP4Cover

from scanner import TAG_KEYS


class MetadataWriter(ABC):
    """Writes/reads a single tag field on a single audio file. Enrichment
    only ever applies APPROVED changes through this interface — the
    pipeline/analysis stages never touch disk.
    """

    @abstractmethod
    def read(self, path: str, field: str) -> str | None:
        """Return the current tag value for `field`, or None if absent."""

    @abstractmethod
    def write(self, path: str, field: str, value: str) -> str | None:
        """Write `value` for `field` on the file at `path`. Returns the
        previous value (for revert bookkeeping), or None if it was empty."""

    @abstractmethod
    def read_artwork(self, path: str) -> tuple[bytes, str] | None:
        """Return (image_bytes, mime_type) for the file's embedded artwork,
        or None if it has none."""

    @abstractmethod
    def write_artwork(self, path: str, image_bytes: bytes | None, mime_type: str | None) -> tuple[bytes, str] | None:
        """Embed `image_bytes`/`mime_type` as the file's cover art, replacing
        whatever was there. `image_bytes=None` clears artwork instead.
        Returns the previous (image_bytes, mime_type), or None (for revert
        bookkeeping)."""


# Maps our field names to the mutagen key written for common tag containers.
# Mirrors scanner.TAG_KEYS ordering (first key is the "canonical" one to
# write); read-back still checks all known synonyms via TAG_KEYS.
_WRITE_KEYS = {
    "album": {"easy": "album", "id3": "TALB"},
    "artist": {"easy": "artist", "id3": "TPE1"},
    "year": {"easy": "date", "id3": "TDRC"},
    "label": {"easy": "organization", "id3": "TPUB"},
    "composer": {"easy": "composer", "id3": "TCOM"},
}

# Containers whose tags are a real mutagen.id3.ID3 (e.g. WAVE, AIFF) reject a
# plain string via item assignment — mutagen's ID3 requires an actual Frame
# instance. MutagenFile(path, easy=True) doesn't wrap these in EasyID3 (that
# wrapper only applies to MP3), so `audio.tags` stays a raw ID3 instance even
# when "easy" was requested; detect that case and build the Frame ourselves.
_ID3_FRAME_CLASSES = {
    "album": TALB,
    "artist": TPE1,
    "year": TDRC,
    "label": TPUB,
    "composer": TCOM,
}


class MutagenMetadataWriter(MetadataWriter):
    """Reuses mutagen (already a project dependency, used by scanner.py) to
    read/write tags. Never invents values — it writes exactly the
    `proposed_value` from an approved MetadataChange.
    """

    def read(self, path: str, field: str) -> str | None:
        audio = MutagenFile(path)
        if audio is None or not audio.tags:
            return None
        for key in TAG_KEYS.get(field, ()):
            for tag_key, value in audio.tags.items():
                if str(tag_key).lower() == key:
                    return self._stringify(value)
        return None

    def write(self, path: str, field: str, value: str) -> str | None:
        if field not in _WRITE_KEYS:
            raise ValueError(f"Unsupported metadata field for writing: {field}")
        previous = self.read(path, field)

        audio = MutagenFile(path, easy=True)
        if audio is not None and audio.tags is not None:
            if isinstance(audio.tags, ID3):
                self._write_id3_frame(audio, field, value)
            else:
                audio[_WRITE_KEYS[field]["easy"]] = value
                audio.save()
            return previous

        audio = MutagenFile(path)
        if audio is None:
            raise ValueError(f"Unsupported or unreadable audio file: {path}")
        if audio.tags is None:
            audio.add_tags()
        self._write_id3_frame(audio, field, value)
        return previous

    @staticmethod
    def _write_id3_frame(audio, field: str, value: str) -> None:
        frame_cls = _ID3_FRAME_CLASSES[field]
        audio.tags.setall(_WRITE_KEYS[field]["id3"], [frame_cls(encoding=3, text=[value])])
        audio.save()

    def read_artwork(self, path: str) -> tuple[bytes, str] | None:
        audio = MutagenFile(path)
        if audio is None:
            return None
        if isinstance(audio, FLAC):
            for picture in audio.pictures:
                if picture.data:
                    return picture.data, picture.mime
            return None
        if isinstance(audio, MP4):
            covers = (audio.tags or {}).get("covr")
            if covers:
                cover = covers[0]
                mime = "image/png" if getattr(cover, "imageformat", None) == MP4Cover.FORMAT_PNG else "image/jpeg"
                return bytes(cover), mime
            return None
        if audio.tags:
            for value in audio.tags.values():
                if isinstance(value, APIC):
                    return value.data, value.mime
        return None

    def write_artwork(self, path: str, image_bytes: bytes | None, mime_type: str | None) -> tuple[bytes, str] | None:
        previous = self.read_artwork(path)
        audio = MutagenFile(path)
        if audio is None:
            raise ValueError(f"Unsupported or unreadable audio file: {path}")

        if isinstance(audio, FLAC):
            audio.clear_pictures()
            if image_bytes is not None:
                picture = Picture()
                picture.data = image_bytes
                picture.type = 3
                picture.mime = mime_type or "image/jpeg"
                audio.add_picture(picture)
        elif isinstance(audio, MP4):
            if image_bytes is not None:
                image_format = MP4Cover.FORMAT_PNG if (mime_type or "").endswith("png") else MP4Cover.FORMAT_JPEG
                audio["covr"] = [MP4Cover(image_bytes, imageformat=image_format)]
            else:
                audio.pop("covr", None)
        else:
            if audio.tags is None:
                audio.add_tags()
            audio.tags.delall("APIC")
            if image_bytes is not None:
                audio.tags.add(APIC(encoding=3, mime=mime_type or "image/jpeg", type=3, desc="Cover", data=image_bytes))

        audio.save()
        return previous

    @staticmethod
    def _stringify(value) -> str | None:
        if isinstance(value, list):
            parts = [str(v) for v in value]
            return "; ".join(parts) if parts else None
        text = str(value)
        return text or None
