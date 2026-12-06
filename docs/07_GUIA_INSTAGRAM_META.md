# 07 · Guía de configuración de Instagram / Meta

> **Responsable:** equipo AG-PUB (Sección 01 · Equipo 07), según el enunciado.  
> **Objetivo:** obtener `IG_USER_ID` y un token válido para publicar en la cuenta de
> demostración de la sección, sin exponer credenciales.

---

## 1. Requisitos previos

| Requisito | Detalle |
|---|---|
| Cuenta de Instagram | Profesional (**Business** o **Creator**), de demostración |
| Página de Facebook | Necesaria para la variante **Facebook Login** (la que usa este código) |
| Cuenta de Meta for Developers | https://developers.facebook.com |
| App de Meta | Tipo Business, con el producto de Instagram |
| Permisos | `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `business_management` |
| Imagen | JPEG, HTTPS pública, 320–1440 px de ancho, 4:5 a 1.91:1, ≤ 8 MB |

> **Dos variantes de API.** Este proyecto usa **Instagram API with Facebook Login**
> (`https://graph.facebook.com`), que exige vincular la cuenta de Instagram a una página
> de Facebook. Meta también ofrece **Instagram API with Instagram Login**
> (`https://graph.instagram.com`), que no requiere página; si la sección eligiera esa
> variante, solo habría que cambiar `AG_PUB_IG_BASE_URL` y el tipo de token (el flujo de
> contenedor/publicación es equivalente). Para el enunciado, la variante con página es la
> esperada.

---

## 2. Crear y vincular las cuentas

### 2.1 Cuenta de Instagram profesional

1. Crear una cuenta nueva (recomendado) o convertir una existente.
2. En la app de Instagram: **Configuración → Cuenta → Cambiar a cuenta profesional**.
3. Elegir **Empresa** (Business) y completar el perfil.
4. Anotar el **username** (será público en la demo).

> Usar datos ficticios del negocio (RetailVenture C.A.) y no marcas ajenas.

### 2.2 Página de Facebook

1. Crear una página (no un perfil personal) con el nombre del negocio ficticio.
2. Ir a **Meta Business Suite → Configuración → Cuentas → Cuentas de Instagram**.
3. **Agregar** la cuenta de Instagram y aceptar la vinculación.
4. Verificar en la página: **Configuración → Cuentas vinculadas → Instagram**.

### 2.3 Comprobar la vinculación por API

```bash
curl "https://graph.facebook.com/v23.0/me/accounts?fields=id,name,instagram_business_account&access_token=TU_TOKEN"
```

Respuesta esperada:

```json
{
  "data": [
    {
      "id": "1234567890",
      "name": "RetailVenture Demo",
      "instagram_business_account": {"id": "17841400000000000"}
    }
  ]
}
```

Ese `instagram_business_account.id` es el **`IG_USER_ID`**.

---

## 3. Crear la app de Meta

1. Ir a https://developers.facebook.com/apps → **Crear app**.
2. Tipo: **Business**.
3. Nombre: `Retail Content Factory - AG-PUB` (o similar).
4. Agregar el producto **Instagram** → **API setup with Facebook login**.
5. En **Configuración básica**, anotar `App ID` y `App Secret` (el secret **no** se usa
   en este agente; solo para el intercambio de token).
6. En **Roles de la app**, agregar la cuenta de Facebook que administra la página y la
   cuenta de Instagram como tester si fuera necesario.

### 3.1 Permisos

Solicitar en Graph API Explorer:

- `instagram_basic`
- `instagram_content_publish`
- `pages_show_list`
- `pages_read_engagement`
- `business_management` (para leer la página y la cuenta vinculada)

En modo desarrollo, la app funciona para administradores/testers sin revisión. Para
producción con usuarios externos, Meta exige **App Review**; para la defensa no es
necesario si se usa la cuenta propia.

---

## 4. Obtener el token

### Opción A · Graph API Explorer (rápida, para clase)

1. Abrir https://developers.facebook.com/tools/explorer/
2. Seleccionar la app.
3. **Get User Access Token** con los permisos de la sección 3.1.
4. Copiar el token (corto plazo, ~1 hora).
5. Intercambiarlo por uno de **larga duración** (60 días):

