from __future__ import annotations

from io import BytesIO
from typing import Any

import requests
from PIL import Image


class ArtworkDownloadError(Exception):
    """Raised when a replacement artwork URL can't be turned into real,
    embeddable image bytes. Callers must not fall back to inventing/guessing
    an image — a failure here just means that change doesn't get applied."""


_MIME_BY_FORMAT = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def download_image(url: str, settings: dict[str, Any] | None = None) -> tuple[bytes, str]:
    """Downloads the artwork found by the enrichment chase and validates it's
    a real, decodable image before returning. Raises ArtworkDownloadError on
    any failure (network, oversize, undecodable) — never returns a guess.
    """
    settings = settings or {}
    download_settings = settings.get("artwork_download", {})
    timeout = download_settings.get("timeout_seconds", 15)
    max_bytes = download_settings.get("max_bytes", 15 * 1024 * 1024)
    user_agent = download_settings.get("user_agent", "MetadataAuditor/1.0")

    try:
        response = requests.get(url, headers={"User-Agent": user_agent}, timeout=timeout, stream=True)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ArtworkDownloadError(f"Could not download artwork from {url}: {exc}") from exc

    data = bytearray()
    for chunk in response.iter_content(chunk_size=65536):
        data.extend(chunk)
        if len(data) > max_bytes:
            response.close()
            raise ArtworkDownloadError(f"Artwork at {url} exceeds the {max_bytes}-byte download limit.")
    image_bytes = bytes(data)

    try:
        with Image.open(BytesIO(image_bytes)) as image:
            image.verify()
            image_format = image.format
    except Exception as exc:
        raise ArtworkDownloadError(f"Artwork at {url} is not a valid, decodable image: {exc}") from exc

    mime_type = _MIME_BY_FORMAT.get(image_format or "", response.headers.get("Content-Type", "image/jpeg").split(";")[0].strip())
    return image_bytes, mime_type
