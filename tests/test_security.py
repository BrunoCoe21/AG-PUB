from __future__ import annotations

import pytest

from ag_pub.config import Settings
from ag_pub.models import AgentError
from ag_pub.security import validate_asset_url


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, allow_private_asset_hosts=False, log_level="WARNING", **overrides)


def test_https_public_host_is_allowed():
    validate_asset_url("https://1.1.1.1/img.jpg", settings())


def test_http_is_rejected_by_default():
    with pytest.raises(AgentError) as exc:
        validate_asset_url("http://cdn.example.com/img.jpg", settings())
    assert exc.value.details["reason"] == "asset_url_scheme"


def test_private_ip_is_rejected():
    with pytest.raises(AgentError) as exc:
        validate_asset_url("https://127.0.0.1/img.jpg", settings())
    assert exc.value.details["reason"] == "asset_url_private_host"


def test_localhost_is_rejected():
    with pytest.raises(AgentError) as exc:
        validate_asset_url("https://localhost/img.jpg", settings())
    assert exc.value.details["reason"] == "asset_url_private_host"


def test_non_standard_port_is_rejected():
    with pytest.raises(AgentError) as exc:
        validate_asset_url("https://cdn.example.com:8443/img.jpg", settings())
    assert exc.value.details["reason"] == "asset_url_port"


def test_url_credentials_are_rejected():
    with pytest.raises(AgentError) as exc:
        validate_asset_url("https://user:pass@cdn.example.com/img.jpg", settings())
    assert exc.value.details["reason"] == "asset_url_credentials"


def test_relative_url_is_rejected():
    with pytest.raises(AgentError) as exc:
        validate_asset_url("/img.jpg", settings())
    assert exc.value.details["reason"] == "asset_url_invalid"
