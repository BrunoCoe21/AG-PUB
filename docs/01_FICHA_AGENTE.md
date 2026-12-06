# 01 · Ficha técnica del agente · AG-PUB

**Proyecto:** Retail Content Factory · Sistema multiagente WhatsApp → Instagram  
**Sección / equipo:** 01 / 07  
**Agente:** AG-PUB · Publicador Instagram  
**Versión:** 1.0.0 · **Contrato:** v1.0  
**Modalidad:** `real` (Instagram Graph API) y `dry_run` (simulación sin efectos)

---

## 1. Misión

> Publicar en la cuenta de Instagram de la sección el contenido **aprobado** por AG-AUD,
> verificar su integridad y vigencia, y devolver **evidencia verificable** (identificador
> y enlace) al Orquestador.

AG-PUB es la última barrera antes de que un contenido salga a producción. Su valor no
está en “subir una foto”, sino en **impedir que se publique algo distinto, vencido o no
aprobado**, y en dejar la prueba de lo que ocurrió.

---

## 2. Alcance

### Incluido

- Verificación de la aprobación de AG-AUD (`approval_id`, veredicto, ejecución, perfil,
  vigencia).
- Verificación criptográfica del contenido (`content_hash`) y del archivo
  (`asset_sha256`, opcional).
- Validación técnica de la imagen para Instagram (HTTPS, JPEG, tamaño, dimensiones,
  aspecto, accesibilidad).
- Publicación de **una imagen única** en feed (Graph API).
- Modo `dry_run` con todas las validaciones y cero llamadas a Instagram.
- Idempotencia, supresión de duplicados y manejo de errores de la API.
- Registro de publicación, intentos por etapa y respuesta completa.
- Devolución de `instagram_media_id` y `permalink`.

### Fuera de alcance (limitaciones declaradas)

- Generar o corregir caption, hashtags, imagen o idea (lo hacen AG-COP/AG-BOR/AG-AUD).
- Carruseles, Reels, Stories, videos o programación de publicaciones.
- Métricas de alcance/interacciones (AG-MEM, solo Sección 02).
- Crear o modificar aprobaciones; solo las consume.
- Reintentar automáticamente un `media_publish` que quedó en estado incierto.
- Publicar si la cuenta no es profesional ni está vinculada a una página de Facebook.

---

## 3. Diagrama de contexto

```mermaid
flowchart TD
    ORQ[AG-ORQ] -->|"POST /webhook/ag-pub/invoke<br/>asset_url, caption, alt_text,<br/>approval_id, content_hash, modo"| PUB[AG-PUB]
    AUD[AG-AUD] -.->|"registro de aprobación<br/>(local o remoto)"| PUB
    PUB -->|"GET/POST Graph API"| IG[(Instagram)]
    PUB -->|"200 completed/failed/needs_info<br/>+ evidencia + data_sources"| ORQ
    PUB <--> DB[(SQLite<br/>runs, approvals,<br/>publications, attempts)]
```

```text
                         ┌────────────────────────────────────────────┐
                         │                 AG-PUB                     │
 WhatsApp → AG-ORQ ────► │ 1 contrato                                 │
                         │ 2 contenido ──────────────┐                │
 AG-AUD ─── aprobación ─►│ 3 aprobación ◄────────────┘                │
                         │ 4 idempotencia / duplicados                │
                         │ 5 asset (HTTPS/JPEG/medidas/hash)          │
                         │ 6 preflight IA (opcional, advisory)        │
                         │ 7 publicar o simular                       │
                         │ 8 persistir evidencia                      │
                         └───────────────┬────────────────────────────┘
                                         │
                         ┌───────────────▼────────────────────────────┐
                         │ Instagram Graph API                        │
                         │ contenedor → FINISHED → media_publish      │
                         │ → media_id + permalink                     │
                         └────────────────────────────────────────────┘
```

---

## 4. INPUT

### 4.1 Sobre del contrato (obligatorio)

