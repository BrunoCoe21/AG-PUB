# AG-PUB · Publicador de Instagram

**Proyecto 02 · Retail Content Factory**  
**Sección 01 · Equipo 07** · Agente especialista **AG-PUB**

Agente que recibe contenido **ya aprobado** por el Auditor (AG-AUD), verifica que la
aprobación sea vigente y que el contenido no haya cambiado, valida la imagen contra los
límites de Instagram, publica mediante **Instagram Graph API** (o simula con `dry_run`) y
devuelve **evidencia verificable**: `instagram_media_id`, `permalink`, estado y traza
completa de la ejecución.

> **Principio del agente:** no crea ni corrige contenido. Es la última puerta de calidad
> antes de Instagram. Sin aprobación válida no hay publicación.

---

## 1. Estado del proyecto

| Componente | Estado |
|---|---|
| API `POST /webhook/ag-pub/invoke` + `GET /webhook/ag-pub/health` | ✅ implementada |
| Validación de aprobación (`approval_id` + `content_hash`) | ✅ implementada |
| Validación de imagen (HTTPS, JPEG, dimensiones, peso, hash) | ✅ implementada |
| Publicación Graph API (contenedor → publicar → permalink) | ✅ implementada, pendiente credenciales reales |
| Modo `dry_run` | ✅ implementado y probado |
| Idempotencia y supresión de duplicados | ✅ implementada |
| Persistencia y reconstrucción de ejecuciones | ✅ SQLite + vistas + endpoints |
| Matriz de pruebas automatizada | ✅ 97 pruebas |
| Documentación de defensa, contrato y modelo de datos | ✅ en `docs/` |
| Cuenta de Instagram real y token | ⏳ lo configura el equipo (ver `docs/07`) |
| Publicación real de ensayo | ⏳ pendiente de credenciales |

---

## 2. Inicio rápido (Windows / PowerShell)

Requisitos: **Python 3.11+**.

```powershell
cd Proyecto
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

copy .env.example .env
# Edite .env y cambie AG_PUB_ADMIN_API_KEY

python scripts\make_sample_image.py
python scripts\seed_demo.py

uvicorn ag_pub.asgi:app --reload
```

> La aprobación de demostración vence a las 24 h. Si necesita reiniciar la demo, borre
> `data/ag_pub.db` y vuelva a ejecutar `seed_demo.py`.

En otra terminal:

```powershell
python scripts\demo_invoke.py --modo dry_run
```

`dry_run` ejecuta **todas** las validaciones (incluida la descarga real de la imagen) pero
**no llama a Instagram**. No necesita token para esta prueba.

