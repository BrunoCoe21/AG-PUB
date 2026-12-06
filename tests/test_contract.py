from __future__ import annotations

from datetime import timedelta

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
from ag_pub.hashing import compute_content_hash
from ag_pub.ids import now_iso, parse_iso


def test_health_ok(client):
    response = client.get("/webhook/ag-pub/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["agent_id"] == "AG-PUB"
    assert body["contract_version"] == "1.0"
    assert body["db"] == "ok"
    assert "dry_run" in body["modes"]
    assert body["timestamp"].endswith("-04:00")


def test_health_alias_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_metadata(client):
    response = client.get("/metadata")
    assert response.status_code == 200
    body = response.json()
    assert body["agent_id"] == "AG-PUB"
    assert body["endpoints"]["invoke"] == "POST /webhook/ag-pub/invoke"
    assert body["endpoints"]["health"] == "GET /webhook/ag-pub/health"
    assert body["endpoints"]["mock"] == "POST /webhook/ag-pub-mock/invoke"


def test_admin_endpoints_require_key(client):
    assert client.post("/v1/approvals", json={}).status_code == 401
    assert client.get("/v1/publications").status_code == 401
    response = client.get("/v1/publications", headers={"X-Admin-Key": "incorrecta"})
    assert response.status_code == 401


def test_content_hash_tool_matches_canonical_function(client):
    response = client.post(
        "/v1/tools/content-hash",
        json={"asset_url": ASSET_URL, "caption": CAPTION, "alt_text": ALT_TEXT},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["content_hash"] == compute_content_hash(ASSET_URL, CAPTION, ALT_TEXT)
    assert body["canonical_payload"]["caption"] == CAPTION


def test_missing_caption_returns_needs_info(client):
    approval = register_approval(client, approval_payload())
    payload = invoke_payload(approval)
    del payload["input"]["caption"]
    response = post_invoke(client, payload)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "needs_info"
    assert body["error"] is None
    assert "input.caption" in body["output"]["missing_info"]
    assert body["meta"]["run_id"] is not None


def test_missing_asset_url_returns_needs_info(client):
    approval = register_approval(client, approval_payload())
    payload = invoke_payload(approval)
    del payload["input"]["asset_url"]
    body = post_invoke(client, payload).json()
    assert body["status"] == "needs_info"
    assert "input.asset_url" in body["output"]["missing_info"]


def test_missing_entire_input_returns_needs_info(client):
    payload = {
        "contract_version": "1.0",
        "execution_id": "EXE-001",
        "agent_id": "AG-PUB",
        "business_profile_id": "BP-001",
    }
    body = post_invoke(client, payload).json()
    assert body["status"] == "needs_info"
    assert body["output"]["missing_info"] == ["input"]


def test_missing_modo_returns_needs_info(client):
    approval = register_approval(client, approval_payload())
    payload = invoke_payload(approval)
    del payload["input"]["modo"]
    body = post_invoke(client, payload).json()
    assert body["status"] == "needs_info"
    assert body["output"]["missing_info"] == ["input.modo"]


def test_mode_alias_is_accepted_for_backward_compatibility(client):
    approval = register_approval(client, approval_payload())
    payload = invoke_payload(approval, mode="dry_run")
    payload["input"]["mode"] = payload["input"].pop("modo")
    body = post_invoke(client, payload).json()
    assert body["status"] == "completed"
    assert body["output"]["publicacion"]["estado"] == "SIMULADO"


def test_timestamps_use_venezuela_offset(client):
    approval = register_approval(client, approval_payload())
    body = post_invoke(client, invoke_payload(approval, mode="dry_run")).json()
    assert body["started_at"].endswith("-04:00")
    assert body["finished_at"].endswith("-04:00")
    assert body["output"]["publicacion"]["timestamp"].endswith("-04:00")


def test_mock_endpoint_is_honest_about_simulation(client):
    payload = invoke_payload(approval_payload(), mode="real")
    response = client.post("/webhook/ag-pub-mock/invoke", json=payload)
    assert response.status_code == 200
    body = response.json()
    publication = body["output"]["publicacion"]
    assert body["status"] == "completed"
    assert publication["estado"] == "SIMULADO"
    assert publication["simulado"] is True
    assert publication["instagram_media_id"] is None
    assert publication["permalink"] is None
    assert publication["modo"] == "dry_run"
    assert body["meta"]["mock"] is True
    assert body["meta"]["modo_solicitado"] == "real"
    assert any(w["code"] == "MOCK_FORCED_DRY_RUN" for w in body["warnings"])


def test_legacy_invoke_alias_still_works(client):
    approval = register_approval(client, approval_payload())
    response = client.post("/invoke", json=invoke_payload(approval, mode="dry_run"))
    assert response.status_code == 200
    assert response.json()["status"] == "completed"


def test_invalid_mode_is_rejected(client):
    approval = register_approval(client, approval_payload())
    payload = invoke_payload(approval)
    payload["input"]["modo"] = "publish"
    body = post_invoke(client, payload).json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "INVALID_INPUT"


def test_unsupported_contract_version(client):
    approval = register_approval(client, approval_payload())
    payload = invoke_payload(approval)
    payload["contract_version"] = "9.9"
    body = post_invoke(client, payload).json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "INVALID_INPUT"
    assert body["error"]["details"]["reason"] == "unsupported_contract_version"


def test_wrong_agent_id(client):
    approval = register_approval(client, approval_payload())
    payload = invoke_payload(approval)
    payload["agent_id"] = "AG-COP"
    body = post_invoke(client, payload).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "wrong_agent_id"


def test_unknown_approval_fails_data_not_found(client):
    approval = approval_payload(approval_id="APR-NO-EXISTE")
    body = post_invoke(client, invoke_payload(approval)).json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "DATA_NOT_FOUND"
    assert body["error"]["retryable"] is False


def test_rejected_approval_cannot_publish(client, instagram):
    approval = register_approval(client, approval_payload(verdict="RECHAZADO"))
    body = post_invoke(client, invoke_payload(approval, mode="real")).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "approval_not_approved"
    assert instagram.calls == []


def test_expired_approval_cannot_publish(client, instagram):
    now = parse_iso(now_iso())
    approval = register_approval(
        client,
        approval_payload(
            approved_at=(now - timedelta(hours=48)).isoformat(),
            expires_at=(now - timedelta(hours=1)).isoformat(),
        ),
    )
    body = post_invoke(client, invoke_payload(approval, mode="real")).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "approval_expired"
    assert instagram.calls == []


def test_invalid_approval_date_is_rejected(client, instagram):
    approval = register_approval(
        client, approval_payload(approved_at="no-es-una-fecha")
    )
    body = post_invoke(client, invoke_payload(approval, mode="real")).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "invalid_approval_date"
    assert instagram.calls == []


def test_content_hash_mismatch(client, instagram):
    approval = register_approval(client, approval_payload())
    payload = invoke_payload(approval, content_hash="sha256:" + "0" * 64)
    body = post_invoke(client, payload).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "content_hash_mismatch"
    assert instagram.calls == []


def test_invalid_content_hash_format(client):
    approval = register_approval(client, approval_payload())
    body = post_invoke(client, invoke_payload(approval, content_hash="no-es-hash")).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "invalid_content_hash"


def test_approval_for_other_execution_rejected(client):
    approval = register_approval(client, approval_payload(execution_id="EXE-A"))
    payload = invoke_payload(approval)
    payload["execution_id"] = "EXE-B"
    body = post_invoke(client, payload).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "approval_execution_mismatch"


def test_approval_for_other_profile_rejected(client):
    approval = register_approval(client, approval_payload(business_profile_id="BP-001"))
    payload = invoke_payload(approval)
    payload["business_profile_id"] = "BP-999"
    body = post_invoke(client, payload).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "approval_profile_mismatch"


def test_caption_too_long(client):
    long_caption = "a" * 2201
    approval = register_approval(client, approval_payload(caption=long_caption, alt_text=None))
    body = post_invoke(client, invoke_payload(approval)).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "caption_too_long"


def test_alt_text_too_long(client):
    long_alt = "a" * 1001
    approval = register_approval(client, approval_payload(alt_text=long_alt))
    body = post_invoke(client, invoke_payload(approval)).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "alt_text_too_long"


def test_too_many_hashtags_in_caption(client):
    caption = " ".join(f"#tag{i}" for i in range(31))
    approval = register_approval(client, approval_payload(caption=caption, alt_text=None))
    body = post_invoke(client, invoke_payload(approval, hashtags=[])).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "too_many_hashtags"


def test_empty_caption_after_normalization(client):
    approval = register_approval(client, approval_payload(caption="   \n  ", alt_text=None))
    body = post_invoke(client, invoke_payload(approval)).json()
    assert body["status"] == "failed"
    assert body["error"]["details"]["reason"] == "missing_caption"


def test_register_approval_rejects_forged_hash(client):
    approval = approval_payload()
    approval["content_hash"] = "sha256:" + "0" * 64
    response = client.post(
        "/v1/approvals", json=approval, headers={"X-Admin-Key": ADMIN_KEY}
    )
    assert response.status_code == 422
    assert response.json()["detail"]["reason"] == "content_hash_mismatch"


def test_approval_is_immutable(client):
    approval = register_approval(client, approval_payload())
    changed = approval_payload(caption="Otro contenido distinto")
    response = client.post(
        "/v1/approvals",
        json={**changed, "approval_id": approval["approval_id"]},
        headers={"X-Admin-Key": ADMIN_KEY},
    )
    assert response.status_code == 409
