from __future__ import annotations

import json
import sqlite3
from typing import Any

from .ids import new_id


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


def _row(row: Any) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _exec(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    if not isinstance(conn, sqlite3.Connection):
        sql = sql.replace("?", "%s")
    return conn.execute(sql, params)


# ---------------------------------------------------------------------------
# Traza de ejecuciones
# ---------------------------------------------------------------------------
def create_run(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    execution_id: str,
    iteration: int,
    step: int | None,
    business_profile_id: str | None,
    mode: str | None,
    request: dict[str, Any],
    received_at: str,
    idempotency_key: str | None = None,
) -> None:
    _exec(conn, 
        """
        INSERT INTO agent_runs (
            run_id, execution_id, iteration, step, business_profile_id, mode,
            idempotency_key, request_json, status, received_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'in_progress', ?)
        """,
        (
            run_id,
            execution_id,
            iteration,
            step,
            business_profile_id,
            mode,
            idempotency_key,
            _dumps(request),
            received_at,
        ),
    )


def finish_run(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    status: str,
    response: dict[str, Any],
    error_code: str | None,
    warnings: list[dict[str, Any]],
    duration_ms: int,
    finished_at: str,
) -> None:
    _exec(conn, 
        """
        UPDATE agent_runs
           SET status = ?, response_json = ?, error_code = ?, warnings_json = ?,
               finished_at = ?, duration_ms = ?
         WHERE run_id = ?
        """,
        (
            status,
            _dumps(response),
            error_code,
            _dumps(warnings),
            finished_at,
            duration_ms,
            run_id,
        ),
    )


def get_run(conn: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    return _row(_exec(conn, "SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone())


def set_run_idempotency(conn: sqlite3.Connection, run_id: str, key: str) -> None:
    _exec(conn, 
        "UPDATE agent_runs SET idempotency_key = ? WHERE run_id = ?",
        (key, run_id),
    )


# ---------------------------------------------------------------------------
# Aprobaciones
# ---------------------------------------------------------------------------
def get_approval(conn: sqlite3.Connection, approval_id: str) -> dict[str, Any] | None:
    return _row(
        _exec(conn, "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)).fetchone()
    )


def insert_approval(
    conn: sqlite3.Connection,
    *,
    approval: dict[str, Any],
    registered_at: str,
) -> dict[str, Any]:
    _exec(conn, 
        """
        INSERT INTO approvals (
            approval_id, execution_id, business_profile_id, verdict, score,
            content_hash, asset_url, caption, alt_text, asset_sha256,
            audit_agent_id, audit_agent_version, approved_at, expires_at,
            raw_json, registered_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            approval["approval_id"],
            approval["execution_id"],
            approval["business_profile_id"],
            approval["verdict"],
            approval.get("score"),
            approval["content_hash"],
            approval["asset_url"],
            approval["caption"],
            approval.get("alt_text"),
            approval.get("asset_sha256"),
            approval.get("audit_agent_id", "AG-AUD"),
            approval.get("audit_agent_version"),
            approval["approved_at"],
            approval.get("expires_at"),
            _dumps(approval),
            registered_at,
        ),
    )
    return get_approval(conn, approval["approval_id"])  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Publicaciones
# ---------------------------------------------------------------------------
def find_published_by_approval(
    conn: sqlite3.Connection, approval_id: str
) -> dict[str, Any] | None:
    return _row(
        _exec(conn, 
            "SELECT * FROM publications WHERE approval_id = ? AND estado = 'PUBLICADO' "
            "ORDER BY created_at DESC LIMIT 1",
            (approval_id,),
        ).fetchone()
    )


def find_publication_by_approval(
    conn: sqlite3.Connection, approval_id: str
) -> dict[str, Any] | None:
    """Última publicación de una aprobación, en cualquier estado."""
    return _row(
        _exec(conn, 
            "SELECT * FROM publications WHERE approval_id = ? ORDER BY created_at DESC LIMIT 1",
            (approval_id,),
        ).fetchone()
    )


def find_published_by_content(
    conn: sqlite3.Connection, business_profile_id: str, content_hash: str
) -> dict[str, Any] | None:
    return _row(
        _exec(conn, 
            "SELECT * FROM publications "
            "WHERE business_profile_id = ? AND content_hash = ? AND estado = 'PUBLICADO' "
            "ORDER BY created_at DESC LIMIT 1",
            (business_profile_id, content_hash),
        ).fetchone()
    )


def create_publication(
    conn: sqlite3.Connection,
    *,
    publication_id: str,
    run_id: str,
    execution_id: str,
    iteration: int,
    business_profile_id: str,
    approval_id: str,
    content_hash: str,
    asset_url: str,
    asset_sha256: str | None,
    caption: str,
    alt_text: str | None,
    mode: str,
    created_at: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    _exec(conn, 
        """
        INSERT INTO publications (
            publication_id, run_id, execution_id, iteration, business_profile_id,
            approval_id, content_hash, asset_url, asset_sha256, caption, alt_text,
            mode, estado, created_at, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'EN_PROCESO', ?, ?)
        """,
        (
            publication_id,
            run_id,
            execution_id,
            iteration,
            business_profile_id,
            approval_id,
            content_hash,
            asset_url,
            asset_sha256,
            caption,
            alt_text,
            mode,
            created_at,
            _dumps(metadata or {}),
        ),
    )


def update_publication_success(
    conn: sqlite3.Connection,
    *,
    publication_id: str,
    estado: str,
    instagram_container_id: str | None,
    instagram_media_id: str | None,
    permalink: str | None,
    ig_graph_version: str | None,
    published_at: str | None,
    duration_ms: int,
    metadata: dict[str, Any] | None = None,
) -> None:
    _exec(conn, 
        """
        UPDATE publications
           SET estado = ?, instagram_container_id = ?, instagram_media_id = ?,
               permalink = ?, ig_graph_version = ?, published_at = ?,
               duration_ms = ?, metadata_json = ?
         WHERE publication_id = ?
        """,
        (
            estado,
            instagram_container_id,
            instagram_media_id,
            permalink,
            ig_graph_version,
            published_at,
            duration_ms,
            _dumps(metadata or {}),
            publication_id,
        ),
    )


def update_publication_failure(
    conn: sqlite3.Connection,
    *,
    publication_id: str,
    error_code: str,
    error_message: str,
    duration_ms: int,
    metadata: dict[str, Any] | None = None,
) -> None:
    _exec(conn, 
        """
        UPDATE publications
           SET estado = 'FALLIDO', error_code = ?, error_message = ?,
               duration_ms = ?, metadata_json = ?
         WHERE publication_id = ?
        """,
        (error_code, error_message, duration_ms, _dumps(metadata or {}), publication_id),
    )


def update_publication_uncertain(
    conn: sqlite3.Connection,
    *,
    publication_id: str,
    error_code: str,
    error_message: str,
    duration_ms: int,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Marca una publicación cuyo resultado externo es incierto.

    Se mantiene en ``EN_PROCESO`` a propósito: un reintento automático debe
    bloquearse hasta que un humano verifique Instagram (evita duplicados).
    """
    _exec(conn, 
        """
        UPDATE publications
           SET estado = 'EN_PROCESO', error_code = ?, error_message = ?,
               duration_ms = ?, metadata_json = ?
         WHERE publication_id = ?
        """,
        (error_code, error_message, duration_ms, _dumps(metadata or {}), publication_id),
    )


def get_publication(conn: sqlite3.Connection, publication_id: str) -> dict[str, Any] | None:
    return _row(
        _exec(conn, 
            "SELECT * FROM v_publication_evidence WHERE publication_id = ?",
            (publication_id,),
        ).fetchone()
    )


def list_publications(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
    business_profile_id: str | None = None,
    estado: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if business_profile_id:
        clauses.append("business_profile_id = ?")
        params.append(business_profile_id)
    if estado:
        clauses.append("estado = ?")
        params.append(estado)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(limit, 200)))
    rows = _exec(conn, 
        f"SELECT * FROM v_publication_evidence {where} ORDER BY created_at DESC LIMIT ?",
        params,
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Intentos / etapas
# ---------------------------------------------------------------------------
def add_attempt(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    publication_id: str | None,
    execution_id: str,
    stage: str,
    status: str,
    started_at: str,
    finished_at: str,
    duration_ms: int,
    attempt_no: int = 1,
    http_status: int | None = None,
    ig_code: int | None = None,
    ig_subcode: int | None = None,
    ig_trace_id: str | None = None,
    message: str | None = None,
    detail: dict[str, Any] | None = None,
) -> str:
    attempt_id = new_id("ATT")
    _exec(conn, 
        """
        INSERT INTO publication_attempts (
            attempt_id, run_id, publication_id, execution_id, stage, attempt_no,
            status, http_status, ig_code, ig_subcode, ig_trace_id, message,
            detail_json, started_at, finished_at, duration_ms
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            attempt_id,
            run_id,
            publication_id,
            execution_id,
            stage,
            attempt_no,
            status,
            http_status,
            ig_code,
            ig_subcode,
            ig_trace_id,
            message,
            _dumps(detail or {}),
            started_at,
            finished_at,
            duration_ms,
        ),
    )
    return attempt_id


# ---------------------------------------------------------------------------
# Idempotencia
# ---------------------------------------------------------------------------
def get_idempotency(
    conn: sqlite3.Connection, key: str
) -> dict[str, Any] | None:
    return _row(
        _exec(conn, 
            "SELECT * FROM idempotency_keys WHERE idempotency_key = ?",
            (key,),
        ).fetchone()
    )


def save_idempotency(
    conn: sqlite3.Connection,
    *,
    key: str,
    run_id: str,
    publication_id: str | None,
    response: dict[str, Any],
    created_at: str,
    expires_at: str,
) -> None:
    _exec(
        conn,
        """
        INSERT INTO idempotency_keys (
            idempotency_key, run_id, publication_id, response_json,
            created_at, expires_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (idempotency_key) DO UPDATE SET
            run_id = EXCLUDED.run_id,
            publication_id = EXCLUDED.publication_id,
            response_json = EXCLUDED.response_json,
            created_at = EXCLUDED.created_at,
            expires_at = EXCLUDED.expires_at
        """,
        (key, run_id, publication_id, _dumps(response), created_at, expires_at),
    )


# ---------------------------------------------------------------------------
# Reconstrucción de una ejecución
# ---------------------------------------------------------------------------
def get_execution_trace(conn: sqlite3.Connection, execution_id: str) -> dict[str, Any]:
    runs = [
        dict(r)
        for r in _exec(conn, 
            "SELECT * FROM agent_runs WHERE execution_id = ? ORDER BY received_at",
            (execution_id,),
        ).fetchall()
    ]
    publications = [
        dict(r)
        for r in _exec(conn, 
            "SELECT * FROM publications WHERE execution_id = ? ORDER BY created_at",
            (execution_id,),
        ).fetchall()
    ]
    attempts = [
        dict(r)
        for r in _exec(conn, 
            "SELECT * FROM publication_attempts WHERE execution_id = ? ORDER BY started_at",
            (execution_id,),
        ).fetchall()
    ]
    return {
        "execution_id": execution_id,
        "runs": runs,
        "publications": publications,
        "attempts": attempts,
    }
