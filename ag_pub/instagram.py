from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from .config import Settings


@dataclass
class InstagramPublishResult:
    container_id: str
    media_id: str
    permalink: str | None
    graph_version: str


class InstagramClientError(Exception):
    """Error normalizado de la API de Instagram (sin exponer el token)."""

    def __init__(
        self,
        message: str,
        *,
        ig_code: int | None = None,
        ig_subcode: int | None = None,
        http_status: int | None = None,
        retryable: bool = False,
        stage: str = "",
        trace_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.ig_code = ig_code
        self.ig_subcode = ig_subcode
        self.http_status = http_status
        self.retryable = retryable
        self.stage = stage
        self.trace_id = trace_id
        self.details = details or {}


class InstagramPublisher(Protocol):
    def publish(self, image_url: str, caption: str, alt_text: str | None) -> InstagramPublishResult: ...


# Códigos de rate limit documentados por Meta.
RATE_LIMIT_CODES = {4, 17, 32, 613, 80004}
# Códigos de token inválido / vencido / permisos.
TOKEN_ERROR_CODES = {190}
# Errores de descarga de la imagen por parte de Meta.
MEDIA_FETCH_CODES = {9004}


class GraphInstagramClient:
    """Cliente de Instagram Graph API (flujo imagen: contenedor -> publicar)."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client or httpx.Client(timeout=settings.http_timeout_seconds)

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------
    def publish(self, image_url: str, caption: str, alt_text: str | None) -> InstagramPublishResult:
        if not self.settings.instagram_configured:
            raise InstagramClientError(
                "Instagram no está configurado (faltan AG_PUB_IG_USER_ID / AG_PUB_IG_ACCESS_TOKEN)",
                retryable=False,
                stage="config",
                details={"reason": "instagram_not_configured"},
            )

        container_id = self._create_container(image_url, caption, alt_text)
        self._wait_container(container_id)
        media_id = self._publish_container(container_id)
        permalink: str | None = None
        try:
            permalink = self._get_permalink(media_id)
        except InstagramClientError:
            # La publicación ya ocurrió: no se falla por no poder leer el permalink.
            permalink = None

        return InstagramPublishResult(
            container_id=container_id,
            media_id=media_id,
            permalink=permalink,
            graph_version=self.settings.ig_graph_version,
        )

    # ------------------------------------------------------------------
    def _create_container(self, image_url: str, caption: str, alt_text: str | None) -> str:
        data: dict[str, Any] = {"image_url": image_url, "caption": caption}
        if alt_text:
            data["alt_text"] = alt_text
        payload = self._request(
            "POST",
            f"{self.settings.ig_user_id}/media",
            data=data,
            stage="create_container",
        )
        container_id = payload.get("id")
        if not container_id:
            raise InstagramClientError(
                "Instagram no devolvió el id del contenedor",
                retryable=True,
                stage="create_container",
                details={"reason": "missing_container_id"},
            )
        return str(container_id)

    def _wait_container(self, container_id: str) -> None:
        deadline = time.monotonic() + self.settings.ig_publish_timeout_seconds
        last_status = "IN_PROGRESS"
        while time.monotonic() < deadline:
            payload = self._request(
                "GET",
                container_id,
                params={"fields": "status_code,status"},
                stage="await_container",
            )
            last_status = payload.get("status_code", "IN_PROGRESS")
            if last_status == "FINISHED":
                return
            if last_status in {"ERROR", "EXPIRED"}:
                raise InstagramClientError(
                    f"El contenedor de Instagram terminó en estado {last_status}",
                    retryable=last_status == "EXPIRED",
                    stage="await_container",
                    details={"reason": "container_failed", "status": last_status, "container_id": container_id},
                )
            time.sleep(self.settings.ig_poll_interval_seconds)

        raise InstagramClientError(
            "Timeout esperando que Instagram procese la imagen",
            retryable=True,
            stage="await_container",
            details={"reason": "container_timeout", "last_status": last_status, "container_id": container_id},
        )

    def _publish_container(self, container_id: str) -> str:
        payload = self._request(
            "POST",
            f"{self.settings.ig_user_id}/media_publish",
            data={"creation_id": container_id},
            stage="publish",
            # Un timeout de media_publish NO es reintentable automáticamente:
            # la publicación pudo haberse creado igualmente.
            timeout_retryable=False,
            timeout_details={"manual_check_required": True},
        )
        media_id = payload.get("id")
        if not media_id:
            raise InstagramClientError(
                "Instagram no devolvió el media_id de la publicación",
                retryable=False,
                stage="publish",
                details={"reason": "missing_media_id", "manual_check_required": True},
            )
        return str(media_id)

    def _get_permalink(self, media_id: str) -> str | None:
        payload = self._request(
            "GET",
            media_id,
            params={"fields": "permalink"},
            stage="fetch_permalink",
        )
        return payload.get("permalink")

    # ------------------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        *,
        data: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        stage: str,
        timeout_retryable: bool = True,
        timeout_details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.settings.ig_base_url.rstrip('/')}/{self.settings.ig_graph_version}/{path}"
        payload_data = dict(data or {})
        payload_params = dict(params or {})
        if method.upper() == "GET":
            payload_params["access_token"] = self.settings.ig_access_token
        else:
            payload_data["access_token"] = self.settings.ig_access_token

        try:
            response = self._client.request(
                method,
                url,
                data=payload_data,
                params=payload_params,
            )
        except httpx.TimeoutException as exc:
            raise InstagramClientError(
                "Timeout llamando a Instagram Graph API",
                retryable=timeout_retryable,
                stage=stage,
                details={"reason": "instagram_timeout", **(timeout_details or {})},
            ) from exc
        except httpx.RequestError as exc:
            raise InstagramClientError(
                "No se pudo conectar con Instagram Graph API",
                retryable=True,
                stage=stage,
                details={"reason": "instagram_unreachable", "error": type(exc).__name__},
            ) from exc

        try:
            body = response.json()
        except ValueError:
            if response.status_code >= 400:
                raise InstagramClientError(
                    f"Instagram respondió HTTP {response.status_code} con un cuerpo no JSON",
                    http_status=response.status_code,
                    retryable=response.status_code >= 500,
                    stage=stage,
                )
            raise InstagramClientError(
                "Instagram devolvió una respuesta no JSON",
                http_status=response.status_code,
                retryable=True,
                stage=stage,
            )

        if response.status_code >= 400 or isinstance(body, dict) and body.get("error"):
            raise self._build_error(body, response.status_code, stage)

        if not isinstance(body, dict):
            raise InstagramClientError(
                "Formato de respuesta inesperado de Instagram",
                http_status=response.status_code,
                retryable=True,
                stage=stage,
            )
        return body

    @staticmethod
    def _build_error(body: dict[str, Any], http_status: int, stage: str) -> InstagramClientError:
        error = body.get("error", {}) if isinstance(body, dict) else {}
        ig_code = error.get("code")
        try:
            ig_code_int = int(ig_code) if ig_code is not None else None
        except (TypeError, ValueError):
            ig_code_int = None
        subcode = error.get("error_subcode")
        try:
            subcode_int = int(subcode) if subcode is not None else None
        except (TypeError, ValueError):
            subcode_int = None

        raw_message = str(error.get("message") or "Error desconocido de Instagram")
        user_message = error.get("error_user_msg")
        message = str(user_message or raw_message)
        trace_id = error.get("fbtrace_id")

        retryable = bool(error.get("is_transient")) or ig_code_int in RATE_LIMIT_CODES
        if ig_code_int in TOKEN_ERROR_CODES:
            retryable = False
            message = (
                "Token de Instagram inválido, vencido o sin permisos. "
                "Renovar AG_PUB_IG_ACCESS_TOKEN y reiniciar el agente. "
                f"Detalle: {raw_message}"
            )
        elif ig_code_int in RATE_LIMIT_CODES:
            message = (
                "Instagram limitó la frecuencia de publicaciones. "
                f"Reintentar más tarde. Detalle: {raw_message}"
            )
        elif ig_code_int in MEDIA_FETCH_CODES or (
            ig_code_int == 100 and "url" in raw_message.lower()
        ):
            retryable = True
            message = (
                "Instagram no pudo descargar la imagen desde asset_url. "
                f"Verificar que sea HTTPS pública y JPEG. Detalle: {raw_message}"
            )

        return InstagramClientError(
            message,
            ig_code=ig_code_int,
            ig_subcode=subcode_int,
            http_status=http_status,
            retryable=retryable,
            stage=stage,
            trace_id=str(trace_id) if trace_id else None,
            details={
                "reason": "instagram_api_error",
                "ig_type": error.get("type"),
                "ig_message": raw_message,
            },
        )


class MockInstagramClient:
    """Cliente simulado para pruebas y demostraciones sin credenciales.

    No sustituye al modo ``dry_run``: ``dry_run`` valida todo sin llamar a
    Instagram; este mock se usa solo en la suite de pruebas con modo ``real``.
    """

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_with: InstagramClientError | None = None

    def publish(self, image_url: str, caption: str, alt_text: str | None) -> InstagramPublishResult:
        self.calls.append(
            {"image_url": image_url, "caption": caption, "alt_text": alt_text}
        )
        if self.fail_with is not None:
            raise self.fail_with
        digest = hashlib.sha256(f"{image_url}|{caption}|{alt_text}".encode("utf-8")).hexdigest()[:12]
        return InstagramPublishResult(
            container_id=f"MOCK_CONTAINER_{digest}",
            media_id=f"MOCK_MEDIA_{digest}",
            permalink=f"https://www.instagram.com/p/MOCK{digest}/",
            graph_version="mock",
        )


def create_instagram_client(settings: Settings) -> InstagramPublisher:
    if settings.instagram_adapter == "mock":
        return MockInstagramClient()
    return GraphInstagramClient(settings)
