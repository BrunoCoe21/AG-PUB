# 03 · Modelo de datos, persistencia y trazabilidad

Este documento responde las siete dimensiones que exige el enunciado para la gestión de
datos: **fuentes, modelo, persistencia, consulta, intercambio, trazabilidad y evidencia**.

---

## 1. Respuesta rápida a las siete dimensiones

| Dimensión | Pregunta del enunciado | Respuesta de AG-PUB |
|---|---|---|
| **Fuentes** | ¿Qué información necesita y de dónde proviene? | Solicitud del Orquestador; aprobación de AG-AUD; imagen en `asset_url`; respuesta de Instagram Graph API |
| **Modelo** | ¿Cómo representa y estructura la información? | 5 tablas relacionales + 4 vistas; JSON solo como snapshot de entrada/salida |
| **Persistencia** | ¿Qué conserva y por qué? | Ejecuciones, aprobaciones usadas, publicaciones, intentos y claves de idempotencia; se conserva la evidencia, no el binario |
| **Consulta** | ¿Cómo recupera los datos y filtra vigencia? | Consultas por `execution_id`, `approval_id`, `content_hash`, estado y fechas; TTL de aprobación e idempotencia |
| **Intercambio** | ¿Cómo recibe y entrega según el contrato? | `POST /webhook/ag-pub/invoke` y respuesta JSON v1.0; `data_sources[]` con cada fuente |
| **Trazabilidad** | ¿Qué hizo, con qué datos y con qué resultado? | `agent_runs` + `publication_attempts` + respuesta guardada; reconstruible por endpoint |
| **Evidencia** | ¿Cómo demuestra que no inventó? | Hash del contenido, snapshot aprobado, hash binario del asset, IDs y enlaces de Instagram |

---

## 2. Diagrama entidad-relación

```mermaid
erDiagram
    AGENT_RUNS ||--o{ PUBLICATIONS : "origina"
    AGENT_RUNS ||--o{ PUBLICATION_ATTEMPTS : "registra"
    APPROVALS  ||--o{ PUBLICATIONS : "autoriza"
    AGENT_RUNS ||--o| IDEMPOTENCY_KEYS : "replay"

    AGENT_RUNS {
        text run_id PK
        text execution_id
        int iteration
        text mode
        text status
        text request_json
        text response_json
        text received_at
        text finished_at
        int duration_ms
    }
    APPROVALS {
        text approval_id PK
        text execution_id
        text business_profile_id
        text verdict
        text content_hash
        text asset_url
        text caption
        text alt_text
        text asset_sha256
        text approved_at
        text expires_at
    }
    PUBLICATIONS {
        text publication_id PK
        text run_id FK
        text approval_id FK
        text content_hash
        text mode
        text estado
        text instagram_media_id
        text permalink
        text published_at
    }
    PUBLICATION_ATTEMPTS {
        text attempt_id PK
        text run_id FK
        text publication_id FK
        text stage
        text status
        int http_status
        int ig_code
        text message
    }
    IDEMPOTENCY_KEYS {
        text idempotency_key PK
        text run_id
        text publication_id
        text response_json
        text expires_at
    }
```

---

## 3. Tablas

### 3.1 `agent_runs` — traza propia de cada invocación

Una fila **por cada `POST /webhook/ag-pub/invoke`**, incluso si falla en validación. Es la base para
reconstruir qué recibió y qué respondió el agente.

