-- ============================================================================
-- AG-PUB · Publicador Instagram
-- Esquema de persistencia (SQLite; compatible con PostgreSQL con cambios
-- menores de tipos). Ejecutado por la aplicación al iniciar.
--
-- Principios:
--   1. Toda invocación deja una fila en agent_runs (traza propia).
--   2. Toda aprobación usada queda registrada y es inmutable.
--   3. Toda publicación (real o simulada) queda registrada con evidencia.
--   4. Cada llamada externa (validación, contenedor, publish) deja un intento.
-- ============================================================================

PRAGMA foreign_keys = ON;

-- ----------------------------------------------------------------------------
-- 1. Ejecuciones del agente (registro propio / traza)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_runs (
    run_id               TEXT PRIMARY KEY,
    execution_id         TEXT NOT NULL,
    iteration            INTEGER NOT NULL DEFAULT 1,
    step                 INTEGER,
    business_profile_id  TEXT,
    mode                 TEXT CHECK (mode IN ('real', 'dry_run')),
    idempotency_key      TEXT,
    request_json         TEXT NOT NULL,
    response_json        TEXT,
    status               TEXT NOT NULL
                           CHECK (status IN ('in_progress', 'completed', 'needs_info', 'rejected', 'failed')),
    error_code           TEXT,
    warnings_json        TEXT,
    received_at          TEXT NOT NULL,
    finished_at          TEXT,
    duration_ms          INTEGER
);

CREATE INDEX IF NOT EXISTS idx_runs_execution
    ON agent_runs (execution_id, received_at);
CREATE INDEX IF NOT EXISTS idx_runs_status
    ON agent_runs (status, received_at);
CREATE INDEX IF NOT EXISTS idx_runs_idempotency
    ON agent_runs (idempotency_key);

