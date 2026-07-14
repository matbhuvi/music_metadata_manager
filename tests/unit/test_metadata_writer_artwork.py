from __future__ import annotations

import struct
import wave

import pytest
from mutagen.flac import FLAC
from mutagen.mp4 import MP4, MP4Cover

import src.interfaces.metadata_writer as metadata_writer_module
from src.interfaces.metadata_writer import MutagenMetadataWriter


class FakeFLAC(FLAC):
    """Bypasses FLAC.__init__'s real-file loading; clear_pictures/add_picture
    /pictures only ever touch self.metadata_blocks, so this is enough to
    exercise the FLAC dispatch branch without a real encoded stream."""

    def __init__(self):
        self.metadata_blocks = []
        self.tags = None
        self.saved = False

    def save(self, *args, **kwargs):
        self.saved = True


class FakeMP4(MP4):
    """Bypasses MP4.__init__'s real-file loading; the covr get/set/pop paths
    used by write_artwork/read_artwork all go through self.tags, which a
    plain dict satisfies."""

    def __init__(self):
        self.tags = {}
        self.saved = False

    def save(self, *args, **kwargs):
        self.saved = True


def _make_wav(path):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(struct.pack("<h", 0) * 100)


def test_wav_id3_roundtrip_write_read_and_clear(tmp_path):
    path = tmp_path / "track.wav"
    _make_wav(path)
    writer = MutagenMetadataWriter()

    assert writer.read_artwork(str(path)) is None

    previous = writer.write_artwork(str(path), b"jpeg-bytes", "image/jpeg")
    assert previous is None
    assert writer.read_artwork(str(path)) == (b"jpeg-bytes", "image/jpeg")

    previous_before_replace = writer.write_artwork(str(path), b"new-png-bytes", "image/png")
    assert previous_before_replace == (b"jpeg-bytes", "image/jpeg")
    assert writer.read_artwork(str(path)) == (b"new-png-bytes", "image/png")

    previous_before_clear = writer.write_artwork(str(path), None, None)
    assert previous_before_clear == (b"new-png-bytes", "image/png")
    assert writer.read_artwork(str(path)) is None


def test_flac_dispatch_writes_and_clears_pictures(monkeypatch):
    fake = FakeFLAC()
    monkeypatch.setattr(metadata_writer_module, "MutagenFile", lambda path: fake)
    writer = MutagenMetadataWriter()

    previous = writer.write_artwork("ignored.flac", b"flac-cover-bytes", "image/png")
    assert previous is None
    assert fake.saved is True
    assert writer.read_artwork("ignored.flac") == (b"flac-cover-bytes", "image/png")

    fake.saved = False
    previous = writer.write_artwork("ignored.flac", None, None)
    assert previous == (b"flac-cover-bytes", "image/png")
    assert fake.saved is True
    assert writer.read_artwork("ignored.flac") is None


def test_mp4_dispatch_writes_and_clears_covr(monkeypatch):
    fake = FakeMP4()
    monkeypatch.setattr(metadata_writer_module, "MutagenFile", lambda path: fake)
    writer = MutagenMetadataWriter()

    previous = writer.write_artwork("ignored.m4a", b"mp4-cover-bytes", "image/jpeg")
    assert previous is None
    assert fake.saved is True
    assert fake.tags["covr"][0].imageformat == MP4Cover.FORMAT_JPEG
    assert writer.read_artwork("ignored.m4a") == (b"mp4-cover-bytes", "image/jpeg")

    fake.saved = False
    previous = writer.write_artwork("ignored.m4a", None, None)
    assert previous == (b"mp4-cover-bytes", "image/jpeg")
    assert fake.saved is True
    assert "covr" not in fake.tags


def test_write_artwork_raises_for_unreadable_file(monkeypatch):
    monkeypatch.setattr(metadata_writer_module, "MutagenFile", lambda path: None)
    writer = MutagenMetadataWriter()

    with pytest.raises(ValueError):
        writer.write_artwork("not-audio.txt", b"bytes", "image/jpeg")
