# 10 · Acuerdos de integración de la Fase 1

**Agente:** AG-PUB · Sección 01 · Equipo 07  
**Versión del agente:** 1.0.0 · **Contrato:** 1.0  
**Estado:** propuesta cerrada por AG-PUB para el acta de la sección (2026-12-06).  
**Implementación:** 97 pruebas automatizadas en verde; mock y `dry_run` verificados.  
**Pendiente:** confirmación de AG-AUD, AG-BOR y AG-ORQ en la sesión A2.

Este documento resume las decisiones que AG-PUB necesita que queden fijas para que el
flujo completo no falle al integrar. No reemplaza el contrato del enunciado: lo precisa.

---

## 1. Rutas oficiales

| Método | Ruta | Uso |
|---|---|---|
| `POST` | `/webhook/ag-pub/invoke` | Invocación real del agente |
| `GET` | `/webhook/ag-pub/health` | Health check (UptimeRobot / Orquestador) |
| `POST` | `/webhook/ag-pub-mock/invoke` | Mock sin efectos externos |
| `POST` | `/invoke` | Alias de compatibilidad |
| `GET` | `/health` | Alias de compatibilidad |

Todas las respuestas del contrato usan **HTTP 200** y el resultado va en `status`
(`completed`, `needs_info`, `failed`; `rejected` no lo emite AG-PUB).

---

## 2. Nombres y sobre

- `snake_case` en todos los campos.
- El interruptor de pruebas va **dentro de `input`** como `modo`: `"real"` o `"dry_run"`.
- `modo` es **obligatorio**. Se acepta `mode` como alias de compatibilidad, pero el
  contrato oficial usa `modo`.
- Si faltan datos, la respuesta es `status="needs_info"` y
  `output.missing_info=["input.campo", ...]`.
- `agent_id` debe ser `"AG-PUB"`.
- `contract_version` debe ser `"1.0"`.
- Fechas en ISO-8601 con zona **-04:00** (Venezuela). Ejemplo:
  `2026-12-06T10:15:30.123-04:00`.

---

## 3. Fórmula de `content_hash` (para AG-AUD y AG-ORQ)

### 3.1 Algoritmo

```
payload = {
  "asset_url":  asset_url.strip(),
  "caption":    normalizar(caption),
  "alt_text":   normalizar(alt_text)
}
si asset_sha256 está presente:
  payload["asset_sha256"] = asset_sha256 en minúsculas, sin prefijo "sha256:"

content_hash = "sha256:" + SHA256(
    JSON(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    codificado en UTF-8
)
```

Normalización de texto:

1. Unicode **NFC**.
2. `\r\n` y `\r` → `\n`.
3. Eliminar espacios al final de cada línea.
4. Eliminar espacios al inicio/fin del texto completo.

### 3.2 Vector de prueba oficial

Entrada:

```json
{
  "asset_url": "https://cdn.example.com/promo.jpg",
  "caption": "Liquidación 20% OFF\n#RetailVenture",
  "alt_text": "Pieza gráfica con la promoción"
}
```

JSON canónico exacto (una línea, sin espacios extra):

```json
{"alt_text":"Pieza gráfica con la promoción","asset_url":"https://cdn.example.com/promo.jpg","caption":"Liquidación 20% OFF\n#RetailVenture"}
```

Resultado esperado:

```text
sha256:8fa978782eae34e0872bb8f13f4666029ce0d8a67268244be8e05f67bac82665
```

Si AG-AUD obtiene otro valor, la normalización o el orden de claves no coinciden. La
referencia ejecutable es `POST /v1/tools/content-hash` y `ag_pub/hashing.py`; la prueba
automatizada es `tests/test_hashing.py::test_ag_aud_reference_vector`.

> **Recomendación:** mantener esta fórmula (cubre caption, alt, URL y opcionalmente el
> binario). Una fórmula de solo `asset_url + caption` es más simple en n8n, pero no cubre
> el texto alternativo ni detecta el cambio de archivo.

---

## 4. Acuerdo de `asset_url` con AG-BOR (Equipo 01)

AG-BOR debe entregar una URL que cumpla **todo** esto:

| Requisito | Valor |
|---|---|
| Esquema | `https://` |
| Tipo de archivo | JPEG real (no PNG renombrado) |
| Acceso | Público, sin login, sin cookies, sin tokens en la URL |
| Redirecciones | Evitar páginas intermedias; idealmente URL directa al `.jpg` |
| Proporción | `1:1` o `4:5` (0.8 a 1.0 de ancho/alto) |
| Ancho | 320–1440 px |
| Alto | 320–1800 px |
| Peso | ≤ 8 MB |
| Puerto | 443 (estándar) |
| Host | Público (no localhost, no IP privada) |