| Columna | Tipo | Restricción | Propósito |
|---|---|---|---|
| `run_id` | TEXT | PK | Identificador único de la invocación |
| `execution_id` | TEXT | NOT NULL | ID del flujo completo (compartido con AG-ORQ) |
| `iteration` | INTEGER | NOT NULL, default 1 | Ciclo de corrección |
| `step` | INTEGER | nullable | Posición en el flujo |
| `business_profile_id` | TEXT | nullable | Perfil de negocio |
| `mode` | TEXT | CHECK `real`/`dry_run` | Modo solicitado (columna interna; el contrato usa `modo`) |
| `idempotency_key` | TEXT | indexada | Clave calculada o del cliente |
| `request_json` | TEXT | NOT NULL | Cuerpo completo recibido, incluidos campos extra del contrato (sin secretos) |
| `response_json` | TEXT | nullable | Respuesta completa devuelta |
| `status` | TEXT | CHECK | `in_progress`, `completed`, `needs_info`, `rejected`, `failed` |
| `error_code` | TEXT | nullable | Código del contrato |
| `warnings_json` | TEXT | nullable | Advertencias |
| `received_at` | TEXT | NOT NULL | ISO-8601 con zona -04:00 |
| `finished_at` | TEXT | nullable | ISO-8601 con zona -04:00 |
| `duration_ms` | INTEGER | nullable | Duración total |

Índices: `(execution_id, received_at)`, `(status, received_at)`, `(idempotency_key)`.

**Por qué:** el enunciado exige que toda ejecución deje registro con solicitud, agente,
entrada, fuentes, salida, tiempos y estado. Aquí está todo, incluso los fallos.

### 3.2 `approvals` — snapshot inmutable de AG-AUD

| Columna | Tipo | Restricción | Propósito |
|---|---|---|---|
| `approval_id` | TEXT | PK | ID de aprobación |
| `execution_id` | TEXT | NOT NULL | Trazabilidad con el flujo |
| `business_profile_id` | TEXT | NOT NULL | Evita publicar en otro cliente |
| `verdict` | TEXT | CHECK `APROBADO`/`RECHAZADO` | Solo se publica `APROBADO` |
| `score` | INTEGER | CHECK 0–100 | Calidad según AG-AUD |
| `content_hash` | TEXT | NOT NULL | Hash canónico aprobado |
| `asset_url` | TEXT | NOT NULL | URL exacta aprobada |
| `caption` | TEXT | NOT NULL | Snapshot del texto aprobado |
| `alt_text` | TEXT | nullable | Snapshot de accesibilidad |
| `asset_sha256` | TEXT | nullable | Hash binario opcional |
| `audit_agent_id` | TEXT | default `AG-AUD` | Quién aprobó |
| `audit_agent_version` | TEXT | nullable | Versión del auditor |
| `approved_at` | TEXT | NOT NULL | Inicio de vigencia |
| `expires_at` | TEXT | nullable | Fin de vigencia (o TTL) |
| `raw_json` | TEXT | nullable | Payload original para auditoría |
| `registered_at` | TEXT | NOT NULL | Cuándo lo recibió AG-PUB |

Índices: `(execution_id)`, `(content_hash)`, `(verdict, approved_at)`.

**Por qué:** sin el snapshot no se puede demostrar que el contenido publicado es el
aprobado. Las aprobaciones son inmutables: si cambia el contenido, cambia el hash y se
requiere una nueva aprobación.

### 3.3 `publications` — evidencia de la publicación

| Columna | Tipo | Restricción | Propósito |
|---|---|---|---|
| `publication_id` | TEXT | PK | ID interno de evidencia |
| `run_id` | TEXT | FK `agent_runs` | Invocación que la produjo |
| `execution_id` | TEXT | NOT NULL | Flujo completo |
| `iteration` | INTEGER | default 1 | Ciclo |
| `business_profile_id` | TEXT | NOT NULL | Cliente |
| `approval_id` | TEXT | FK `approvals` | Aprobación usada |
| `content_hash` | TEXT | NOT NULL | Hash publicado |
| `asset_url` | TEXT | NOT NULL | URL publicada |
| `asset_sha256` | TEXT | nullable | Hash del archivo descargado |
| `caption` | TEXT | NOT NULL | Texto publicado |
| `alt_text` | TEXT | nullable | Alt publicado |
| `mode` | TEXT | CHECK `real`/`dry_run` | Modo (columna interna; el contrato usa `modo`) |
| `estado` | TEXT | CHECK | `EN_PROCESO`, `PUBLICADO`, `SIMULADO`, `SUPRIMIDO_DUPLICADO`, `FALLIDO` |
| `instagram_container_id` | TEXT | nullable | Contenedor de Graph API |
| `instagram_media_id` | TEXT | nullable | Evidencia principal |
| `permalink` | TEXT | nullable | Enlace público |
| `ig_graph_version` | TEXT | nullable | Versión usada |
| `published_at` | TEXT | nullable | Hora de publicación |
| `created_at` | TEXT | NOT NULL | Creación |
| `duration_ms` | INTEGER | nullable | Duración |
| `error_code` / `error_message` | TEXT | nullable | Fallo |
| `metadata_json` | TEXT | nullable | Asset, approval, preflight |