-- ----------------------------------------------------------------------------
-- 2. Registro de aprobaciones (AG-AUD)
--    AG-PUB no publica nada sin una aprobación vigente y con hash coincidente.
--    Las aprobaciones son inmutables: si cambia el contenido, cambia el hash
--    y debe existir una nueva aprobación.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS approvals (
    approval_id           TEXT PRIMARY KEY,
    execution_id          TEXT NOT NULL,
    business_profile_id   TEXT NOT NULL,
    verdict               TEXT NOT NULL CHECK (verdict IN ('APROBADO', 'RECHAZADO')),
    score                 INTEGER CHECK (score BETWEEN 0 AND 100),
    content_hash          TEXT NOT NULL,
    asset_url             TEXT NOT NULL,
    caption               TEXT NOT NULL,
    alt_text              TEXT,
    asset_sha256          TEXT,
    audit_agent_id        TEXT NOT NULL DEFAULT 'AG-AUD',
    audit_agent_version   TEXT,
    approved_at           TEXT NOT NULL,
    expires_at            TEXT,
    raw_json              TEXT,
    registered_at         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_approvals_execution
    ON approvals (execution_id);
CREATE INDEX IF NOT EXISTS idx_approvals_hash
    ON approvals (content_hash);
CREATE INDEX IF NOT EXISTS idx_approvals_verdict
    ON approvals (verdict, approved_at);

-- ----------------------------------------------------------------------------
-- 3. Publicaciones (una fila por intento de publicación/simulación)
--    El índice único parcial garantiza que una misma aprobación no produzca
--    dos publicaciones reales (idempotencia a nivel de evidencia).
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS publications (
    publication_id          TEXT PRIMARY KEY,
    run_id                  TEXT NOT NULL REFERENCES agent_runs (run_id),
    execution_id            TEXT NOT NULL,
    iteration               INTEGER NOT NULL DEFAULT 1,
    business_profile_id     TEXT NOT NULL,
    approval_id             TEXT NOT NULL REFERENCES approvals (approval_id),
    content_hash            TEXT NOT NULL,
    asset_url               TEXT NOT NULL,
    asset_sha256            TEXT,
    caption                 TEXT NOT NULL,
    alt_text                TEXT,
    mode                    TEXT NOT NULL CHECK (mode IN ('real', 'dry_run')),
    estado                  TEXT NOT NULL
                              CHECK (estado IN ('EN_PROCESO', 'PUBLICADO', 'SIMULADO',
                                                'SUPRIMIDO_DUPLICADO', 'FALLIDO')),
    instagram_container_id  TEXT,
    instagram_media_id      TEXT,
    permalink               TEXT,
    ig_graph_version        TEXT,
    published_at            TEXT,
    created_at              TEXT NOT NULL,
    duration_ms             INTEGER,
    error_code              TEXT,
    error_message           TEXT,
    metadata_json           TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_pub_active_approval_mode
    ON publications (approval_id, mode)
    WHERE estado IN ('EN_PROCESO', 'PUBLICADO');

CREATE INDEX IF NOT EXISTS idx_pub_execution
    ON publications (execution_id, created_at);
CREATE INDEX IF NOT EXISTS idx_pub_content
    ON publications (business_profile_id, content_hash, estado);
CREATE INDEX IF NOT EXISTS idx_pub_estado
    ON publications (estado, created_at);

-- ----------------------------------------------------------------------------
-- 4. Intentos por etapa (trazabilidad técnica de cada llamada)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS publication_attempts (
    attempt_id      TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES agent_runs (run_id),
    publication_id  TEXT REFERENCES publications (publication_id),
    execution_id    TEXT NOT NULL,
    stage           TEXT NOT NULL,
    attempt_no      INTEGER NOT NULL DEFAULT 1,
    status          TEXT NOT NULL CHECK (status IN ('ok', 'error', 'skipped')),
    http_status     INTEGER,
    ig_code         INTEGER,
    ig_subcode      INTEGER,
    ig_trace_id     TEXT,
    message         TEXT,
    detail_json     TEXT,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    duration_ms     INTEGER
);

CREATE INDEX IF NOT EXISTS idx_attempts_run
    ON publication_attempts (run_id, started_at);
CREATE INDEX IF NOT EXISTS idx_attempts_stage
    ON publication_attempts (stage, status);

-- ----------------------------------------------------------------------------
-- 5. Idempotencia de invocaciones
--    Se guarda la respuesta completa para devolver exactamente lo mismo ante
--    un reintento del Orquestador con la misma clave.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key  TEXT PRIMARY KEY,
    run_id           TEXT NOT NULL,
    publication_id   TEXT,
    response_json    TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    expires_at       TEXT
);

CREATE INDEX IF NOT EXISTS idx_idem_expires
    ON idempotency_keys (expires_at);

-- ----------------------------------------------------------------------------
-- 6. Vistas de consulta (evidencia y reconstrucción)
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS v_publication_evidence;
CREATE VIEW v_publication_evidence AS
SELECT
    p.publication_id,
    p.execution_id,
    p.iteration,
    p.business_profile_id,
    p.mode,
    p.estado,
    p.approval_id,
    a.verdict           AS approval_verdict,
    a.score             AS approval_score,
    a.approved_at,
    a.expires_at,
    p.content_hash,
    p.asset_url,
    p.instagram_container_id,
    p.instagram_media_id,
    p.permalink,
    p.published_at,
    p.created_at,
    p.duration_ms,
    p.error_code,
    p.error_message
FROM publications p
LEFT JOIN approvals a ON a.approval_id = p.approval_id;

DROP VIEW IF EXISTS v_execution_summary;
CREATE VIEW v_execution_summary AS
SELECT
    r.execution_id,
    COUNT(*)                                        AS total_runs,
    SUM(CASE WHEN r.status = 'completed' THEN 1 ELSE 0 END) AS completed_runs,
    SUM(CASE WHEN r.status = 'failed' THEN 1 ELSE 0 END)    AS failed_runs,
    MIN(r.received_at)                              AS first_seen,
    MAX(r.finished_at)                              AS last_finished,
    MAX(r.iteration)                                AS max_iteration
FROM agent_runs r
GROUP BY r.execution_id;

DROP VIEW IF EXISTS v_publication_stats;
CREATE VIEW v_publication_stats AS
SELECT
    business_profile_id,
    mode,
    estado,
    COUNT(*)              AS total,
    ROUND(AVG(duration_ms), 1) AS avg_duration_ms
FROM publications
GROUP BY business_profile_id, mode, estado;

DROP VIEW IF EXISTS v_failure_stats;
CREATE VIEW v_failure_stats AS
SELECT
    error_code,
    COUNT(*)          AS total,
    MAX(finished_at)  AS last_seen
FROM agent_runs
WHERE status = 'failed'
GROUP BY error_code;
