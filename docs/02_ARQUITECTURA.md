# 02 · Arquitectura y decisiones técnicas

## 1. Vista de componentes

```mermaid
flowchart TB
    subgraph API["Capa API · FastAPI"]
        INV["POST /webhook/ag-pub/invoke"]
        HEALTH["GET /webhook/ag-pub/health"]
        ADMIN["/v1/approvals · /v1/publications · /v1/executions"]
        TOOLS["POST /v1/tools/content-hash"]
    end

    subgraph CORE["Núcleo · PublisherService"]
        V1[Validar contrato]
        V2[Validar contenido]
        V3[Validar aprobación]
        V4[Idempotencia/duplicados]
        V5[Validar asset]
        V6[Preflight IA opcional]
        V7[Publicar/simular]
        V8[Persistir evidencia]
    end

    subgraph PORTS["Adaptadores"]
        APPROV["ApprovalResolver<br/>local | remoto"]
        MEDIA["MediaInspector<br/>HTTP + Pillow"]
        IG["InstagramPublisher<br/>Graph | Mock"]
        AI["AiPreflight<br/>Null | LLM"]
    end

    subgraph DATA["Persistencia"]
        REPO[Repository]
        DB[(SQLite<br/>WAL)]
    end

    INV --> CORE
    CORE --> PORTS
    CORE --> REPO --> DB
    ADMIN --> REPO
    TOOLS --> CORE
    HEALTH --> DB
```

**Estilo:** monolito modular con puertos/adaptadores. Un solo proceso, cero servicios
externos obligatorios (salvo Instagram y, opcionalmente, el LLM). Esto facilita la demo
y la defensa, y a la vez permite sustituir piezas sin tocar el flujo.

| Capa | Archivos | Responsabilidad |
|---|---|---|
| API | `main.py`, `asgi.py` | Contrato HTTP, auth admin, validación de esquema, manejo de errores |
| Orquestación interna | `service.py` | Secuencia de controles, decisiones, persistencia del resultado |
| Dominio | `models.py`, `hashing.py`, `security.py` | Modelos, errores, hash canónico, anti-SSRF |
| Puertos/adaptadores | `instagram.py`, `media.py`, `approvals.py`, `ai_preflight.py` | Integraciones reemplazables |
| Datos | `db.py`, `repository.py`, `sql/` | Conexión, SQL, vistas, evidencias |
| Config | `config.py` | Variables de entorno y valores por defecto |

---

## 2. Flujo feliz (modo real)

```mermaid
sequenceDiagram
    autonumber
    participant O as AG-ORQ
    participant P as AG-PUB
    participant A as AG-AUD (registro)
    participant M as asset_url
    participant I as Instagram
    participant D as SQLite

    O->>P: POST /webhook/ag-pub/invoke (approval_id, hash, asset, caption, modo=real)
    P->>D: INSERT agent_runs (in_progress)
    P->>P: validar contrato + contenido
    P->>A: resolver approval_id
    A-->>P: aprobación (APROBADO, hash, snapshot, vigencia)
    P->>P: recalcular hash y comparar
    P->>D: consultar idempotencia/duplicados
    P->>M: GET asset (HTTPS, JPEG)
    M-->>P: bytes + dimensiones + sha256
    P->>D: INSERT publications (EN_PROCESO)
    P->>I: POST /{ig}/media (image_url, caption, alt_text)
    I-->>P: container_id
    loop hasta FINISHED (máx. 60 s)
        P->>I: GET /{container_id}?fields=status_code
    end
    P->>I: POST /{ig}/media_publish (creation_id)
    I-->>P: media_id
    P->>I: GET /{media_id}?fields=permalink
    I-->>P: permalink
    P->>D: UPDATE publications (PUBLICADO, media_id, permalink)
    P->>D: INSERT attempts + finish_run + idempotency
    P-->>O: 200 completed + evidencia + data_sources
```

### Variantes

| Caso | Diferencia |
|---|---|
| `dry_run` | No se llama a Instagram; `estado=SIMULADO`, `simulado=true` |
| Replay idempotente | Se devuelve la respuesta guardada; `meta.idempotent_replay=true` |
| Duplicado | Se devuelve la publicación existente como `SUPRIMIDO_DUPLICADO` |
| Error de Instagram | Se actualiza `publications=FALLIDO`, se registra el intento y se responde `failed` |
| Aprobación inválida | Falla antes de descargar la imagen y antes de crear publicación |

