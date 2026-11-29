from __future__ import annotations

import hashlib
import hmac
import json
import unicodedata


def normalize_text(value: str | None) -> str:
    """Normaliza texto para que el hash sea reproducible entre agentes.

    Reglas (contrato AG-PUB v1.0):
      1. Unicode NFC.
      2. ``\\r\\n`` y ``\\r`` -> ``\\n``.
      3. Se eliminan espacios al final de cada línea.
      4. Se eliminan espacios al inicio/fin del texto completo.
    """
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()


def normalize_asset_sha256(value: str | None) -> str | None:
    if not value:
        return None
    digest = value.strip().lower()
    if digest.startswith("sha256:"):
        digest = digest[7:]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("asset_sha256 debe ser un SHA-256 hexadecimal de 64 caracteres")
    return digest


def canonical_payload(
    asset_url: str,
    caption: str,
    alt_text: str | None = None,
    asset_sha256: str | None = None,
) -> dict:
    payload = {
        "asset_url": (asset_url or "").strip(),
        "caption": normalize_text(caption),
        "alt_text": normalize_text(alt_text),
    }
    if asset_sha256:
        payload["asset_sha256"] = normalize_asset_sha256(asset_sha256)
    return payload


def canonical_json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compute_content_hash(
    asset_url: str,
    caption: str,
    alt_text: str | None = None,
    asset_sha256: str | None = None,
) -> str:
    """Hash canónico del contenido aprobado: ``sha256:<hex>``.

    Incluye URL del asset, caption normalizado, alt_text normalizado y, si se
    informa, el hash binario del asset. Es la base anti-tampering de AG-PUB.
    """
    payload = canonical_payload(asset_url, caption, alt_text, asset_sha256)
    digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def normalize_hash(value: str) -> str:
    digest = (value or "").strip().lower()
    if digest.startswith("sha256:"):
        digest = digest[7:]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("content_hash debe ser SHA-256 hexadecimal (con o sin prefijo sha256:)")
    return f"sha256:{digest}"


def hashes_match(left: str, right: str) -> bool:
    try:
        return hmac.compare_digest(normalize_hash(left), normalize_hash(right))
    except ValueError:
        return False
