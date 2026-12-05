from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

VET_TZ = timezone(timedelta(hours=-4))


def now_vet() -> datetime:
    return datetime.now(VET_TZ)


def now_iso() -> str:
    """ISO-8601 en zona -04:00 (Venezuela) con milisegundos."""
    return now_vet().isoformat(timespec="milliseconds")


def parse_iso(value: str) -> datetime:
    """Parsea ISO-8601 aceptando ``Z`` y offsets explícitos, normalizado a -04:00."""
    if not value or not isinstance(value, str):
        raise ValueError("fecha vacía o inválida")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=VET_TZ)
    return parsed.astimezone(VET_TZ)


def new_id(prefix: str) -> str:
    """Identificador legible y único: PREFIX-YYYYMMDDHHMMSS-XXXXXXXX."""
    stamp = now_vet().strftime("%Y%m%d%H%M%S")
    return f"{prefix}-{stamp}-{secrets.token_hex(4).upper()}"


def fingerprint(parts: dict) -> str:
    """Huella SHA-256 estable para claves de idempotencia."""
    payload = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "IDK-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()