Índices:
- **único parcial** `(approval_id, mode) WHERE estado IN ('EN_PROCESO','PUBLICADO')` →
  una aprobación, una publicación activa por modo (backstop de concurrencia).
- `(business_profile_id, content_hash, estado)` → detección de contenido repetido.
- `(execution_id, created_at)`.

**Por qué se crea en `EN_PROCESO` antes de publicar:** si el proceso muere tras
`media_publish`, la fila evidencia el intento y bloquea un reintento ciego. Si el timeout
ocurre en `media_publish`, la publicación permanece en `EN_PROCESO` con `error_code` y
`manual_check_required`, aunque la respuesta al Orquestador sea `failed`.

### 3.4 `publication_attempts` — traza técnica por etapa

| Columna | Propósito |
|---|---|
| `attempt_id` | PK |
| `run_id` / `publication_id` / `execution_id` | Correlación |
| `stage` | `validate_contract`, `validate_content`, `validate_approval`, `check_idempotency`, `check_duplicates`, `validate_media`, `ai_preflight`, `publish`, `simulate`, `duplicate_suppressed`, `idempotency_hit` |
| `attempt_no` | Número de intento |
| `status` | `ok`, `error`, `skipped` |
| `http_status` / `ig_code` / `ig_subcode` / `ig_trace_id` | Diagnóstico de Graph API |
| `message` | Error legible |
| `detail_json` | Evidencia (hash, media id, etc.) |
| `started_at` / `finished_at` / `duration_ms` | Tiempos |

**Por qué:** permite responder “¿en qué paso falló y por qué?” sin leer logs.

### 3.5 `idempotency_keys` — replay seguro

| Columna | Propósito |
|---|---|
| `idempotency_key` | PK; clave del cliente o huella del request |
| `run_id` | Invocación original |
| `publication_id` | Evidencia asociada |
| `response_json` | Respuesta completa a devolver |
| `created_at` / `expires_at` | TTL (24 h por defecto) |

**Por qué:** un reintento del Orquestador (timeout de red, doble envío de WhatsApp) debe
devolver exactamente el mismo resultado, no publicar otra vez.

---

## 4. Vistas

| Vista | Uso |
|---|---|
| `v_publication_evidence` | Publicación + aprobación en una sola fila (defensa) |
| `v_execution_summary` | Runs, completados, fallidos, primera/última vez |
| `v_publication_stats` | Totales y duración media por perfil/modo/estado |
| `v_failure_stats` | Fallas agrupadas por código |

Se usan en `GET /v1/publications` y en `sql/queries.sql`.

---

## 5. Consultas de evidencia

### 5.1 Reconstruir una ejecución

```sql
-- 1. ¿Qué recibió el agente?
SELECT run_id, status, mode, request_json, response_json, duration_ms
FROM agent_runs
WHERE execution_id = 'EXE-DEMO-001';

-- 2. ¿Qué aprobación usó?
SELECT a.*
FROM approvals a
JOIN publications p ON p.approval_id = a.approval_id
WHERE p.execution_id = 'EXE-DEMO-001';

-- 3. ¿Qué publicó?
SELECT publication_id, estado, instagram_media_id, permalink, published_at
FROM publications
WHERE execution_id = 'EXE-DEMO-001';

-- 4. ¿Qué pasó en cada etapa?
SELECT stage, status, http_status, ig_code, message, duration_ms
FROM publication_attempts
WHERE execution_id = 'EXE-DEMO-001'
ORDER BY started_at;
```

