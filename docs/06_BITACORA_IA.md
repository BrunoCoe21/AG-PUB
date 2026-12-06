# 06 · Bitácora de uso de IA y criterio técnico

> **Importante:** esta bitácora documenta el uso real de asistentes de IA durante el
> diseño y la construcción del agente. Cada fila debe ser **revisada, validada y
> firmada** por un integrante del equipo antes de exportarla a PDF. No se debe declarar
> como aceptado nada que el equipo no haya comprobado.

---

## 1. Política del equipo

1. La IA se usa como **asistente de ingeniería**, no como autoridad.
2. Toda sugerencia se contrasta con el enunciado, se prueba y se revisa.
3. Las decisiones críticas (seguridad, integridad, publicación) son **deterministas** y
   están cubiertas por pruebas.
4. Ningún secreto (token, clave, contraseña) se comparte con la IA ni se pega en prompts.
5. Los datos de demostración son ficticios; no se usan datos personales ni marcas ajenas.
6. Se registra también lo **rechazado**, porque el criterio se demuestra tanto al aceptar
   como al decir “no”.

Herramientas usadas: asistente de IA en el IDE/CLI (modelo conversacional), Python,
pytest, SQLite, FastAPI, documentación oficial de Meta.

---

## 2. Registro de entradas

| ID | Fecha | Herramienta / modelo | Prompt (resumen) | Resultado de la IA | Componente afectado | Validación técnica | Decisión | Justificación |
|---|---|---|---|---|---|---|---|---|
| IA-01 | 2026-11-29 | Asistente IA (modelo conversacional) | “Lee el PDF del proyecto y explica el rol del Equipo 07 / AG-PUB; identifica entregables y criterios” | Resumen del flujo, rol, dependencias y criterios de nota | Entendimiento / alcance | Contraste línea por línea con el PDF (16 páginas) y tabla de equipos | **Aceptar con modificaciones** | Se ajustó el alcance: AG-PUB no audita ni redacta; solo publica lo aprobado |
| IA-02 | 2026-11-29 | Asistente IA | “Propón la ficha INPUT → PROCESS → DATA → OUTPUT → NEXT AGENT para un publicador de Instagram” | Borrador de ficha y diagrama | `docs/01` | Revisión contra Sección 6 del enunciado; se añadieron controles de hash y vigencia | **Aceptar con modificaciones** | Se incorporó el registro de aprobaciones y el modo `dry_run` |
| IA-03 | 2026-11-29 | Asistente IA | “Diseña un hash canónico para que AG-AUD y AG-PUB detecten cambios de contenido” | Propuesta de hash solo sobre `caption` | `hashing.py`, contrato | Prueba de swapping de imagen: un hash solo de caption no detecta cambio de asset | **Rechazar y modificar** | Se incluyó `asset_url` y `asset_sha256` opcional; se documentó la normalización |
| IA-04 | 2026-11-29 | Asistente IA | “Propón el esquema SQL para trazar ejecuciones, aprobaciones, publicaciones e intentos” | 5 tablas, vistas e índices | `sql/schema.sql`, `docs/03` | Revisión de constraints, FK, índice único parcial; consultas de reconstrucción | **Aceptar con modificaciones** | Se agregó `EN_PROCESO` antes de publicar y el índice único por aprobación |
| IA-05 | 2026-11-29 | Asistente IA | “Implementa el flujo de validación y publicación con FastAPI” | Borrador de `service.py`, `main.py`, adaptadores | `ag_pub/` | 97 pruebas; revisión manual de orden de controles y errores | **Aceptar con modificaciones** | Se corrigió el manejo de FK en aprobaciones remotas y se protegió la persistencia post-publicación |
| IA-06 | 2026-11-29 | Asistente IA | “Genera casos de prueba, incluyendo entradas inválidas y fallas de API” | Matriz inicial de ~20 casos | `tests/` | Ejecución real de pytest; se añadieron casos de SSRF, idempotencia y prompt injection | **Aceptar con modificaciones** | La suite final tiene 97 casos; se verificó que fallaran los casos negativos |
| IA-07 | 2026-11-29 | Asistente IA | “¿Conviene reintentar automáticamente `media_publish` ante timeout?” | Sugerencia inicial de reintentar | `instagram.py` | Análisis de idempotencia de la API: un timeout puede haber publicado | **Rechazar** | Se implementó `manual_check_required` y `retryable=false` |
| IA-08 | 2026-11-29 | Asistente IA | “Diseña la verificación de aprobaciones entre agentes” | Propuesta de JWT firmado | Contrato / seguridad | Complejidad de coordinar secreto compartido en la sección; no hay tiempo para A2 | **Rechazar por ahora** | Se eligió registro local + consulta remota opcional; JWT queda como trabajo futuro |
| IA-09 | 2026-11-29 | Asistente IA | “Revisa el caption y sugiere mejoras de ortografía” | Observaciones de estilo | `ai_preflight.py` | Se prueba que un fallo del LLM no bloquea y que no reescribe | **Aceptar con modificaciones** | La IA es advisory; el contenido aprobado nunca se altera |
| IA-10 | 2026-11-29 | Asistente IA | “Genera la documentación de defensa y preguntas probables” | Guion y banco de preguntas | `docs/08`, `docs/05` | Ensayo del equipo; se ajustan respuestas a la implementación real | **Pendiente de validación del equipo** | Completar con nombres y experiencias propias |
| IA-11 | 2026-12-06 | Asistente IA | “Revisa main y el checklist; identifica qué falta para integrar con el Orquestador” | Lista de brechas: 4 tests, docs/contratos desalineados, mock ambiguo, SQLite vs Neon | `CHECKLIST_AG_PUB.txt` | Ejecución de pytest (84/88 antes de la Fase 1), inspección de rutas y revisión de esquemas | **Aceptar con modificaciones** | Se ordenó la Fase 1 y se marcaron los bloqueos reales |
| IA-12 | 2026-12-06 | Asistente IA | “Alinea el contrato a `modo`, `missing_info`, rutas `/webhook/...` y zona -04:00” | Cambios en modelos, mock, tests, esquemas, ejemplos y docs | `ag_pub/`, `tests/`, `contracts/`, `examples/`, `docs/` | pytest 97/97, validación de ejemplos con jsonschema, prueba manual del mock | **Aceptar con modificaciones** | Se conservó `mode` como alias y se documentó el vector de hash para AG-AUD |

