from __future__ import annotations

from scanner import discover_album_dirs, inventory_library


def touch_audio(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"audio")


def relative_paths(paths, root):
    return [str(path.relative_to(root)).replace("\\", "/") for path in paths]


def test_discovers_direct_language_album_folder(tmp_path):
    root = tmp_path / "Music"
    touch_audio(root / "Tamil" / "Shamitaab" / "01 Track.wav")

    albums = discover_album_dirs(root)

    assert relative_paths(albums, root) == ["Tamil/Shamitaab"]


def test_discovers_album_below_artist_folder(tmp_path):
    root = tmp_path / "Music"
    touch_audio(root / "English" / "Michael Jackson" / "1982 - Thriller" / "01 Track.wav")
    touch_audio(root / "English" / "Michael Jackson" / "1987 - Bad" / "01 Track.wav")

    albums = discover_album_dirs(root)

    assert relative_paths(albums, root) == [
        "English/Michael Jackson/1982 - Thriller",
        "English/Michael Jackson/1987 - Bad",
    ]


def test_rolls_disc_folders_up_to_parent_album(tmp_path):
    root = tmp_path / "Music"
    history = root / "English" / "Michael Jackson" / "1995 - History"
    touch_audio(history / "Disc 1 - History Begins" / "01 - Billie Jean.wav")
    touch_audio(history / "Disc 2 - History Continues" / "01 - Scream.wav")

    albums = discover_album_dirs(root)

    assert relative_paths(albums, root) == ["English/Michael Jackson/1995 - History"]


def test_inventory_uses_recursive_album_discovery(tmp_path):
    root = tmp_path / "Music"
    touch_audio(root / "English" / "Michael Jackson" / "1982 - Thriller" / "01 Track.wav")
    touch_audio(root / "English" / "Michael Jackson" / "1995 - History" / "CD1" / "01 Track.wav")
    touch_audio(root / "English" / "Michael Jackson" / "1995 - History" / "CD2" / "01 Track.wav")

    inventory = inventory_library(root)

    assert relative_paths(inventory["album_dirs"], root) == [
        "English/Michael Jackson/1982 - Thriller",
        "English/Michael Jackson/1995 - History",
    ]
    assert inventory["supported_audio_files"] == 3
