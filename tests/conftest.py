from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ag_pub.config import Settings  # noqa: E402
from ag_pub.hashing import compute_content_hash, normalize_asset_sha256  # noqa: E402
from ag_pub.ids import now_iso  # noqa: E402
from ag_pub.instagram import MockInstagramClient  # noqa: E402
from ag_pub.main import create_app  # noqa: E402
from ag_pub.media import MediaInfo  # noqa: E402
from ag_pub.models import AgentError  # noqa: E402

CAPTION = (
    "🔥 Liquidación de ropa deportiva este fin de semana.\n"
    "Hasta 20% de descuento en prendas seleccionadas.\n"
    "Visita nuestra tienda y entrena con estilo.\n"
    "#RetailVenture #Deporte #Liquidacion"
)
ALT_TEXT = "Pieza gráfica con fondo degradado y la promoción 'Hasta 20% off'."
ASSET_URL = "https://cdn.example.com/demo.jpg"
ADMIN_KEY = "test-admin-key"


class FakeMediaInspector:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []
        self.error: AgentError | None = None
        self.info = MediaInfo(
            final_url=ASSET_URL,
            content_type="image/jpeg",
            width=1080,
            height=1080,
            size_bytes=123_456,
            sha256="a" * 64,
            format="JPEG",
            aspect_ratio=1.0,
        )

    def inspect(self, url: str, expected_sha256: str | None = None) -> MediaInfo:
        self.calls.append((url, expected_sha256))
        if self.error is not None:
            raise self.error
        if expected_sha256:
            expected = normalize_asset_sha256(expected_sha256)
            if expected != self.info.sha256:
                raise AgentError(
                    "INVALID_INPUT",
                    "asset_sha256 mismatch",
                    details={"reason": "asset_sha256_mismatch"},
                )
        return self.info


class FakePreflight:
    def __init__(self, warnings: list[dict[str, Any]] | None = None) -> None:
        self.warnings = warnings or []
        self.calls: list[tuple] = []

    def review(self, caption, alt_text, brand_voice=None, forbidden_claims=None):
        self.calls.append((caption, alt_text, brand_voice, forbidden_claims))
        return self.warnings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_path=tmp_path / "ag_pub_test.db",
        admin_api_key=ADMIN_KEY,
        instagram_adapter="mock",
        approval_verify_mode="local",
        approval_ttl_hours=24,
        duplicate_content_policy="warn",
        ai_preflight_enabled=False,
        allow_private_asset_hosts=True,
        log_level="WARNING",
    )


@pytest.fixture
def media() -> FakeMediaInspector:
    return FakeMediaInspector()


@pytest.fixture
def instagram() -> MockInstagramClient:
    return MockInstagramClient()


@pytest.fixture
def preflight() -> FakePreflight:
    return FakePreflight()


@pytest.fixture
def app(settings, media, instagram, preflight):
    return create_app(
        settings,
        media_inspector=media,
        instagram_client=instagram,
        preflight=preflight,
    )


@pytest.fixture
def client(app):
    return TestClient(app)


# ---------------------------------------------------------------------------
# Constructores de payloads
# ---------------------------------------------------------------------------
def approval_payload(
    *,
    approval_id: str = "APR-001",
    execution_id: str = "EXE-001",
    business_profile_id: str = "BP-001",
    caption: str = CAPTION,
    alt_text: str | None = ALT_TEXT,
    asset_url: str = ASSET_URL,
    asset_sha256: str | None = None,
    verdict: str = "APROBADO",
    score: int = 95,
    approved_at: str | None = None,
    expires_at: str | None = None,
) -> dict[str, Any]:
    return {
        "approval_id": approval_id,
        "execution_id": execution_id,
        "business_profile_id": business_profile_id,
        "verdict": verdict,
        "score": score,
        "content_hash": compute_content_hash(asset_url, caption, alt_text, asset_sha256),
        "asset_url": asset_url,
        "caption": caption,
        "alt_text": alt_text,
        "asset_sha256": asset_sha256,
        "audit_agent_id": "AG-AUD",
        "audit_agent_version": "1.0.0",
        "approved_at": approved_at or now_iso(),
        "expires_at": expires_at,
    }


def register_approval(client: TestClient, approval: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        "/v1/approvals",
        json=approval,
        headers={"X-Admin-Key": ADMIN_KEY},
    )
    assert response.status_code == 200, response.text
    return response.json()["approval"]


def invoke_payload(
    approval: dict[str, Any],
    *,
    mode: str = "dry_run",
    **input_overrides: Any,
) -> dict[str, Any]:
    payload_input = {
        "asset_url": approval["asset_url"],
        "caption": approval["caption"],
        "alt_text": approval["alt_text"],
        "approval_id": approval["approval_id"],
        "content_hash": approval["content_hash"],
        "modo": mode,
        "hashtags": ["#RetailVenture", "#Deporte", "#Liquidacion"],
    }
    payload_input.update(input_overrides)
    return {
        "contract_version": "1.0",
        "execution_id": approval["execution_id"],
        "step": 7,
        "iteration": 1,
        "agent_id": "AG-PUB",
        "business_profile_id": approval["business_profile_id"],
        "user_request": "Quiero una publicación para promocionar la liquidación.",
        "input": payload_input,
        "sent_at": now_iso(),
    }


def post_invoke(client: TestClient, payload: dict[str, Any]):
    return client.post("/webhook/ag-pub/invoke", json=payload)
