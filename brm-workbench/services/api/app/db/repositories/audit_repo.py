"""Repository for AuditEvent provenance logging."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AuditEvent
from .base import BaseRepository


class AuditRepository(BaseRepository[AuditEvent]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, AuditEvent)

    def record(
        self,
        entity_type: str,
        entity_id: str,
        event_type: str,
        from_state: str | None = None,
        to_state: str | None = None,
        actor: str = "system",
        details: dict[str, Any] | None = None,
    ) -> AuditEvent:
        evt = AuditEvent(
            entity_type=entity_type,
            entity_id=entity_id,
            event_type=event_type,
            from_state=from_state,
            to_state=to_state,
            actor=actor,
            details_json=details or {},
        )
        self.db.add(evt)
        self.db.flush()
        return evt

    def list_for_entity(self, entity_type: str, entity_id: str) -> list[AuditEvent]:
        stmt = (
            select(AuditEvent)
            .where(AuditEvent.entity_type == entity_type, AuditEvent.entity_id == entity_id)
            .order_by(AuditEvent.created_at.asc())
        )
        return list(self.db.scalars(stmt).all())
