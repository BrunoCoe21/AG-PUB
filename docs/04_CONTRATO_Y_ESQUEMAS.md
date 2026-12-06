# 04 · Contrato de interoperabilidad · Anexo AG-PUB v1.0

Este documento complementa el contrato base de la sección (enunciado, Sección 7). No
elimina ni renombra campos obligatorios: **solo agrega precisión** donde el contrato base
dejaba ambigüedad.

### Rutas convenidas con el Orquestador

| Método | Ruta | Uso |
|---|---|---|
| `POST` | `/webhook/ag-pub/invoke` | Invocación del agente |
| `GET` | `/webhook/ag-pub/health` | Health check |
| `POST` | `/webhook/ag-pub-mock/invoke` | Mock sin efectos externos |
| `POST` / `GET` | `/invoke` / `/health` | Alias de compatibilidad |

Todas las respuestas del contrato son **HTTP 200**; el resultado se lee en `status`.
Las fechas se expresan en ISO-8601 con zona `-04:00`.

---

## 1. Invocación

```http
POST /webhook/ag-pub/invoke
Content-Type: application/json
```

```json
{
  "contract_version": "1.0",
  "execution_id": "EXE-0007",
  "step": 7,
  "iteration": 1,
  "agent_id": "AG-PUB",
  "business_profile_id": "BP-001",
  "user_request": "Quiero una publicación para promocionar la liquidación...",
  "input": {
    "asset_url": "https://cdn.cliente.com/pieza.jpg",
    "caption": "Texto final de la publicación #marca",
    "alt_text": "Descripción de la imagen para accesibilidad",
    "approval_id": "APR-0007",
    "content_hash": "sha256:...",
    "modo": "real"
  },
  "sent_at": "2026-01-15T14:32:10-04:00"
}
```

### 1.1 Campos específicos de AG-PUB

| Campo | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `asset_url` | string (URI HTTPS) | sí | Imagen exacta aprobada |
| `caption` | string ≤ 2200 | sí | Texto final, con hashtags si aplica |
| `alt_text` | string ≤ 1000 | no | Texto alternativo |
| `approval_id` | string | sí | Aprobación de AG-AUD |
| `content_hash` | string | sí | Hash canónico del contenido |
| `modo` | `real` \| `dry_run` | **sí** | Publicar o solo validar (`mode` se acepta como alias) |
| `asset_sha256` | string | no | Hash binario del archivo |
| `hashtags` | string[] ≤ 30 | no | Declarativos; no se anexan automáticamente |
| `brand_voice` | string/object | no | Solo preflight IA |
| `forbidden_claims` | string[] | no | Solo preflight IA |
| `idempotency_key` | string ≤ 128 | no | Clave de reintento del Orquestador |
| `allow_duplicate_content` | boolean | no | Fuerza publicación de contenido repetido |

> **Importante:** `caption` debe ser el texto **final** que se publicará. AG-PUB no
> agrega hashtags, emojis ni CTAs. Si AG-COP devuelve `hashtags[]` por separado, el
> Orquestador (o AG-COP) debe concatenarlos antes de calcular el hash y enviar el caption.

---

## 2. Respuesta

```json
{
  "contract_version": "1.0",
  "execution_id": "EXE-0007",
  "agent_id": "AG-PUB",
  "status": "completed",
  "output": {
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
      "asset_sha256": "…",
      "media": {"width": 1080, "height": 1080, "size_bytes": 245000,
                "format": "JPEG", "aspect_ratio": 1.0},
      "simulado": false,
      "duration_ms": 7200
    }
  },
  "data_sources": [
    {"source": "ag_pub.aprobaciones", "ref": "APR-0007"},
    {"source": "asset_url", "ref": "https://cdn.cliente.com/pieza.jpg"},
    {"source": "ag_pub.publicaciones", "ref": "PUB-20260115143210-AB12CD34"}
  ],
  "warnings": [],
  "error": null,
  "started_at": "2026-01-15T10:32:10.000-04:00",
  "finished_at": "2026-01-15T10:32:19.000-04:00",
  "meta": {
    "run_id": "RUN-20260115143210-11223344",
    "agent_version": "1.0.0",
    "modo": "real",
    "duration_ms": 9000
  }
}
```

