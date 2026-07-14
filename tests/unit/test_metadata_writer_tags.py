from __future__ import annotations

import struct
import wave

from src.interfaces.metadata_writer import MutagenMetadataWriter


def _make_wav(path):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(struct.pack("<h", 0) * 100)


def test_wav_tag_write_uses_a_real_id3_frame_not_a_raw_string(tmp_path):
    """Reproduces a real bug: mutagen.File(path, easy=True) doesn't wrap WAV
    (or AIFF) in EasyID3 the way it does for MP3 — audio.tags stays a raw
    mutagen.id3.ID3 either way, so item assignment (`audio["composer"] =
    value`) raised "TypeError: 'value' not a Frame instance" and the write
    silently failed on every real WAV file, surfacing only as a write_errors
    entry in the Apply response."""
    path = tmp_path / "track.wav"
    _make_wav(path)
    writer = MutagenMetadataWriter()

    for field, value in [("album", "Shamitabh"), ("artist", "Ilaiyaraaja"), ("year", "2015"), ("label", "Eros International"), ("composer", "Ilaiyaraaja")]:
        writer.write(str(path), field, value)
        assert writer.read(str(path), field) == value


def test_wav_tag_overwrite_replaces_rather_than_duplicates(tmp_path):
    path = tmp_path / "track.wav"
    _make_wav(path)
    writer = MutagenMetadataWriter()

    previous = writer.write(str(path), "composer", "Ilaiyaraaja")
    assert previous is None
    assert writer.read(str(path), "composer") == "Ilaiyaraaja"

    previous = writer.write(str(path), "composer", "Someone Else")
    assert previous == "Ilaiyaraaja"
    assert writer.read(str(path), "composer") == "Someone Else"
