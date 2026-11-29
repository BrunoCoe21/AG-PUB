from __future__ import annotations

import sqlite3
from urllib.parse import quote

import httpx

from . import repository
from .config import Settings
from .models import AgentError, ApprovalRecord


class ApprovalResolver:
    """Obtiene y valida la aprobación emitida por AG-AUD.

    Modos:
      * ``local``: AG-PUB mantiene un registro de aprobaciones que el
        Orquestador (o AG-AUD) publica en ``POST /v1/approvals``.
      * ``remote``: AG-PUB consulta ``GET {AG_AUD_BASE_URL}/approvals/{id}``.

    Cualquier fallo al verificar la aprobación impide publicar.
    """

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client or httpx.Client(
            timeout=settings.approval_http_timeout_seconds
        )

    def close(self) -> None:
        self._client.close()

    def resolve(self, conn: sqlite3.Connection, approval_id: str) -> ApprovalRecord:
        if self.settings.approval_verify_mode == "remote":
            return self._resolve_remote(approval_id)

        row = repository.get_approval(conn, approval_id)
        if row is None:
            raise AgentError(
                "DATA_NOT_FOUND",
                "No existe una aprobación registrada para approval_id. "
                "AG-PUB no publica sin evidencia de AG-AUD.",
                details={
                    "reason": "approval_not_found",
                    "approval_id": approval_id,
                    "verify_mode": "local",
                },
            )
        return self._to_record(row)

    # ------------------------------------------------------------------
    def _resolve_remote(self, approval_id: str) -> ApprovalRecord:
        if not self.settings.ag_aud_base_url:
            raise AgentError(
                "INVALID_INPUT",
                "AG_PUB_APPROVAL_VERIFY_MODE=remote requiere AG_PUB_AG_AUD_BASE_URL",
                details={"reason": "approval_remote_not_configured"},
            )

        url = f"{self.settings.ag_aud_base_url.rstrip('/')}/approvals/{quote(approval_id, safe='')}"
        try:
            response = self._client.get(url)
        except httpx.TimeoutException as exc:
            raise AgentError(
                "TIMEOUT",
                "Timeout consultando la aprobación en AG-AUD",
                retryable=True,
                details={"reason": "approval_remote_timeout", "approval_id": approval_id},
            ) from exc
        except httpx.RequestError as exc:
            raise AgentError(
                "EXTERNAL_API_ERROR",
                "No se pudo consultar la aprobación en AG-AUD",
                retryable=True,
                details={"reason": "approval_remote_unreachable", "approval_id": approval_id},
            ) from exc

        if response.status_code == 404:
            raise AgentError(
                "DATA_NOT_FOUND",
                "AG-AUD no reconoce el approval_id recibido",
                details={"reason": "approval_not_found", "approval_id": approval_id},
            )
        if response.status_code >= 400:
            raise AgentError(
                "EXTERNAL_API_ERROR",
                f"AG-AUD respondió HTTP {response.status_code} al verificar la aprobación",
                retryable=response.status_code >= 500,
                details={
                    "reason": "approval_remote_error",
                    "approval_id": approval_id,
                    "http_status": response.status_code,
                },
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise AgentError(
                "EXTERNAL_API_ERROR",
                "AG-AUD devolvió una aprobación que no es JSON",
                details={"reason": "approval_remote_invalid_json"},
            ) from exc

        return self._to_record(body)

    @staticmethod
    def _to_record(data: dict) -> ApprovalRecord:
        try:
            return ApprovalRecord.model_validate(data)
        except Exception as exc:  # pydantic.ValidationError
            raise AgentError(
                "EXTERNAL_API_ERROR",
                "La aprobación recibida no cumple el esquema acordado",
                details={"reason": "approval_invalid_schema"},
            ) from exc