| Campo | Tipo | Obligatorio | Regla |
|---|---|---|---|
| `contract_version` | string | sí | Debe ser `1.0` (configurable) |
| `execution_id` | string | sí | `^[A-Za-z0-9][A-Za-z0-9._:-]{2,63}$`; mismo que la aprobación |
| `agent_id` | string | sí | Debe ser `AG-PUB` |
| `business_profile_id` | string | sí | Debe coincidir con la aprobación |
| `step` | integer | no | Posición en el flujo (informativo) |
| `iteration` | integer | no (default 1) | ≥ 1; ciclos de corrección |
| `user_request` | string | no | Texto original de WhatsApp (contexto/traza) |
| `input` | object | sí | Ver 4.2 |
| `sent_at` | ISO-8601 | no | Informativo |

### 4.2 Entrada específica de AG-PUB

| Campo | Tipo | Obligatorio | Regla / uso |
|---|---|---|---|
| `asset_url` | string HTTPS | **sí** | URL pública, JPEG, puerto estándar, sin credenciales |
| `caption` | string | **sí** | ≤ 2.200 caracteres, incluidos hashtags; se publica tal cual (normalizado) |
| `approval_id` | string | **sí** | Debe existir y estar `APROBADO` |
| `content_hash` | string | **sí** | `sha256:<64 hex>`; debe coincidir con el aprobado y el recalculado |
| `modo` | `real` \| `dry_run` | **sí** | `real` publica; `dry_run` solo valida (`mode` es alias) |
| `alt_text` | string | no | ≤ 1.000 caracteres; se recomienda para accesibilidad |
| `asset_sha256` | string | no | SHA-256 del archivo; si existe, se verifica contra la descarga |
| `hashtags` | string[] | no | ≤ 30; si no están en el caption se advierte (no se añaden) |
| `brand_voice` | string \| object | no | Solo para preflight IA (advisory) |
| `forbidden_claims` | string[] | no | Solo para preflight IA (advisory) |
| `idempotency_key` | string | no | Clave del Orquestador; un reintento con la misma clave devuelve la misma respuesta |
| `allow_duplicate_content` | boolean | no | Fuerza publicación aunque el mismo contenido ya haya salido |

**Campos faltantes:** si falta un campo obligatorio *dentro de `input`*, la respuesta es
`needs_info` con `output.missing_info`. Si el sobre está malformado, es `failed` con
`INVALID_INPUT`.

> Los campos extra que envíe el Orquestador (por ejemplo, remitente o id del mensaje de
> WhatsApp) se aceptan y se conservan en `agent_runs.request_json` para la trazabilidad.

Ejemplo completo: `examples/request_dry_run.json`.

---

## 5. PROCESS

### 5.1 Secuencia exacta

| # | Etapa | Qué hace | Si falla |
|---|---|---|---|
| 1 | `validate_contract` | Versión, `agent_id`, `execution_id`, perfil, iteración | `failed / INVALID_INPUT` |
| 2 | `validate_content` | Normaliza, valida longitudes, hashtags, formato de hash | `failed / INVALID_INPUT` |
| 3 | `validate_approval` | Busca la aprobación, verifica veredicto, ejecución, perfil, snapshot, vigencia | `failed / DATA_NOT_FOUND` o `INVALID_INPUT` |
| 4 | `check_idempotency` | Calcula clave; si existe respuesta previa, la devuelve | `completed` (replay) |
| 5 | `check_duplicates` | Misma aprobación ya publicada / mismo contenido según política | `completed` con `SUPRIMIDO_DUPLICADO` o warning |
| 6 | `validate_media` | Descarga el asset y valida HTTPS, tipo, JPEG, peso, dimensiones, aspecto y hash | `failed / EXTERNAL_API_ERROR` o `INVALID_INPUT` |
| 7 | `ai_preflight` | Revisión opcional con LLM; solo agrega warnings | Nunca bloquea |
| 8 | `publish` / `simulate` | Graph API o simulación | `failed` con código y `retryable` |
| 9 | `persist` | Publicación, intentos, respuesta, idempotencia | `PERSISTENCE_DEGRADED` (no cambia el resultado si ya publicó) |
| 10 | `finalize` | Cierra la traza y responde al Orquestador | Warning de traza si falla la escritura |

### 5.2 Validación de la aprobación (la más importante)

Se exige **todo** lo siguiente:

