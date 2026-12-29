"""Health check endpoint verifying database, Clang toolchain, and LLM configuration."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

WORKBENCH_ROOT = Path(__file__).resolve().parents[5]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from analysis.clang import discover_clang_toolchain  # noqa: E402
from ...core.config import Settings, get_settings  # noqa: E402
from ...db.session import get_db  # noqa: E402
from ...schemas.common import HealthResponse  # noqa: E402

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    clang_info = discover_clang_toolchain(
        configured_path=settings.clang_binary_path,
        configured_target=settings.clang_target_triple,
    )
    dialect = "sqlite" if settings.database_url.startswith("sqlite") else "postgresql"

    return HealthResponse(
        status="ok" if (db_ok and clang_info.available) else "degraded",
        app_name=settings.app_name,
        environment=settings.app_env,
        database_connected=db_ok,
        database_dialect=dialect,
        clang_available=clang_info.available,
        clang_binary_path=clang_info.binary_path,
        clang_version=clang_info.version_text,
        clang_target_triple=clang_info.target_triple,
        configured_llm_providers=settings.configured_providers(),
        default_llm_provider=settings.llm_provider,
        default_llm_model=settings.llm_model_id,
        analyzer_version=settings.analyzer_version,
        evaluator_version=settings.evaluator_version,
    )