---

## 3. Máquina de estados

```mermaid
stateDiagram-v2
    [*] --> EN_PROCESO: aprobación válida + asset válido
    EN_PROCESO --> PUBLICADO: media_publish OK
    EN_PROCESO --> SIMULADO: dry_run OK
    EN_PROCESO --> FALLIDO: error de Instagram / timeout
    PUBLICADO --> [*]
    SIMULADO --> [*]
    FALLIDO --> [*]
    [*] --> SUPRIMIDO_DUPLICADO: ya existía
    SUPRIMIDO_DUPLICADO --> [*]
```

La fila se crea en `EN_PROCESO` **antes** de llamar a Instagram. Si el proceso muere
durante `media_publish`, la aprobación queda “en proceso” y un reintento se bloquea con
`manual_check_required`; nunca se publica a ciegas.

---

## 4. Puertos y adaptadores (reemplazabilidad)

### 4.1 Instagram

```python
class InstagramPublisher(Protocol):
    def publish(image_url, caption, alt_text) -> InstagramPublishResult: ...
```

| Adaptador | Uso |
|---|---|
| `GraphInstagramClient` | Producción: Graph API real |
| `MockInstagramClient` | Pruebas y demos sin credenciales |

Se elige con `AG_PUB_INSTAGRAM_ADAPTER=graph|mock`. El flujo no cambia.

**F10 (sustitución de agente):** el Orquestador puede apuntar a otra implementación de
AG-PUB cambiando su registro (endpoint/versión). AG-PUB, a su vez, puede cambiar su
adaptador de Instagram sin afectar a los demás agentes.

### 4.2 Aprobaciones

| Adaptador | Uso |
|---|---|
| `local` | AG-PUB guarda las aprobaciones recibidas por `POST /v1/approvals` |
| `remote` | Consulta `GET {AG_AUD_BASE_URL}/approvals/{id}` |
| `(cache)` | En remoto se guarda una copia local para evidencia y FK |

### 4.3 Asset

`HttpMediaInspector` usa `httpx` + `Pillow`. En pruebas se inyecta un inspector falso
para no depender de Internet.

### 4.4 IA

`NullPreflight` (por defecto) y `LlmPreflight` (OpenAI-compatible). Es un extra
advisory; el flujo funciona sin IA.

---

## 5. Contrato y validación

- **Entrada:** Pydantic `InvokeRequest` + `PublishInput`, con `extra="allow"` para no
  romper si la sección agrega campos.
- **Salida:** diccionario con los campos del contrato + `meta`. Los JSON Schema están en
  `contracts/`.
- **Campos faltantes en `input`:** `needs_info` (no es un error del servidor).
- **Resto de inválidos:** `failed / INVALID_INPUT`.
- **HTTP:** todas las respuestas de dominio son `200` con `status` en el cuerpo (así el
  Orquestador siempre puede leer el contrato). Solo hay `401/503` en admin y `500` en
  fallas internas no controladas.

---

## 6. Datos y transacciones

- SQLite con `isolation_level=None` (autocommit) y escrituras cortas.
- `PRAGMA foreign_keys=ON`, `busy_timeout=10s`, `journal_mode=WAL`.
- La publicación se crea antes de la llamada externa; se actualiza al final.
- La respuesta se guarda completa en `agent_runs.response_json`.
- La idempotencia se guarda solo para respuestas `completed` (los fallos se pueden
  reintentar).
- Un fallo al persistir **después** de publicar no cambia el resultado a `failed`; se
  devuelve `completed` con warning `PERSISTENCE_DEGRADED` para evitar duplicados.

---

## 7. Concurrencia e idempotencia

| Mecanismo | Alcance |
|---|---|
| Índice único parcial `(approval_id, mode) WHERE estado IN ('EN_PROCESO','PUBLICADO')` | Una aprobación → una publicación activa por modo |
| `idempotency_keys` | Reintento exacto devuelve la misma respuesta |
| Estado `EN_PROCESO` | Bloquea reintentos si el proceso murió a mitad de publicación |
| `UNIQUE` en claves | Evita carreras a nivel de base |

SQLite serializa escrituras; para varias instancias se recomienda PostgreSQL y una
restricción única equivalente.

---

## 8. Seguridad por capas

