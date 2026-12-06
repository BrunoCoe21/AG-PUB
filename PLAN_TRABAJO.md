# Plan de trabajo · AG-PUB (Sección 01 · Equipo 07)

Este documento organiza el proyecto en fases, tareas, responsables y entregables.
El código base ya está construido; lo que queda marcado con `[ ]` requiere al equipo,
credenciales de Meta o decisiones de la sesión de integración (A2).

---

## 1. Resumen del rol

| Elemento | Valor |
|---|---|
| Sección / equipo | 01 / 07 |
| Agente | **AG-PUB · Publicador Instagram** |
| Responsabilidad | Publicar el material aprobado en Instagram y devolver evidencia verificable |
| Posición en el flujo | Después de AG-AUD (APROBADO) y antes del cierre del Orquestador |
| Nota | 30 % función individual + 70 % flujo completo |
| Entregables | Ficha, código, scripts/datos, matriz de pruebas, bitácora IA, PPTX |

---

## 2. Roles sugeridos (5–6 integrantes)

Ajustar nombres. Cada integrante debe poder explicar **todo** el agente, pero conviene
asignar un dueño por área para la defensa individual.

| # | Rol | Responsabilidad principal | Archivos clave |
|---|---|---|---|
| 1 | **Líder / integración** | Contrato con la sección, registro de agentes, coordinación A2/A4 | `docs/04`, `README`, `PLAN_TRABAJO` |
| 2 | **Backend / API** | FastAPI, contrato v1.0, manejo de errores, idempotencia | `ag_pub/main.py`, `service.py` |
| 3 | **Datos / SQL** | Esquema, consultas, evidencias, reconstrucción de ejecuciones | `sql/`, `repository.py`, `docs/03` |
| 4 | **Instagram / Meta** | Cuenta profesional, app Meta, token, publicación real, rate limits | `docs/07`, `instagram.py`, `.env` |
| 5 | **QA / seguridad** | Matriz de pruebas, casos de falla, anti-SSRF, revisión de secretos | `tests/`, `docs/05` |
| 6 | **Documentación / defensa** | Ficha PDF, bitácora IA, PPTX, guion y ensayo | `docs/01`, `docs/06`, `docs/08` |

> Si el equipo tiene 5 integrantes, los roles 1 y 6 pueden unirse; el rol 5 puede
> repartirse entre backend y datos.

---

## 3. Fases alineadas al enunciado

### Fase A1 · Diseño y especificación (✅ base lista, ⏳ revisar en equipo)

- [x] Ficha INPUT → PROCESS → DATA → OUTPUT → NEXT AGENT (`docs/01`).
- [x] Diagrama de arquitectura y secuencia (`docs/02`).
- [x] Esquemas JSON de entrada/salida y aprobación (`contracts/`).
- [x] Fuentes, modelo de datos, persistencia y registro propio (`docs/03`, `sql/`).
- [x] Reglas anti-alucinación (`docs/01`, sección 8).
- [x] Casos de error y códigos del contrato (`docs/01`, sección 9).
- [ ] Revisión crítica del equipo: que cada integrante explique cada decisión.
- [ ] Ajustar nombres de archivos/entrega a la convención del docente.

**Criterio de cierre:** la ficha se puede leer sin el código y responde qué entra, qué
sale, qué se guarda y cómo se demuestra.

### Fase A2 · Integración y congelamiento del contrato (⏳ depende de la sección)

- [ ] Presentar en A2 el **anexo AG-PUB** (`docs/04`, sección 6):
  - algoritmo de `content_hash`;
  - necesidad de un registro de aprobaciones (local o remoto);
  - campos obligatorios de la aprobación;
  - semántica de `modo` (`real`/`dry_run`).
- [ ] Acordar con AG-AUD y AG-ORQ cómo se publica/consulta la aprobación.
- [ ] Confirmar `contract_version` y `agent_id` en el registro de agentes.
- [ ] Entregar mocks de entrada/salida:
  - `examples/request_dry_run.json`
  - `examples/response_completed.json`
  - `examples/approval_register.json`
- [ ] Firmar acta de la sesión (la publica el Orquestador).

**Riesgo principal:** si AG-AUD calcula el hash con otra normalización, todo será
rechazado. Mitigación: usar `POST /v1/tools/content-hash` como referencia única.

### Fase A3 · Implementación y pruebas individuales (✅ base lista, ⏳ pruebas reales)

- [x] Punto de invocación `POST /webhook/ag-pub/invoke` y `GET /webhook/ag-pub/health`.
- [x] Validación de entrada/salida contra el esquema.
- [x] Matriz automatizada de 97 casos.
- [x] `dry_run` sin efectos externos.
- [x] Modo `real` con Graph API y cliente mock para pruebas.
- [ ] Ejecutar `dry_run` con la URL real de la imagen del equipo.
- [ ] Ejecutar una publicación real controlada y guardar evidencia.
- [ ] Exportar matriz a PDF/Excel (`docs/matriz_pruebas.csv` → Excel).
- [ ] Revisar logs y base después de cada prueba.

**Comando:** `pytest -q` → 97 passed.

### Fase A4 · Integración progresiva y ensayo general (⏳)

- [ ] Probar AG-PUB aislado con `examples/request_dry_run.json`.
- [ ] Integrar con AG-ORQ y AG-AUD en `dry_run`.
- [ ] Verificar que el Orquestador envía `approval_id` y `content_hash` correctos.
- [ ] Probar el ciclo rechazo → corrección → nueva aprobación → publicación.
- [ ] Ensayo general con publicación real.
- [ ] Medir tiempo total (referencia del enunciado: ≤ 5 minutos sin rechazos).
- [ ] Congelar versión para defensa (tag de Git).

