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
