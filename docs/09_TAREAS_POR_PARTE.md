# 09 · Tareas por parte (checklist de construcción)

Este documento divide el proyecto en partes manejables. Cada parte tiene archivos,
tareas y un criterio de aceptación. El código ya está implementado; use los checkboxes
para revisar, entender y completar lo que depende de credenciales o de la sección.

---

## Parte 0 · Preparación del entorno

**Archivos:** `requirements.txt`, `.env.example`, `.gitignore`, `README.md`

- [x] Estructura del repositorio.
- [x] Dependencias fijadas.
- [x] Variables de entorno documentadas.
- [x] `.gitignore` excluye `.env`, `.venv`, `data/*.db`.
- [ ] Crear `.env` local a partir de `.env.example`.
- [ ] Crear repositorio GitHub y subir sin secretos.
- [ ] Verificar `pip install -r requirements-dev.txt` en una máquina limpia.

**Aceptado cuando:** `pytest -q` corre en un clon limpio.

---

## Parte 1 · Contrato, esquemas y hash canónico

**Archivos:** `contracts/`, `examples/`, `ag_pub/hashing.py`, `docs/04`

- [x] Request/response v1.0.
- [x] Esquema de aprobación.
- [x] Hash canónico con normalización NFC/CRLF/trim.
- [x] Endpoint `POST /v1/tools/content-hash`.
- [x] Pruebas de estabilidad y manipulación.
- [ ] Acordar el algoritmo con AG-AUD/AG-COP en A2.
- [ ] Confirmar que el Orquestador enviará `approval_id` y `content_hash`.
- [ ] Ajustar `contract_version` si la sección lo decide.

**Aceptado cuando:** AG-AUD calcula el mismo hash con el endpoint y AG-PUB no rechaza
contenido legítimo.

**Riesgo:** normalización distinta. Mitigación: usar el endpoint como referencia única.

---

## Parte 2 · Modelo de datos y persistencia

**Archivos:** `sql/schema.sql`, `sql/queries.sql`, `ag_pub/db.py`, `ag_pub/repository.py`, `docs/03`

- [x] Tablas `agent_runs`, `approvals`, `publications`, `publication_attempts`,
      `idempotency_keys`.
- [x] Vistas de evidencia, resumen, estadísticas y fallas.
- [x] Índices y restricciones.
- [x] Índice único de publicación activa por aprobación/modo.
- [x] Consultas de reconstrucción.
- [ ] Abrir la base y ejecutar `sql/queries.sql` en la demo.
- [ ] Definir política de retención/purga para producción.

**Aceptado cuando:** se puede reconstruir una ejecución completa solo con SQL.

---

## Parte 3 · Verificación de aprobaciones

**Archivos:** `ag_pub/approvals.py`, `ag_pub/models.py`, `docs/04` (sección 5)

- [x] Modo local con `POST /v1/approvals` protegido.
- [x] Modo remoto `GET /approvals/{id}`.
- [x] Validación de veredicto, ejecución, perfil, snapshot, vigencia y hash.
- [x] Inmutabilidad de aprobaciones.
- [x] Cache local en modo remoto.
- [ ] Acordar con AG-AUD quién registra la aprobación.
- [ ] Probar con una aprobación real de AG-AUD.

**Aceptado cuando:** una aprobación inexistente, vencida o de otro perfil no publica.

---

## Parte 4 · Validación de imagen

**Archivos:** `ag_pub/media.py`, `ag_pub/security.py`, `scripts/check_asset.py`

- [x] HTTPS obligatorio.
- [x] Anti-SSRF (IP privada, loopback, puerto).
- [x] JPEG, peso, dimensiones y aspecto.
- [x] Redirecciones revalidadas.
- [x] SHA-256 binario opcional.
- [x] Mensajes de error específicos.
- [ ] Validar la imagen real del equipo con `check_asset.py`.
- [ ] Subir la imagen a un hosting HTTPS público.

**Aceptado cuando:** `check_asset.py` devuelve JPEG válido y AG-PUB lo acepta en `dry_run`.

---

## Parte 5 · Integración con Instagram

**Archivos:** `ag_pub/instagram.py`, `docs/07`

- [x] Crear contenedor.
- [x] Esperar `FINISHED`.
- [x] Publicar (`media_publish`).
- [x] Obtener permalink.
- [x] Mapeo de errores (190, rate limit, 9004, timeouts).
- [x] Cliente mock para pruebas.
- [ ] Crear cuenta profesional y página de Facebook.
- [ ] Crear app de Meta y obtener token.
- [ ] Probar los 4 pasos con curl.
- [ ] Configurar `.env` y ejecutar `real`.
- [ ] Guardar evidencia (media_id, permalink, captura).

**Aceptado cuando:** una publicación real aparece en Instagram y la respuesta trae el
enlace.

