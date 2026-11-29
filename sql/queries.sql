-- ============================================================================
-- Consultas de evidencia y operación — AG-PUB
-- Se ejecutan con: sqlite3 data/ag_pub.db < sql/queries.sql
-- ============================================================================

-- 1) Últimas ejecuciones del agente
SELECT run_id, execution_id, iteration, mode, status, error_code,
       received_at, duration_ms
FROM agent_runs
ORDER BY received_at DESC
LIMIT 20;

-- 2) Reconstruir una ejecución completa (cambiar :execution_id)
SELECT r.run_id, r.status AS run_status, r.mode, r.received_at, r.finished_at,
       p.publication_id, p.estado AS publication_status, p.instagram_media_id,
       p.permalink, p.error_code, p.error_message
FROM agent_runs r
LEFT JOIN publications p ON p.run_id = r.run_id
WHERE r.execution_id = 'EXE-DEMO-001'
ORDER BY r.received_at;

-- 3) Detalle de cada intento de una ejecución (etapas y errores de API)
SELECT a.stage, a.attempt_no, a.status, a.http_status, a.ig_code,
       a.message, a.started_at, a.duration_ms
FROM publication_attempts a
JOIN agent_runs r ON r.run_id = a.run_id
WHERE r.execution_id = 'EXE-DEMO-001'
ORDER BY a.started_at;

-- 4) Evidencia de publicación: aprobación ↔ contenido ↔ resultado
SELECT publication_id, execution_id, approval_id, approval_verdict,
       approval_score, content_hash, estado, instagram_media_id, permalink
FROM v_publication_evidence
ORDER BY created_at DESC
LIMIT 20;

-- 5) Aprobaciones aprobadas que aún no tienen publicación real
SELECT a.approval_id, a.execution_id, a.business_profile_id, a.approved_at, a.expires_at
FROM approvals a
LEFT JOIN publications p
       ON p.approval_id = a.approval_id AND p.estado = 'PUBLICADO'
WHERE a.verdict = 'APROBADO' AND p.publication_id IS NULL
ORDER BY a.approved_at DESC;

-- 6) Duplicados suprimidos (idempotencia / contenido repetido)
SELECT publication_id, execution_id, approval_id, estado, metadata_json, created_at
FROM publications
WHERE estado = 'SUPRIMIDO_DUPLICADO'
ORDER BY created_at DESC;

-- 7) Ranking de fallas por código de error
SELECT error_code, total, last_seen
FROM v_failure_stats
ORDER BY total DESC;

-- 8) Desempeño por perfil de negocio y modo
SELECT * FROM v_publication_stats
ORDER BY business_profile_id, mode;

-- 9) Contenedores de Instagram que quedaron en proceso (posible intervención)
SELECT publication_id, instagram_container_id, estado, created_at
FROM publications
WHERE mode = 'real'
  AND estado = 'EN_PROCESO'
ORDER BY created_at DESC;

-- 10) Tiempo medio y máximo desde recepción hasta publicación real
SELECT ROUND(AVG(p.duration_ms), 1) AS avg_ms,
       MAX(p.duration_ms)           AS max_ms,
       COUNT(*)                     AS publicaciones
FROM publications p
WHERE p.estado = 'PUBLICADO';
