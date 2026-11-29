from __future__ import annotations

import hashlib
import io
from dataclasses import asdict, dataclass
from typing import Protocol
from urllib.parse import urljoin

import httpx
from PIL import Image, UnidentifiedImageError

from .config import Settings
from .hashing import normalize_asset_sha256
from .models import AgentError
from .security import validate_asset_url

ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/jpg",
    "application/octet-stream",
    "binary/octet-stream",
}


@dataclass
class MediaInfo:
    final_url: str
    content_type: str
    width: int
    height: int
    size_bytes: int
    sha256: str
    format: str
    aspect_ratio: float

    def to_dict(self) -> dict:
        return asdict(self)


class MediaInspector(Protocol):
    def inspect(self, url: str, expected_sha256: str | None = None) -> MediaInfo: ...


class HttpMediaInspector:
    """Descarga y valida la imagen exactamente como la verá Instagram.

    Comprueba accesibilidad HTTPS, tipo de contenido, tamaño máximo, formato
    JPEG, dimensiones y relación de aspecto. Devuelve además el SHA-256 binario
    para detectar que el archivo no cambió después de la auditoría.
    """

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client or httpx.Client(
            timeout=settings.http_timeout_seconds,
            follow_redirects=False,
            headers={
                "User-Agent": "AG-PUB/1.0 (+validador-de-assets)",
                "Accept": "image/jpeg,image/*;q=0.8,*/*;q=0.5",
            },
        )

    def close(self) -> None:
        self._client.close()

    def inspect(self, url: str, expected_sha256: str | None = None) -> MediaInfo:
        current = (url or "").strip()
        data: bytes | None = None
        content_type = ""

        for _ in range(self.settings.max_asset_redirects + 1):
            validate_asset_url(current, self.settings)
            try:
                with self._client.stream("GET", current) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            raise AgentError(
                                "EXTERNAL_API_ERROR",
                                "El asset respondió una redirección sin destino",
                                retryable=False,
                                details={"reason": "asset_redirect_invalid", "http_status": response.status_code},
                            )
                        current = urljoin(current, location)
                        continue

                    if response.status_code != 200:
                        raise AgentError(
                            "EXTERNAL_API_ERROR",
                            f"El asset respondió HTTP {response.status_code}",
                            retryable=response.status_code >= 500,
                            details={
                                "reason": "asset_http_error",
                                "http_status": response.status_code,
                                "url": current,
                            },
                        )

                    content_type = (
                        response.headers.get("content-type", "").split(";")[0].strip().lower()
                    )
                    if content_type and content_type not in ALLOWED_CONTENT_TYPES:
                        raise AgentError(
                            "INVALID_INPUT",
                            f"El asset no es una imagen JPEG (content-type: {content_type})",
                            details={"reason": "asset_content_type", "content_type": content_type},
                        )

                    declared_length = response.headers.get("content-length")
                    if declared_length and int(declared_length) > self.settings.max_image_bytes:
                        raise AgentError(
                            "INVALID_INPUT",
                            "La imagen excede el tamaño máximo permitido por Instagram",
                            details={
                                "reason": "asset_too_large",
                                "max_bytes": self.settings.max_image_bytes,
                            },
                        )

                    chunks: list[bytes] = []
                    total = 0
                    for chunk in response.iter_bytes():
                        total += len(chunk)
                        if total > self.settings.max_image_bytes:
                            raise AgentError(
                                "INVALID_INPUT",
                                "La imagen excede el tamaño máximo permitido por Instagram",
                                details={
                                    "reason": "asset_too_large",
                                    "max_bytes": self.settings.max_image_bytes,
                                },
                            )
                        chunks.append(chunk)
                    data = b"".join(chunks)
                    break
            except httpx.TimeoutException as exc:
                raise AgentError(
                    "TIMEOUT",
                    "Timeout al descargar el asset para validarlo",
                    retryable=True,
                    details={"reason": "asset_timeout", "url": current},
                ) from exc
            except httpx.RequestError as exc:
                raise AgentError(
                    "EXTERNAL_API_ERROR",
                    "No se pudo descargar el asset para validarlo",
                    retryable=True,
                    details={"reason": "asset_unreachable", "url": current, "error": type(exc).__name__},
                ) from exc
        else:
            raise AgentError(
                "EXTERNAL_API_ERROR",
                "El asset excede el número máximo de redirecciones",
                retryable=False,
                details={"reason": "asset_too_many_redirects"},
            )

        if not data:
            raise AgentError(
                "INVALID_INPUT",
                "El asset está vacío",
                details={"reason": "asset_empty", "url": current},
            )

        digest = hashlib.sha256(data).hexdigest()
        if expected_sha256:
            try:
                expected = normalize_asset_sha256(expected_sha256)
            except ValueError as exc:
                raise AgentError(
                    "INVALID_INPUT",
                    "asset_sha256 tiene un formato inválido",
                    details={"reason": "asset_sha256_invalid"},
                ) from exc
            if digest != expected:
                raise AgentError(
                    "INVALID_INPUT",
                    "El archivo del asset no coincide con el asset_sha256 aprobado",
                    details={
                        "reason": "asset_sha256_mismatch",
                        "expected": expected,
                        "actual": digest,
                    },
                )

        try:
            with Image.open(io.BytesIO(data)) as image:
                image_format = (image.format or "").upper()
                width, height = image.size
                image.verify()
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise AgentError(
                "INVALID_INPUT",
                "El asset no es una imagen válida",
                details={"reason": "asset_not_image"},
            ) from exc

        if image_format != "JPEG":
            raise AgentError(
                "INVALID_INPUT",
                f"Instagram exige JPEG para publicaciones de imagen (recibido: {image_format or 'desconocido'})",
                details={"reason": "asset_format", "format": image_format},
            )

        if width < self.settings.min_image_side or height < self.settings.min_image_side:
            raise AgentError(
                "INVALID_INPUT",
                f"La imagen es demasiado pequeña ({width}x{height}); mínimo {self.settings.min_image_side}px por lado",
                details={"reason": "asset_too_small", "width": width, "height": height},
            )

        if width > self.settings.max_image_width or height > self.settings.max_image_height:
            raise AgentError(
                "INVALID_INPUT",
                f"La imagen excede las dimensiones admitidas ({width}x{height})",
                details={
                    "reason": "asset_dimensions",
                    "width": width,
                    "height": height,
                    "max_width": self.settings.max_image_width,
                    "max_height": self.settings.max_image_height,
                },
            )

        aspect_ratio = width / height
        if (
            aspect_ratio < self.settings.min_aspect_ratio
            or aspect_ratio > self.settings.max_aspect_ratio
        ):
            raise AgentError(
                "INVALID_INPUT",
                f"Relación de aspecto no admitida ({aspect_ratio:.3f}); Instagram permite entre "
                f"{self.settings.min_aspect_ratio} (4:5) y {self.settings.max_aspect_ratio} (1.91:1)",
                details={
                    "reason": "asset_aspect_ratio",
                    "aspect_ratio": round(aspect_ratio, 4),
                    "width": width,
                    "height": height,
                },
            )

        return MediaInfo(
            final_url=current,
            content_type=content_type or "image/jpeg",
            width=width,
            height=height,
            size_bytes=len(data),
            sha256=digest,
            format=image_format,
            aspect_ratio=round(aspect_ratio, 4),
        )
