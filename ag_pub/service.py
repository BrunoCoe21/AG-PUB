from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from datetime import timedelta
from typing import Any

from . import repository
from .approvals import ApprovalResolver
from .config import Settings
from .db import get_conn
from .hashing import (
    compute_content_hash,
    hashes_match,
    normalize_asset_sha256,
    normalize_hash,
    normalize_text,
)
from .ids import fingerprint, new_id, now_iso, parse_iso
from .instagram import InstagramClientError, InstagramPublisher
from .media import MediaInspector
from .models import AgentError, ApprovalRecord, InvokeRequest

logger = logging.getLogger("ag_pub.service")

EXECUTION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,63}$")
HASHTAG_RE = re.compile(r"(?<!\w)#\w+", re.UNICODE)


class PublisherService:
    """Caso de uso completo de AG-PUB.

    Orden de controles:
      contrato -> contenido -> aprobación -> idempotencia -> duplicados ->
      asset -> IA advisory -> publicación/simulación -> evidencia.
    """

    def __init__(
        self,
        settings: Settings,
        media: MediaInspector,
        instagram: InstagramPublisher,
        approvals: ApprovalResolver,
        preflight: Any,
    ) -> None:
        self.settings = settings
        self.media = media
        self.instagram = instagram
        self.approvals = approvals
        self.preflight = preflight

    # ------------------------------------------------------------------
    # Entrada pública
    # ------------------------------------------------------------------
    def invoke(self, req: InvokeRequest) -> dict[str, Any]:
        t0 = time.perf_counter()
        started_at = now_iso()

        try:
            with get_conn(self.settings.database_path, database_url=self.settings.database_url) as conn:
                return self._execute(conn, req, t0=t0, started_at=started_at)
        except AgentError as exc:
            # Fallo antes de poder abrir/usar la base de datos.
            logger.error("Fallo de dominio sin persistencia: %s", exc.message)
            return self._build_response(
                req=req,
                run_id=None,
                status=exc.status,
                output=self._error_output(exc),
                data_sources=[],
                warnings=[],
                error=exc.to_dict(),
                started_at=started_at,
                finished_at=now_iso(),
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error interno no controlado en AG-PUB")
            error = AgentError(
                "INTERNAL_ERROR",
                "Error interno del agente publicador",
                retryable=False,
                details={"reason": "unhandled_exception", "error": type(exc).__name__},
            )
            return self._build_response(
                req=req,
                run_id=None,
                status="failed",
                output={},
                data_sources=[],
                warnings=[],
                error=error.to_dict(),
                started_at=started_at,
                finished_at=now_iso(),
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

    # ------------------------------------------------------------------
    # Flujo principal
    # ------------------------------------------------------------------
    def _execute(self, conn, req: InvokeRequest, *, t0: float, started_at: str) -> dict[str, Any]:
        run_id = new_id("RUN")
        warnings: list[dict[str, Any]] = []
        data_sources: list[dict[str, Any]] = []
        approval: ApprovalRecord | None = None
        publication_id: str | None = None
        idempotency_key: str | None = None
        content_hash = ""
        caption = ""
        alt_text = ""
        asset_url = ""

        repository.create_run(
            conn,
            run_id=run_id,
            execution_id=req.execution_id,
            iteration=req.iteration,
            step=req.step,
            business_profile_id=req.business_profile_id,
            mode=req.input.modo,
            request=req.model_dump(mode="json"),
            received_at=started_at,
        )

        stage = "validate_contract"
        stage_started_at = now_iso()
        stage_t0 = time.perf_counter()

        try:
            # 1. Contrato -------------------------------------------------
            self._validate_contract(req)
            self._attempt_ok(conn, run_id, None, req, stage, stage_started_at, stage_t0)

            # 2. Contenido ------------------------------------------------
            stage, stage_started_at, stage_t0 = "validate_content", now_iso(), time.perf_counter()
            caption = normalize_text(req.input.caption)
            alt_text = normalize_text(req.input.alt_text)
            asset_url = (req.input.asset_url or "").strip()
            warnings.extend(self._validate_content(req, caption, alt_text, asset_url))
            content_hash = compute_content_hash(
                asset_url, caption, alt_text, req.input.asset_sha256
            )
            self._attempt_ok(
                conn, run_id, None, req, stage, stage_started_at, stage_t0,
                detail={"content_hash": content_hash},
            )

            # 3. Aprobación de AG-AUD -------------------------------------
            stage, stage_started_at, stage_t0 = "validate_approval", now_iso(), time.perf_counter()
            approval = self.approvals.resolve(conn, req.input.approval_id)
            if (
                self.settings.approval_verify_mode == "remote"
                and repository.get_approval(conn, approval.approval_id) is None
            ):
                # Cache local de la aprobación remota: deja evidencia y permite
                # la FK de publications sin acoplar la base de datos de AG-AUD.
                try:
                    repository.insert_approval(
                        conn,
                        approval=approval.model_dump(mode="json"),
                        registered_at=now_iso(),
                    )
                except Exception:  # noqa: BLE001 - una carrera no debe romper el flujo
                    logger.warning(
                        "No se pudo cachear localmente la aprobación remota %s",
                        approval.approval_id,
                    )
            approval_warnings, content_hash = self._validate_approval(
                approval, req, caption, alt_text, asset_url, content_hash
            )
            warnings.extend(approval_warnings)
            data_sources.append(
                {
                    "source": (
                        "ag_aud.aprobaciones"
                        if self.settings.approval_verify_mode == "remote"
                        else "ag_pub.aprobaciones"
                    ),
                    "ref": approval.approval_id,
                    "detail": {
                        "verdict": approval.verdict,
                        "score": approval.score,
                        "approved_at": approval.approved_at,
                        "expires_at": approval.expires_at,
                    },
                }
            )
            self._attempt_ok(
                conn, run_id, None, req, stage, stage_started_at, stage_t0,
                detail={"approval_id": approval.approval_id, "score": approval.score},
            )

            # 4. Idempotencia ---------------------------------------------
            stage, stage_started_at, stage_t0 = "check_idempotency", now_iso(), time.perf_counter()
            idempotency_key = self._idempotency_key(req, content_hash, asset_url)
            repository.set_run_idempotency(conn, run_id, idempotency_key)
            cached = repository.get_idempotency(conn, idempotency_key)
            if cached:
                warnings.append(
                    self._warning(
                        "IDEMPOTENT_REPLAY",
                        "Se devolvió la respuesta previamente registrada para esta misma invocación.",
                    )
                )
                response = json.loads(cached["response_json"])
                response["warnings"] = list(response.get("warnings") or []) + warnings
                response["started_at"] = started_at
                response["finished_at"] = now_iso()
                response["meta"] = {
                    **(response.get("meta") or {}),
                    "run_id": run_id,
                    "idempotent_replay": True,
                }
                self._attempt_ok(
                    conn, run_id, cached.get("publication_id"), req, "idempotency_hit",
                    stage_started_at, stage_t0,
                    detail={"idempotency_key": idempotency_key},
                )
                return self._finalize(
                    conn, run_id, req, response["status"], response["output"],
                    data_sources, warnings, None, started_at, t0,
                    idempotency_key=None, publication_id=cached.get("publication_id"),
                    prebuilt=response,
                )
            self._attempt_ok(
                conn, run_id, None, req, stage, stage_started_at, stage_t0,
                detail={"idempotency_key": idempotency_key},
            )

            # 5. Duplicados -----------------------------------------------
            stage, stage_started_at, stage_t0 = "check_duplicates", now_iso(), time.perf_counter()
            if req.input.modo == "real":
                previous = repository.find_publication_by_approval(conn, approval.approval_id)
                if previous is not None:
                    if previous["estado"] == "PUBLICADO":
                        warnings.append(
                            self._warning(
                                "DUPLICATE_APPROVAL_SUPPRESSED",
                                "Esa aprobación ya produjo una publicación real; no se publica de nuevo.",
                            )
                        )
                        return self._duplicate_response(
                            conn, run_id, req, previous, warnings, data_sources,
                            started_at, t0, idempotency_key, reason="approval",
                        )
                    if previous["estado"] == "EN_PROCESO":
                        raise AgentError(
                            "EXTERNAL_API_ERROR",
                            "Existe una publicación en proceso para esta aprobación. "
                            "No se reintenta automáticamente para evitar duplicados; requiere revisión manual.",
                            retryable=False,
                            details={
                                "reason": "publication_in_progress",
                                "publication_id": previous["publication_id"],
                                "manual_check_required": True,
                            },
                        )

                duplicate_content = repository.find_published_by_content(
                    conn, req.business_profile_id, content_hash
                )
                if (
                    duplicate_content is not None
                    and not req.input.allow_duplicate_content
                    and self.settings.duplicate_content_policy != "ignore"
                ):
                    if self.settings.duplicate_content_policy == "block":
                        warnings.append(
                            self._warning(
                                "DUPLICATE_CONTENT_SUPPRESSED",
                                "El mismo contenido ya fue publicado para este perfil y la política es 'block'.",
                            )
                        )
                        return self._duplicate_response(
                            conn, run_id, req, duplicate_content, warnings, data_sources,
                            started_at, t0, idempotency_key, reason="content",
                        )
                    warnings.append(
                        self._warning(
                            "DUPLICATE_CONTENT_DETECTED",
                            "El mismo contenido ya fue publicado antes para este perfil (política 'warn').",
                        )
                    )
            self._attempt_ok(conn, run_id, None, req, stage, stage_started_at, stage_t0)

            # 6. Asset ----------------------------------------------------
            stage, stage_started_at, stage_t0 = "validate_media", now_iso(), time.perf_counter()
            expected_asset_sha = req.input.asset_sha256 or approval.asset_sha256
            media_info = self.media.inspect(asset_url, expected_asset_sha)
            data_sources.append(
                {
                    "source": "asset_url",
                    "ref": asset_url,
                    "detail": media_info.to_dict(),
                }
            )
            self._attempt_ok(
                conn, run_id, None, req, stage, stage_started_at, stage_t0,
                detail={"width": media_info.width, "height": media_info.height,
                        "bytes": media_info.size_bytes, "sha256": media_info.sha256},
            )

            # 7. Registro de la publicación (EN_PROCESO antes de publicar) -
            stage, stage_started_at, stage_t0 = "create_publication", now_iso(), time.perf_counter()
            candidate_publication_id = new_id("PUB")
            try:
                repository.create_publication(
                    conn,
                    publication_id=candidate_publication_id,
                    run_id=run_id,
                    execution_id=req.execution_id,
                    iteration=req.iteration,
                    business_profile_id=req.business_profile_id,
                    approval_id=approval.approval_id,
                    content_hash=content_hash,
                    asset_url=asset_url,
                    asset_sha256=media_info.sha256,
                    caption=caption,
                    alt_text=alt_text or None,
                    mode=req.input.modo,
                    created_at=now_iso(),
                    metadata={"asset": media_info.to_dict()},
                )
            except Exception as exc:
                if not isinstance(exc, sqlite3.IntegrityError) and type(exc).__name__ not in {"UniqueViolation", "IntegrityError"}:
                    raise
                # Backstop de concurrencia: el índice único impide dos
                # publicaciones activas para la misma aprobación y modo.
                raise AgentError(
                    "EXTERNAL_API_ERROR",
                    "Ya existe una publicación activa para esta aprobación y modo. "
                    "No se publica de nuevo para evitar duplicados.",
                    retryable=False,
                    details={"reason": "publication_in_progress", "manual_check_required": True},
                ) from exc
            publication_id = candidate_publication_id

            # 8. Preflight con IA (opcional, advisory) --------------------
            stage, stage_started_at, stage_t0 = "ai_preflight", now_iso(), time.perf_counter()
            ai_warnings = self.preflight.review(
                caption,
                alt_text or None,
                req.input.brand_voice,
                req.input.forbidden_claims,
            )
            warnings.extend(ai_warnings)
            self._attempt_ok(
                conn, run_id, publication_id, req, stage, stage_started_at, stage_t0,
                detail={"warnings": len(ai_warnings)},
            )

            # 9. Publicar o simular ---------------------------------------
            stage = "publish" if req.input.modo == "real" else "simulate"
            stage_started_at, stage_t0 = now_iso(), time.perf_counter()
            result = None
            if req.input.modo == "real":
                try:
                    result = self.instagram.publish(asset_url, caption, alt_text or None)
                except InstagramClientError as exc:
                    raise AgentError(
                        "TIMEOUT" if "timeout" in str(exc.details.get("reason", "")) else "EXTERNAL_API_ERROR",
                        exc.message,
                        retryable=exc.retryable,
                        details={
                            "reason": exc.details.get("reason", "instagram_api_error"),
                            "stage": exc.stage,
                            **exc.details,
                            **({"ig_code": exc.ig_code} if exc.ig_code is not None else {}),
                            **({"ig_subcode": exc.ig_subcode} if exc.ig_subcode is not None else {}),
                            **({"http_status": exc.http_status} if exc.http_status is not None else {}),
                            **({"ig_trace_id": exc.trace_id} if exc.trace_id else {}),
                        },
                    ) from exc

            publish_ms = int((time.perf_counter() - stage_t0) * 1000)
            finished_at = now_iso()
            estado = "PUBLICADO" if result is not None else "SIMULADO"
            try:
                repository.update_publication_success(
                    conn,
                    publication_id=publication_id,
                    estado=estado,
                    instagram_container_id=result.container_id if result else None,
                    instagram_media_id=result.media_id if result else None,
                    permalink=result.permalink if result else None,
                    ig_graph_version=result.graph_version if result else None,
                    published_at=finished_at if result else None,
                    duration_ms=publish_ms,
                    metadata={
                        "asset": media_info.to_dict(),
                        "approval": {
                            "approval_id": approval.approval_id,
                            "score": approval.score,
                            "approved_at": approval.approved_at,
                            "expires_at": approval.expires_at,
                        },
                        "ai_preflight": ai_warnings,
                    },
                )
                self._attempt_ok(
                    conn, run_id, publication_id, req, stage, stage_started_at, stage_t0,
                    detail={
                        "estado": estado,
                        "media_id": result.media_id if result else None,
                        "container_id": result.container_id if result else None,
                    },
                )
            except Exception:  # noqa: BLE001
                # La publicación ya ocurrió: nunca se reporta fallo al
                # Orquestador por un problema de persistencia posterior.
                logger.exception("Fallo persistiendo la evidencia de la publicación %s", publication_id)
                warnings.append(
                    self._warning(
                        "PERSISTENCE_DEGRADED",
                        "La publicación se ejecutó, pero no se pudo guardar toda la evidencia. "
                        "Revisar el registro manualmente.",
                        severity="high",
                    )
                )
            data_sources.append({"source": "ag_pub.publicaciones", "ref": publication_id})

            output = {
                "publicacion": {
                    "publication_id": publication_id,
                    "estado": estado,
                    "instagram_media_id": result.media_id if result else None,
                    "permalink": result.permalink if result else None,
                    "timestamp": finished_at,
                    "modo": req.input.modo,
                    "approval_id": approval.approval_id,
                    "content_hash": content_hash,
                    "asset_url": asset_url,
                    "asset_sha256": media_info.sha256,
                    "media": {
                        "width": media_info.width,
                        "height": media_info.height,
                        "size_bytes": media_info.size_bytes,
                        "format": media_info.format,
                        "aspect_ratio": media_info.aspect_ratio,
                    },
                    "simulado": result is None,
                    "duration_ms": publish_ms,
                }
            }

            if result is None:
                warnings.append(
                    self._warning(
                        "DRY_RUN",
                        "Modo dry_run: todas las validaciones se ejecutaron, pero no se llamó a Instagram.",
                        severity="info",
                    )
                )
            elif not result.permalink:
                warnings.append(
                    self._warning(
                        "PERMALINK_UNAVAILABLE",
                        "La publicación se realizó, pero Instagram no devolvió el permalink. "
                        "El media_id sigue siendo evidencia válida.",
                    )
                )
            if not alt_text:
                warnings.append(
                    self._warning(
                        "ALT_TEXT_MISSING",
                        "La publicación se realizó sin texto alternativo (accesibilidad mejorable).",
                        severity="info",
                    )
                )

            return self._finalize(
                conn, run_id, req, "completed", output, data_sources, warnings,
                None, started_at, t0, idempotency_key=idempotency_key,
                publication_id=publication_id,
            )

        except AgentError as exc:
            finished_at = now_iso()
            duration_ms = int((time.perf_counter() - stage_t0) * 1000) if stage else 0
            if publication_id:
                try:
                    updater = (
                        repository.update_publication_uncertain
                        if exc.details.get("manual_check_required")
                        else repository.update_publication_failure
                    )
                    updater(
                        conn,
                        publication_id=publication_id,
                        error_code=exc.code,
                        error_message=exc.message,
                        duration_ms=int((time.perf_counter() - t0) * 1000),
                        metadata={"stage": stage, "details": exc.details},
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("No se pudo marcar la publicación como fallida")
            try:
                repository.add_attempt(
                    conn,
                    run_id=run_id,
                    publication_id=publication_id,
                    execution_id=req.execution_id,
                    stage=stage,
                    status="error",
                    started_at=stage_started_at,
                    finished_at=finished_at,
                    duration_ms=duration_ms,
                    message=exc.message,
                    detail={"code": exc.code, **exc.details},
                )
            except Exception:  # noqa: BLE001
                logger.exception("No se pudo registrar el intento fallido")

            return self._finalize(
                conn, run_id, req, exc.status, self._error_output(exc),
                data_sources, warnings, exc.to_dict(), started_at, t0,
                idempotency_key=None, publication_id=publication_id,
            )

        except Exception as exc:  # noqa: BLE001
            logger.exception("Error no controlado dentro del flujo de publicación")
            error = AgentError(
                "INTERNAL_ERROR",
                "Error interno del agente publicador",
                retryable=False,
                details={"reason": "unhandled_exception", "error": type(exc).__name__, "stage": stage},
            )
            if publication_id:
                try:
                    repository.update_publication_failure(
                        conn,
                        publication_id=publication_id,
                        error_code=error.code,
                        error_message=error.message,
                        duration_ms=int((time.perf_counter() - t0) * 1000),
                        metadata={"stage": stage},
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("No se pudo marcar la publicación como fallida")
            return self._finalize(
                conn, run_id, req, "failed", self._error_output(error),
                data_sources, warnings, error.to_dict(), started_at, t0,
                idempotency_key=None, publication_id=publication_id,
            )

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------
    def _validate_contract(self, req: InvokeRequest) -> None:
        if req.contract_version not in self.settings.supported_contract_version_list:
            raise AgentError(
                "INVALID_INPUT",
                f"contract_version '{req.contract_version}' no soportada por AG-PUB "
                f"(soportadas: {', '.join(self.settings.supported_contract_version_list)})",
                details={"reason": "unsupported_contract_version"},
            )
        if req.agent_id != self.settings.agent_id:
            raise AgentError(
                "INVALID_INPUT",
                f"agent_id debe ser {self.settings.agent_id}",
                details={"reason": "wrong_agent_id", "agent_id": req.agent_id},
            )
        if not EXECUTION_ID_RE.match(req.execution_id or ""):
            raise AgentError(
                "INVALID_INPUT",
                "execution_id tiene un formato inválido",
                details={"reason": "invalid_execution_id"},
            )
        if not (req.business_profile_id or "").strip():
            raise AgentError(
                "INVALID_INPUT",
                "business_profile_id es obligatorio",
                details={"reason": "missing_business_profile_id"},
            )
        if req.iteration < 1:
            raise AgentError(
                "INVALID_INPUT",
                "iteration debe ser >= 1",
                details={"reason": "invalid_iteration"},
            )

    def _validate_content(
        self, req: InvokeRequest, caption: str, alt_text: str, asset_url: str
    ) -> list[dict[str, Any]]:
        warnings: list[dict[str, Any]] = []

        if not asset_url:
            raise AgentError(
                "INVALID_INPUT",
                "asset_url es obligatorio",
                details={"reason": "missing_asset_url"},
            )
        if not caption:
            raise AgentError(
                "INVALID_INPUT",
                "caption es obligatorio y no puede estar vacío",
                details={"reason": "missing_caption"},
            )
        if "\x00" in caption or "\x00" in alt_text:
            raise AgentError(
                "INVALID_INPUT",
                "El contenido contiene caracteres nulos no permitidos",
                details={"reason": "nul_character"},
            )
        try:
            normalize_hash(req.input.content_hash)
        except ValueError as exc:
            raise AgentError(
                "INVALID_INPUT",
                "content_hash tiene un formato inválido",
                details={"reason": "invalid_content_hash"},
            ) from exc

        if len(caption) > self.settings.max_caption_chars:
            raise AgentError(
                "INVALID_INPUT",
                f"caption excede {self.settings.max_caption_chars} caracteres "
                f"({len(caption)} recibidos)",
                details={
                    "reason": "caption_too_long",
                    "length": len(caption),
                    "max": self.settings.max_caption_chars,
                },
            )
        if len(alt_text) > self.settings.max_alt_text_chars:
            raise AgentError(
                "INVALID_INPUT",
                f"alt_text excede {self.settings.max_alt_text_chars} caracteres "
                f"({len(alt_text)} recibidos)",
                details={
                    "reason": "alt_text_too_long",
                    "length": len(alt_text),
                    "max": self.settings.max_alt_text_chars,
                },
            )

        hashtags = req.input.hashtags or []
        if len(hashtags) > self.settings.max_hashtags:
            raise AgentError(
                "INVALID_INPUT",
                f"Se recibieron {len(hashtags)} hashtags; Instagram permite máximo "
                f"{self.settings.max_hashtags}",
                details={"reason": "too_many_hashtags"},
            )
        for tag in hashtags:
            if not isinstance(tag, str) or not tag.startswith("#") or " " in tag:
                raise AgentError(
                    "INVALID_INPUT",
                    f"Hashtag inválido: {tag!r}",
                    details={"reason": "invalid_hashtag", "hashtag": str(tag)[:80]},
                )
        explicit_missing = [tag for tag in hashtags if tag not in caption]
        if explicit_missing:
            warnings.append(
                self._warning(
                    "HASHTAGS_NOT_IN_CAPTION",
                    "Algunos hashtags declarados no aparecen en el caption; Instagram publica "
                    "el caption tal como se recibe.",
                    details={"hashtags": explicit_missing[:10]},
                )
            )

        total_hashtags = len(HASHTAG_RE.findall(caption))
        if total_hashtags > self.settings.max_hashtags:
            raise AgentError(
                "INVALID_INPUT",
                f"El caption contiene {total_hashtags} hashtags; el máximo es "
                f"{self.settings.max_hashtags}",
                details={"reason": "too_many_hashtags", "count": total_hashtags},
            )
        return warnings

    def _validate_approval(
        self,
        approval: ApprovalRecord,
        req: InvokeRequest,
        caption: str,
        alt_text: str,
        asset_url: str,
        content_hash: str,
    ) -> tuple[list[dict[str, Any]], str]:
        warnings: list[dict[str, Any]] = []

        if approval.verdict != "APROBADO":
            raise AgentError(
                "INVALID_INPUT",
                "AG-PUB no publica contenido con veredicto distinto de APROBADO",
                details={"reason": "approval_not_approved", "verdict": approval.verdict},
            )
        if approval.execution_id != req.execution_id:
            raise AgentError(
                "INVALID_INPUT",
                "La aprobación pertenece a otra ejecución",
                details={
                    "reason": "approval_execution_mismatch",
                    "approval_execution_id": approval.execution_id,
                    "execution_id": req.execution_id,
                },
            )
        if approval.business_profile_id != req.business_profile_id:
            raise AgentError(
                "INVALID_INPUT",
                "La aprobación pertenece a otro Perfil de Negocio",
                details={
                    "reason": "approval_profile_mismatch",
                    "approval_business_profile_id": approval.business_profile_id,
                },
            )

        if not hashes_match(approval.content_hash, req.input.content_hash):
            raise AgentError(
                "INVALID_INPUT",
                "El content_hash recibido no coincide con el aprobado por AG-AUD",
                details={"reason": "content_hash_mismatch", "stage": "approval_vs_input"},
            )

        effective_hash = content_hash
        if not hashes_match(approval.content_hash, effective_hash):
            # El hash aprobado puede incluir asset_sha256 aunque el Orquestador no
            # lo reenvíe (es opcional en el input). Se reconstruye con el valor
            # aprobado y, si coincide, se usa ese hash como vínculo efectivo.
            if approval.asset_sha256 and not req.input.asset_sha256:
                try:
                    with_asset = compute_content_hash(
                        asset_url, caption, alt_text, approval.asset_sha256
                    )
                except ValueError:
                    with_asset = ""
                if with_asset and hashes_match(approval.content_hash, with_asset):
                    effective_hash = with_asset
        if not hashes_match(approval.content_hash, effective_hash):
            raise AgentError(
                "INVALID_INPUT",
                "El contenido recibido no coincide con el contenido aprobado (hash recalculado)",
                details={
                    "reason": "content_hash_mismatch",
                    "stage": "approval_vs_computed",
                    "expected": approval.content_hash,
                    "computed": effective_hash,
                },
            )

        approved_caption = normalize_text(approval.caption)
        approved_alt = normalize_text(approval.alt_text)
        if approved_caption != caption or approved_alt != alt_text:
            raise AgentError(
                "INVALID_INPUT",
                "El caption o alt_text difieren de la versión aprobada por AG-AUD",
                details={"reason": "approved_content_changed"},
            )
        if (approval.asset_url or "").strip() != asset_url:
            raise AgentError(
                "INVALID_INPUT",
                "asset_url difiere del aprobado por AG-AUD",
                details={"reason": "approved_asset_url_changed"},
            )

        if approval.asset_sha256 and req.input.asset_sha256:
            try:
                approved_sha = normalize_asset_sha256(approval.asset_sha256)
                received_sha = normalize_asset_sha256(req.input.asset_sha256)
            except ValueError as exc:
                raise AgentError(
                    "INVALID_INPUT",
                    "asset_sha256 tiene un formato inválido",
                    details={"reason": "asset_sha256_invalid"},
                ) from exc
            if approved_sha != received_sha:
                raise AgentError(
                    "INVALID_INPUT",
                    "asset_sha256 difiere del aprobado por AG-AUD",
                    details={"reason": "asset_sha256_mismatch"},
                )

        try:
            approved_at = parse_iso(approval.approved_at)
        except ValueError as exc:
            raise AgentError(
                "INVALID_INPUT",
                "approved_at de la aprobación no es una fecha ISO-8601 válida",
                details={"reason": "invalid_approval_date", "approved_at": approval.approved_at},
            ) from exc
        now = parse_iso(now_iso())
        if approved_at > now + timedelta(seconds=self.settings.clock_skew_seconds):
            raise AgentError(
                "INVALID_INPUT",
                "La aprobación tiene una fecha futura (posible error de reloj o manipulación)",
                details={"reason": "approval_from_future", "approved_at": approval.approved_at},
            )

        if approval.expires_at:
            try:
                expires_at = parse_iso(approval.expires_at)
            except ValueError as exc:
                raise AgentError(
                    "INVALID_INPUT",
                    "expires_at de la aprobación no es una fecha ISO-8601 válida",
                    details={"reason": "invalid_approval_date", "expires_at": approval.expires_at},
                ) from exc
        else:
            expires_at = approved_at + timedelta(hours=self.settings.approval_ttl_hours)
        if now > expires_at:
            raise AgentError(
                "INVALID_INPUT",
                "La aprobación está vencida; se requiere una nueva auditoría",
                details={
                    "reason": "approval_expired",
                    "approved_at": approval.approved_at,
                    "expires_at": expires_at.isoformat(),
                },
            )
        if expires_at - now <= timedelta(hours=2):
            warnings.append(
                self._warning(
                    "APPROVAL_EXPIRING_SOON",
                    f"La aprobación vence en menos de 2 horas ({expires_at.isoformat()}).",
                )
            )
        if approval.score is not None and approval.score < 80:
            warnings.append(
                self._warning(
                    "APPROVAL_LOW_SCORE",
                    f"AG-AUD aprobó con score {approval.score}/100; revisar si es aceptable para marca.",
                    severity="info",
                )
            )
        return warnings, effective_hash

    # ------------------------------------------------------------------
    # Duplicados / idempotencia
    # ------------------------------------------------------------------
    def _idempotency_key(self, req: InvokeRequest, content_hash: str, asset_url: str) -> str:
        payload = {
            "agent_id": self.settings.agent_id,
            "execution_id": req.execution_id,
            "iteration": req.iteration,
            "approval_id": req.input.approval_id,
            "content_hash": content_hash,
            "modo": req.input.modo,
            "asset_url": asset_url,
        }
        if req.input.idempotency_key:
            # La clave del cliente manda: un reintento con la misma clave debe
            # devolver la misma respuesta, aunque el cuerpo se reenvíe distinto.
            return fingerprint(
                {"agent_id": self.settings.agent_id, "client_idempotency_key": req.input.idempotency_key}
            )
        return fingerprint(payload)

    def _duplicate_response(
        self,
        conn,
        run_id: str,
        req: InvokeRequest,
        previous: dict[str, Any],
        warnings: list[dict[str, Any]],
        data_sources: list[dict[str, Any]],
        started_at: str,
        t0: float,
        idempotency_key: str,
        *,
        reason: str,
    ) -> dict[str, Any]:
        data_sources.append(
            {"source": "ag_pub.publicaciones", "ref": previous["publication_id"]}
        )
        output = {
            "publicacion": {
                "publication_id": previous["publication_id"],
                "estado": "SUPRIMIDO_DUPLICADO",
                "instagram_media_id": previous.get("instagram_media_id"),
                "permalink": previous.get("permalink"),
                "timestamp": previous.get("published_at"),
                "modo": req.input.modo,
                "approval_id": previous.get("approval_id"),
                "content_hash": previous.get("content_hash"),
                "duplicate_of": previous["publication_id"],
                "duplicate_reason": reason,
                "simulado": False,
            }
        }
        self._attempt_ok(
            conn, run_id, previous["publication_id"], req, "duplicate_suppressed",
            now_iso(), time.perf_counter(),
            detail={"reason": reason, "existing_publication_id": previous["publication_id"]},
        )
        return self._finalize(
            conn, run_id, req, "completed", output, data_sources, warnings, None,
            started_at, t0, idempotency_key=idempotency_key,
            publication_id=previous["publication_id"],
        )

    # ------------------------------------------------------------------
    # Salida / persistencia
    # ------------------------------------------------------------------
    def _finalize(
        self,
        conn,
        run_id: str,
        req: InvokeRequest,
        status: str,
        output: dict[str, Any],
        data_sources: list[dict[str, Any]],
        warnings: list[dict[str, Any]],
        error: dict[str, Any] | None,
        started_at: str,
        t0: float,
        *,
        idempotency_key: str | None,
        publication_id: str | None,
        prebuilt: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        finished_at = now_iso()
        duration_ms = int((time.perf_counter() - t0) * 1000)

        response = prebuilt or self._build_response(
            req=req,
            run_id=run_id,
            status=status,
            output=output,
            data_sources=data_sources,
            warnings=warnings,
            error=error,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
        )

        try:
            repository.finish_run(
                conn,
                run_id=run_id,
                status=status,
                response=response,
                error_code=(error or {}).get("code"),
                warnings=warnings,
                duration_ms=duration_ms,
                finished_at=finished_at,
            )
        except Exception:  # noqa: BLE001
            logger.exception("No se pudo cerrar la traza de la ejecución %s", run_id)
            response.setdefault("warnings", []).append(
                self._warning(
                    "TRACE_WRITE_FAILED",
                    "La publicación se completó pero falló el registro de la traza.",
                    severity="high",
                )
            )

        if status == "completed" and idempotency_key:
            try:
                expires = parse_iso(finished_at) + timedelta(
                    hours=self.settings.idempotency_ttl_hours
                )
                repository.save_idempotency(
                    conn,
                    key=idempotency_key,
                    run_id=run_id,
                    publication_id=publication_id,
                    response=response,
                    created_at=finished_at,
                    expires_at=expires.isoformat(),
                )
            except Exception:  # noqa: BLE001
                logger.exception("No se pudo guardar la clave de idempotencia")

        return response

    def _build_response(
        self,
        *,
        req: InvokeRequest,
        run_id: str | None,
        status: str,
        output: dict[str, Any],
        data_sources: list[dict[str, Any]],
        warnings: list[dict[str, Any]],
        error: dict[str, Any] | None,
        started_at: str,
        finished_at: str,
        duration_ms: int,
    ) -> dict[str, Any]:
        return {
            "contract_version": self.settings.contract_version,
            "execution_id": req.execution_id,
            "agent_id": self.settings.agent_id,
            "status": status,
            "output": output,
            "data_sources": data_sources,
            "warnings": warnings,
            "error": error,
            "started_at": started_at,
            "finished_at": finished_at,
            "meta": {
                "run_id": run_id,
                "agent_version": self.settings.agent_version,
                "modo": req.input.modo,
                "duration_ms": duration_ms,
            },
        }

    @staticmethod
    def _error_output(exc: AgentError) -> dict[str, Any]:
        output: dict[str, Any] = {}
        if exc.missing_info:
            output["missing_info"] = exc.missing_info
        return output

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    @staticmethod
    def _warning(
        code: str,
        message: str,
        *,
        severity: str = "warning",
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": code, "severity": severity, "message": message}
        if details:
            payload["details"] = details
        return payload

    def _attempt_ok(
        self,
        conn,
        run_id: str,
        publication_id: str | None,
        req: InvokeRequest,
        stage: str,
        started_at: str,
        t0: float,
        detail: dict[str, Any] | None = None,
    ) -> None:
        try:
            repository.add_attempt(
                conn,
                run_id=run_id,
                publication_id=publication_id,
                execution_id=req.execution_id,
                stage=stage,
                status="ok",
                started_at=started_at,
                finished_at=now_iso(),
                duration_ms=int((time.perf_counter() - t0) * 1000),
                detail=detail,
            )
        except Exception:  # noqa: BLE001
            logger.exception("No se pudo registrar el intento %s", stage)