1. `approval_id` existe en el registro (local o AG-AUD remoto).
2. `verdict == "APROBADO"`.
3. `approval.execution_id == execution_id` del request.
4. `approval.business_profile_id == business_profile_id`.
5. `approval.content_hash == input.content_hash`.
6. `hash(asset_url, caption, alt_text[, asset_sha256]) == input.content_hash`.
7. `approval.caption` y `approval.alt_text` normalizados == contenido recibido.
8. `approval.asset_url == asset_url`.
9. Si hay `asset_sha256` en ambos lados, coinciden.
10. `approved_at` no está en el futuro (tolerancia de reloj configurable).
11. `now <= expires_at` (o `approved_at + TTL`, por defecto 24 h).

Cualquier diferencia produce `RECHAZADO` lógico: **no se publica**. Las aprobaciones son
inmutables; si cambia el contenido, AG-AUD debe emitir una nueva.

### 5.3 Validación de la imagen

| Regla | Valor por defecto | Motivo |
|---|---|---|
| Esquema | HTTPS | Instagram descarga la URL desde sus servidores |
| Host | Público (sin IP privada/loopback) | Anti-SSRF |
| Puerto | 443 (o 80 si se habilita HTTP) | Evitar servicios internos |
| Tipo | JPEG (`image/jpeg`) | Feed de Instagram |
| Peso | ≤ 8 MB | Límite de la API |
| Lado mínimo | 320 px | Calidad mínima |
| Ancho máximo | 1.440 px | Límite recomendado |
| Alto máximo | 1.800 px | Límite para 4:5 |
| Aspecto | 0,8 (4:5) a 1,91:1 | Formatos admitidos en feed |
| `asset_sha256` | Opcional | Detecta que el archivo cambió tras la auditoría |

También se siguen hasta 3 redirecciones, revalidando cada destino.

### 5.4 Publicación en Instagram

```text
POST /{ig-user-id}/media          → creation_id
GET  /{creation_id}?fields=status_code,status
      repetir hasta FINISHED (máx. 60 s; 2 s entre consultas)
POST /{ig-user-id}/media_publish  → media_id
GET  /{media_id}?fields=permalink → permalink (best effort)
```

- `media_publish` **no se reintenta automáticamente**: un timeout puede significar que la
  publicación sí ocurrió. Se devuelve `manual_check_required: true`.
- Si el permalink falla, la publicación se considera exitosa con warning.

### 5.5 Idempotencia y duplicados

- **Clave de idempotencia:** `idempotency_key` del cliente si existe; si no, huella de
  `execution_id + iteration + approval_id + content_hash + modo + asset_url`.
- **Misma aprobación:** máximo una publicación activa por modo (índice único parcial en SQLite).
- **Mismo contenido:** política configurable:
  - `warn` (default): publica y advierte;
  - `block`: devuelve la publicación existente como `SUPRIMIDO_DUPLICADO`;
  - `ignore`: no comprueba.
- **`dry_run` no bloquea** una publicación real posterior.

---

## 6. DATA

### 6.1 Fuentes

| Fuente | Qué aporta | Vigencia |
|---|---|---|
| `input` del Orquestador | Contenido aprobado y metadatos | Por ejecución |
| Registro de aprobaciones (AG-AUD / local) | Prueba de aprobación, score, fechas | `expires_at` o TTL |
| `asset_url` | Imagen real (bytes, dimensiones, hash) | Se descarga en cada intento |
| Instagram Graph API | `container_id`, `media_id`, `permalink` | Inmediata |
| Base `ag_pub.db` | Traza, evidencias, idempotencia | Persistente |

### 6.2 Modelo y persistencia

Cinco tablas y cuatro vistas. Detalle completo en `docs/03_MODELO_DATOS.md`.

```text
agent_runs 1──N publication_attempts
agent_runs 1──N publications N──1 approvals
agent_runs 1──1 idempotency_keys (por clave)
```

- Toda invocación crea un `agent_runs` (incluso las que fallan por validación).
- La aprobación usada se guarda/cachea con su snapshot.
- La publicación se crea en `EN_PROCESO` **antes** de llamar a Instagram; así un crash
  deja evidencia y bloquea un reintento ciego.
- Cada etapa deja un `publication_attempts` con estado, tiempos y error de API.

### 6.3 Consulta y reconstrucción

- `GET /v1/executions/{execution_id}` devuelve runs + publicaciones + intentos.
- `v_publication_evidence` une publicación y aprobación.
- `sql/queries.sql` contiene consultas para defensa y operación.

