from __future__ import annotations

import json
import os
from pathlib import Path

CREDENTIALS_PATH = Path(__file__).resolve().parent.parent.parent.parent / "config" / "spotify_credentials.json"


def save_credentials(client_id: str, client_secret: str | None) -> None:
    """`client_secret=None` (or blank) keeps the previously saved secret, so
    re-saving a corrected client_id doesn't require re-entering the secret."""
    existing = load_credentials() or {}
    payload = {
        "client_id": client_id.strip(),
        "client_secret": client_secret.strip() if client_secret and client_secret.strip() else existing.get("client_secret", ""),
    }
    CREDENTIALS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CREDENTIALS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.chmod(CREDENTIALS_PATH, 0o600)


def load_credentials() -> dict[str, str] | None:
    if not CREDENTIALS_PATH.exists():
        return None
    try:
        data = json.loads(CREDENTIALS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not data.get("client_id") or not data.get("client_secret"):
        return None
    return data


def has_credentials() -> bool:
    return load_credentials() is not None
