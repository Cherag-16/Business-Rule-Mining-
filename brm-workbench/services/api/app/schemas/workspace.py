"""Pydantic schemas for projects and C++17 source file ingestion."""

from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class SourceFileUploadItem(BaseModel):
    relative_path: str = Field(..., min_length=1, max_length=512)
    content: str


class SourceUploadRequest(BaseModel):
    project_id: str | None = None
    project_name: str | None = None
    description: str = ""
    files: list[SourceFileUploadItem] = Field(..., min_length=1)


class SourceFileOut(BaseModel):
    id: str
    project_id: str
    relative_path: str
    extension: str
    line_count: int
    byte_size: int
    sha256_hash: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SourceFileDetailOut(SourceFileOut):
    content: str


class ProjectOut(BaseModel):
    id: str
    workspace_id: str
    name: str
    description: str
    source_hash: str
    file_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ArchiveImportResult(BaseModel):
    project: ProjectOut
    imported_files: list[SourceFileOut]
    skipped_files: list[str]
