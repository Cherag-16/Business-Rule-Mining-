"""C++17 source upload, archive import, and source retrieval routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from ...core.config import Settings, get_settings
from ...core.security import UnsafePathError, UnsupportedFileError
from ...db.session import get_db
from ...schemas.workspace import (
    ArchiveImportResult,
    ProjectOut,
    SourceFileDetailOut,
    SourceFileOut,
    SourceUploadRequest,
)
from ...services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/source", tags=["source"])


def _project_out(project, count: int) -> ProjectOut:  # type: ignore[no-untyped-def]
    return ProjectOut(
        id=project.id,
        workspace_id=project.workspace_id,
        name=project.name,
        description=project.description,
        source_hash=project.source_hash,
        file_count=count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.post("/upload", response_model=ArchiveImportResult, status_code=status.HTTP_201_CREATED)
def upload_source_json(
    payload: SourceUploadRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ArchiveImportResult:
    svc = WorkspaceService(db, settings)
    try:
        project, stored = svc.ingest_source_files(
            project_id=payload.project_id,
            project_name=payload.project_name,
            description=payload.description,
            files=[(f.relative_path, f.content) for f in payload.files],
        )
        all_files = svc.list_files(project.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (UnsafePathError, UnsupportedFileError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return ArchiveImportResult(
        project=_project_out(project, len(all_files)),
        imported_files=[SourceFileOut.model_validate(f) for f in stored],
        skipped_files=[],
    )


@router.post("/upload-files", response_model=ArchiveImportResult, status_code=status.HTTP_201_CREATED)
async def upload_multipart_files(
    files: list[UploadFile] = File(...),
    project_id: str | None = Form(default=None),
    project_name: str | None = Form(default=None),
    description: str = Form(default=""),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ArchiveImportResult:
    svc = WorkspaceService(db, settings)
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No files provided.")

    # Single ZIP archive import
    if len(files) == 1 and (files[0].filename or "").lower().endswith(".zip"):
        raw = await files[0].read()
        try:
            project, stored, skipped = svc.ingest_zip_archive(
                archive_bytes=raw,
                project_id=project_id,
                project_name=project_name or Path(files[0].filename or "archive").stem,
                description=description,
            )
            all_files = svc.list_files(project.id)
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except (UnsafePathError, UnsupportedFileError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        return ArchiveImportResult(
            project=_project_out(project, len(all_files)),
            imported_files=[SourceFileOut.model_validate(f) for f in stored],
            skipped_files=skipped,
        )

    decoded_files: list[tuple[str, str]] = []
    for up in files:
        name = up.filename or "unnamed.cpp"
        raw_bytes = await up.read()
        if len(raw_bytes) > settings.max_file_size_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File '{name}' exceeds limit ({settings.max_file_size_bytes} bytes).",
            )
        decoded_files.append((name, raw_bytes.decode("utf-8", errors="replace")))

    try:
        project, stored = svc.ingest_source_files(
            project_id=project_id,
            project_name=project_name,
            description=description,
            files=decoded_files,
        )
        all_files = svc.list_files(project.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (UnsafePathError, UnsupportedFileError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return ArchiveImportResult(
        project=_project_out(project, len(all_files)),
        imported_files=[SourceFileOut.model_validate(f) for f in stored],
        skipped_files=[],
    )


@router.get("/{file_id}", response_model=SourceFileDetailOut)
def get_source_file(
    file_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SourceFileDetailOut:
    svc = WorkspaceService(db, settings)
    try:
        sf = svc.get_file_or_raise(file_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return SourceFileDetailOut.model_validate(sf)