### 6.4 Qué se conserva y qué no

- **Se conserva:** hashes, URLs, caption, alt_text, IDs de Instagram, estados, tiempos,
  errores, fuentes y respuestas.
- **No se conserva:** el archivo binario de la imagen (solo URL + SHA-256), tokens ni
  secretos.
- **Retención sugerida:** 12 meses para evidencias; purgar claves de idempotencia
  vencidas (job manual o script).

---

## 7. OUTPUT

### 7.1 Sobre de respuesta

```json
{
  "contract_version": "1.0",
  "execution_id": "EXE-0007",
  "agent_id": "AG-PUB",
  "status": "completed",
  "output": {},
  "data_sources": [],
  "warnings": [],
  "error": null,
  "started_at": "2026-01-15T10:32:10.000-04:00",
  "finished_at": "2026-01-15T10:32:19.000-04:00",
  "meta": {
    "run_id": "RUN-...",
    "agent_version": "1.0.0",
    "modo": "real",
    "duration_ms": 9000
  }
}
```

`status` permitido: `completed`, `needs_info`, `failed`. (`rejected` es exclusivo de
AG-AUD y AG-PUB nunca lo emite.)

### 7.2 Salida en éxito

```json
{
  "publicacion": {
    "publication_id": "PUB-20260115143210-AB12CD34",
    "estado": "PUBLICADO",
    "instagram_media_id": "17895695668004550",
    "permalink": "https://www.instagram.com/p/ABC123/",
    "timestamp": "2026-01-15T10:32:19.000-04:00",
    "modo": "real",
    "approval_id": "APR-0007",
    "content_hash": "sha256:...",
    "asset_url": "https://cdn.cliente.com/pieza.jpg",
    "asset_sha256": "...",
    "media": {
      "width": 1080,
      "height": 1080,
      "size_bytes": 245000,
      "format": "JPEG",
      "aspect_ratio": 1.0
    },
    "simulado": false,
    "duration_ms": 7200
  }
}
```

| `estado` | Significado |
|---|---|
| `PUBLICADO` | Publicación real confirmada por Instagram |
| `SIMULADO` | `dry_run`: validaciones completas, sin llamada a Instagram |
| `SUPRIMIDO_DUPLICADO` | No se publicó porque ya existía una publicación equivalente |

En error, `output` puede incluir `missing_info`; la publicación fallida queda en la
base como `FALLIDO` con su `error_code`.

### 7.3 `data_sources` (evidencia anti-alucinación)

Ejemplo:

```json
[
  {"source": "ag_pub.aprobaciones", "ref": "APR-0007",
   "detail": {"verdict": "APROBADO", "score": 94, "expires_at": null}},
  {"source": "asset_url", "ref": "https://cdn.cliente.com/pieza.jpg",
   "detail": {"width": 1080, "height": 1080, "sha256": "..."}},
  {"source": "ag_pub.publicaciones", "ref": "PUB-20260115143210-AB12CD34"}
]
```

### 7.4 `warnings`

Objetos `{code, severity, message, details?}`. Códigos usados:

| Código | Cuándo |
|---|---|
| `DRY_RUN` | Simulación exitosa |
| `ALT_TEXT_MISSING` | Publicación sin texto alternativo |
| `HASHTAGS_NOT_IN_CAPTION` | Hashtags declarados que no están en el caption |
| `DUPLICATE_CONTENT_DETECTED` | Mismo contenido ya publicado (política `warn`) |
| `DUPLICATE_CONTENT_SUPPRESSED` | Mismo contenido, no se publicó (política `block`) |
| `DUPLICATE_APPROVAL_SUPPRESSED` | La aprobación ya tenía publicación real |
| `IDEMPOTENT_REPLAY` | Reintento con la misma clave |
| `APPROVAL_EXPIRING_SOON` | Vence en < 2 h |
| `APPROVAL_LOW_SCORE` | Score de AG-AUD < 80 (informativo) |
| `AI_PREFLIGHT_ISSUE` | Observación advisory del LLM |
| `AI_PREFLIGHT_UNAVAILABLE` | El LLM falló; no bloquea |
| `PERMALINK_UNAVAILABLE` | Se publicó pero Instagram no devolvió el enlace |
| `PERSISTENCE_DEGRADED` | Se publicó pero falló parte de la evidencia |
| `TRACE_WRITE_FAILED` | No se pudo cerrar la traza |