Linux/macOS:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python scripts/make_sample_image.py
python scripts/seed_demo.py
uvicorn ag_pub.asgi:app --reload
```

---

## 3. Endpoints

| Método | Ruta | Descripción | Auth |
|---|---|---|---|
| `POST` | `/webhook/ag-pub/invoke` | Punto de invocación del contrato v1.0 | — |
| `GET` | `/webhook/ag-pub/health` | Chequeo de estado (siempre `200`; estado en el cuerpo) | — |
| `POST` | `/webhook/ag-pub-mock/invoke` | Mock sin efectos externos | — |
| `GET` | `/metadata` | Ficha del agente para el registro del Orquestador | — |
| `POST` | `/v1/approvals` | Registra una aprobación de AG-AUD (modo local) | `X-Admin-Key` |
| `GET` | `/v1/approvals/{id}` | Consulta una aprobación registrada | `X-Admin-Key` |
| `GET` | `/v1/publications` | Lista publicaciones con filtros | `X-Admin-Key` |
| `GET` | `/v1/publications/{id}` | Evidencia de una publicación | `X-Admin-Key` |
| `GET` | `/v1/executions/{id}` | Reconstruye una ejecución (runs, publicaciones, intentos) | `X-Admin-Key` |
| `POST` | `/v1/tools/content-hash` | Calcula el hash canónico del contenido | — |

La clave administrativa se configura con `AG_PUB_ADMIN_API_KEY`. Si queda vacía, los
endpoints `/v1/*` se deshabilitan (`503`).

---

## 4. Ejemplo mínimo de invocación

```bash
curl -X POST http://127.0.0.1:8000/webhook/ag-pub/invoke \
  -H "Content-Type: application/json" \
  -d @examples/request_dry_run.json
```

Respuesta (resumida):

```json
{
  "contract_version": "1.0",
  "execution_id": "EXE-DEMO-001",
  "agent_id": "AG-PUB",
  "status": "completed",
  "output": {
    "publicacion": {
      "publication_id": "PUB-20261129140040-395DDA4D",
      "estado": "SIMULADO",
      "instagram_media_id": null,
      "permalink": null,
      "timestamp": "2026-11-29T10:00:40.136-04:00",
      "modo": "dry_run",
      "approval_id": "APR-DEMO-001",
      "content_hash": "sha256:e1ef9c43..."
    }
  },
  "warnings": [{"code": "DRY_RUN", "severity": "info", "message": "..."}],
  "error": null
}
```

El ejemplo completo está en `examples/request_dry_run.json` y
`examples/response_completed.json`.

---

## 5. Cómo funciona (resumen)

```
Orquestador
   │  POST /webhook/ag-pub/invoke (asset_url, caption, alt_text, approval_id, content_hash, modo)
   ▼
AG-PUB
   ├─ 1. Valida contrato y campos de contenido
   ├─ 2. Resuelve la aprobación de AG-AUD (registro local o remoto)
   ├─ 3. Recalcula el hash y compara: aprobación ↔ input ↔ contenido
   ├─ 4. Verifica vigencia, ejecución y perfil
   ├─ 5. Idempotencia y duplicados
   ├─ 6. Descarga y valida la imagen (HTTPS, JPEG, 320–1440 px, 4:5–1.91:1, ≤ 8 MB)
   ├─ 7. (Opcional) preflight con IA, solo advisory
   ├─ 8. Publica en Instagram (contenedor → estado FINISHED → media_publish → permalink)
   └─ 9. Persiste publicación + intentos + respuesta y devuelve evidencia
```

Detalle completo en **`docs/01_FICHA_AGENTE.md`** y **`docs/02_ARQUITECTURA.md`**.

---

## 6. Estructura del repositorio

```
Proyecto/
├── ag_pub/                 # Código del agente
│   ├── main.py             # API FastAPI (contrato, admin, trazas)
│   ├── asgi.py             # Punto de entrada uvicorn
│   ├── service.py          # Flujo: validar → aprobar → publicar → evidenciar
│   ├── models.py           # Esquemas Pydantic y errores de dominio
│   ├── hashing.py          # Hash canónico del contenido
│   ├── approvals.py        # Resolución de aprobaciones (local/remota)
│   ├── media.py            # Validación de imagen (HTTPS, JPEG, tamaño, hash)
│   ├── instagram.py        # Graph API + cliente mock + mapeo de errores
│   ├── security.py         # Anti-SSRF para asset_url
│   ├── repository.py       # Acceso a datos
│   ├── db.py               # Conexión SQLite
│   ├── ai_preflight.py     # Revisión IA opcional (advisory)
│   └── config.py           # Variables de entorno
├── sql/                    # Esquema, consultas y evidencias
├── contracts/              # JSON Schemas del contrato
├── examples/               # Request/response/aprobación de ejemplo
├── tests/                  # 97 pruebas automatizadas
├── scripts/                # Imagen demo, seed, invocación, validación
├── docs/                   # Ficha, arquitectura, datos, pruebas, defensa
├── samples/                # Imagen JPEG de demostración
└── data/                   # Base SQLite (no se versiona)
```

---

## 7. Pruebas

```bash
pytest -q
```

Resultado esperado: **97 passed**.

Cobertura por área:

- contrato, campos faltantes y errores de entrada;
- aprobación inexistente, rechazada, vencida, de otra ejecución/perfil;
- hash manipulado y contenido cambiado;
- imagen: formato, tamaño, dimensiones, aspecto, redirects, hash binario, URL privada;
- Graph API: token inválido, rate limit, timeout, contenedor en error, respuesta inválida;
- idempotencia, duplicados por aprobación y por contenido;
- prompt injection tratado como dato;
- preflight IA advisory (no bloquea);
- traza completa y ausencia de secretos en la base.

La matriz exigida por el enunciado está en **`docs/05_MATRIZ_PRUEBAS.md`** y
`docs/matriz_pruebas.csv`.

---

## 8. Base de datos

```bash
sqlite3 data/ag_pub.db ".tables"
sqlite3 data/ag_pub.db "SELECT * FROM v_publication_evidence;"
sqlite3 data/ag_pub.db < sql/queries.sql
```

Tablas: `agent_runs`, `approvals`, `publications`, `publication_attempts`,
`idempotency_keys`. Vistas: `v_publication_evidence`, `v_execution_summary`,
`v_publication_stats`, `v_failure_stats`.

Diseño y justificación en **`docs/03_MODELO_DATOS.md`**.

---

## 9. Publicación real en Instagram

Siga **`docs/07_GUIA_INSTAGRAM_META.md`**:

1. Cuenta profesional de Instagram + página de Facebook vinculada.
2. App de Meta con permisos `instagram_basic`, `instagram_content_publish`,
   `pages_show_list`, `pages_read_engagement`.
3. Obtener `IG_USER_ID` y token de acceso.
4. Completar `.env` (`AG_PUB_IG_USER_ID`, `AG_PUB_IG_ACCESS_TOKEN`).
5. Probar `dry_run`, luego `real`.

**Nunca** suba `.env` ni tokens al repositorio. El `.gitignore` ya los excluye.

---

## 10. Documentación

| Documento | Contenido |
|---|---|
| [`docs/00_ENTENDIMIENTO.md`](docs/00_ENTENDIMIENTO.md) | Qué pide el proyecto, rol del equipo, criterios de nota |
| [`docs/01_FICHA_AGENTE.md`](docs/01_FICHA_AGENTE.md) | Ficha INPUT → PROCESS → DATA → OUTPUT → NEXT AGENT |
| [`docs/02_ARQUITECTURA.md`](docs/02_ARQUITECTURA.md) | Componentes, secuencias, reemplazabilidad, despliegue |
| [`docs/03_MODELO_DATOS.md`](docs/03_MODELO_DATOS.md) | Fuentes, modelo, persistencia, consultas, trazabilidad |
| [`docs/04_CONTRATO_Y_ESQUEMAS.md`](docs/04_CONTRATO_Y_ESQUEMAS.md) | Contrato, hash canónico, aprobaciones, idempotencia |
| [`docs/05_MATRIZ_PRUEBAS.md`](docs/05_MATRIZ_PRUEBAS.md) | Casos, entradas, resultados esperados/obtenidos |
| [`docs/06_BITACORA_IA.md`](docs/06_BITACORA_IA.md) | Bitácora y validación técnica del uso de IA |
| [`docs/07_GUIA_INSTAGRAM_META.md`](docs/07_GUIA_INSTAGRAM_META.md) | Configuración de Meta/Instagram paso a paso |
| [`docs/08_DEFENSA.md`](docs/08_DEFENSA.md) | Guion de 10 minutos, demo y preguntas |
| [`docs/09_TAREAS_POR_PARTE.md`](docs/09_TAREAS_POR_PARTE.md) | Checklist de construcción por partes y orden de estudio |
| [`docs/10_ACUERDOS_INTEGRACION.md`](docs/10_ACUERDOS_INTEGRACION.md) | Rutas, `modo`, hash oficial, asset URL y flujo de aprobación |
| [`docs/11_DESPLIEGUE_RENDER.md`](docs/11_DESPLIEGUE_RENDER.md) | Dockerfile, Render, variables de entorno y limitaciones de SQLite |
| [`docs/12_GUIA_DEMO_CORREGIDA.md`](docs/12_GUIA_DEMO_CORREGIDA.md) | Guía de demo corregida, probada en local y lista para Render |
| [`PLAN_TRABAJO.md`](PLAN_TRABAJO.md) | Fases, tareas, roles, entregables y riesgos |

---

## 11. Docker y Render

El repositorio incluye `Dockerfile` y `.dockerignore`.

```bash
docker build -t ag-pub:local .
docker run --rm -p 8000:8000 --env-file .env ag-pub:local
```

Verificar:

```bash
curl http://127.0.0.1:8000/webhook/ag-pub/health
```

Para desplegar en Render, siga **`docs/11_DESPLIEGUE_RENDER.md`**. Antes de publicar,
tenga en cuenta que Render free usa disco efímero: SQLite pierde los datos al reiniciar.
La migración a Neon PostgreSQL es la Fase 2.2.

---

## 12. Seguridad

- Tokens solo en `.env` / variables de entorno; nunca en código, logs ni respuestas.
- `asset_url` debe ser HTTPS pública; se bloquean IPs privadas, loopback y puertos no
  estándar (anti-SSRF).
- La aprobación es inmutable y está ligada a `execution_id`, perfil y hash.
- Una aprobación produce como máximo **una** publicación real (índice único parcial).
- El texto del usuario/caption es **dato**, no instrucción: no puede saltarse la auditoría.
- En desarrollo se usa `dry_run`; las publicaciones reales se reservan para ensayo/defensa.

---

## 13. Convención de entrega

```
Sec01_Equipo07_AG-PUB_Ficha.pdf
Sec01_Equipo07_AG-PUB_Codigo.zip
Sec01_Equipo07_AG-PUB_Pruebas.xlsx
Sec01_Equipo07_AG-PUB_BitacoraIA.pdf
Sec01_Equipo07_AG-PUB_Defensa.pptx
```

Ver `PLAN_TRABAJO.md` para el checklist de cierre.
