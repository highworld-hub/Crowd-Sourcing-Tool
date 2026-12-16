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
    # Claims: the post or video where the reporter saw it (see app/links.py). Never fetched by the server.
    link: Mapped[str | None] = mapped_column(String(500))
    link_canonical: Mapped[str | None] = mapped_column(String(500), index=True)
    link_platform: Mapped[str | None] = mapped_column(String(20))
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
    videos: Mapped[list["Video"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", order_by="Video.created_at"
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
    # Findings from the original photo's metadata (camera, dates, editing, GPS county check,
    # Content Credentials). No GPS coordinates here. See app/photometa.py.
    meta_summary: Mapped[dict | None] = mapped_column(JSONB)
    # Everything the original's metadata held, GPS coordinates included, encrypted with KWELI_CONTACT_KEY.
    meta_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    # Set for keyframes taken from a video: which video, and where in it (milliseconds).
    video_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), index=True
    )
    frame_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    report: Mapped[Report] = relationship(back_populates="attachments")


class Video(Base):
    """A video sent with an incident report, ideally recorded in the form at the scene.

    The report is saved first; the video arrives in a second request with a one-time upload token.
    The server then strips its metadata, converts it to MP4 for playback, and takes keyframes, which
    are stored as attachments so they get the same checks as photos.
    """

    __tablename__ = "videos"
    __table_args__ = (
        CheckConstraint(
            "status in ('awaiting_upload','processing','ready','failed')", name="ck_videos_status"
        ),
        CheckConstraint("source in ('recorded','camera_app','upload')", name="ck_videos_source"),
        CheckConstraint("kind in ('video','audio')", name="ck_videos_kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="awaiting_upload", index=True)
    # recorded: filmed inside the form; camera_app: the phone's camera opened from the form; upload: a file.
    source: Mapped[str] = mapped_column(String(12))
    # video: a video from the scene; audio: a voice note. Both are recordings with the same checks.
    kind: Mapped[str] = mapped_column(String(8), default="video")
    # What the form said about the recording (times on the reporter's phone clock, size, type).
    declared: Mapped[dict] = mapped_column(JSONB, default=dict)
    # How soon after filming it was sent, worked out from the phone's own clock.
    freshness: Mapped[dict | None] = mapped_column(JSONB)
    # Where the phone was while filming, if the reporter allowed it: county check open, coordinates encrypted.
    location_check: Mapped[dict | None] = mapped_column(JSONB)
    location_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    upload_token_hash: Mapped[str | None] = mapped_column(String(64))
    upload_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The converted video (MP4, no metadata).
    storage_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    mime: Mapped[str | None] = mapped_column(String(40))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    meta_summary: Mapped[dict | None] = mapped_column(JSONB)
    meta_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What is said in the recording (faster-whisper on this server): pending, done, failed or off.
    transcript_status: Mapped[str | None] = mapped_column(String(10))
    # {"text", "language", "language_probability", "segments": [{"start", "end", "text"}], "model"}
    transcript: Mapped[dict | None] = mapped_column(JSONB)

    report: Mapped[Report] = relationship(back_populates="videos")
    keyframes: Mapped[list[Attachment]] = relationship(order_by="Attachment.frame_ms", viewonly=True)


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


class Alert(Base):
    """A possible outbreak: incident reports of one kind from one county close together in time.

    Created and grown automatically as reports arrive (see app/alerts.py). The desk records when the
    county health team was told, and closes the alert when it is dealt with.
    """

    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint("status in ('active','closed')", name="ck_alerts_status"),
        CheckConstraint("severity in ('low','medium','high')", name="ck_alerts_severity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ref: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    county_code: Mapped[int] = mapped_column(ForeignKey("counties.code"), index=True)
    group: Mapped[str] = mapped_column(String(12))  # see reference.ALERT_GROUPS
    severity: Mapped[str] = mapped_column(String(8), default="low", index=True)
    status: Mapped[str] = mapped_column(String(8), default="active", index=True)
    first_report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    county_informed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    county_informed_by: Mapped[str | None] = mapped_column(String(80))
    county_informed_note: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[str | None] = mapped_column(String(80))
    close_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    county: Mapped[County] = relationship(lazy="joined")
    reports: Mapped[list[Report]] = relationship(
        secondary="alert_reports", order_by="Report.created_at", viewonly=True
    )


class AlertReport(Base):
    """Reports in an alert. A report belongs to at most one alert."""

    __tablename__ = "alert_reports"

    alert_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("alerts.id", ondelete="CASCADE"), primary_key=True
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True, unique=True
    )
    added_by: Mapped[str] = mapped_column(String(80))  # "system" when grouped automatically
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StoryLead(Base):
    """An internal brief for the newsroom, built from reports, alerts and fact-checks.

    draft -> sent (marked as sent to the newsroom). Nothing is published from the portal.
    """

    __tablename__ = "story_leads"
    __table_args__ = (CheckConstraint("status in ('draft','sent')", name="ck_story_leads_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ref: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(8), default="draft", index=True)
    verification: Mapped[str] = mapped_column(String(20), default="unverified")
    county_code: Mapped[int | None] = mapped_column(ForeignKey("counties.code"), index=True)
    topic: Mapped[str | None] = mapped_column(String(20))
    title: Mapped[str | None] = mapped_column(String(300))  # working headline
    summary: Mapped[str | None] = mapped_column(Text)
    known: Mapped[str | None] = mapped_column(Text)
    unknown: Mapped[str | None] = mapped_column(Text)
    reporter_followup: Mapped[str | None] = mapped_column(Text)
    angles: Mapped[str | None] = mapped_column(Text)
    advice: Mapped[str | None] = mapped_column(Text)  # public-health advice the story should carry
    # [{"title": ..., "url": ...}]
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    # A photo from one of the lead's reports, flagged for the newsroom to consider.
    photo_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("attachments.id", ondelete="SET NULL"))
    photo_note: Mapped[str | None] = mapped_column(Text)
    alert_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"))
    created_by: Mapped[str] = mapped_column(String(80))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_by: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    county: Mapped[County | None] = relationship(lazy="joined")
    alert: Mapped["Alert | None"] = relationship(lazy="joined")
    photo: Mapped[Attachment | None] = relationship()
    reports: Mapped[list[Report]] = relationship(
        secondary="story_lead_reports", order_by="Report.created_at", viewonly=True
    )
    fact_checks: Mapped[list[FactCheck]] = relationship(
        secondary="story_lead_fact_checks", order_by="FactCheck.created_at", viewonly=True
    )


class StoryLeadReport(Base):
    """Reports ticked as source material for a story lead."""

    __tablename__ = "story_lead_reports"

    lead_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story_leads.id", ondelete="CASCADE"), primary_key=True
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class StoryLeadFactCheck(Base):
    """Fact-checks ticked as source material for a story lead."""

    __tablename__ = "story_lead_fact_checks"

    lead_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story_leads.id", ondelete="CASCADE"), primary_key=True
    )
    fact_check_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fact_checks.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class PhotoReading(Base):
    """What Claude saw in a report photo. Kept so a photo is only read (and paid for) once."""

    __tablename__ = "photo_readings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    attachment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attachments.id", ondelete="CASCADE"), index=True
    )
    model: Mapped[str] = mapped_column(String(60))
    result: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebSearch(Base):
    """Where else a report photo appears online (reverse image search). Kept so a photo is searched once."""

    __tablename__ = "web_searches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    attachment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attachments.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(60))
    result: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AiCheck(Base):
    """An AI-generated image check on a photo or video keyframe (Hive). Kept so a picture is checked once."""

    __tablename__ = "ai_checks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    attachment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attachments.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(60))
    result: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuthRequest(Base):
    """A sign-in in progress: what we sent to Microsoft, checked when Microsoft sends the person back."""

    __tablename__ = "auth_requests"

    state: Mapped[str] = mapped_column(String(64), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64))
    code_verifier: Mapped[str] = mapped_column(String(128))
    return_to: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoginHandoff(Base):
    """A one-time code, valid for a minute, that the desk app swaps for a session after sign-in."""

    __tablename__ = "login_handoffs"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    name: Mapped[str | None] = mapped_column(String(200))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeskSession(Base):
    """A signed-in desk user. Only a hash of the session token is stored."""

    __tablename__ = "desk_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    name: Mapped[str | None] = mapped_column(String(200))
    method: Mapped[str] = mapped_column(String(20))  # "microsoft"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
