from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from src.enrichment.providers.artwork_downloader import ArtworkDownloadError, download_image

URL = "https://coverartarchive.org/release/abc-123-mbid/front-1200.jpg"


def _png_bytes(size=(4, 4)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, color=(10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_download_image_returns_bytes_and_mime_on_success(requests_mock):
    image_bytes = _png_bytes()
    requests_mock.get(URL, content=image_bytes, headers={"Content-Type": "image/png"})

    data, mime_type = download_image(URL, settings={})

    assert data == image_bytes
    assert mime_type == "image/png"


def test_download_image_raises_on_http_error(requests_mock):
    requests_mock.get(URL, status_code=404)

    with pytest.raises(ArtworkDownloadError):
        download_image(URL, settings={})


def test_download_image_raises_on_connection_error(requests_mock):
    import requests

    requests_mock.get(URL, exc=requests.ConnectionError("boom"))

    with pytest.raises(ArtworkDownloadError):
        download_image(URL, settings={})


def test_download_image_raises_on_undecodable_bytes(requests_mock):
    requests_mock.get(URL, content=b"not-an-image-at-all", headers={"Content-Type": "image/jpeg"})

    with pytest.raises(ArtworkDownloadError):
        download_image(URL, settings={})


def test_download_image_raises_when_over_size_limit(requests_mock):
    requests_mock.get(URL, content=_png_bytes(), headers={"Content-Type": "image/png"})

    with pytest.raises(ArtworkDownloadError):
        download_image(URL, settings={"artwork_download": {"max_bytes": 10}})


def test_download_image_uses_settings_timeout_and_user_agent(requests_mock):
    requests_mock.get(URL, content=_png_bytes(), headers={"Content-Type": "image/png"})

    download_image(URL, settings={"artwork_download": {"timeout_seconds": 3, "user_agent": "TestAgent/9.9"}})

    assert requests_mock.last_request.headers["User-Agent"] == "TestAgent/9.9"