**Riesgo:** token vencido/permisos. Mitigación: probar temprano y renovar token.

---

## Parte 6 · Núcleo y API

**Archivos:** `ag_pub/service.py`, `ag_pub/main.py`, `ag_pub/asgi.py`

- [x] `POST /webhook/ag-pub/invoke` y `GET /webhook/ag-pub/health`.
- [x] Orden de validaciones.
- [x] Idempotencia y duplicados.
- [x] Modo `dry_run`.
- [x] Persistencia de publicación e intentos.
- [x] Respuestas `completed/needs_info/failed`.
- [x] Manejo de errores de dominio y de esquema.
- [ ] Revisar el código en equipo, función por función.
- [ ] Medir tiempos en una ejecución real.

**Aceptado cuando:** el agente responde al contrato sin intervención manual.

---

## Parte 7 · Pruebas y seguridad

**Archivos:** `tests/`, `docs/05`, `docs/matriz_pruebas.csv`

- [x] 97 pruebas automatizadas.
- [x] Casos de entradas incompletas/inválidas.
- [x] Casos de aprobación y hash.
- [x] Casos de imagen y SSRF.
- [x] Casos de Graph API y timeouts.
- [x] Casos de idempotencia/duplicados.
- [x] Prompt injection y secretos.
- [ ] Ejecutar la suite en la máquina de la defensa.
- [ ] Exportar la matriz a Excel/PDF.
- [ ] Añadir casos manuales M-01…M-09 de `docs/05`.

**Aceptado cuando:** 97/97 pasan y los casos manuales tienen evidencia.

---

## Parte 8 · Documentación y defensa

**Archivos:** `README.md`, `docs/00`–`docs/08`, `PLAN_TRABAJO.md`

- [x] Entendimiento y alcance.
- [x] Ficha técnica.
- [x] Arquitectura.
- [x] Modelo de datos.
- [x] Contrato y hash.
- [x] Matriz de pruebas.
- [x] Bitácora (plantilla + entradas).
- [x] Guía de Meta.
- [x] Guion de defensa y preguntas.
- [ ] Revisar y firmar la bitácora.
- [ ] Exportar ficha, matriz y bitácora a PDF.
- [ ] Crear PPTX (7–9 diapositivas).
- [ ] Ensayar 10 minutos con cronómetro.
- [ ] Asignar preguntas por integrante.

**Aceptado cuando:** cada integrante defiende su parte sin leer y los 5 entregables están
en Canvas.

---

## Parte 9 · Integración con la sección

**Archivos:** `docs/04`, `examples/`, registro de agentes (AG-ORQ)

- [ ] Entregar mocks a AG-ORQ/AG-AUD.
- [ ] Acordar registro de aprobaciones y hash.
- [ ] Probar AG-PUB aislado.
- [ ] Integrar con AG-ORQ en `dry_run`.
- [ ] Integrar con AG-AUD (ciclo rechazo/corrección).
- [ ] Ensayo general con publicación real.
- [ ] Probar F8, F9 y F10.
- [ ] Congelar versión (tag de Git) antes de la defensa.

**Aceptado cuando:** el docente envía una solicitud por WhatsApp y termina en una
publicación real sin intervención manual.

---

## Orden recomendado para estudiar el código

| Orden | Archivo | Qué entender |
|---|---|---|
| 1 | `models.py` | Qué entra, qué sale, qué es un error |
| 2 | `hashing.py` | Cómo se detecta un cambio de contenido |
| 3 | `approvals.py` | Cómo se verifica una aprobación |
| 4 | `media.py` + `security.py` | Cómo se valida la imagen y se evita SSRF |
| 5 | `service.py` | El flujo completo y el orden de controles |
| 6 | `instagram.py` | Cómo se publica y cómo se mapean errores |
| 7 | `repository.py` + `sql/schema.sql` | Cómo se guarda la evidencia |
| 8 | `main.py` | Cómo se expone el contrato |
| 9 | `tests/` | Qué comportamiento está garantizado |

---

## Estimación de esfuerzo restante (equipo de 5–6)

| Actividad | Esfuerzo | Responsable |
|---|---|---|
| Revisión de código y contrato | 3–4 h | Backend + líder |
| Configuración de Meta/Instagram | 3–6 h (puede tener espera) | Instagram |
| Publicación real y evidencias | 2 h | Instagram + QA |
| Integración con AG-ORQ/AUD | 4–8 h | Líder + backend |
| Exportar PDF/PPTX y bitácora | 4–6 h | Documentación |
| Ensayos de defensa | 3 h | Todos |

---

## Regla de oro

> No agregar funcionalidad nueva si las 97 pruebas no pasan y la publicación real no está
> demostrada. Primero asegurar el flujo completo; después, mejoras.
