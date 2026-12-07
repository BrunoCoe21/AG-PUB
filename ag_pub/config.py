from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración del agente.

    Todas las variables se leen del entorno con el prefijo ``AG_PUB_`` o de un
    archivo ``.env``. Los secretos (token de Instagram, claves de IA) nunca se
    escriben en el código ni se devuelven en las respuestas.
    """

    model_config = SettingsConfigDict(
        env_prefix="AG_PUB_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Identidad / contrato
    agent_id: str = "AG-PUB"
    agent_name: str = "Publicador Instagram"
    agent_version: str = "1.0.0"
    contract_version: str = "1.0"
    supported_contract_versions: str = "1.0"
    env: str = "development"
    log_level: str = "INFO"

    # Persistencia
    database_path: Path = Path("./data/ag_pub.db")
    database_url: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices("AG_PUB_DATABASE_URL", "DATABASE_URL"),
    )
    admin_api_key: str = ""

    # Verificación de aprobaciones
    approval_verify_mode: Literal["local", "remote"] = "local"
    ag_aud_base_url: str = ""
    approval_ttl_hours: int = 24
    clock_skew_seconds: int = 300
    approval_http_timeout_seconds: float = 10.0

    # Instagram Graph API
    instagram_adapter: Literal["graph", "mock"] = "graph"
    ig_user_id: str = ""
    ig_access_token: str = Field(default="", repr=False)
    ig_graph_version: str = "v23.0"
    ig_base_url: str = "https://graph.facebook.com"
    ig_publish_timeout_seconds: int = 60
    ig_poll_interval_seconds: float = 2.0
    max_publication_retries: int = 2

    # Validación general
    http_timeout_seconds: float = 30.0
    max_caption_chars: int = 2200
    max_alt_text_chars: int = 1000
    max_hashtags: int = 30

    # Validación de imágenes
    max_image_bytes: int = 8 * 1024 * 1024
    min_image_side: int = 320
    max_image_width: int = 1440
    max_image_height: int = 1800
    min_aspect_ratio: float = 0.8
    max_aspect_ratio: float = 1.91
    allow_http_assets: bool = False
    allow_private_asset_hosts: bool = False
    max_asset_redirects: int = 3

    # Duplicados / idempotencia
    duplicate_content_policy: Literal["warn", "block", "ignore"] = "warn"
    idempotency_ttl_hours: int = 24

    # Preflight con IA (opcional, advisory: nunca bloquea ni reescribe)
    ai_preflight_enabled: bool = False
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_api_key: str = Field(default="", repr=False)
    ai_timeout_seconds: float = 20.0

    # ------------------------------------------------------------------
    @property
    def supported_contract_version_list(self) -> list[str]:
        return [v.strip() for v in self.supported_contract_versions.split(",") if v.strip()]

    @property
    def schema_path(self) -> Path:
        return Path(__file__).resolve().parent.parent / "sql" / "schema.sql"

    @property
    def instagram_configured(self) -> bool:
        return bool(self.ig_user_id and self.ig_access_token)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
