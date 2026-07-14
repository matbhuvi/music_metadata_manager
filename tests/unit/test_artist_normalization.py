from __future__ import annotations

import pytest

from src.enrichment.artist_normalization import (
    ArtistNormalizationStage,
    normalize_artist_formatting,
    split_artist_names,
)
from tests.conftest import build_context

CONFIG = {
    "separators": [" & ", " and ", ", ", "; ", " / ", " with "],
    "canonical_joiner": " & ",
    "canonical_list_separator": ", ",
    "canonical_final_joiner": " & ",
}


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("KK & Mahalakshmi Iyer", "KK & Mahalakshmi Iyer"),
        ("KK and Mahalakshmi Iyer", "KK & Mahalakshmi Iyer"),
        ("KK, Mahalakshmi Iyer", "KK & Mahalakshmi Iyer"),
        ("KK, Mahalakshmi Iyer, Shreya Ghoshal", "KK, Mahalakshmi Iyer & Shreya Ghoshal"),
        ("Solo Artist", "Solo Artist"),
    ],
)
def test_normalize_artist_formatting(raw, expected):
    assert normalize_artist_formatting(raw, CONFIG) == expected


def test_split_artist_names_never_changes_the_names_themselves():
    names = split_artist_names("KK, Mahalakshmi Iyer and Shreya Ghoshal", CONFIG["separators"])
    assert names == ["KK", "Mahalakshmi Iyer", "Shreya Ghoshal"]


def test_stage_returns_no_change_for_already_canonical_value(album_factory):
    album = album_factory(artist="KK & Mahalakshmi Iyer")
    context = build_context(report={"albums": [album]}, aliases={"artist_normalization": CONFIG})
    assert ArtistNormalizationStage().analyze(album, context) == []


def test_stage_proposes_canonical_joiner_change(album_factory):
    album = album_factory(artist="KK and Mahalakshmi Iyer")
    context = build_context(report={"albums": [album]}, aliases={"artist_normalization": CONFIG})

    changes = ArtistNormalizationStage().analyze(album, context)

    assert len(changes) == 1
    assert changes[0].current_value == "KK and Mahalakshmi Iyer"
    assert changes[0].proposed_value == "KK & Mahalakshmi Iyer"
    assert changes[0].source == "artist_normalization"


def test_stage_never_modifies_a_single_artist_name(album_factory):
    album = album_factory(artist="A. R. Rahman")
    context = build_context(report={"albums": [album]}, aliases={"artist_normalization": CONFIG})
    assert ArtistNormalizationStage().analyze(album, context) == []
