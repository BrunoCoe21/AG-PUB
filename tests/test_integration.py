from __future__ import annotations

import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import (
    ADMIN_KEY,
    ALT_TEXT,
    ASSET_URL,
    CAPTION,
    approval_payload,
    invoke_payload,
    post_invoke,
    register_approval,
)
from ag_pub import repository
from ag_pub.approvals import ApprovalResolver
from ag_pub.db import get_conn
from ag_pub.ids import now_iso, parse_iso
from ag_pub.main import create_app


def test_remote_approval_is_resolved_from_ag_aud(settings, media, instagram, preflight):
    remote = approval_payload(approval_id="APR-REMOTE-1")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/approvals/APR-REMOTE-1")
        return httpx.Response(200, json=remote)

    settings = settings.model_copy(
        update={
            "approval_verify_mode": "remote",
            "ag_aud_base_url": "https://aud.example.com",
        }
    )
    resolver = ApprovalResolver(
        settings, client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    app = create_app(
        settings,
        media_inspector=media,
        instagram_client=instagram,
        preflight=preflight,
        approvals_resolver=resolver,
    )
    client = TestClient(app)
    body = post_invoke(client, invoke_payload(remote, mode="dry_run")).json()

    assert body["status"] == "completed"
    assert body["data_sources"][0]["source"] == "ag_aud.aprobaciones"
    assert body["data_sources"][0]["ref"] == "APR-REMOTE-1"


def test_remote_approval_404_is_data_not_found(settings, media, instagram, preflight):
    remote = approval_payload(approval_id="APR-REMOTE-404")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "not found"})

    settings = settings.model_copy(
        update={
            "approval_verify_mode": "remote",
            "ag_aud_base_url": "https://aud.example.com",
        }
    )
    resolver = ApprovalResolver(
        settings, client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    app = create_app(
        settings,
        media_inspector=media,
        instagram_client=instagram,
        preflight=preflight,
        approvals_resolver=resolver,
    )
    client = TestClient(app)
    body = post_invoke(client, invoke_payload(remote, mode="dry_run")).json()

    assert body["status"] == "failed"
    assert body["error"]["code"] == "DATA_NOT_FOUND"


def test_execution_trace_allows_reconstruction(client, instagram, app):
    approval = register_approval(client, approval_payload())
    body = post_invoke(client, invoke_payload(approval, mode="real")).json()
    publication_id = body["output"]["publicacion"]["publication_id"]

    trace = client.get(
        f"/v1/executions/{approval['execution_id']}", headers={"X-Admin-Key": ADMIN_KEY}
    ).json()

    assert trace["execution_id"] == "EXE-001"
    assert len(trace["runs"]) == 1
    assert len(trace["publications"]) == 1
    assert trace["publications"][0]["publication_id"] == publication_id
    assert trace["publications"][0]["estado"] == "PUBLICADO"

    stages = {attempt["stage"] for attempt in trace["attempts"]}
    assert {
        "validate_contract",
        "validate_content",
        "validate_approval",
        "check_idempotency",
        "validate_media",
        "ai_preflight",
        "publish",
    }.issubset(stages)

    run = trace["runs"][0]
    assert run["status"] == "completed"
    assert approval["approval_id"] in run["request_json"]
    assert '"status":"completed"' in run["response_json"]
    assert run["duration_ms"] is not None


def test_secrets_are_not_persisted(client, app, instagram):
    app.state.settings.ig_access_token = "SUPER-SECRET-TOKEN"
    approval = register_approval(client, approval_payload())
    post_invoke(client, invoke_payload(approval, mode="dry_run"))

    trace = client.get(
        f"/v1/executions/{approval['execution_id']}", headers={"X-Admin-Key": ADMIN_KEY}
    ).text
    assert "SUPER-SECRET-TOKEN" not in trace


def test_publication_detail_and_filters(client):
    approval = register_approval(client, approval_payload())
    body = post_invoke(client, invoke_payload(approval, mode="real")).json()
    publication_id = body["output"]["publicacion"]["publication_id"]

    detail = client.get(
        f"/v1/publications/{publication_id}", headers={"X-Admin-Key": ADMIN_KEY}
    )
    assert detail.status_code == 200
    assert detail.json()["approval_id"] == approval["approval_id"]

    filtered = client.get(
        "/v1/publications",
        params={"business_profile_id": "BP-001", "estado": "PUBLICADO"},
        headers={"X-Admin-Key": ADMIN_KEY},
    ).json()
    assert len(filtered) == 1

    missing = client.get(
        "/v1/publications/PUB-NO-EXISTE", headers={"X-Admin-Key": ADMIN_KEY}
    )
    assert missing.status_code == 404


def test_database_blocks_second_active_publication(client, app):
    approval = register_approval(client, approval_payload())
    post_invoke(client, invoke_payload(approval, mode="real"))

    with get_conn(app.state.settings.database_path) as conn:
        previous = repository.find_published_by_approval(conn, approval["approval_id"])
        assert previous is not None
        with pytest.raises(sqlite3.IntegrityError):
            repository.create_publication(
                conn,
                publication_id="PUB-DUPLICADA-001",
                run_id=previous["run_id"],
                execution_id=previous["execution_id"],
                iteration=1,
                business_profile_id=previous["business_profile_id"],
                approval_id=previous["approval_id"],
                content_hash=previous["content_hash"],
                asset_url=previous["asset_url"],
                asset_sha256=previous["asset_sha256"],
                caption=previous["caption"],
                alt_text=previous["alt_text"],
                mode="real",
                created_at=now_iso(),
            )
