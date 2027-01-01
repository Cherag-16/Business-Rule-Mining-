"""Workspace & project source management service with strict path & archive safety."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from ..core.config import Settings
from ..core.security import (
    UnsupportedFileError,
    extract_safe_cpp_archive,
    normalize_relative_cpp_path,
    resolve_safe_target,
    sha256_text,
)
from ..db.models import Project, SourceFile
from ..db.repositories import AuditRepository, ProjectRepository


class WorkspaceService:
    """Manages local research projects and untrusted C++17 source ingestion."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.projects = ProjectRepository(db)
        self.audit = AuditRepository(db)

    def create_project(self, name: str, description: str = "") -> Project:
        ws = self.projects.ensure_default_workspace()
        project = Project(
            workspace_id=ws.id,
            name=name.strip(),
            description=description.strip(),
            source_hash="",
        )
        self.projects.add(project)
        project_dir = (self.settings.upload_path / project.id).resolve()
        project_dir.mkdir(parents=True, exist_ok=True)
        project.root_path = str(project_dir)
        self.audit.record(
            entity_type="project",
            entity_id=project.id,
            event_type="project_created",
            details={"name": project.name},
        )
        self.db.commit()
        self.db.refresh(project)
        return project

    def list_projects(self, limit: int = 100, offset: int = 0) -> list[tuple[Project, int]]:
        items = self.projects.list_projects(limit=limit, offset=offset)
        result: list[tuple[Project, int]] = []
        for proj in items:
            files = self.projects.list_project_files(proj.id)
            result.append((proj, len(files)))
        return result

    def get_project_or_raise(self, project_id: str) -> Project:
        project = self.projects.get(project_id)
        if project is None:
            raise LookupError(f"Project '{project_id}' not found.")
        return project

    def list_files(self, project_id: str) -> list[SourceFile]:
        self.get_project_or_raise(project_id)
        return self.projects.list_project_files(project_id)

    def get_file_or_raise(self, file_id: str) -> SourceFile:
        sf = self.projects.get_source_file(file_id)
        if sf is None:
            raise LookupError(f"Source file '{file_id}' not found.")
        return sf

    def ingest_source_files(
        self,
        project_id: str | None,
        project_name: str | None,
        description: str,
        files: list[tuple[str, str]],
    ) -> tuple[Project, list[SourceFile]]:
        if project_id:
            project = self.get_project_or_raise(project_id)
        else:
            name = (project_name or "Untitled C++17 Project").strip()
            project = self.create_project(name=name, description=description)

        project_dir = (
            (self.settings.upload_path / project.id).resolve()
            if (self.settings.is_serverless or not project.root_path)
            else Path(project.root_path).resolve()
        )
        try:
            project_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            project_dir = (self.settings.upload_path / project.id).resolve()
            project_dir.mkdir(parents=True, exist_ok=True)
        project.root_path = str(project_dir)

        stored: list[SourceFile] = []
        for raw_rel, content in files:
            rel_path = normalize_relative_cpp_path(raw_rel)
            encoded = content.encode("utf-8")
            if len(encoded) > self.settings.max_file_size_bytes:
                raise UnsupportedFileError(
                    f"File '{rel_path}' ({len(encoded)} bytes) exceeds max limit "
                    f"({self.settings.max_file_size_bytes} bytes)."
                )

            target = resolve_safe_target(project_dir, rel_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

            ext = Path(rel_path).suffix.lower()
            line_count = len(content.splitlines()) or 1
            file_hash = sha256_text(content)
            sf = self.projects.upsert_source_file(
                project_id=project.id,
                relative_path=rel_path,
                extension=ext,
                content=content,
                line_count=line_count,
                byte_size=len(encoded),
                sha256_hash=file_hash,
            )
            stored.append(sf)

        self._refresh_project_hash(project)
        self.audit.record(
            entity_type="project",
            entity_id=project.id,
            event_type="source_files_uploaded",
            details={"file_count": len(stored), "files": [f.relative_path for f in stored]},
        )
        self.db.commit()
        self.db.refresh(project)
        return project, stored

    def ingest_zip_archive(
        self,
        archive_bytes: bytes,
        project_id: str | None = None,
        project_name: str | None = None,
        description: str = "",
    ) -> tuple[Project, list[SourceFile], list[str]]:
        extracted, skipped = extract_safe_cpp_archive(
            archive_bytes=archive_bytes,
            max_total_bytes=self.settings.max_archive_size_bytes,
            max_file_bytes=self.settings.max_file_size_bytes,
            max_files=self.settings.max_archive_files,
        )
        if not extracted:
            raise UnsupportedFileError(
                "Archive contained no supported C++17 source or header files "
                "(.cpp, .cc, .cxx, .h, .hpp, .hh, .hxx)."
            )
        project, stored = self.ingest_source_files(
            project_id=project_id,
            project_name=project_name,
            description=description,
            files=extracted,
        )
        return project, stored, skipped

    def _refresh_project_hash(self, project: Project) -> None:
        all_files = self.projects.list_project_files(project.id)
        digest_input = "|".join(f"{f.relative_path}:{f.sha256_hash}" for f in all_files)
        project.source_hash = sha256_text(digest_input)
