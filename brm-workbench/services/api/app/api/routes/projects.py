"""Project management routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ...core.config import Settings, get_settings
from ...db.session import get_db
from ...schemas.workspace import ProjectCreate, ProjectOut, SourceFileOut
from ...services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _to_project_out(project, file_count: int) -> ProjectOut:  # type: ignore[no-untyped-def]
    return ProjectOut(
        id=project.id,
        workspace_id=project.workspace_id,
        name=project.name,
        description=project.description,
        source_hash=project.source_hash,
        file_count=file_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("", response_model=list[ProjectOut])
def list_projects(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[ProjectOut]:
    svc = WorkspaceService(db, settings)
    rows = svc.list_projects(limit=limit, offset=offset)
    return [_to_project_out(proj, count) for proj, count in rows]


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProjectOut:
    svc = WorkspaceService(db, settings)
    project = svc.create_project(name=payload.name, description=payload.description)
    return _to_project_out(project, 0)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProjectOut:
    svc = WorkspaceService(db, settings)
    try:
        project = svc.get_project_or_raise(project_id)
        files = svc.list_files(project_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_project_out(project, len(files))


@router.get("/{project_id}/files", response_model=list[SourceFileOut])
def list_project_files(
    project_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[SourceFileOut]:
    svc = WorkspaceService(db, settings)
    try:
        files = svc.list_files(project_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [SourceFileOut.model_validate(f) for f in files]