### 2.1 `status`

| Valor | Cuándo |
|---|---|
| `completed` | Publicado, simulado o duplicado suprimido |
| `needs_info` | Falta información en `input`; `output.missing_info` |
| `failed` | Error controlado; ver `error` |

`rejected` **no lo emite AG-PUB**: es exclusivo de AG-AUD.

### 2.2 `output.publicacion.estado`

| Valor | Efecto externo | Evidencia |
|---|---|---|
| `PUBLICADO` | Sí, en Instagram | `instagram_media_id`, `permalink` |
| `SIMULADO` | No | Validaciones + `publication_id` |
| `SUPRIMIDO_DUPLICADO` | No (ya existía) | `duplicate_of`, enlace existente |

### 2.3 `warnings`

Objetos, no strings:

```json
{"code": "ALT_TEXT_MISSING", "severity": "info", "message": "...", "details": {}}
```

Códigos completos en `docs/01`, sección 7.4. El Orquestador puede ignorarlos o mostrarlos,
pero **no cambian el resultado**.

### 2.4 `error`

```json
{
  "code": "EXTERNAL_API_ERROR",
  "message": "Token de Instagram inválido, vencido o sin permisos...",
  "retryable": false,
  "details": {"reason": "instagram_api_error", "ig_code": 190, "http_status": 400}
}
```

Códigos: `TIMEOUT`, `INVALID_INPUT`, `DATA_NOT_FOUND`, `LLM_ERROR`,
`EXTERNAL_API_ERROR`, `INTERNAL_ERROR` (extensión AG-PUB para fallas internas de
persistencia).

---

## 3. HTTP

| Situación | HTTP | Cuerpo |
|---|---|---|
| Resultado de dominio (`completed`, `needs_info`, `failed`) | **200** | Sobre del contrato |
| Falla interna no controlada | 200 | Sobre con `INTERNAL_ERROR` (el contrato siempre lee `status`) |
| Endpoint admin sin clave | 401 | `{"detail": "..."}` |
| Admin deshabilitado | 503 | `{"detail": "..."}` |
| `GET /webhook/ag-pub/health` degradado | 200 | Estado con `status: "degraded"` |

**¿Por qué 200 en errores de dominio?** Porque el contrato define `status` y `error`
dentro del cuerpo; así el Orquestador siempre puede registrar la respuesta sin depender
de códigos HTTP de herramientas de bajo nivel. Los códigos 4xx/5xx se reservan para
problemas de infraestructura o autenticación.

---

## 4. Hash canónico del contenido (obligatorio congelar en A2)

### 4.1 Definición

```
payload = {
  "asset_url":  asset_url.strip(),
  "caption":    normalizar(caption),
  "alt_text":   normalizar(alt_text)
}
si asset_sha256 está presente:
  payload["asset_sha256"] = asset_sha256 en minúsculas, sin prefijo

content_hash = "sha256:" + SHA256(
    JSON(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    codificado en UTF-8
)
```

### 4.2 Normalización de texto

1. Unicode **NFC**.
2. `\r\n` y `\r` → `\n`.
3. Eliminar espacios al final de cada línea.
4. Eliminar espacios al inicio y al final del texto completo.

### 4.3 Ejemplo

```
caption = "Hola\r\nMundo   "  →  "Hola\nMundo"
```

### 4.4 Implementación de referencia

- Python: `ag_pub/hashing.py` (`compute_content_hash`).
- HTTP: `POST /v1/tools/content-hash`.

```bash
curl -X POST http://127.0.0.1:8000/v1/tools/content-hash \
  -H "Content-Type: application/json" \
  -d '{"asset_url":"https://cdn/x.jpg","caption":"Hola #marca","alt_text":"texto"}'
```

```json
{
  "algorithm": "sha256",
  "content_hash": "sha256:...",
  "canonical_payload": {
    "asset_url": "https://cdn/x.jpg",
    "caption": "Hola #marca",
    "alt_text": "texto"
  },
  "normalization": {
    "unicode": "NFC",
    "line_endings": "CRLF/CR -> LF",
    "trailing_spaces": "eliminados por línea",
    "outer_whitespace": "eliminado",
    "json": "sort_keys=true, separators=(',', ':'), UTF-8"
  }
}
```