```bash
curl "https://graph.facebook.com/v23.0/oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=TOKEN_CORTO"
```

6. Guardar el `access_token` resultante en `.env`.

### Opción B · Token de página

```bash
curl "https://graph.facebook.com/v23.0/PAGE_ID?fields=access_token&access_token=TOKEN_USUARIO"
```

El token de página también puede publicar en la cuenta vinculada. Si se usa, colocarlo en
`AG_PUB_IG_ACCESS_TOKEN`.

### Verificar el token

```bash
curl "https://graph.facebook.com/v23.0/IG_USER_ID?fields=username&access_token=TOKEN"
```

Debe devolver `{"username": "...", "id": "..."}`. Si devuelve error 190, el token no
sirve.

> **Nunca** pegar el token en el chat, en capturas, en el repositorio ni en la PPTX. Si se
> filtra, revocarlo en **Configuración → Apps y sitios web → Eliminar**.

---

## 5. Probar la publicación manualmente (curl)

### 5.1 Crear contenedor

```bash
curl -X POST "https://graph.facebook.com/v23.0/IG_USER_ID/media" \
  -d "image_url=https://TU-HOSTING-PUBLICO/demo_promo.jpg" \
  -d "caption=Prueba de publicación desde AG-PUB #Demo" \
  -d "alt_text=Imagen de prueba con fondo degradado" \
  -d "access_token=TOKEN"
```

Respuesta: `{"id": "CONTAINER_ID"}`.

### 5.2 Esperar el procesamiento

```bash
curl "https://graph.facebook.com/v23.0/CONTAINER_ID?fields=status_code,status&access_token=TOKEN"
```

Repetir hasta `status_code = FINISHED`. Si aparece `ERROR` o `EXPIRED`, revisar la URL o
el formato.

### 5.3 Publicar

```bash
curl -X POST "https://graph.facebook.com/v23.0/IG_USER_ID/media_publish" \
  -d "creation_id=CONTAINER_ID" \
  -d "access_token=TOKEN"
```

Respuesta: `{"id": "MEDIA_ID"}`.

### 5.4 Obtener enlace

```bash
curl "https://graph.facebook.com/v23.0/MEDIA_ID?fields=permalink&access_token=TOKEN"
```

Respuesta: `{"permalink": "https://www.instagram.com/p/..."}`.

Si estos cuatro pasos funcionan, el agente también funcionará.

---

## 6. Configurar AG-PUB

Editar `.env`:

```ini
AG_PUB_INSTAGRAM_ADAPTER=graph
AG_PUB_IG_USER_ID=17841400000000000
AG_PUB_IG_ACCESS_TOKEN=EAAG...
AG_PUB_IG_GRAPH_VERSION=v23.0
AG_PUB_IG_BASE_URL=https://graph.facebook.com
AG_PUB_APPROVAL_VERIFY_MODE=local
AG_PUB_ADMIN_API_KEY=una-clave-larga-y-secreta
AG_PUB_DATABASE_PATH=./data/ag_pub.db
```

Reiniciar:

```bash
uvicorn ag_pub.asgi:app --reload
```

Verificar:

```bash
curl http://127.0.0.1:8000/webhook/ag-pub/health
```

Debe mostrar `"instagram_configured": true` (salvo que se use el adaptador `mock`).

---

## 7. Preparar la imagen pública

Instagram descarga la imagen desde **sus** servidores; una URL local no sirve.

Opciones para la demo:

1. **GitHub Pages / repositorio público:** subir `samples/demo_promo.jpg` y usar la URL
   `https://raw.githubusercontent.com/USUARIO/REPO/main/samples/demo_promo.jpg`.
2. **Cloudinary / Imgur / S3:** subir y copiar la URL HTTPS directa.
3. **Servidor propio con HTTPS:** no usar `localhost`.

Validar con:

```bash
python scripts/check_asset.py "https://TU-URL/demo_promo.jpg"
```

Debe devolver `width`, `height`, `format: JPEG` y `sha256`.

Para usar esa URL en la demo:

```powershell
$env:DEMO_ASSET_URL="https://TU-URL/demo_promo.jpg"
python scripts/seed_demo.py
python scripts/demo_invoke.py --modo dry_run
python scripts/demo_invoke.py --modo real
```

