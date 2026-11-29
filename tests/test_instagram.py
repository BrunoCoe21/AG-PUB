from __future__ import annotations

import httpx
import pytest

from ag_pub.config import Settings
from ag_pub.instagram import GraphInstagramClient, InstagramClientError, MockInstagramClient


def make_client(handler, **overrides) -> GraphInstagramClient:
    settings = Settings(
        _env_file=None,
        instagram_adapter="graph",
        ig_user_id="17841400000000000",
        ig_access_token="SECRET-TOKEN",
        ig_graph_version="v23.0",
        ig_poll_interval_seconds=0,
        log_level="WARNING",
        **overrides,
    )
    return GraphInstagramClient(settings, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_successful_publish_flow():
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "CONTAINER-1"})
        if request.url.path.endswith("/CONTAINER-1"):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "MEDIA-1"})
        if request.url.path.endswith("/MEDIA-1"):
            return httpx.Response(200, json={"permalink": "https://www.instagram.com/p/ABC/"})
        return httpx.Response(404, json={"error": {"message": "not found", "code": 100}})

    result = make_client(handler).publish(
        "https://cdn.example.com/demo.jpg", "Hola #marca", "texto alternativo"
    )
    assert result.container_id == "CONTAINER-1"
    assert result.media_id == "MEDIA-1"
    assert result.permalink == "https://www.instagram.com/p/ABC/"
    assert result.graph_version == "v23.0"
    assert len(calls) == 4


def test_token_error_is_not_retryable_and_does_not_leak_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "Invalid OAuth access token",
                    "type": "OAuthException",
                    "code": 190,
                    "error_subcode": 463,
                    "fbtrace_id": "TRACE-1",
                }
            },
        )

    with pytest.raises(InstagramClientError) as exc:
        make_client(handler).publish("https://cdn.example.com/demo.jpg", "Hola", None)

    assert exc.value.ig_code == 190
    assert exc.value.ig_subcode == 463
    assert exc.value.retryable is False
    assert "Token de Instagram" in exc.value.message
    assert "SECRET-TOKEN" not in exc.value.message
    assert "SECRET-TOKEN" not in str(exc.value.details)


def test_rate_limit_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"error": {"message": "Application request limit reached", "code": 4, "is_transient": True}},
        )

    with pytest.raises(InstagramClientError) as exc:
        make_client(handler).publish("https://cdn.example.com/demo.jpg", "Hola", None)
    assert exc.value.retryable is True
    assert "frecuencia" in exc.value.message


def test_media_fetch_error_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "The media could not be fetched from the URL",
                    "code": 9004,
                }
            },
        )

    with pytest.raises(InstagramClientError) as exc:
        make_client(handler).publish("https://cdn.example.com/demo.jpg", "Hola", None)
    assert exc.value.retryable is True
    assert "no pudo descargar la imagen" in exc.value.message


def test_container_error_status_is_reported():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "CONTAINER-2"})
        return httpx.Response(200, json={"status_code": "ERROR"})

    with pytest.raises(InstagramClientError) as exc:
        make_client(handler).publish("https://cdn.example.com/demo.jpg", "Hola", None)
    assert exc.value.stage == "await_container"
    assert exc.value.details["reason"] == "container_failed"
    assert exc.value.retryable is False


def test_publish_timeout_requires_manual_check():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "CONTAINER-3"})
        if request.url.path.endswith("/CONTAINER-3"):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.url.path.endswith("/media_publish"):
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(404)

    with pytest.raises(InstagramClientError) as exc:
        make_client(handler).publish("https://cdn.example.com/demo.jpg", "Hola", None)
    assert exc.value.stage == "publish"
    assert exc.value.retryable is False
    assert exc.value.details["manual_check_required"] is True


def test_missing_configuration_is_reported():
    settings = Settings(
        _env_file=None,
        instagram_adapter="graph",
        ig_user_id="",
        ig_access_token="",
        log_level="WARNING",
    )
    client = GraphInstagramClient(settings)
    with pytest.raises(InstagramClientError) as exc:
        client.publish("https://cdn.example.com/demo.jpg", "Hola", None)
    assert exc.value.details["reason"] == "instagram_not_configured"


def test_mock_client_is_deterministic():
    client = MockInstagramClient()
    first = client.publish("https://x/y.jpg", "Hola", None)
    second = client.publish("https://x/y.jpg", "Hola", None)
    assert first.media_id == second.media_id
    assert len(client.calls) == 2