---

## 8. NEXT AGENT

- **Sección 01:** `AG-ORQ` (cierre con el usuario por WhatsApp y respuesta con enlace).
- **Sección 02:** `AG-ORQ` y luego `AG-MEM` para registrar la publicación.
- AG-PUB **no llama directamente** a otros agentes: siempre responde al Orquestador.

El Orquestador debe usar `status` + `output.publicacion.estado` para decidir:
- `PUBLICADO` → informar enlace;
- `SIMULADO` → informar simulación (no hay enlace);
- `SUPRIMIDO_DUPLICADO` → informar que ya estaba publicado;
- `needs_info` → pedir datos faltantes;
- `failed` → reintentar según `error.retryable` o escalar.

---

## 9. Control clave

> **AG-PUB nunca publica sin una aprobación vigente cuyo hash coincida exactamente con el
> contenido recibido. Una aprobación produce como máximo una publicación real.**

Controles concretos:

1. Sin `approval_id` verificado → `DATA_NOT_FOUND`.
2. Veredicto distinto de `APROBADO` → `INVALID_INPUT`.
3. Hash distinto → `INVALID_INPUT` (antes de descargar la imagen).
4. Aprobación vencida → `INVALID_INPUT`.
5. Publicación ya existente → no se vuelve a publicar.
6. Timeout incierto en `media_publish` → no se reintenta; revisión manual.
7. Cualquier cambio en el contenido invalida la aprobación.

---

## 10. Reglas anti-alucinación

AG-PUB **no genera texto**, por lo que su riesgo de alucinación es bajo. Aun así:

| Regla | Implementación |
|---|---|
| No inventar datos | No hay LLM en el camino de publicación; solo se publica lo aprobado |
| No completar campos faltantes | `needs_info` con lista de campos; jamás se rellena con placeholders |
| No “arreglar” el copy | Se compara con el snapshot aprobado; si difiere, falla |
| Evidencia de fuentes | `data_sources[]` con id, URL, hashes y checks |
| Hash canónico | Cualquier cambio de caption/alt/URL/hash binario se detecta |
| Aprobación inmutable | Un `approval_id` no se puede reutilizar con otro contenido |
| IA opcional y acotada | Preflight advisory, sin herramientas, sin reescritura, falla abierta |
| Prompt injection | El caption es dato; se delimita y no se ejecuta; no puede saltarse controles |

---

## 11. Manejo de errores

| Situación | `status` | `error.code` | `retryable` | Acción del Orquestador |
|---|---|---|---|---|
| Falta campo en `input` | `needs_info` | — (null) | — | Pedir dato al usuario |
| JSON/campo inválido | `failed` | `INVALID_INPUT` | `false` | Corregir solicitud |
| Aprobación inexistente | `failed` | `DATA_NOT_FOUND` | `false` | Verificar integración con AG-AUD |
| Aprobación rechazada/vencida/hash distinto | `failed` | `INVALID_INPUT` | `false` | Volver a auditar/corregir |
| Imagen no HTTPS / formato / tamaño | `failed` | `INVALID_INPUT` | `false` | Corregir asset (AG-BOR) |
| Imagen inaccesible (404) | `failed` | `EXTERNAL_API_ERROR` | `false` | Corregir URL |
| Timeout de red al asset | `failed` | `TIMEOUT` | `true` | Reintentar |
| Token de Instagram inválido (190) | `failed` | `EXTERNAL_API_ERROR` | `false` | Renovar token |
| Rate limit (4/17/32/613) | `failed` | `EXTERNAL_API_ERROR` | `true` | Reintentar más tarde |
| Contenedor `ERROR` | `failed` | `EXTERNAL_API_ERROR` | `false` | Revisar imagen |
| Contenedor `EXPIRED` | `failed` | `EXTERNAL_API_ERROR` | `true` | Reintentar con nuevo contenedor |
| Timeout esperando contenedor | `failed` | `TIMEOUT` | `true` | Reintentar (aún no publicado) |
| Timeout en `media_publish` | `failed` | `TIMEOUT` | `false` | **Revisión manual**; pudo publicarse |
| Publicación en proceso para la aprobación | `failed` | `EXTERNAL_API_ERROR` | `false` | Revisión manual |
| Falla interna/traza | `failed` | `INTERNAL_ERROR` | `false` | Escalar |

