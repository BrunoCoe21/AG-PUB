from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from .config import Settings
from .models import AgentError


def validate_asset_url(url: str, settings: Settings) -> None:
    """Valida esquema, puerto y destino de la URL del asset.

    Evita SSRF: rechaza hosts privados, loopback, link-local o reservados.
    Instagram descarga la imagen desde sus propios servidores, pero AG-PUB
    también la descarga para validarla; nunca debe poder apuntar a la red local.
    """
    parsed = urlparse((url or "").strip())
    if not parsed.scheme or not parsed.hostname:
        raise AgentError(
            "INVALID_INPUT",
            "asset_url debe ser una URL absoluta",
            details={"reason": "asset_url_invalid"},
        )

    allowed_schemes = {"https"}
    if settings.allow_http_assets:
        allowed_schemes.add("http")
    if parsed.scheme.lower() not in allowed_schemes:
        raise AgentError(
            "INVALID_INPUT",
            "asset_url debe usar HTTPS (Instagram exige una URL pública HTTPS)",
            details={"reason": "asset_url_scheme", "scheme": parsed.scheme},
        )

    if parsed.username or parsed.password:
        raise AgentError(
            "INVALID_INPUT",
            "asset_url no puede incluir credenciales",
            details={"reason": "asset_url_credentials"},
        )

    default_port = 443 if parsed.scheme.lower() == "https" else 80
    try:
        port = parsed.port or default_port
    except ValueError as exc:
        raise AgentError(
            "INVALID_INPUT", "asset_url tiene un puerto inválido", details={"reason": "asset_url_port"}
        ) from exc
    if port != default_port:
        raise AgentError(
            "INVALID_INPUT",
            f"asset_url debe usar el puerto estándar ({default_port})",
            details={"reason": "asset_url_port", "port": port},
        )

    if settings.allow_private_asset_hosts:
        return

    try:
        infos = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise AgentError(
            "EXTERNAL_API_ERROR",
            "No se pudo resolver el host de asset_url",
            retryable=True,
            details={"reason": "asset_dns_error", "host": parsed.hostname},
        ) from exc

    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if not ip.is_global:
            raise AgentError(
                "INVALID_INPUT",
                "asset_url apunta a una red privada o reservada (bloqueado por seguridad)",
                details={"reason": "asset_url_private_host", "host": parsed.hostname},
            )
