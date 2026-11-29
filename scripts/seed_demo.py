"""Registra una aprobación de demostración (AG-AUD -> AG-PUB) y muestra el hash.

Uso:
    python scripts/seed_demo.py

Variables relevantes:
    AG_PUB_DATABASE_PATH   ruta de la base (por defecto ./data/ag_pub.db)
    DEMO_ASSET_URL         URL HTTPS pública de samples/demo_promo.jpg
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ag_pub import repository  # noqa: E402
from ag_pub.config import get_settings  # noqa: E402
from ag_pub.db import get_conn, init_db  # noqa: E402
from ag_pub.hashing import compute_content_hash  # noqa: E402
from ag_pub.ids import now_iso  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

EXECUTION_ID = "EXE-DEMO-001"
PROFILE_ID = "BP-001"
APPROVAL_ID = "APR-DEMO-001"

CAPTION = (
    "🔥 Liquidación de ropa deportiva este fin de semana.\n"
    "Hasta 20% de descuento en prendas seleccionadas.\n"
    "Visita nuestra tienda y entrena con estilo.\n"
    "#RetailVenture #Deporte #Liquidacion"
)
ALT_TEXT = (
    "Pieza gráfica con fondo degradado oscuro y rojo, texto 'Liquidación deportiva' "
    "y la promoción 'Hasta 20% off'."
)


def main() -> None:
    settings = get_settings()
    init_db(settings.database_path)

    asset_url = os.getenv(
        "DEMO_ASSET_URL",
        "https://picsum.photos/seed/agpub/1080/1080",
    ).strip()
    content_hash = compute_content_hash(asset_url, CAPTION, ALT_TEXT)

    with get_conn(settings.database_path) as conn:
        existing = repository.get_approval(conn, APPROVAL_ID)
        if existing:
            print("La aprobación ya existe:")
            print(f"  approval_id : {existing['approval_id']}")
            print(f"  content_hash: {existing['content_hash']}")
            print(f"  asset_url   : {existing['asset_url']}")
            return

        approval = {
            "approval_id": APPROVAL_ID,
            "execution_id": EXECUTION_ID,
            "business_profile_id": PROFILE_ID,
            "verdict": "APROBADO",
            "score": 94,
            "content_hash": content_hash,
            "asset_url": asset_url,
            "caption": CAPTION,
            "alt_text": ALT_TEXT,
            "audit_agent_id": "AG-AUD",
            "audit_agent_version": "1.0.0",
            "approved_at": now_iso(),
            "expires_at": None,
        }
        repository.insert_approval(conn, approval=approval, registered_at=now_iso())

    print("Aprobación de demostración registrada.")
    print(f"  DB          : {settings.database_path}")
    print(f"  approval_id : {APPROVAL_ID}")
    print(f"  execution_id: {EXECUTION_ID}")
    print(f"  asset_url   : {asset_url}")
    print(f"  content_hash: {content_hash}")
    print()
    print("Siguiente paso:")
    print("  1) uvicorn ag_pub.asgi:app --reload")
    print("  2) python scripts/demo_invoke.py --mode dry_run")
    print()
    print("Para publicación real, suba samples/demo_promo.jpg a un hosting HTTPS público")
    print("y exporte DEMO_ASSET_URL con esa URL antes de ejecutar este script.")


if __name__ == "__main__":
    main()
