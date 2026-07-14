from __future__ import annotations

import os

_ENV_VAR = "METADATA_AUDITOR_USE_TGT_CERTS"
_FALSE_VALUES = {"0", "false", "no", "off"}


def bootstrap() -> bool:
    """Wires `requests` to trust Target's corporate TLS-inspection proxy
    certificate, when the internal `tgt-certs` package is installed (see
    docs/enrichment-workflow.md). A no-op everywhere else (ImportError, or
    any other failure), so this stays fully portable outside that network —
    lookups just fall back to default certifi verification, which will
    legitimately fail if that's not the actual problem.
    """
    if os.environ.get(_ENV_VAR, "").strip().lower() in _FALSE_VALUES:
        return False

    try:
        import tgt_certs

        tgt_certs.setup_requests()
        return True
    except Exception:
        return False