> **Propuesta para A2:** este endpoint es la **referencia única**. AG-AUD y AG-COP deben
> usarlo (o replicar exactamente el algoritmo) para calcular el hash que enviarán.

### 4.5 Por qué incluir `asset_url` y `asset_sha256`
- `asset_url`: evita aprobar una imagen y publicar otra.
- `asset_sha256`: detecta que el archivo en esa URL cambió después de la auditoría
  (defensa anti-tampering). Es opcional porque no todos los equipos lo generan, pero se
  recomienda.

> **Vector oficial para AG-AUD:** `docs/10_ACUERDOS_INTEGRACION.md`, sección 3.2.
> La prueba que lo bloquea es `tests/test_hashing.py::test_ag_aud_reference_vector`.

---

## 5. Registro de aprobaciones (anexo necesario)

El contrato base dice que AG-PUB recibe `approval_id` y `content_hash`, pero no define un
servicio donde consultarlos. Sin eso, `approval_id` sería un texto no verificable.
AG-PUB soporta dos modos.

### 5.1 Modo local (por defecto, recomendado para la sección)

AG-PUB expone:

```http
POST /v1/approvals
X-Admin-Key: <clave>
Content-Type: application/json
```

```json
{
  "approval_id": "APR-0007",
  "execution_id": "EXE-0007",
  "business_profile_id": "BP-001",
  "verdict": "APROBADO",
  "score": 94,
  "content_hash": "sha256:...",
  "asset_url": "https://cdn.cliente.com/pieza.jpg",
  "caption": "Texto final...",
  "alt_text": "Descripción...",
  "asset_sha256": null,
  "audit_agent_id": "AG-AUD",
  "audit_agent_version": "1.0.0",
  "approved_at": "2026-01-15T10:30:00-04:00",
  "expires_at": "2026-01-16T10:30:00-04:00"
}
```

Respuesta:

```json
{"created": true, "approval": { "...": "..." }}
```

Controles:
- AG-PUB **recalcula** el hash y rechaza (`422`) si no corresponde al contenido.
- Un `approval_id` es inmutable: si ya existe con otro hash/ejecución → `409`.
- `expires_at` es opcional; si falta, se usa `approved_at + AG_PUB_APPROVAL_TTL_HOURS`.

**Quién llama:** el Orquestador (o AG-AUD) justo después de recibir la aprobación, antes
de invocar a AG-PUB. Es una llamada administrativa de una sola vez.

### 5.2 Modo remoto (si AG-AUD expone consulta)

```http
GET {AG_AUD_BASE_URL}/approvals/{approval_id}
```

Respuesta esperada (mismos campos que 5.1):

```json
{
  "approval_id": "APR-0007",
  "execution_id": "EXE-0007",
  "business_profile_id": "BP-001",
  "verdict": "APROBADO",
  "score": 94,
  "content_hash": "sha256:...",
  "asset_url": "https://...",
  "caption": "...",
  "alt_text": "...",
  "approved_at": "...",
  "expires_at": "..."
}
```

- `404` → `DATA_NOT_FOUND`.
- `5xx`/timeout → `EXTERNAL_API_ERROR`/`TIMEOUT` reintentable.
- Respuesta inválida → `EXTERNAL_API_ERROR` (no se publica).
- AG-PUB cachea una copia local para evidencia.

### 5.3 Propuesta de acuerdo para A2 (texto para el acta)

> AG-PUB verificará `approval_id` y `content_hash` contra un registro de aprobaciones.
> La sección acuerda que AG-AUD (o el Orquestador) registrará cada aprobación mediante
> `POST /v1/approvals` de AG-PUB, o que AG-AUD expondrá `GET /approvals/{id}` con el
> esquema del anexo. El `content_hash` se calculará con el algoritmo canónico de AG-PUB
> (`POST /v1/tools/content-hash`). Sin aprobación vigente y hash coincidente, AG-PUB no
> publica.

---

## 6. Idempotencia

