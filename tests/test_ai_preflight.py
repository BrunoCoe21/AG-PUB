from __future__ import annotations

import json

import httpx

from ag_pub.ai_preflight import LlmPreflight
from ag_pub.config import Settings


def make_settings(**overrides) -> Settings:
    return Settings(
        _env_file=None,
        ai_preflight_enabled=True,
        ai_api_key="test-key",
        ai_base_url="https://llm.example.com/v1",
        ai_model="test-model",
        log_level="WARNING",
        **overrides,
    )


def test_llm_preflight_maps_issues_to_warnings():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "issues": [
                                        {
                                            "severity": "medium",
                                            "category": "ortografia",
                                            "message": "Revisar la tilde de 'liqudación'.",
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    preflight = LlmPreflight(
        make_settings(), client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    warnings = preflight.review("liqudación", "alt", None, None)
    assert len(warnings) == 1
    assert warnings[0]["code"] == "AI_PREFLIGHT_ISSUE"
    assert warnings[0]["severity"] == "medium"


def test_llm_preflight_failure_is_advisory():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "down"})

    preflight = LlmPreflight(
        make_settings(), client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    warnings = preflight.review("hola", None, None, None)
    assert len(warnings) == 1
    assert warnings[0]["code"] == "AI_PREFLIGHT_UNAVAILABLE"
    assert warnings[0]["severity"] == "info"


def test_llm_preflight_invalid_json_is_advisory():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "no es json"}}]}
        )

    preflight = LlmPreflight(
        make_settings(), client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    warnings = preflight.review("hola", None, None, None)
    assert warnings[0]["code"] == "AI_PREFLIGHT_UNAVAILABLE"
