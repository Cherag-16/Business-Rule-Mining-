"""Tests for Vercel container runtime settings, PostgreSQL URL normalization, and serverless execution."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

WORKBENCH_ROOT = Path(__file__).resolve().parents[2]
API_ROOT = WORKBENCH_ROOT / "services" / "api"
for p in (str(WORKBENCH_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.config import Settings, get_settings, normalize_database_url  # noqa: E402
from app.db.session import Base, reset_engine_for_tests  # noqa: E402
from app.main import create_app  # noqa: E402


def test_normalize_database_url_converts_postgres_schemes() -> None:
    assert normalize_database_url("postgres://u:p@db.example/n") == "postgresql+psycopg://u:p@db.example/n"
    assert normalize_database_url("postgresql://u:p@db.example/n") == "postgresql+psycopg://u:p@db.example/n"
    assert (
        normalize_database_url("postgresql+psycopg://u:p@db.example/n")
        == "postgresql+psycopg://u:p@db.example/n"
    )
    assert normalize_database_url("sqlite:///./data/brm.db") == "sqlite:///./data/brm.db"


def test_vercel_env_triggers_serverless_defaults_and_postgres_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL_POOLED", raising=False)
    monkeypatch.delenv("UPLOAD_DIR", raising=False)
    monkeypatch.setenv("POSTGRES_URL", "postgres://user:pass@ep-cool.neon.tech/neondb?sslmode=require")
    monkeypatch.setenv("VERCEL", "1")
    s = Settings(_env_file=None)
    assert s.is_serverless is True
    assert s.upload_dir == "/tmp/brm-workbench-uploads"
    assert s.database_url == "postgresql+psycopg://user:pass@ep-cool.neon.tech/neondb?sslmode=require"


def test_brm_serverless_without_postgres_falls_back_to_tmp_sqlite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL_POOLED", raising=False)
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    monkeypatch.delenv("PRISMA_DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("BRM_SERVERLESS", "1")
    s = Settings(_env_file=None)
    assert s.is_serverless is True
    assert s.database_url == "sqlite:////tmp/brm_workbench.db"
    assert s.upload_dir == "/tmp/brm-workbench-uploads"


def test_serverless_runs_experiment_synchronously_when_sync_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "vercel_sync.db"
    upload_dir = tmp_path / "uploads"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("VERCEL", "1")
    get_settings.cache_clear()
    engine = reset_engine_for_tests(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=engine)

    try:
        app = create_app()
        with TestClient(app) as client:
            create_resp = client.post(
                "/api/experiments",
                json={
                    "name": "Serverless Static Run",
                    "benchmark_version": "DEV-FIXTURES-v0.1",
                    "mode": "static_only",
                    "ablation_code": None,
                    "execution_mode": "research",
                },
            )
            assert create_resp.status_code == 201
            exp_id = create_resp.json()["id"]

            # Even with sync=false, serverless executes before returning HTTP 200
            run_resp = client.post(f"/api/experiments/{exp_id}/run?sync=false")
            assert run_resp.status_code == 200
            assert run_resp.json()["state"] == "VALID"
    finally:
        get_settings.cache_clear()


def test_vercel_deployment_files_exist_and_are_valid() -> None:
    vercel_cfg = json.loads((WORKBENCH_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["framework"] == "container"
    dockerfile = (WORKBENCH_ROOT / "Dockerfile.vercel").read_text(encoding="utf-8")
    assert "clang" in dockerfile
    assert "uvicorn app.main:app" in dockerfile
    assert "${PORT:-80}" in dockerfile
