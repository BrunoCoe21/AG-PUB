"""Envía una solicitud de ejemplo a un AG-PUB en ejecución.

Uso:
    python scripts/demo_invoke.py --mode dry_run
    python scripts/demo_invoke.py --mode real --url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ag_pub import repository  # noqa: E402
from ag_pub.config import get_settings  # noqa: E402
from ag_pub.db import get_conn  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

APPROVAL_ID = "APR-DEMO-001"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--modo", "--mode", dest="mode", choices=["real", "dry_run"], default="dry_run")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--approval-id", default=APPROVAL_ID)
    parser.add_argument("--idempotency-key", default=None)
    args = parser.parse_args()

    settings = get_settings()
    with get_conn(settings.database_path) as conn:
        approval = repository.get_approval(conn, args.approval_id)
    if approval is None:
        raise SystemExit(
            f"No existe {args.approval_id}. Ejecute primero: python scripts/seed_demo.py"
        )

    payload = {
        "contract_version": "1.0",
        "execution_id": approval["execution_id"],
        "step": 7,
        "iteration": 1,
        "agent_id": "AG-PUB",
        "business_profile_id": approval["business_profile_id"],
        "user_request": "Quiero una publicación para la liquidación de ropa deportiva.",
        "input": {
            "asset_url": approval["asset_url"],
            "caption": approval["caption"],
            "alt_text": approval["alt_text"],
            "approval_id": approval["approval_id"],
            "content_hash": approval["content_hash"],
            "modo": args.mode,
            "hashtags": ["#RetailVenture", "#Deporte", "#Liquidacion"],
            **({"idempotency_key": args.idempotency_key} if args.idempotency_key else {}),
        },
        "sent_at": "2026-01-15T14:32:10-04:00",
    }

    response = httpx.post(f"{args.url.rstrip('/')}/webhook/ag-pub/invoke", json=payload, timeout=120)
    print(f"HTTP {response.status_code}")
    print(json.dumps(response.json(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
