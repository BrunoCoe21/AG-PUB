from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# Códigos de error del contrato v1.0 (más INTERNAL_ERROR, extensión documentada
# por AG-PUB para fallas de persistencia no atribuibles a otro agente).
ERROR_CODES = {
    "TIMEOUT",
    "INVALID_INPUT",
    "DATA_NOT_FOUND",
    "LLM_ERROR",
    "EXTERNAL_API_ERROR",
    "INTERNAL_ERROR",
}


class AgentError(Exception):
    """Error de dominio que se traduce al bloque ``error`` del contrato."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
        status: Literal["failed", "needs_info"] = "failed",
        missing_fields: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code if code in ERROR_CODES else "INTERNAL_ERROR"
        self.message = message
        self.retryable = retryable
        self.details = details or {}
        self.status = status
        self.missing_fields = missing_fields or []

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
        }
        if self.details:
            payload["details"] = self.details
        return payload


class PublishInput(BaseModel):
    """Entrada específica de AG-PUB (ver ficha / contrato)."""

    model_config = ConfigDict(extra="allow")

    asset_url: str
    caption: str
    approval_id: str
    content_hash: str
    mode: Literal["real", "dry_run"]

    # Opcionales
    alt_text: str | None = None
    asset_sha256: str | None = None
    hashtags: list[str] | None = None
    brand_voice: str | dict[str, Any] | None = None
    forbidden_claims: list[str] | None = None
    idempotency_key: str | None = None
    allow_duplicate_content: bool = False


class InvokeRequest(BaseModel):
    """Sobre estándar del contrato de interoperabilidad v1.0."""

    model_config = ConfigDict(extra="allow")

    contract_version: str
    execution_id: str
    agent_id: str
    business_profile_id: str
    input: PublishInput

    step: int | None = None
    iteration: int = Field(default=1, ge=1)
    user_request: str | None = None
    sent_at: str | None = None


class ApprovalRecord(BaseModel):
    """Aprobación emitida por AG-AUD (registro local o remoto)."""

    model_config = ConfigDict(extra="allow")

    approval_id: str
    execution_id: str
    business_profile_id: str
    verdict: Literal["APROBADO", "RECHAZADO"]
    content_hash: str
    asset_url: str
    caption: str
    alt_text: str | None = None
    asset_sha256: str | None = None
    approved_at: str
    expires_at: str | None = None
    score: int | None = None
    audit_agent_id: str = "AG-AUD"
    audit_agent_version: str | None = None