Validación antes de integrar:

```bash
python scripts/check_asset.py "https://URL-DE-AG-BOR/pieza.jpg"
```

Debe devolver `format: "JPEG"`, dimensiones válidas y `sha256`. Si AG-BOR entrega un
enlace de Google Drive, Dropbox, Imgur con página HTML o un PNG, AG-PUB lo rechazará.

**Ejemplo de respuesta que debe dar AG-BOR al equipo:**

```json
{
  "asset_url": "https://cdn.cliente.com/piezas/2026-12-06-promo.jpg",
  "formato": "JPEG",
  "dimensiones": "1080x1350",
  "peso_bytes": 245000,
  "asset_sha256": "…"
}
```

---

## 5. Flujo de `approval_id` con AG-AUD y AG-ORQ

AG-PUB no publica con un `approval_id` “de palabra”: necesita verificar la aprobación.
Hay dos mecanismos soportados.

### 5.1 Opción recomendada: registro local

Secuencia:

1. AG-AUD aprueba y devuelve `approval_id`, `content_hash` y el snapshot del contenido.
2. AG-ORQ (o AG-AUD) llama una vez:

```http
POST /v1/approvals
X-Admin-Key: <AG_PUB_ADMIN_API_KEY>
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
  "asset_url": "https://cdn.example.com/promo.jpg",
  "caption": "Liquidación 20% OFF\n#RetailVenture",
  "alt_text": "Pieza gráfica con la promoción",
  "asset_sha256": null,
  "approved_at": "2026-12-06T10:00:00-04:00",
  "expires_at": "2026-12-07T10:00:00-04:00"
}
```

3. AG-ORQ invoca `POST /webhook/ag-pub/invoke` con el mismo `approval_id` y
   `content_hash`.

AG-PUB valida: veredicto, ejecución, perfil, snapshot, vigencia y hash. Si algo no
coincide, no publica.

### 5.2 Opción remota

Si AG-AUD prefiere exponer la consulta:

```http
GET {AG_AUD_BASE_URL}/approvals/{approval_id}
```

Debe devolver el mismo esquema. AG-PUB cachea una copia local para la evidencia.

### 5.3 Lo que NO se acepta

Validar únicamente que `approval_id` venga como texto, sin comprobar que exista, sería
un control decorativo. Si la sección elige esa vía, AG-PUB no puede garantizar el
principio “sin aprobación no hay publicación”.

---

## 6. Mock

`POST /webhook/ag-pub-mock/invoke` devuelve **siempre**:

- `estado: "SIMULADO"`;
- `instagram_media_id: null`;
- `permalink: null`;
- `modo: "dry_run"`;
- warning `MOCK_ENDPOINT` y, si se pidió `real`, `MOCK_FORCED_DRY_RUN`.

El mock sirve para que el Orquestador pruebe el contrato sin credenciales; no simula una
publicación real con IDs falsos que puedan confundir la trazabilidad.

---

## 7. Idempotencia

- `approval_id` produce como máximo **una publicación real**.
- Un reintento con la misma `idempotency_key` devuelve la respuesta guardada.
- Un `dry_run` no bloquea una publicación real posterior.
- El índice único de la base es el backstop ante concurrencia.

---

## 8. Tiempo de respuesta (para el timeout del Orquestador)

| Escenario | Referencia |
|---|---|
| `dry_run` con asset público | ~2–5 s (depende de la descarga del asset) |
| `real` con Graph API | ~5–20 s + tiempo de procesamiento de Instagram |
| Error de token/URL | < 2 s |

**Pendiente:** medir con la URL real de AG-BOR y la cuenta de Instagram, y reportar el
valor al Orquestador. Recomendación inicial de timeout: **60 s**.

---

## 9. Decisiones pendientes de confirmación

| Tema | Propuesta AG-PUB | Responsable |
|---|---|---|
| `modo` obligatorio | Sí, con alias `mode` | AG-ORQ |
| Fórmula de hash | JSON canónico de la sección 3 | AG-AUD |
| Registro de aprobación | Local (`POST /v1/approvals`) | AG-AUD + AG-ORQ |
| Formato de asset | HTTPS directo JPEG 1:1/4:5 | AG-BOR |
| Mock sin IDs | Sí, siempre SIMULADO | AG-ORQ |
| Timeout | 60 s inicial, medir y ajustar | AG-ORQ |
| Variables de entorno | `AG_PUB_*` o genéricas (Fase 2) | AG-ORQ + infra |

Cuando estas filas se confirmen, copiarlas al acta de la sección y actualizar
`docs/04_CONTRATO_Y_ESQUEMAS.md` si cambia algo.