> Si cambia la URL, se debe **volver a registrar la aprobación** (el hash incluye la URL).
> Borrar `data/ag_pub.db` o usar otro `approval_id`/`execution_id` para evitar el 409 de
> inmutabilidad.

---

## 8. Errores frecuentes de Meta

| Código / mensaje | Significado | Solución |
|---|---|---|
| `190` / subcode `463` | Token vencido | Generar token de larga duración |
| `190` / subcode `467` | Token inválido | Revisar copia; no incluir espacios |
| `190` / subcode `460` | Contraseña cambiada | Regenerar token |
| `4`, `17`, `32`, `613`, `80004` | Rate limit | Esperar; máximo ~25 publicaciones API/24 h |
| `9004` | Instagram no pudo descargar la imagen | URL HTTPS pública, JPEG, sin auth |
| `100` con “url” | Parámetro de URL inválido | Verificar URL y formato |
| `36003` | Relación de aspecto no admitida | Usar 1:1, 4:5 o 1.91:1 |
| `36001` / `36002` | Imagen inválida / tamaño | Revisar peso y dimensiones |
| `(#10) Application does not have permission` | Falta permiso o App Review | Revisar permisos y rol de tester |
| `Unsupported post request` | ID o versión incorrectos | Verificar `IG_USER_ID` y `v23.0` |
| `The user is not an Instagram Business` | Cuenta no profesional o no vinculada | Convertir y vincular a la página |
| `Media ID is not available` | Contenedor aún no listo | Esperar `FINISHED` (el agente ya lo hace) |

> Meta cambia versiones y límites periódicamente. Verificar la documentación vigente y
> actualizar `AG_PUB_IG_GRAPH_VERSION` si es necesario.

---

## 9. Buenas prácticas y seguridad

1. **Cuenta dedicada a la demo.** No usar la cuenta personal de un integrante.
2. **Token en `.env`.** `git status` no debe mostrar `.env`.
3. **Rotar el token** si se comparte pantalla, se graba o se sospecha filtración.
4. **Modo `dry_run`** durante el desarrollo. Reservar publicaciones reales para el ensayo
   y la defensa.
5. **No publicar contenido ofensivo, discriminatorio ni engañoso.** Usar datos ficticios.
6. **No automatizar follows/likes/comentarios.** Solo publicación de contenido propio.
7. **Revisar la cuenta** después de cada ensayo y borrar publicaciones de prueba si es
   necesario (desde la app, no por API).
8. **Compartir acceso** con el equipo mediante roles de Meta Business, no compartiendo la
   contraseña.

---

## 10. Checklist de configuración

- [ ] Cuenta de Instagram profesional creada.
- [ ] Página de Facebook creada y vinculada.
- [ ] App de Meta creada (tipo Business).
- [ ] Permisos `instagram_basic`, `instagram_content_publish`, `pages_show_list`,
      `pages_read_engagement` concedidos.
- [ ] `IG_USER_ID` obtenido y verificado con `/IG_USER_ID?fields=username`.
- [ ] Token de larga duración generado y guardado en `.env`.
- [ ] Imagen JPEG subida a un hosting HTTPS público.
- [ ] `scripts/check_asset.py` devuelve JPEG válido.
- [ ] `seed_demo.py` registra la aprobación con la URL correcta.
- [ ] `demo_invoke.py --modo dry_run` devuelve `SIMULADO`.
- [ ] `demo_invoke.py --modo real` devuelve `PUBLICADO` + `permalink`.
- [ ] `GET /webhook/ag-pub/health` muestra `instagram_configured: true`.
- [ ] `.env` está en `.gitignore` y no se subió al repositorio.

---

## 11. Evidencia para la defensa

Guardar (sin token):

- captura de la publicación en Instagram;
- respuesta JSON con `instagram_media_id` y `permalink`;
- fila de `publications` con `estado=PUBLICADO`;
- fila de `publication_attempts` con `stage=publish` y `status=ok`;
- `GET /v1/executions/{execution_id}` completo.

Si algo falla durante la defensa, es una oportunidad para demostrar F8: mostrar el error
controlado, el `error_code`, la fila `FALLIDO` y explicar por qué no se publicó.