### 6.1 Clave

- Si el Orquestador envía `idempotency_key`, se usa esa (hasheada) como clave.
- Si no, se calcula:

```
IDK = SHA256(agent_id | execution_id | iteration | approval_id |
             content_hash | modo | asset_url)
```

### 6.2 Comportamiento

| Caso | Respuesta |
|---|---|
| Misma clave, misma solicitud | Respuesta guardada + warning `IDEMPOTENT_REPLAY` + `meta.idempotent_replay=true` |
| Misma aprobación, nueva clave, ya `PUBLICADO` | `SUPRIMIDO_DUPLICADO` + enlace existente |
| Misma aprobación, estado `EN_PROCESO` | `failed` + `manual_check_required` |
| Mismo contenido, otra aprobación | Según `AG_PUB_DUPLICATE_CONTENT_POLICY` |
| `dry_run` repetido | Replay o nueva simulación; nunca publica |

### 6.3 Política de contenido duplicado

| Valor | Comportamiento |
|---|---|
| `warn` (default) | Publica + warning `DUPLICATE_CONTENT_DETECTED` |
| `block` | No publica; devuelve la evidencia existente como `SUPRIMIDO_DUPLICADO` |
| `ignore` | No comprueba contenido repetido |

`allow_duplicate_content=true` en el input fuerza la publicación (si la aprobación es
válida).

---

## 7. Vigencia

- `expires_at` manda si existe.
- Si no, `approved_at + AG_PUB_APPROVAL_TTL_HOURS` (24 h por defecto).
- Se tolera un desfase de reloj de 5 minutos (`AG_PUB_CLOCK_SKEW_SECONDS`).
- Aprobación vencida → `INVALID_INPUT` con `details.reason=approval_expired`.
- Si vence en menos de 2 h → warning `APPROVAL_EXPIRING_SOON` (no bloquea).

---

## 8. Versionado

- Campo `contract_version` en request y response.
- AG-PUB acepta `1.0` por defecto (`AG_PUB_SUPPORTED_CONTRACT_VERSIONS=1.0`).
- Agregar campos opcionales **no** requiere cambiar versión (los esquemas permiten
  `additionalProperties`).
- Eliminar/renombrar un campo obligatorio **sí** requiere `2.0` y acuerdo de la sección.
- El `agent_version` de AG-PUB se reporta en `/webhook/ag-pub/health`, `/metadata` y `meta`.

---

## 9. Compatibilidad y errores de integración típicos

| Síntoma | Causa probable | Solución |
|---|---|---|
| `DATA_NOT_FOUND` con `approval_id` correcto | No se registró la aprobación | Llamar `POST /v1/approvals` o activar modo remoto |
| `content_hash_mismatch` | AG-AUD usó otra normalización/orden | Usar `/v1/tools/content-hash` |
| `approval_execution_mismatch` | Se reutilizó una aprobación de otra ejecución | Emitir nueva aprobación |
| `approved_content_changed` | El Orquestador modificó el caption después de auditar | Reauditar |
| `INVALID_INPUT` por hashtags | Se enviaron 31+ | Ajustar a ≤ 30 |
| `EXTERNAL_API_ERROR` 190 | Token vencido | Renovar token |
| `EXTERNAL_API_ERROR` 9004 | Instagram no puede descargar la imagen | URL pública HTTPS/JPEG |
| `TIMEOUT` en `media_publish` | Red incierta | Revisar Instagram antes de reintentar |

---

## 10. Archivos de esquema

| Archivo | Contenido |
|---|---|
| `contracts/invoke_request.v1.schema.json` | Request completo |
| `contracts/invoke_response.v1.schema.json` | Response completo |
| `contracts/approval.v1.schema.json` | Registro de aprobación |
| `examples/request_dry_run.json` | Ejemplo listo para curl |
| `examples/response_completed.json` | Respuesta real de `dry_run` |
| `examples/response_needs_info.json` | Respuesta de faltantes (`missing_info`) |
| `examples/response_failed.json` | Respuesta de error controlado |
| `examples/response_mock.json` | Respuesta del endpoint mock |
| `examples/approval_register.json` | Aprobación de ejemplo |
