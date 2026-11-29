"""Calcula el content_hash canónico que AG-PUB exige a AG-AUD.

Uso (caption desde archivo):
    python scripts/hash_content.py --asset-url https://... --caption-file caption.txt

Uso (caption en línea):
    python scripts/hash_content.py --asset-url https://... --caption "Hola #marca"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ag_pub.hashing import canonical_payload, compute_content_hash  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset-url", required=True)
    parser.add_argument("--caption", default=None)
    parser.add_argument("--caption-file", default=None)
    parser.add_argument("--alt-text", default=None)
    parser.add_argument("--asset-sha256", default=None)
    args = parser.parse_args()

    if args.caption_file:
        caption = Path(args.caption_file).read_text(encoding="utf-8")
    elif args.caption is not None:
        caption = args.caption
    else:
        raise SystemExit("Indique --caption o --caption-file")

    print(
        json.dumps(
            {
                "content_hash": compute_content_hash(
                    args.asset_url, caption, args.alt_text, args.asset_sha256
                ),
                "canonical_payload": canonical_payload(
                    args.asset_url, caption, args.alt_text, args.asset_sha256
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