### 5.2 Verificar que no hay duplicados

```sql
SELECT approval_id, COUNT(*) AS publicados
FROM publications
WHERE estado = 'PUBLICADO'
GROUP BY approval_id
HAVING COUNT(*) > 1;   -- debe devolver 0 filas
```

El índice único parcial lo impide a nivel de motor.

### 5.3 Auditar aprobaciones aprobadas sin publicación

```sql
SELECT a.approval_id, a.execution_id, a.approved_at
FROM approvals a
LEFT JOIN publications p
       ON p.approval_id = a.approval_id AND p.estado = 'PUBLICADO'
WHERE a.verdict = 'APROBADO' AND p.publication_id IS NULL;
```

### 5.4 Ver fallas por código

```sql
SELECT error_code, total, last_seen
FROM v_failure_stats
ORDER BY total DESC;
```

Más consultas en `sql/queries.sql`.

---

## 6. Vigencia y retención

| Dato | Regla |
|---|---|
| Aprobación | Válida hasta `expires_at` o `approved_at + 24 h` (configurable) |
| Idempotencia | 24 h (configurable) |
| Publicaciones | 12 meses sugeridos para evidencias |
| Intentos | 12 meses (o mismo periodo que publicaciones) |
| Binario de imagen | **No se guarda**; solo URL y SHA-256 |
| Tokens | **Nunca** se guardan |

**Purga sugerida:**

```sql
DELETE FROM idempotency_keys WHERE expires_at < strftime('%Y-%m-%dT%H:%M:%fZ','now');
```

(Programar como tarea operativa; no se ejecuta automáticamente para no perder evidencia
durante la demo.)

---

## 7. Integridad y concurrencia

- `PRAGMA foreign_keys = ON` impide publicaciones sin aprobación registrada.
- `CHECK` en estados y veredictos evita valores fuera del contrato.
- `UNIQUE` parcial evita doble publicación real.
- `busy_timeout=10s` + WAL permiten lectura durante escritura.
- La creación de la publicación antes de la llamada externa convierte un crash en un
  estado visible (`EN_PROCESO`), no en una publicación fantasma.

---

## 8. Seguridad de los datos

| Riesgo | Control |
|---|---|
| Token en base/logs | Nunca se serializa; test que busca el secreto en la traza |
| Aprobación forjada | Registro protegido por `X-Admin-Key` + recálculo de hash al registrar |
| Reutilizar aprobación con otro contenido | Hash + snapshot + inmutabilidad |
| Publicar en otro perfil | `business_profile_id` comparado |
| URL maliciosa | Anti-SSRF + HTTPS + puerto estándar |
| Modificar evidencia | No hay endpoint de update/delete; las tablas son de solo inserción desde la API |

---

## 9. Migración a PostgreSQL

El esquema es casi portable:

1. `TEXT` → `text`; `INTEGER` → `integer`; timestamps → `timestamptz`.
2. `AUTOINCREMENT` no se usa (IDs generados en aplicación).
3. Los índices parciales existen en PostgreSQL:
   `CREATE UNIQUE INDEX ... ON publications (approval_id, mode) WHERE estado IN ('EN_PROCESO','PUBLICADO');`
4. Reemplazar `strftime` por `now()` en purgas.
5. Cambiar `sqlite3` por `psycopg` en `db.py`/`repository.py` (el resto del flujo no
   cambia).

Para la demo, SQLite es suficiente y mucho más fácil de defender.

---

## 10. Evidencia para la defensa (1 minuto)

1. Abrir `data/ag_pub.db` y mostrar `agent_runs` con la solicitud.
2. Mostrar `approvals` con el hash aprobado y el snapshot.
3. Mostrar `publications` con `instagram_media_id` y `permalink`.
4. Mostrar `publication_attempts` con cada etapa y tiempos.
5. Ejecutar `GET /v1/executions/EXE-...` y señalar que todo está enlazado.
6. Cerrar con la consulta de duplicados: 0 filas.
