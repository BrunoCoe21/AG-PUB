from __future__ import annotations

import secrets
from datetime import datetime, timezone


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    """ISO-8601 en UTC con milisegundos y sufijo Z (ordenable como texto)."""
    return now_utc().isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    """Parsea ISO-8601 aceptando ``Z`` y fechas sin zona (se asumen UTC)."""
    if not value or not isinstance(value, str):
        raise ValueError("fecha vacía o inválida")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def new_id(prefix: str) -> str:
    """Identificador legible y único: PREFIX-YYYYMMDDHHMMSS-XXXXXXXX."""
    stamp = now_utc().strftime("%Y%m%d%H%M%S")
    return f"{prefix}-{stamp}-{secrets.token_hex(4).upper()}"


def fingerprint(parts: dict) -> str:
    """Huella SHA-256 estable para claves de idempotencia."""
    import hashlib
    import json

    payload = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "IDK-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()
