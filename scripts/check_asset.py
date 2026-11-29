"""Valida un asset como lo hará AG-PUB (HTTPS, JPEG, dimensiones, peso, hash).

Uso:
    python scripts/check_asset.py https://mi-cdn.com/imagen.jpg
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ag_pub.config import get_settings  # noqa: E402
from ag_pub.media import HttpMediaInspector  # noqa: E402
from ag_pub.models import AgentError  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--asset-sha256", default=None)
    args = parser.parse_args()

    settings = get_settings()
    inspector = HttpMediaInspector(settings)
    try:
        info = inspector.inspect(args.url, args.asset_sha256)
        print(json.dumps(info.to_dict(), ensure_ascii=False, indent=2))
    except AgentError as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False, indent=2))
        raise SystemExit(2)
    finally:
        inspector.close()


if __name__ == "__main__":
    main()
