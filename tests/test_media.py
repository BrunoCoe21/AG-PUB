from __future__ import annotations

import io

import httpx
import pytest
from PIL import Image

from ag_pub.config import Settings
from ag_pub.media import HttpMediaInspector
from ag_pub.models import AgentError


def jpeg_bytes(width: int = 1080, height: int = 1080) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (180, 40, 60)).save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def png_bytes(width: int = 1080, height: int = 1080) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (180, 40, 60)).save(buffer, format="PNG")
    return buffer.getvalue()


def make_inspector(handler, **overrides) -> HttpMediaInspector:
    settings = Settings(
        _env_file=None,
        allow_private_asset_hosts=True,
        log_level="WARNING",
        **overrides,
    )
    return HttpMediaInspector(settings, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_valid_jpeg_is_accepted():
    payload = jpeg_bytes()
    inspector = make_inspector(
        lambda request: httpx.Response(
            200, content=payload, headers={"content-type": "image/jpeg"}
        )
    )
    info = inspector.inspect("https://cdn.example.com/demo.jpg")
    assert info.width == 1080
    assert info.height == 1080
    assert info.format == "JPEG"
    assert info.aspect_ratio == 1.0
    assert info.size_bytes == len(payload)


def test_html_content_type_is_rejected():
    inspector = make_inspector(
        lambda request: httpx.Response(
            200, content=b"<html>not found</html>", headers={"content-type": "text/html"}
        )
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/demo.jpg")
    assert exc.value.details["reason"] == "asset_content_type"


def test_png_is_rejected_even_with_jpeg_content_type():
    inspector = make_inspector(
        lambda request: httpx.Response(
            200, content=png_bytes(), headers={"content-type": "image/jpeg"}
        )
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/demo.png")
    assert exc.value.details["reason"] == "asset_format"


def test_oversized_image_is_rejected():
    inspector = make_inspector(
        lambda request: httpx.Response(
            200, content=jpeg_bytes(), headers={"content-type": "image/jpeg"}
        ),
        max_image_bytes=1000,
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/big.jpg")
    assert exc.value.details["reason"] == "asset_too_large"


def test_bad_aspect_ratio_is_rejected():
    inspector = make_inspector(
        lambda request: httpx.Response(
            200, content=jpeg_bytes(1080, 1351), headers={"content-type": "image/jpeg"}
        )
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/tall.jpg")
    assert exc.value.details["reason"] == "asset_aspect_ratio"


def test_dimensions_above_limit_are_rejected():
    inspector = make_inspector(
        lambda request: httpx.Response(
            200, content=jpeg_bytes(1600, 1600), headers={"content-type": "image/jpeg"}
        )
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/wide.jpg")
    assert exc.value.details["reason"] == "asset_dimensions"


def test_small_image_is_rejected():
    inspector = make_inspector(
        lambda request: httpx.Response(
            200, content=jpeg_bytes(200, 200), headers={"content-type": "image/jpeg"}
        )
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/small.jpg")
    assert exc.value.details["reason"] == "asset_too_small"


def test_redirect_is_followed_and_revalidated():
    payload = jpeg_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "cdn.example.com":
            return httpx.Response(302, headers={"location": "https://cdn2.example.com/img.jpg"})
        return httpx.Response(200, content=payload, headers={"content-type": "image/jpeg"})

    inspector = make_inspector(handler)
    info = inspector.inspect("https://cdn.example.com/demo.jpg")
    assert info.final_url == "https://cdn2.example.com/img.jpg"


def test_too_many_redirects_is_rejected():
    inspector = make_inspector(
        lambda request: httpx.Response(
            302, headers={"location": "https://cdn.example.com/loop.jpg"}
        ),
        max_asset_redirects=2,
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/loop.jpg")
    assert exc.value.details["reason"] == "asset_too_many_redirects"


def test_asset_hash_mismatch_is_rejected():
    inspector = make_inspector(
        lambda request: httpx.Response(
            200, content=jpeg_bytes(), headers={"content-type": "image/jpeg"}
        )
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/demo.jpg", "0" * 64)
    assert exc.value.details["reason"] == "asset_sha256_mismatch"


def test_unreachable_asset_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin conexión", request=request)

    inspector = make_inspector(handler)
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/demo.jpg")
    assert exc.value.code == "EXTERNAL_API_ERROR"
    assert exc.value.retryable is True


def test_404_asset_is_not_retryable():
    inspector = make_inspector(
        lambda request: httpx.Response(404, content=b"not found")
    )
    with pytest.raises(AgentError) as exc:
        inspector.inspect("https://cdn.example.com/demo.jpg")
    assert exc.value.code == "EXTERNAL_API_ERROR"
    assert exc.value.retryable is False