---

## 3. Errores y correcciones detectadas durante el desarrollo

| # | Problema | Cómo se detectó | Corrección | Aprendizaje |
|---|---|---|---|---|
| 1 | La publicación remota violaba la FK de `approvals` | Test de aprobación remota falló con `FOREIGN KEY constraint failed` | Cachear localmente la aprobación remota antes de crear la publicación | La evidencia local también sirve para auditoría |
| 2 | Un fallo al guardar la publicación después de publicar podía reportarse como `failed` | Revisión del flujo post-`media_publish` | Se captura el error y se responde `completed` con `PERSISTENCE_DEGRADED` | Nunca convertir un éxito externo en fallo reintentable |
| 3 | Hash solo de caption no detectaba cambio de imagen | Caso hipotético de swapping | Incluir `asset_url` y `asset_sha256` | El hash debe cubrir todo lo que se publica |
| 4 | Reintentar `media_publish` podía duplicar | Análisis de la API | No reintentar; marcar revisión manual | La idempotencia del cliente no garantiza la del proveedor |
| 5 | La IA podía “corregir” el copy y saltarse la auditoría | Revisión de diseño | Preflight advisory, sin escritura | La IA no debe tener poder de publicación |

---

## 4. Prompts representativos (para anexo)

> Estos son resúmenes. Si el equipo conserva el historial completo, adjuntarlo como
> anexo o enlace; la rúbrica valora la validación, no el volumen.

### P-01 · Entendimiento

```text
Actúa como experto en bases de datos e IA. Lee el PDF adjunto del Proyecto 02
"Retail Content Factory". Explica en español: (1) qué debe hacer el sistema completo,
(2) qué rol tiene el equipo 07 de la sección 01 (AG-PUB), (3) qué deliverables exige
el enunciado, (4) qué escenarios de falla le afectan. Cita secciones del PDF.
```

**Validación:** se contrastaron las páginas 3, 6, 8–9, 12–16.

### P-02 · Diseño de integridad

```text
Propón un mecanismo para que AG-PUB verifique que el contenido que recibe es
exactamente el que aprobó AG-AUD. Considera caption, alt_text, URL de imagen y
posibles cambios del archivo. Define el algoritmo, la normalización y los casos de error.
```

**Validación:** prueba unitaria de estabilidad CRLF/trim; prueba de hash manipulado;
prueba de `asset_sha256`.

### P-03 · Revisión crítica de seguridad

```text
Revisa este flujo de publicación y enumera riesgos de: (a) publicar sin aprobación,
(b) duplicar publicaciones, (c) SSRF por asset_url, (d) filtrar tokens en logs,
(e) prompt injection en el caption. Propón controles verificables con pruebas.
```

**Validación:** cada riesgo tiene al menos un test o una consulta SQL.

---

## 5. Plantilla para nuevas entradas

| Campo | Contenido |
|---|---|
| ID | IA-XX |
| Fecha / responsable | |
| Herramienta / modelo | |
| Prompt (resumen) | |
| Resultado de la IA | |
| Componente afectado | |
| Validación técnica | (test, revisión, consulta, demo) |
| Decisión | Aceptar / Aceptar con modificaciones / Rechazar |
| Justificación | |

---

## 6. Declaración del equipo

> Declaramos que las entradas anteriores reflejan el uso real de IA en este proyecto,
> que cada sugerencia aceptada fue validada técnicamente y que comprendemos el código y
> las decisiones aquí documentadas.

| Integrante | Rol | Firma |
|---|---|---|
| | Líder / integración | |
| | Backend / API | |
| | Datos / SQL | |
| | Instagram / Meta | |
| | QA / seguridad | |
| | Documentación / defensa | |

**Fecha:** ____________________

---

## 7. Cómo exportar a PDF

1. Revisar y completar la tabla.
2. Exportar desde el editor Markdown (VS Code + extensión Markdown PDF) o imprimir a PDF.
3. Verificar que no aparezcan tokens, rutas personales ni datos sensibles.
4. Nombrar `Sec01_Equipo07_AG-PUB_BitacoraIA.pdf`.