```text
Borde        → API key para admin, límites de tamaño, JSON estricto
Contenido    → aprobación + hash + snapshot (no se confía en el cliente)
Red          → HTTPS, anti-SSRF, puerto estándar, redirects revalidados
Secretos     → variables de entorno, nunca persistidos
Operación    → dry_run por defecto en desarrollo, logs sin tokens
Datos        → aprobaciones inmutables, trazas append-only
```

---

## 9. Despliegue

### Local (recomendado para la defensa)

```bash
python -m venv .venv
pip install -r requirements.txt
cp .env.example .env
uvicorn ag_pub.asgi:app --host 0.0.0.0 --port 8000
```

### Docker (opcional)

El proyecto no incluye Dockerfile para mantener la entrega simple, pero el servicio es
compatible:

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "ag_pub.asgi:app", "--host", "0.0.0.0", "--port", "8000"]
```

> En producción: Postgres, gestor de secretos, HTTPS detrás de un proxy y límites de
> rate del lado del Orquestador.

### Variables imprescindibles

| Variable | Uso |
|---|---|
| `AG_PUB_DATABASE_PATH` | Ruta de SQLite |
| `AG_PUB_ADMIN_API_KEY` | Protege endpoints de evidencias/aprobaciones |
| `AG_PUB_IG_USER_ID` / `AG_PUB_IG_ACCESS_TOKEN` | Publicación real |
| `AG_PUB_APPROVAL_VERIFY_MODE` | `local` o `remote` |
| `AG_PUB_INSTAGRAM_ADAPTER` | `graph` o `mock` |

Lista completa en `.env.example`.

---

## 10. Decisiones y trade-offs

| Decisión | Alternativa | Por qué elegimos esta |
|---|---|---|
| FastAPI | n8n/Make | Código explícito, validación tipada, fácil de testear y explicar |
| SQLite + SQL | ORM + Postgres | Visible para la defensa, cero instalación; migrable |
| Hash canónico propio | Confiar en el `content_hash` del cliente | El cliente podría equivocarse o mentir |
| Registro de aprobaciones | Solo `approval_id` | Sin registro no hay verificación posible |
| Preflight IA opcional | Auditoría con LLM en AG-PUB | El auditor es AG-AUD; duplicar IA añade riesgo |
| `media_publish` sin retry | Retry automático | Evita duplicados; la API no es idempotente aquí |
| Respuestas 200 con `status` | 4xx/5xx | El contrato define estados; el Orquestador lee el cuerpo |
| Guardar snapshot de aprobación | Guardar solo el ID | Permite comparar y reconstruir la evidencia |

---

## 11. Observabilidad

- Logs de aplicación con nivel configurable (`AG_PUB_LOG_LEVEL`).
- `run_id` y `execution_id` en la respuesta y en la base.
- Intentos por etapa con duración y `http_status`/`ig_code`.
- Vistas SQL para fallas, duraciones y publicaciones por perfil.
- `GET /webhook/ag-pub/health` verifica la base; `instagram_configured` avisa si faltan credenciales.

---

## 12. Pruebas de arquitectura

| Prueba | Qué demuestra |
|---|---|
| 97 tests automatizados | Contrato, datos, errores, idempotencia, seguridad |
| Adaptador mock | El flujo real se prueba sin publicar |
| `dry_run` | Todas las validaciones sin efectos externos |
| Inyección de fallas de Graph | Mapeo correcto de errores y persistencia |
| Reconstrucción por `/v1/executions/{id}` | Trazabilidad de extremo a extremo |
| Búsqueda de secretos en la traza | Los tokens no se filtran |

---

## 13. Diagrama de despliegue para la defensa

```text
┌──────────────────────┐        HTTPS         ┌──────────────────────────┐
│ WhatsApp / Docente   │ ───────────────────► │ AG-ORQ (equipo 03)       │
└──────────────────────┘                      │  - WhatsApp channel      │
                                              │  - registro de agentes   │
                                              └───────────┬──────────────┘
                                                          │ POST /webhook/ag-pub/invoke
                                                          ▼
                                              ┌──────────────────────────┐
                                              │ AG-PUB :8000             │
                                              │ FastAPI + SQLite         │
                                              │ .env con token           │
                                              └───────────┬──────────────┘
                                                          │ Graph API
                                                          ▼
                                              ┌──────────────────────────┐
                                              │ Instagram profesional    │
                                              │ @cuenta_demostracion     │
                                              └──────────────────────────┘
```

Todo corre en la máquina del equipo o en una VM pequeña; no se requieren servicios de
pago salvo la cuenta de Instagram y, opcionalmente, el LLM.
