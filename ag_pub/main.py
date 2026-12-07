from __future__ import annotations

import hmac
import json
import logging
import sqlite3
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import __version__, repository
from .ai_preflight import build_preflight
from .approvals import ApprovalResolver
from .config import Settings, get_settings
from .db import get_conn, init_db
from .hashing import (
    canonical_payload,
    compute_content_hash,
    hashes_match,
    normalize_text,
)
from .ids import new_id, now_iso
from .instagram import create_instagram_client
from .media import HttpMediaInspector
from .models import ApprovalRecord, InvokeRequest
from .service import PublisherService

logger = logging.getLogger("ag_pub")


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
    )


class HashRequest(BaseModel):
    asset_url: str
    caption: str
    alt_text: str | None = None
    asset_sha256: str | None = None


def require_admin(request: Request) -> None:
    settings: Settings = request.app.state.settings
    if not settings.admin_api_key:
        raise HTTPException(
            status_code=503,
            detail="Endpoints administrativos deshabilitados: configure AG_PUB_ADMIN_API_KEY",
        )
    provided = request.headers.get("x-admin-key", "")
    if not hmac.compare_digest(provided, settings.admin_api_key):
        raise HTTPException(status_code=401, detail="X-Admin-Key inválida")


def create_app(
    settings: Settings | None = None,
    *,
    media_inspector=None,
    instagram_client=None,
    preflight=None,
    approvals_resolver=None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    init_db(settings.database_path, database_url=settings.database_url)

    media = media_inspector or HttpMediaInspector(settings)
    instagram = instagram_client or create_instagram_client(settings)
    approvals = approvals_resolver or ApprovalResolver(settings)
    ai = preflight if preflight is not None else build_preflight(settings)

    app = FastAPI(
        title="AG-PUB · Publicador Instagram",
        description=(
            "Agente especialista del sistema Retail Content Factory. "
            "Publica en Instagram únicamente contenido aprobado por AG-AUD, "
            "o lo simula en modo dry_run."
        ),
        version=__version__,
    )
    app.state.settings = settings
    app.state.media = media
    app.state.instagram = instagram
    app.state.approvals = approvals
    app.state.preflight = ai
    app.state.service = PublisherService(settings, media, instagram, approvals, ai)

    # ------------------------------------------------------------------
    # Contrato de interoperabilidad (rutas estándar + rutas Orquestador)
    # ------------------------------------------------------------------
    @app.get("/health", tags=["contrato"])
    @app.get("/webhook/ag-pub/health", tags=["contrato"])
    def health(request: Request):
        db_ok = True
        db_error = None
        try:
            with get_conn(settings.database_path, database_url=settings.database_url) as conn:
                conn.execute("SELECT 1").fetchone()
        except Exception as exc:  # pragma: no cover
            db_ok = False
            db_error = type(exc).__name__

        body: dict[str, Any] = {
            "status": "ok" if db_ok else "degraded",
            "agent_id": settings.agent_id,
            "agent_version": settings.agent_version,
            "contract_version": settings.contract_version,
            "supported_contract_versions": settings.supported_contract_version_list,
            "db": "ok" if db_ok else "error",
            "instagram_adapter": settings.instagram_adapter,
            "instagram_configured": (
                settings.instagram_configured or settings.instagram_adapter == "mock"
            ),
            "approval_verify_mode": settings.approval_verify_mode,
            "modes": ["real", "dry_run"],
            "timestamp": now_iso(),
        }
        if db_error:
            body["db_error"] = db_error
        return JSONResponse(status_code=200, content=body)

    @app.get("/metadata", tags=["contrato"])
    def metadata():
        return {
            "agent_id": settings.agent_id,
            "name": settings.agent_name,
            "version": settings.agent_version,
            "contract_version": settings.contract_version,
            "description": "Publica en Instagram contenido aprobado y devuelve evidencia verificable.",
            "endpoints": {
                "invoke": "POST /webhook/ag-pub/invoke",
                "health": "GET /webhook/ag-pub/health",
                "mock": "POST /webhook/ag-pub-mock/invoke",
            },
            "input_schema": "contracts/invoke_request.v1.schema.json",
            "output_schema": "contracts/invoke_response.v1.schema.json",
            "modes": ["real", "dry_run"],
            "approval_verification": settings.approval_verify_mode,
            "capabilities": [
                "validacion de aprobacion AG-AUD (approval_id + content_hash)",
                "validacion HTTPS/JPEG/dimensiones/peso del asset",
                "publicacion via Instagram Graph API",
                "modo dry_run sin efectos externos",
                "idempotencia y supresion de duplicados",
                "trazabilidad por ejecucion y etapa",
            ],
        }

    @app.post("/invoke", tags=["contrato"])
    @app.post("/webhook/ag-pub/invoke", tags=["contrato"])
    def invoke(req: InvokeRequest, request: Request):
        result = request.app.state.service.invoke(req)
        return JSONResponse(status_code=200, content=result)

    @app.post("/webhook/ag-pub-mock/invoke", tags=["contrato"])
    async def invoke_mock(request: Request):
        """Simulador sin efectos secundarios para pruebas del Orquestador."""
        started = now_iso()
        body: dict[str, Any] = {}
        try:
            raw = await request.body()
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    body = parsed
        except Exception:  # noqa: BLE001
            body = {}

        execution_id = str(body.get("execution_id") or "EXE-MOCK-0001")
        raw_input = body.get("input") if isinstance(body.get("input"), dict) else {}
        requested_modo = raw_input.get("modo") or raw_input.get("mode") or "dry_run"
        asset_url = raw_input.get("asset_url") or "https://example.com/mock_post.jpg"
        caption = raw_input.get("caption") or "Publicación de prueba mock."
        alt_text = raw_input.get("alt_text") or ""
        approval_id = raw_input.get("approval_id") or "APR-MOCK-0001"
        content_hash = raw_input.get("content_hash") or compute_content_hash(
            asset_url, normalize_text(caption), normalize_text(alt_text)
        )
        finished = now_iso()

        warnings = [
            {
                "code": "MOCK_ENDPOINT",
                "severity": "info",
                "message": "Respuesta generada por el endpoint mock de AG-PUB; no se llamó a Instagram.",
            }
        ]
        if requested_modo == "real":
            warnings.append(
                {
                    "code": "MOCK_FORCED_DRY_RUN",
                    "severity": "warning",
                    "message": "El mock no publica: aunque se solicitó modo=real, la respuesta es SIMULADO.",
                }
            )

        mock_response = {
            "contract_version": settings.contract_version,
            "execution_id": execution_id,
            "agent_id": settings.agent_id,
            "status": "completed",
            "output": {
                "publicacion": {
                    "publication_id": "PUB-MOCK-0001",
                    "estado": "SIMULADO",
                    "instagram_media_id": None,
                    "permalink": None,
                    "timestamp": finished,
                    "modo": "dry_run",
                    "approval_id": approval_id,
                    "content_hash": content_hash,
                    "asset_url": asset_url,
                    "simulado": True,
                    "duration_ms": 12,
                }
            },
            "data_sources": [
                {"source": "ag_pub.mock", "ref": approval_id},
            ],
            "warnings": warnings,
            "error": None,
            "started_at": started,
            "finished_at": finished,
            "meta": {
                "run_id": "RUN-MOCK-0001",
                "agent_version": settings.agent_version,
                "modo": "dry_run",
                "modo_solicitado": requested_modo,
                "mock": True,
                "duration_ms": 12,
            },
        }
        return JSONResponse(status_code=200, content=mock_response)

    # ------------------------------------------------------------------
    # Administración / evidencias
    # ------------------------------------------------------------------
    @app.post("/v1/approvals", tags=["admin"], dependencies=[Depends(require_admin)])
    def register_approval(payload: dict[str, Any]):
        try:
            record = ApprovalRecord.model_validate(payload)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Aprobación inválida: {exc}") from exc

        caption = normalize_text(record.caption)
        alt_text = normalize_text(record.alt_text)
        computed = compute_content_hash(
            record.asset_url.strip(), caption, alt_text, record.asset_sha256
        )
        if not hashes_match(computed, record.content_hash):
            raise HTTPException(
                status_code=422,
                detail={
                    "reason": "content_hash_mismatch",
                    "message": "El content_hash no corresponde al contenido declarado según el "
                    "algoritmo canónico de AG-PUB.",
                    "computed": computed,
                },
            )

        registered_at = now_iso()
        with get_conn(settings.database_path, database_url=settings.database_url) as conn:
            existing = repository.get_approval(conn, record.approval_id)
            if existing is not None:
                same = (
                    existing["content_hash"] == record.content_hash
                    and existing["execution_id"] == record.execution_id
                    and existing["verdict"] == record.verdict
                )
                if not same:
                    raise HTTPException(
                        status_code=409,
                        detail="approval_id ya existe con otro contenido/ejecución; "
                        "las aprobaciones son inmutables.",
                    )
                return {"created": False, "approval": existing}
            row = repository.insert_approval(
                conn, approval=record.model_dump(mode="json"), registered_at=registered_at
            )
            return {"created": True, "approval": row}

    @app.get(
        "/v1/approvals/{approval_id}", tags=["admin"], dependencies=[Depends(require_admin)]
    )
    def get_approval(approval_id: str):
        with get_conn(settings.database_path, database_url=settings.database_url) as conn:
            row = repository.get_approval(conn, approval_id)
        if row is None:
            raise HTTPException(status_code=404, detail="approval_id no encontrado")
        return row

    @app.get("/v1/publications", tags=["admin"], dependencies=[Depends(require_admin)])
    def list_publications(
        limit: int = Query(default=20, ge=1, le=200),
        business_profile_id: str | None = None,
        estado: str | None = None,
    ):
        with get_conn(settings.database_path, database_url=settings.database_url) as conn:
            return repository.list_publications(
                conn,
                limit=limit,
                business_profile_id=business_profile_id,
                estado=estado,
            )

    @app.get(
        "/v1/publications/{publication_id}",
        tags=["admin"],
        dependencies=[Depends(require_admin)],
    )
    def get_publication(publication_id: str):
        with get_conn(settings.database_path, database_url=settings.database_url) as conn:
            row = repository.get_publication(conn, publication_id)
        if row is None:
            raise HTTPException(status_code=404, detail="publication_id no encontrado")
        return row

    @app.get(
        "/v1/executions/{execution_id}", tags=["admin"], dependencies=[Depends(require_admin)]
    )
    def get_execution(execution_id: str):
        with get_conn(settings.database_path, database_url=settings.database_url) as conn:
            trace = repository.get_execution_trace(conn, execution_id)
        if not trace["runs"]:
            raise HTTPException(status_code=404, detail="execution_id sin registros")
        return trace

    @app.post("/v1/tools/content-hash", tags=["utilidades"])
    def content_hash(payload: HashRequest):
        canonical = canonical_payload(
            payload.asset_url, payload.caption, payload.alt_text, payload.asset_sha256
        )
        return {
            "algorithm": "sha256",
            "content_hash": compute_content_hash(
                payload.asset_url, payload.caption, payload.alt_text, payload.asset_sha256
            ),
            "canonical_payload": canonical,
            "normalization": {
                "unicode": "NFC",
                "line_endings": "CRLF/CR -> LF",
                "trailing_spaces": "eliminados por línea",
                "outer_whitespace": "eliminado",
                "json": "sort_keys=true, separators=(',', ':'), UTF-8",
            },
        }

    # ------------------------------------------------------------------
    # Manejo de errores (siempre HTTP 200 con sobre del contrato v1.0)
    # ------------------------------------------------------------------
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        body: dict[str, Any] = {}
        try:
            raw_bytes = await request.body()
            if raw_bytes:
                parsed = json.loads(raw_bytes)
                if isinstance(parsed, dict):
                    body = parsed
        except Exception:  # noqa: BLE001
            body = {}

        errors = exc.errors()
        missing_info: list[str] = []
        non_missing = False
        for error in errors:
            loc = [str(part) for part in error.get("loc", [])]
            if error.get("type") == "missing" and "input" in loc:
                index = loc.index("input")
                tail = ".".join(loc[index + 1 :])
                missing_info.append(f"input.{tail}" if tail else "input")
            else:
                non_missing = True

        status = "needs_info" if missing_info and not non_missing else "failed"
        if status == "needs_info":
            error_payload = None
        else:
            first = errors[0] if errors else {}
            loc_text = ".".join(str(part) for part in first.get("loc", []))
            message = f"Entrada inválida{f' en {loc_text}' if loc_text else ''}: {first.get('msg', 'error de validación')}"
            error_payload = {
                "code": "INVALID_INPUT",
                "message": message,
                "retryable": False,
                "details": {"reason": "request_schema"},
            }

        response = {
            "contract_version": settings.contract_version,
            "execution_id": str(body.get("execution_id") or "UNKNOWN"),
            "agent_id": settings.agent_id,
            "status": status,
            "output": {"missing_info": missing_info} if missing_info else {},
            "data_sources": [],
            "warnings": [],
            "error": error_payload,
            "started_at": now_iso(),
            "finished_at": now_iso(),
            "meta": {"run_id": None, "agent_version": settings.agent_version},
        }
        recorded_run_id = _record_rejected_request(settings, body, response, status)
        if recorded_run_id:
            response["meta"]["run_id"] = recorded_run_id
        return JSONResponse(status_code=200, content=response)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Error no controlado en la API")
        return JSONResponse(
            status_code=200,
            content={
                "contract_version": settings.contract_version,
                "execution_id": "UNKNOWN",
                "agent_id": settings.agent_id,
                "status": "failed",
                "output": {},
                "data_sources": [],
                "warnings": [],
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Error interno del agente publicador",
                    "retryable": True,
                },
                "started_at": now_iso(),
                "finished_at": now_iso(),
            },
        )

    return app


