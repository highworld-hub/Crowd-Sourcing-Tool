"""Audit log helper. Every desk action that reads personal data or changes a record goes through here."""

from sqlalchemy.orm import Session

from .models import AuditEvent


def record(db: Session, *, actor: str, action: str, entity_type: str, entity_id: str, **details) -> None:
    db.add(
        AuditEvent(actor=actor, action=action, entity_type=entity_type, entity_id=entity_id, details=details)
    )
