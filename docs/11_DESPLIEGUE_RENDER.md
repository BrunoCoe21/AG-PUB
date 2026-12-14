# 11 · Despliegue en Render con Docker

Este documento cubre la **Fase 2.1**: contenerización y despliegue del agente en Render.
El `Dockerfile` y `.dockerignore` ya están en la raíz del repositorio.

> **Importante sobre la base de datos:** el código soporta SQLite y PostgreSQL/Neon.
> Si `DATABASE_URL` está configurada, tiene prioridad; si no, usa
> `AG_PUB_DATABASE_PATH` (SQLite). Render en plan gratuito usa disco efímero, por lo que
> SQLite pierde los datos en cada reinicio. Para una demo estable use Neon.

---

## 1. Probar la imagen localmente

Requisitos: Docker Desktop iniciado.

```bash
docker build -t ag-pub:local .
```

```bash
docker run --rm -p 8000:8000 \
  --env-file .env \
  -v ag_pub_data:/app/data \
  ag-pub:local
```

En PowerShell:

```powershell
docker run --rm -p 8000:8000 `
  --env-file .env `
  -v ag_pub_data:/app/data `
  ag-pub:local
```

Verificar:

```bash
curl http://127.0.0.1:8000/webhook/ag-pub/health
```

Debe responder `200` con `"status": "ok"` y `"agent_id": "AG-PUB"`.

Probar el mock (no necesita Instagram):

```bash
curl -X POST http://127.0.0.1:8000/webhook/ag-pub-mock/invoke \
  -H "Content-Type: application/json" \
  -d '{"execution_id":"EXE-DOCKER-1","input":{"modo":"dry_run"}}'
```

Debe devolver `estado: "SIMULADO"`, `instagram_media_id: null`.

---

## 2. Crear el Web Service en Render

1. Entrar a https://dashboard.render.com.
2. **New → Web Service**.
3. Conectar el repositorio `BrunoCoe21/AG-PUB`.
4. Configurar:

| Campo | Valor |
|---|---|
| Name | `ag-pub` (o el que asigne el equipo) |
| Region | la más cercana |
| Branch | `main` |
| Runtime | **Docker** |
| Root Directory | vacío (el Dockerfile está en la raíz) |
| Plan | Free |
| Health Check Path | `/webhook/ag-pub/health` |

5. Render detecta el `Dockerfile` automáticamente.
6. **Create Web Service**.

La primera build puede tardar varios minutos porque instala `Pillow`, `FastAPI`, etc.

---

## 3. Variables de entorno en Render

En **Environment → Environment Variables**, agregar:

| Variable | Ejemplo / valor | Secreto |
|---|---|---|
| `AG_PUB_ENV` | `production` | No |
| `AG_PUB_LOG_LEVEL` | `INFO` | No |
| `DATABASE_URL` | `postgresql://...?sslmode=require` (Neon) | **Sí** |
| `AG_PUB_DATABASE_PATH` | `/app/data/ag_pub.db` (solo si no hay `DATABASE_URL`) | No |
| `AG_PUB_ADMIN_API_KEY` | cadena larga aleatoria | **Sí** |
| `AG_PUB_APPROVAL_VERIFY_MODE` | `local` | No |
| `AG_PUB_IG_USER_ID` | ID de Instagram | No |
| `AG_PUB_IG_ACCESS_TOKEN` | token de larga duración | **Sí** |
| `AG_PUB_IG_GRAPH_VERSION` | `v23.0` | No |
| `AG_PUB_DUPLICATE_CONTENT_POLICY` | `warn` | No |
| `AG_PUB_AI_PREFLIGHT_ENABLED` | `false` | No |

> El código acepta `DATABASE_URL` (o `AG_PUB_DATABASE_URL`) y las variables `AG_PUB_*`.
> La propuesta del grupo de usar también `IG_USER_ID`, `IG_ACCESS_TOKEN`, etc. requiere
> la Fase 2.3 (alias en `config.py`). No mezclar ambos conjuntos sin hacer ese cambio.

`PORT` lo inyecta Render automáticamente; el `Dockerfile` ya usa `${PORT:-8000}`.

---

## 4. Verificar el despliegue

```bash
curl https://TU-SERVICIO.onrender.com/webhook/ag-pub/health
```

```bash
curl -X POST https://TU-SERVICIO.onrender.com/webhook/ag-pub-mock/invoke \
  -H "Content-Type: application/json" \
  -d '{"execution_id":"EXE-RENDER-1","input":{"modo":"dry_run"}}'
```

Luego:

```bash
curl -X POST https://TU-SERVICIO.onrender.com/webhook/ag-pub/invoke \
  -H "Content-Type: application/json" \
  -d @examples/request_dry_run.json
```

Para que el `dry_run` funcione, la aprobación `APR-DEMO-001` debe existir en la base del
servicio. En Render no hay `seed_demo.py` ejecutándose, así que primero hay que registrar
la aprobación con `POST /v1/approvals` usando `AG_PUB_ADMIN_API_KEY`.

---

## 5. UptimeRobot

Crear un monitor HTTP(s) cada 5 minutos:

```text
GET https://TU-SERVICIO.onrender.com/webhook/ag-pub/health
```

Código esperado: `200`.

> El health check devuelve `200` incluso si la base está degradada; el estado real está
> en el campo `status` del cuerpo. Render y UptimeRobot solo miran el código HTTP.

---

## 6. Limitaciones actuales

- **SQLite efímero:** si no usa `DATABASE_URL`, las aprobaciones y publicaciones se
  pierden al reiniciar el servicio gratuito.
- **Neon:** el soporte está implementado, pero debe verificarse `/health` con `db: ok`.
- **Sin token de Instagram:** el mock funciona, pero `modo=real` falla hasta configurar
  las variables de Meta.
- **Registro de aprobaciones:** en Render no se ejecuta `seed_demo.py`; hay que usar
  `POST /v1/approvals`.

---

## 7. Checklist de esta tarea

- [x] `Dockerfile` en la raíz.
- [x] `.dockerignore` sin secretos ni bases locales.
- [x] Comando con `${PORT:-8000}`.
- [x] Documento de despliegue.
- [ ] Build local (requiere Docker Desktop iniciado).
- [ ] Web Service creado en Render.
- [ ] Variables de entorno cargadas.
- [ ] Health check remoto en `200`.
- [ ] UptimeRobot configurado.
