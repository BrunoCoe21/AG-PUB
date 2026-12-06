# Ejemplos de contrato

| Archivo | Uso |
|---|---|
| `approval_register.json` | Cuerpo para `POST /v1/approvals` (registro local de AG-AUD) |
| `request_dry_run.json` | Cuerpo para `POST /webhook/ag-pub/invoke` en modo `dry_run` |
| `response_completed.json` | Respuesta real de referencia para `completed` |
| `response_needs_info.json` | Respuesta de referencia para `needs_info` (falta `input.caption`) |
| `response_failed.json` | Respuesta de referencia para `failed` (`DATA_NOT_FOUND`) |
| `response_mock.json` | Respuesta de `/webhook/ag-pub-mock/invoke` (siempre `SIMULADO`) |

## Importante sobre fechas y hash

El `content_hash` de estos ejemplos corresponde **exactamente** a:

- `asset_url = https://picsum.photos/seed/agpub/1080/1080`
- `caption` y `alt_text` del archivo,
- sin `asset_sha256`.

Si cambia cualquier carácter, la URL o el alt, el hash cambia y AG-PUB rechazará la
solicitud. Para recalcularlo:

```bash
python scripts/hash_content.py \
  --asset-url "https://TU-URL/imagen.jpg" \
  --caption-file caption.txt \
  --alt-text "Descripción de la imagen"
```

O con el endpoint:

```bash
curl -X POST http://127.0.0.1:8000/v1/tools/content-hash \
  -H "Content-Type: application/json" \
  -d '{"asset_url":"https://TU-URL/imagen.jpg","caption":"Texto","alt_text":"Alt"}'
```

La fecha `approved_at` es ilustrativa. Si la aprobación tiene más de 24 h (TTL por
defecto), regenere el ejemplo con `scripts/seed_demo.py` o actualice `approved_at` y
`expires_at` antes de usarlo.

## Flujo de prueba

```bash
# 1. Registrar la aprobación (una vez)
python scripts/seed_demo.py

# 2. Invocar
python scripts/demo_invoke.py --modo dry_run
```

Si usa `curl`, recuerde que `request_dry_run.json` depende de que `APR-DEMO-001` exista en
la base con ese mismo hash.