def _record_rejected_request(
    settings: Settings, body: dict[str, Any], response: dict[str, Any], status: str
) -> str | None:
    """Registra peticiones inválidas para que también queden en la traza."""
    try:
        run_id = new_id("RUN")
        received = now_iso()
        raw_input = body.get("input") if isinstance(body.get("input"), dict) else {}
        raw_mode = raw_input.get("modo") or raw_input.get("mode")
        mode = raw_mode if raw_mode in {"real", "dry_run"} else None
        iteration = body.get("iteration", 1)
        if not isinstance(iteration, int) or iteration < 1:
            iteration = 1
        with get_conn(settings.database_path, database_url=settings.database_url) as conn:
            repository.create_run(
                conn,
                run_id=run_id,
                execution_id=str(body.get("execution_id") or "UNKNOWN"),
                iteration=iteration,
                step=body.get("step") if isinstance(body.get("step"), int) else None,
                business_profile_id=body.get("business_profile_id"),
                mode=mode,
                request={"raw_body": body},
                received_at=received,
            )
            repository.finish_run(
                conn,
                run_id=run_id,
                status=status,
                response=response,
                error_code=(response.get("error") or {}).get("code"),
                warnings=[],
                duration_ms=0,
                finished_at=now_iso(),
            )
        response["meta"]["run_id"] = run_id
        return run_id
    except Exception:  # noqa: BLE001
        logger.exception("No se pudo registrar la solicitud rechazada")
        return None