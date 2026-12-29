"""Common Pydantic schemas."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    database_connected: bool
    database_dialect: str
    clang_available: bool
    clang_binary_path: str | None
    clang_version: str
    clang_target_triple: str | None
    configured_llm_providers: dict[str, bool]
    default_llm_provider: str
    default_llm_model: str
    analyzer_version: str
    evaluator_version: str


class PaginatedResponse(BaseModel):
    items: list[Any]
    total: int
    limit: int
    offset: int
