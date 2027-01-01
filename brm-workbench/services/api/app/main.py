"""FastAPI application entrypoint for BRM Workbench."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import sys

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

API_ROOT = Path(__file__).resolve().parents[1]
WORKBENCH_ROOT = API_ROOT.parents[1]
for p in (str(API_ROOT), str(WORKBENCH_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.api.routes import analysis, benchmarks, experiments, health, metrics, projects, reports, rules, slicing, source  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.logging import configure_logging, get_logger  # noqa: E402
from app.db.session import Base, get_engine, get_session_factory  # noqa: E402
from app.services.benchmark_service import BenchmarkService  # noqa: E402


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = get_logger("brm_workbench.startup")
    Base.metadata.create_all(bind=get_engine())
    db = get_session_factory()()
    try:
        BenchmarkService(db, settings).import_dev_fixtures_if_missing()
    except IntegrityError:
        db.rollback()
    finally:
        db.close()
    logger.info(
        "workbench_api_started",
        app_name=settings.app_name,
        environment=settings.app_env,
        database_dialect="sqlite" if settings.database_url.startswith("sqlite") else "postgresql",
    )
    yield
    logger.info("workbench_api_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="BRM Workbench API",
        description="Hybrid LLM + Static Analysis Research Workbench — Cherag Saxena",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(projects.router)
    app.include_router(source.router)
    app.include_router(analysis.router)
    app.include_router(slicing.router)
    app.include_router(rules.router)
    app.include_router(benchmarks.router)
    app.include_router(experiments.router)
    app.include_router(metrics.router)
    app.include_router(reports.router)

    # Serve built React SPA when present (for production or single-server demo)
    dist_dir = WORKBENCH_ROOT / "apps" / "web" / "dist"
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith("api/") or full_path in ("docs", "openapi.json", "redoc"):
                raise HTTPException(status_code=404, detail="Not found")
            index_html = dist_dir / "index.html"
            if index_html.exists():
                return FileResponse(str(index_html))
            raise HTTPException(status_code=404, detail="Frontend build missing")

    return app


app = create_app()
