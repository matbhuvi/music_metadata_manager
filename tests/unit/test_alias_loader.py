from __future__ import annotations

import json

from src.enrichment import alias_loader


def test_resolve_composer_alias_matches_case_insensitively(tmp_path, monkeypatch):
    (tmp_path / "composer_aliases.json").write_text(json.dumps({"AR Rahman": "A. R. Rahman"}), encoding="utf-8")
    monkeypatch.setattr(alias_loader, "CONFIG_DIR", tmp_path)
    alias_loader.reset_cache()

    assert alias_loader.resolve_composer_alias("ar rahman") == "A. R. Rahman"
    assert alias_loader.resolve_composer_alias("AR RAHMAN") == "A. R. Rahman"


def test_resolve_composer_alias_returns_none_for_unknown_name(tmp_path, monkeypatch):
    (tmp_path / "composer_aliases.json").write_text(json.dumps({"AR Rahman": "A. R. Rahman"}), encoding="utf-8")
    monkeypatch.setattr(alias_loader, "CONFIG_DIR", tmp_path)
    alias_loader.reset_cache()

    assert alias_loader.resolve_composer_alias("Some Unknown Composer") is None


def test_resolve_composer_alias_returns_none_when_already_canonical(tmp_path, monkeypatch):
    (tmp_path / "composer_aliases.json").write_text(json.dumps({"A. R. Rahman": "A. R. Rahman"}), encoding="utf-8")
    monkeypatch.setattr(alias_loader, "CONFIG_DIR", tmp_path)
    alias_loader.reset_cache()

    assert alias_loader.resolve_composer_alias("A. R. Rahman") is None


def test_resolve_label_alias_matches_case_insensitively(tmp_path, monkeypatch):
    (tmp_path / "label_aliases.json").write_text(json.dumps({"Sony Music": "Sony Music Entertainment India"}), encoding="utf-8")
    monkeypatch.setattr(alias_loader, "CONFIG_DIR", tmp_path)
    alias_loader.reset_cache()

    assert alias_loader.resolve_label_alias("sony music") == "Sony Music Entertainment India"


def test_missing_alias_file_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(alias_loader, "CONFIG_DIR", tmp_path)
    alias_loader.reset_cache()

    assert alias_loader.resolve_composer_alias("Anything") is None