**Evidencia a guardar:** `execution_id`, `approval_id`, `publication_id`,
`instagram_media_id`, `permalink`, captura de la publicación y fila de la base.

### Fase A5 · Defensa (⏳)

- [ ] PDF de ficha técnica.
- [ ] ZIP del código sin `.env` ni base.
- [ ] Matriz de pruebas en Excel/PDF.
- [ ] Bitácora de IA en PDF.
- [ ] PPTX de 10 minutos.
- [ ] Ensayo cronometrado con las preguntas de `docs/08`.
- [ ] Probar F8 (token inválido / URL inaccesible) y F9 (mensaje duplicado).
- [ ] Verificar que cada integrante puede responder sin diapositivas.

---

## 4. Checklist de entregables

| Entregable | Archivo sugerido | Estado |
|---|---|---|
| Ficha técnica PDF | `Sec01_Equipo07_AG-PUB_Ficha.pdf` | ⏳ exportar `docs/01` |
| Código ZIP | `Sec01_Equipo07_AG-PUB_Codigo.zip` | ⏳ excluir `.env`, `.venv`, `data/` |
| Scripts y datos | `sql/schema.sql`, `sql/queries.sql`, `scripts/`, `samples/` | ✅ |
| Matriz de pruebas | `Sec01_Equipo07_AG-PUB_Pruebas.xlsx` | ⏳ exportar CSV |
| Bitácora IA PDF | `Sec01_Equipo07_AG-PUB_BitacoraIA.pdf` | ⏳ completar y exportar |
| Presentación | `Sec01_Equipo07_AG-PUB_Defensa.pptx` | ⏳ |
| Registro de agentes (solo ORQ) | lo entrega el equipo orquestador | — |

> **Regla:** la versión de Canvas es la oficial. No dejar la entrega para el último día.

---

## 5. Backlog priorizado

### Prioridad alta (bloquea la nota)

1. Configurar cuenta profesional + app Meta + token (`docs/07`).
2. Acordar con AG-AUD el registro de aprobaciones y el hash.
3. Publicar una pieza real en `dry_run` y luego en `real`.
4. Integrar con el Orquestador.
5. Completar bitácora con prompts reales y validación.

### Prioridad media

6. Exportar documentos y PPTX.
7. Ensayar F8/F9/F10.
8. Revisar que los logs no expongan tokens.
9. Medir tiempos y documentarlos.

### Prioridad baja (mejora)

10. Añadir métricas post-publicación para AG-MEM (Solo Sección 02; no aplica).
11. Añadir soporte para carrusel/reels (fuera del alcance mínimo).
12. Panel web de evidencias (no requerido).

---

## 6. Riesgos y mitigación

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Token de Meta vencido o sin permisos | No se puede publicar | Token de larga duración, checklist `docs/07`, prueba temprana |
| AG-AUD usa otro hash | Todo se rechaza | Congelar algoritmo en A2; endpoint `/v1/tools/content-hash` |
| La URL de imagen no es pública/HTTPS | Instagram no descarga | Validar con `scripts/check_asset.py` antes de invocar |
| Se publica dos veces | Evidencia duplicada | Idempotencia + índice único + prueba F9 |
| Cuenta de Instagram sancionada por exceso | Bloqueo | Usar `dry_run`; límite de 25 publicaciones API/24 h |
| Cambios de último minuto en el contrato | Rompe integración | Versionar (`contract_version`), no renombrar campos |
| Un integrante no domina el tema | Nota individual baja | Rotar explicaciones en cada ensayo |

---

## 7. Calendario sugerido (ajustar a la fecha de defensa)

| Semana | Objetivo |
|---|---|
| Semana 10 | Revisar PDF, repartir roles, crear repo GitHub, correr pruebas |
| Semana 11 | Configurar Meta/Instagram, `dry_run` con imagen propia, acordar contrato (A2) |
| Semana 12 | Integración con Orquestador y Auditor; corregir incompatibilidades |
| Semana 13 | Ensayo general, publicación real, matriz final, bitácora, PPTX |
| Semana 14 | Entrega en Canvas y defensa |

---

## 8. Definición de terminado (Definition of Done)

- [ ] `pytest -q` pasa completo en una máquina limpia.
- [ ] `dry_run` funciona con la URL real del equipo.
- [ ] Publicación real verificable con `instagram_media_id` y `permalink`.
- [ ] La traza permite reconstruir la ejecución (solicitud → aprobación → publicación).
- [ ] El Orquestador puede invocar el agente sin adaptaciones manuales.
- [ ] Los 5 entregables están exportados y cargados en Canvas.
- [ ] Cada integrante aprueba un ensayo de preguntas individuales.
- [ ] No hay secretos en el repositorio (`git grep` de tokens, `.env` ignorado).

---

## 9. Primeros pasos concretos (hoy)

1. Crear el repositorio GitHub y subir **sin** `.env` ni `data/`.
2. Ejecutar `pytest -q` y `scripts/seed_demo.py`.
3. Abrir `docs/07` y comenzar la configuración de Meta (puede tardar).
4. Leer `docs/04` y preparar la propuesta para A2.
5. Repartir los roles de la sección 2 y agendar el primer ensayo.
