"""Database tables. Changes here need a matching Alembic migration in alembic/versions/."""

import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class County(Base):
    __tablename__ = "counties"

    code: Mapped[int] = mapped_column(Integer, primary_key=True)  # official county code, 1 to 47
    name: Mapped[str] = mapped_column(String(40), unique=True)
    # Boundary, loaded later from public boundary data. Used for maps and spatial grouping.
    geom = mapped_column(Geometry("MULTIPOLYGON", srid=4326, spatial_index=False), nullable=True)


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("kind in ('incident','claim')", name="ck_reports_kind"),
        CheckConstraint("lang in ('en','sw')", name="ck_reports_lang"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ref: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)
    source: Mapped[str] = mapped_column(String(20), default="web")
    lang: Mapped[str] = mapped_column(String(2), default="en")
    county_code: Mapped[int] = mapped_column(ForeignKey("counties.code"), index=True)
    place: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(20))
    started: Mapped[str | None] = mapped_column(String(10))
    affected: Mapped[int | None] = mapped_column(Integer)
    channel: Mapped[str | None] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    # Contact details are encrypted with KWELI_CONTACT_KEY and only decrypted for desk users.
    contact_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    # Desk user (token label) handling this report, if any.
    assigned_to: Mapped[str | None] = mapped_column(String(80), index=True)
    embedded_on: Mapped[str | None] = mapped_column(String(120))
    # Salted hash of the sender's network address, for abuse checks. The address itself is never stored.
    sender_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    county: Mapped[County] = relationship(lazy="joined")
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", order_by="Attachment.position"
    )
    notes: Mapped[list["DeskNote"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", order_by="DeskNote.created_at"
    )


class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    storage_key: Mapped[str] = mapped_column(String(200), unique=True)
    original_name: Mapped[str | None] = mapped_column(String(120))
    mime: Mapped[str] = mapped_column(String(40))
    size_bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    # 64-bit difference hash: finds the same picture sent again, even resized or recompressed.
    dhash: Mapped[str] = mapped_column(String(16), index=True)
    file_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    report: Mapped[Report] = relationship(back_populates="attachments")


class DeskNote(Base):
    __tablename__ = "desk_notes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(80))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    report: Mapped[Report] = relationship(back_populates="notes")


class FactCheck(Base):
    """An internal fact-check of a claim. Written by the desk, approved by an editor.

    draft -> in_review -> approved. Changing the content while in review clears the approval,
    so the editor always approves the final text. Once approved, changes are made as corrections.
    """

    __tablename__ = "fact_checks"
    __table_args__ = (
        CheckConstraint("status in ('draft','in_review','approved')", name="ck_fact_checks_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ref: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    claim: Mapped[str] = mapped_column(Text)  # the claim as people are sharing it
    topic: Mapped[str] = mapped_column(String(20), index=True)
    harm: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)
    verdict: Mapped[str | None] = mapped_column(String(12), index=True)
    headline_en: Mapped[str | None] = mapped_column(String(300))
    headline_sw: Mapped[str | None] = mapped_column(String(300))
    explanation_en: Mapped[str | None] = mapped_column(Text)
    explanation_sw: Mapped[str | None] = mapped_column(Text)
    # [{"title": ..., "url": ...}]
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    # Optional: a health expert the desk consulted, and what they said.
    expert_name: Mapped[str | None] = mapped_column(String(200))
    expert_note: Mapped[str | None] = mapped_column(Text)
    # [{"by": label, "at": iso time}]
    approvals: Mapped[list] = mapped_column(JSONB, default=list)
    # [{"by": label, "at": iso time, "note": ..., "verdict_from": ..., "verdict_to": ...}]
    corrections: Mapped[list] = mapped_column(JSONB, default=list)
    created_by: Mapped[str] = mapped_column(String(80))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    reports: Mapped[list[Report]] = relationship(
        secondary="fact_check_reports", order_by="Report.created_at.desc()", viewonly=True
    )


class FactCheckReport(Base):
    """Links reports of the same claim to one fact-check."""

    __tablename__ = "fact_check_reports"

    fact_check_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fact_checks.id", ondelete="CASCADE"), primary_key=True
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    linked_by: Mapped[str] = mapped_column(String(80))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    """Append-only record of who did what. Rows are never updated or deleted by the application."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
