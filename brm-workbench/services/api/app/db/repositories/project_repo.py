"""Repository for Workspace, Project, and SourceFile entities."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Project, SourceFile, Workspace
from .base import BaseRepository


class ProjectRepository(BaseRepository[Project]):
    """Persistence operations for local research projects and C++17 source files."""

    def __init__(self, db: Session) -> None:
        super().__init__(db, Project)

    def ensure_default_workspace(self) -> Workspace:
        stmt = select(Workspace).limit(1)
        ws = self.db.scalars(stmt).first()
        if ws is None:
            ws = Workspace(name="BRM Research Workspace", owner_label="local-researcher")
            self.db.add(ws)
            self.db.flush()
        return ws

    def list_projects(self, limit: int = 100, offset: int = 0) -> list[Project]:
        stmt = select(Project).order_by(Project.updated_at.desc()).offset(offset).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_source_file(self, file_id: str) -> SourceFile | None:
        return self.db.get(SourceFile, file_id)

    def get_source_file_by_path(self, project_id: str, relative_path: str) -> SourceFile | None:
        stmt = select(SourceFile).where(
            SourceFile.project_id == project_id,
            SourceFile.relative_path == relative_path,
        )
        return self.db.scalars(stmt).first()

    def list_project_files(self, project_id: str) -> list[SourceFile]:
        stmt = select(SourceFile).where(SourceFile.project_id == project_id).order_by(SourceFile.relative_path.asc())
        return list(self.db.scalars(stmt).all())

    def upsert_source_file(
        self,
        project_id: str,
        relative_path: str,
        extension: str,
        content: str,
        line_count: int,
        byte_size: int,
        sha256_hash: str,
    ) -> SourceFile:
        existing = self.get_source_file_by_path(project_id, relative_path)
        if existing is not None:
            existing.extension = extension
            existing.content = content
            existing.line_count = line_count
            existing.byte_size = byte_size
            existing.sha256_hash = sha256_hash
            self.db.flush()
            return existing

        sf = SourceFile(
            project_id=project_id,
            relative_path=relative_path,
            extension=extension,
            content=content,
            line_count=line_count,
            byte_size=byte_size,
            sha256_hash=sha256_hash,
        )
        self.db.add(sf)
        self.db.flush()
        return sf
