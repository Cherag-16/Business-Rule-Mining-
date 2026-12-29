"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


WORKBENCH_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """Typed runtime settings for BRM Workbench API and analysis engine."""

    model_config = SettingsConfigDict(
        env_file=str(WORKBENCH_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "BRM Workbench"
    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str = f"sqlite:///{(WORKBENCH_ROOT / 'data' / 'brm_workbench.db').as_posix()}"
    upload_dir: str = str(WORKBENCH_ROOT / "data" / "uploads")
    max_file_size_bytes: int = Field(default=1_048_576, ge=1024)
    max_archive_size_bytes: int = Field(default=10_485_760, ge=4096)
    max_archive_files: int = Field(default=500, ge=1)

    clang_binary_path: Optional[str] = None
    clang_target_triple: Optional[str] = None
    clang_timeout_seconds: int = Field(default=20, ge=2, le=120)

    analyzer_version: str = "brm-clang17-ast-cfg-v1.0.0"
    evaluator_version: str = "brm-strict-tp-v1.0.0"

    llm_provider: str = "gemini"
    llm_model_id: str = "gemini-2.5-flash"
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_timeout_seconds: int = Field(default=45, ge=5, le=300)
    llm_max_retries: int = Field(default=2, ge=0, le=5)

    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: Optional[str] = None

    llm_input_price_per_1k: Optional[float] = None
    llm_output_price_per_1k: Optional[float] = None

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        if not path.is_absolute():
            path = WORKBENCH_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path

    def configured_providers(self) -> dict[str, bool]:
        """Report provider credential availability without ever exposing secret values."""
        return {
            "gemini": bool(self.gemini_api_key and self.gemini_api_key.strip()),
            "openai": bool(self.openai_api_key and self.openai_api_key.strip()),
            "anthropic": bool(self.anthropic_api_key and self.anthropic_api_key.strip()),
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
