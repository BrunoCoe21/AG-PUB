"""Genera una imagen JPEG de demostración compatible con Instagram (1:1).

Uso:
    python scripts/make_sample_image.py
    python scripts/make_sample_image.py --width 1080 --height 1350
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def build(width: int, height: int) -> Image.Image:
    image = Image.new("RGB", (width, height), "#101820")
    draw = ImageDraw.Draw(image)

    # Fondo degradado vertical.
    top = (16, 24, 32)
    bottom = (196, 30, 58)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3))
        draw.line([(0, y), (width, y)], fill=color)

    # Círculos decorativos.
    draw.ellipse(
        [width * 0.62, -height * 0.18, width * 1.2, height * 0.45],
        fill=(255, 210, 63),
    )
    draw.ellipse(
        [-width * 0.15, height * 0.66, width * 0.35, height * 1.12],
        fill=(255, 255, 255),
    )

    # Textos.
    margin = int(width * 0.08)
    draw.text((margin, int(height * 0.20)), "RETAILVENTURE", font=load_font(int(width * 0.085), True), fill="white")
    draw.text((margin, int(height * 0.33)), "LIQUIDACIÓN", font=load_font(int(width * 0.13), True), fill=(255, 210, 63))
    draw.text((margin, int(height * 0.47)), "DEPORTIVA", font=load_font(int(width * 0.13), True), fill="white")
    draw.text((margin, int(height * 0.65)), "HASTA 20% OFF", font=load_font(int(width * 0.065), True), fill="white")
    draw.text((margin, int(height * 0.75)), "Solo este fin de semana", font=load_font(int(width * 0.045)), fill=(230, 230, 230))
    draw.text((margin, int(height * 0.87)), "#RetailVenture  #Deporte", font=load_font(int(width * 0.038)), fill=(255, 210, 63))
    draw.text((margin, int(height * 0.94)), "Imagen de demostración · datos ficticios", font=load_font(int(width * 0.025)), fill=(200, 200, 200))
    return image


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--out", type=Path, default=ROOT / "samples" / "demo_promo.jpg")
    args = parser.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    image = build(args.width, args.height)
    image.save(args.out, format="JPEG", quality=92, optimize=True)
    print(f"Imagen creada: {args.out} ({args.width}x{args.height}, {args.out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
