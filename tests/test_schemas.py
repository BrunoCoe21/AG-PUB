from __future__ import annotations

import json
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parent.parent


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate(instance_name: str, schema_name: str) -> None:
    instance = load(ROOT / "examples" / instance_name)
    schema = load(ROOT / "contracts" / schema_name)
    jsonschema.validate(instance=instance, schema=schema)


def test_request_example_matches_contract_schema():
    validate("request_dry_run.json", "invoke_request.v1.schema.json")


def test_response_example_matches_contract_schema():
    validate("response_completed.json", "invoke_response.v1.schema.json")


def test_approval_example_matches_approval_schema():
    validate("approval_register.json", "approval.v1.schema.json")


def test_request_schema_accepts_mode_alias():
    instance = load(ROOT / "examples" / "request_dry_run.json")
    instance["input"]["mode"] = instance["input"].pop("modo")
    schema = load(ROOT / "contracts" / "invoke_request.v1.schema.json")
    jsonschema.validate(instance=instance, schema=schema)


def test_response_schema_accepts_missing_info():
    instance = load(ROOT / "examples" / "response_completed.json")
    instance["status"] = "needs_info"
    instance["output"] = {"missing_info": ["input.modo"]}
    instance["error"] = None
    schema = load(ROOT / "contracts" / "invoke_response.v1.schema.json")
    jsonschema.validate(instance=instance, schema=schema)