Reglas:
- Todo error incluye `message` accionable y `details.reason` estable para máquinas.
- Nunca se devuelve el token ni la respuesta cruda con secretos.
- Todo fallo se registra en `agent_runs` y en `publication_attempts`.

---

## 12. Seguridad

- **Secretos:** `.env`/entorno; nunca en código, base, logs, capturas ni PPTX.
- **SSRF:** se bloquean IPs privadas, loopback, link-local y puertos no estándar.
- **Aprobaciones:** registro protegido con `X-Admin-Key`; inmutables.
- **Contenido:** se trata como dato; no se interpretan instrucciones.
- **Instagram:** token de larga duración, rotación y permisos mínimos.
- **Idempotencia:** índice único parcial + clave de idempotencia.
- **Auditoría:** toda ejecución deja traza reconstruible.

---

## 13. Uso de IA

El enunciado indica que en AG-PUB el uso de IA es **opcional**. Decisión del equipo:

- El **camino crítico es determinista**: reglas, hashes, validaciones y Graph API.
- La IA se usa solo como **preflight advisory** (`AG_PUB_AI_PREFLIGHT_ENABLED=true`):
  revisa ortografía/tono/buenas prácticas y devuelve observaciones.
- **Nunca** modifica el contenido, **nunca** bloquea, **nunca** decide la publicación.
- Si el proveedor falla, se devuelve `AI_PREFLIGHT_UNAVAILABLE` y el flujo continúa.
- El prompt trata caption/alt como datos delimitados e ignora instrucciones internas.

Esto es deliberado: en un publicador, la trazabilidad y la integridad valen más que un
LLM creativo. La bitácora (`docs/06`) documenta el uso real y su validación.

---

## 14. Límites y supuestos

1. Instagram exige cuenta **profesional** (Business/Creator) vinculada a una página de
   Facebook y una app de Meta con permisos de publicación.
2. Solo se publican **imágenes JPEG** en feed. No carrusel, Reels ni Stories.
3. La cuenta tiene un límite de publicaciones vía API (25/24 h es una referencia
   conservadora); el agente mapea el error de rate limit.
4. La URL del asset debe ser accesible desde Internet; una URL de `localhost` no sirve.
5. La aprobación debe incluir el snapshot del contenido (caption, alt, URL y hash). Si
   AG-AUD solo entrega el `approval_id`, hace falta el registro local o remoto.
6. El `permalink` puede no estar disponible inmediatamente; se devuelve `null` con
   warning y el `media_id` sigue siendo evidencia.
7. SQLite es suficiente para la demo; para producción se migra a PostgreSQL.
8. La zona horaria se normaliza a **-04:00** (Venezuela); las fechas se devuelven en
   ISO-8601 con ese offset.

---

## 15. Métricas y observabilidad

- `agent_runs.duration_ms`: tiempo total por invocación.
- `publications.duration_ms`: tiempo de publicación.
- `v_failure_stats`: fallas por código.
- `v_publication_stats`: publicaciones por perfil/modo/estado.
- Logs con `run_id`, `execution_id`, etapa y código de error (sin secretos).

Referencia del enunciado: una ejecución sin rechazos debería tardar pocos minutos
(valor guía: 5 min). AG-PUB suele aportar segundos, más el tiempo de Instagram.

---

## 16. Checklist de la ficha (para la defensa)

- [x] Misión y responsabilidad en una frase.
- [x] INPUT con campos, tipos y obligatoriedad.
- [x] PROCESS paso a paso con controles.
- [x] DATA: fuentes, modelo, persistencia, consulta y retención.
- [x] OUTPUT con estados y evidencia.
- [x] NEXT AGENT y cierre con el Orquestador.
- [x] Control clave.
- [x] Reglas anti-alucinación.
- [x] Manejo de errores con `retryable`.
- [x] Límites y supuestos.
- [x] Diagrama y esquemas JSON.
- [x] Seguridad y uso de IA.
