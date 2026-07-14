from __future__ import annotations

import sys
from types import SimpleNamespace

from src.enrichment.providers import corporate_certs


def test_bootstrap_is_noop_when_tgt_certs_is_not_installed(monkeypatch):
    monkeypatch.delenv("METADATA_AUDITOR_USE_TGT_CERTS", raising=False)
    monkeypatch.delitem(sys.modules, "tgt_certs", raising=False)

    assert corporate_certs.bootstrap() is False


def test_bootstrap_sets_up_requests_when_tgt_certs_is_available(monkeypatch):
    calls = []
    monkeypatch.delenv("METADATA_AUDITOR_USE_TGT_CERTS", raising=False)
    monkeypatch.setitem(sys.modules, "tgt_certs", SimpleNamespace(setup_requests=lambda: calls.append("setup")))

    assert corporate_certs.bootstrap() is True
    assert calls == ["setup"]


def test_bootstrap_can_be_disabled_with_environment_variable(monkeypatch):
    calls = []
    monkeypatch.setenv("METADATA_AUDITOR_USE_TGT_CERTS", "0")
    monkeypatch.setitem(sys.modules, "tgt_certs", SimpleNamespace(setup_requests=lambda: calls.append("setup")))

    assert corporate_certs.bootstrap() is False
    assert calls == []
