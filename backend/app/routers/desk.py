"""Verification desk endpoints. Every call needs a desk token; reads of personal data are audited."""

import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import alerts, audit
from ..aicheck import Hive, get_hive, require_hive
from ..claude import Claude, get_claude, require_claude
from ..config import Settings, get_settings
from ..db import get_db
from ..images import hamming
from ..models import (
    AiCheck,
    Alert,
    Attachment,
    County,
    DeskNote,
    FactCheck,
    FactCheckReport,
    PhotoReading,
    Report,
    StoryLead,
    StoryLeadReport,
    Video,
    WebSearch,
)
from ..notify import notify_alert
from ..reference import COUNTY_CODE_BY_NAME, KINDS, STATUSES
from ..schemas import (
    AttachmentOut,
    CountySummary,
    DeskMe,
    NoteOut,
    PhotoReadingOut,
    ReportDetail,
    ReportSummary,
    ReportUpdate,
)
from ..security import ContactCipher, DeskUser, get_cipher, require_desk_user
from ..storage import Storage, get_storage
from ..websearch import GoogleVision, get_vision, require_vision

router = APIRouter(prefix="/v1/desk", tags=["desk"])

SEEN_BEFORE_BITS = 8  # dHash distance treated as "the same picture"


def _team(settings: Settings) -> list[str]:
    """Everyone on the desk, for assignment: members' work emails, plus access-code labels if codes are on."""
    codes = {e.partition(":")[0] for e in settings.desk_tokens if ":" in e}
    return sorted(settings.members | (codes if settings.access_codes_enabled else set()))


def _summary(r: Report) -> dict:
    return {
        "ref": r.ref,
        "kind": r.kind,
        "status": r.status,
        "assigned_to": r.assigned_to,
        "county": r.county.name,
        "place": r.place,
        "category": r.category,
        "channel": r.channel,
        "link_platform": r.link_platform,
        "affected": r.affected,
        "lang": r.lang,
        "text_preview": r.text[:160],
        "photos": sum(1 for a in r.attachments if a.video_id is None),
        "video_count": len(r.videos),
        "has_contact": r.contact_encrypted is not None,
        "created_at": r.created_at,
    }


def _same_link(db: Session, r: Report) -> list[str]:
    """Other reports that point to the same post or video, newest first."""
    if not r.link_canonical:
        return []
    return list(
        db.scalars(
            select(Report.ref)
            .where(Report.link_canonical == r.link_canonical, Report.id != r.id)
            .order_by(Report.created_at.desc())
            .limit(50)
        )
    )


def _alert_link(a: Alert | None) -> dict | None:
    if a is None:
        return None
    return {"ref": a.ref, "status": a.status, "severity": a.severity, "group": a.group}


def _get_report(db: Session, ref: str) -> Report:
    r = db.scalar(
        select(Report)
        .where(Report.ref == ref)
        .options(selectinload(Report.attachments), selectinload(Report.notes), selectinload(Report.videos))
    )
    if r is None:
        raise HTTPException(404, "Report not found")
    return r


@router.get("/me", response_model=DeskMe, summary="Who is signed in, and the desk team")
def me(user: DeskUser = Depends(require_desk_user), settings: Settings = Depends(get_settings)):
    return DeskMe(
        label=user.label,
        team=_team(settings),
        is_editor=settings.is_editor(user.label),
        name=user.name,
        method=user.method,
        editors=sorted(settings.desk_editors),
        claude=bool(settings.anthropic_api_key),
        web_search=bool(settings.google_vision_api_key),
        ai_check=bool(settings.hive_api_key),
        transcription=settings.transcription != "off",
    )


@router.get("/reports", response_model=list[ReportSummary], summary="List reports, newest first")
def list_reports(
    response: Response,
    kind: str | None = Query(None),
    status: str | None = Query(None),
    county: str | None = Query(None),
    assigned: str | None = Query(None, description='A desk user label, or "none" for unassigned'),
    q: str | None = Query(None, max_length=100, description="Search reference, place and report text"),
    since: datetime | None = Query(None, description="Only reports received after this time"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    query = select(Report)
    if kind:
        if kind not in KINDS:
            raise HTTPException(422, "kind must be incident or claim")
        query = query.where(Report.kind == kind)
    if status:
        if status not in STATUSES:
            raise HTTPException(422, "unknown status")
        query = query.where(Report.status == status)
    if county:
        if county not in COUNTY_CODE_BY_NAME:
            raise HTTPException(422, "unknown county")
        query = query.where(Report.county_code == COUNTY_CODE_BY_NAME[county])
    if assigned:
        query = query.where(
            Report.assigned_to.is_(None) if assigned == "none" else Report.assigned_to == assigned
        )
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(
            or_(
                Report.ref.ilike(like),
                Report.place.ilike(like),
                Report.text.ilike(like),
                Report.link.ilike(like),
                Report.id.in_(select(Video.report_id).where(Video.transcript["text"].astext.ilike(like))),
            )
        )
    if since:
        query = query.where(Report.created_at > since)

    total = db.scalar(select(func.count()).select_from(query.subquery()))
    response.headers["X-Total-Count"] = str(total)
    rows = (
        db.scalars(
            query.options(selectinload(Report.attachments), selectinload(Report.videos))
            .order_by(Report.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        .unique()
        .all()
    )
    return [_summary(r) for r in rows]


@router.get("/reports/{ref}", response_model=ReportDetail, summary="One report with photos and notes")
def get_report(
    ref: str,
    include_contact: bool = Query(False, description="Decrypt the reporter's contact details (logged)"),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    cipher: ContactCipher = Depends(get_cipher),
):
    r = _get_report(db, ref)
    contact = None
    if include_contact and r.contact_encrypted is not None:
        contact = cipher.decrypt(r.contact_encrypted)
        audit.record(
            db, actor=user.label, action="report.contact_viewed", entity_type="report", entity_id=r.ref
        )
    audit.record(db, actor=user.label, action="report.viewed", entity_type="report", entity_id=r.ref)
    db.commit()

    # Photos from other reports, to spot the same picture sent again (dHash within a few bits).
    # Fine for the first tens of thousands of photos; move to a BK-tree or pgvector bit index after that.
    candidates = (
        db.execute(
            select(Attachment.dhash, Report.ref)
            .join(Report, Attachment.report_id == Report.id)
            .where(Attachment.report_id != r.id)
            .order_by(Attachment.created_at.desc())
            .limit(20000)
        ).all()
        if r.attachments
        else []
    )
    attachments, frames = [], {}
    for a in r.attachments:
        seen = sorted({other_ref for h, other_ref in candidates if hamming(h, a.dhash) <= SEEN_BEFORE_BITS})
        out = AttachmentOut(
            id=str(a.id),
            position=a.position,
            mime=a.mime,
            size_bytes=a.size_bytes,
            width=a.width,
            height=a.height,
            sha256=a.sha256,
            dhash=a.dhash,
            file_date=a.file_date,
            url=f"/v1/desk/attachments/{a.id}",
            seen_before=seen[:20],
            reading=_reading_out(_latest_reading(db, a.id)),
            metadata=a.meta_summary,
            has_full_metadata=a.meta_encrypted is not None,
            web_search=_search_out(_latest_search(db, a.id)),
            ai_check=_ai_check_out(_latest_ai_check(db, a.id)),
            frame_ms=a.frame_ms,
        )
        if a.video_id is None:
            attachments.append(out)
        else:
            frames.setdefault(a.video_id, []).append(out)
    videos = [_video_out(v, sorted(frames.get(v.id, []), key=lambda f: f.frame_ms or 0)) for v in r.videos]
    return ReportDetail(
        **_summary(r),
        text=r.text,
        started=r.started,
        source=r.source,
        embedded_on=r.embedded_on,
        link=r.link,
        same_link=_same_link(db, r),
        contact=contact,
        attachments=attachments,
        videos=videos,
        notes=[NoteOut(author=n.author, body=n.body, created_at=n.created_at) for n in r.notes],
        updated_at=r.updated_at,
        alert=_alert_link(alerts.alert_for_report(db, r)),
        story_leads=[
            {"ref": s.ref, "status": s.status, "title": s.title}
            for s in db.scalars(
                select(StoryLead)
                .join(StoryLeadReport, StoryLeadReport.lead_id == StoryLead.id)
                .where(StoryLeadReport.report_id == r.id)
                .order_by(StoryLead.created_at.desc())
            )
        ],
        fact_checks=[
            {
                "ref": f.ref,
                "status": f.status,
                "verdict": f.verdict,
                "headline_en": f.headline_en,
                "claim": f.claim,
            }
            for f in db.scalars(
                select(FactCheck)
                .join(FactCheckReport, FactCheckReport.fact_check_id == FactCheck.id)
                .where(FactCheckReport.report_id == r.id)
                .order_by(FactCheck.created_at.desc())
            )
        ],
    )


@router.patch("/reports/{ref}", response_model=ReportDetail, summary="Change status and/or add a desk note")
def update_report(
    ref: str,
    change: ReportUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    cipher: ContactCipher = Depends(get_cipher),
    settings: Settings = Depends(get_settings),
):
    r = _get_report(db, ref)
    alert_change = None
    if change.assigned_to is not None:
        new_assignee = change.assigned_to.strip() or None
        if new_assignee is not None and new_assignee not in _team(settings):
            raise HTTPException(422, "assigned_to must be a desk user")
        if new_assignee != r.assigned_to:
            audit.record(
                db,
                actor=user.label,
                action="report.assigned",
                entity_type="report",
                entity_id=r.ref,
                old=r.assigned_to,
                new=new_assignee,
            )
            r.assigned_to = new_assignee
    if change.status and change.status != r.status:
        audit.record(
            db,
            actor=user.label,
            action="report.status_changed",
            entity_type="report",
            entity_id=r.ref,
            old=r.status,
            new=change.status,
        )
        r.status = change.status
        # Confirming a report, or marking it a false alarm, can change its alert's severity.
        alert_change = alerts.report_changed(db, r, user.label)
    if change.note:
        db.add(DeskNote(report_id=r.id, author=user.label, body=change.note))
        audit.record(db, actor=user.label, action="report.note_added", entity_type="report", entity_id=r.ref)
    db.commit()
    if alert_change is not None:
        background.add_task(notify_alert, settings, alert_change)
    db.expire_all()
    return get_report(ref, include_contact=False, db=db, user=user, cipher=cipher)


def _latest_reading(db: Session, attachment_id: uuid.UUID) -> PhotoReading | None:
    return db.scalar(
        select(PhotoReading)
        .where(PhotoReading.attachment_id == attachment_id)
        .order_by(PhotoReading.created_at.desc())
        .limit(1)
    )


def _reading_out(p: PhotoReading | None) -> dict | None:
    if p is None:
        return None
    return {**p.result, "model": p.model, "read_by": p.created_by, "read_at": p.created_at}


def _photo_context(r: Report, a: Attachment | None = None) -> str:
    """What Claude is told about the report. Never contact details or GPS coordinates."""
    findings = [f["text"] for f in ((a.meta_summary or {}).get("findings") or [])] if a else []
    lines = [
        f"Report {r.ref}, received {r.created_at:%d %b %Y}.",
        f"County: {r.county.name}. Place: {r.place or 'not given'}.",
        f"Kind of event: {r.category or 'not given'}. Started: {r.started or 'not given'}.",
        f"People or animals affected, as reported: {r.affected or 'not given'}.",
        "Report text (from a member of the public, unverified):",
        r.text,
        "",
        *(["What the photo's metadata shows (checked automatically):", *findings, ""] if findings else []),
        "Describe the photo sent with this report.",
    ]
    return "\n".join(lines)


@router.get(
    "/attachments/{attachment_id}/metadata",
    summary="Everything in the original photo's metadata, GPS included (logged)",
)
def photo_metadata(
    attachment_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    cipher: ContactCipher = Depends(get_cipher),
):
    a = db.get(Attachment, attachment_id)
    if a is None:
        raise HTTPException(404, "Photo not found")
    full = cipher.decrypt(a.meta_encrypted)
    if full is None:
        raise HTTPException(404, "No metadata was kept for this photo")
    audit.record(
        db,
        actor=user.label,
        action="attachment.metadata_viewed",
        entity_type="report",
        entity_id=a.report.ref,
        attachment=str(a.id),
    )
    db.commit()
    return {"summary": a.meta_summary, **json.loads(full)}


@router.post(
    "/attachments/{attachment_id}/read",
    response_model=PhotoReadingOut,
    summary="Have Claude read a photo (logged; reuses an earlier reading unless again=true)",
)
def read_photo(
    attachment_id: uuid.UUID,
    again: bool = Query(False, description="Read it again even if Claude already has"),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    storage: Storage = Depends(get_storage),
    claude: Claude | None = Depends(get_claude),
):
    a = db.get(Attachment, attachment_id)
    if a is None:
        raise HTTPException(404, "Photo not found")
    existing = _latest_reading(db, a.id)
    if existing is not None and not again:
        return _reading_out(existing)
    helper = require_claude(claude)
    reading = helper.read_photo(storage.get(a.storage_key), _photo_context(a.report, a))
    p = PhotoReading(
        attachment_id=a.id, model=helper.model, result=reading.model_dump(), created_by=user.label
    )
    db.add(p)
    audit.record(
        db,
        actor=user.label,
        action="attachment.read_by_claude",
        entity_type="report",
        entity_id=a.report.ref,
        attachment=str(a.id),
        model=helper.model,
    )
    db.commit()
    db.refresh(p)
    return _reading_out(p)


def _latest_search(db: Session, attachment_id: uuid.UUID) -> WebSearch | None:
    return db.scalar(
        select(WebSearch)
        .where(WebSearch.attachment_id == attachment_id)
        .order_by(WebSearch.created_at.desc())
        .limit(1)
    )


def _search_out(s: WebSearch | None) -> dict | None:
    if s is None:
        return None
    return {**s.result, "provider": s.provider, "searched_by": s.created_by, "searched_at": s.created_at}


@router.post(
    "/attachments/{attachment_id}/ai-check",
    summary="Check whether a photo or keyframe looks AI-generated (Hive; logged; reused unless again=true)",
)
def ai_check(
    attachment_id: uuid.UUID,
    again: bool = Query(False),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    storage: Storage = Depends(get_storage),
    hive: Hive | None = Depends(get_hive),
):
    a = db.get(Attachment, attachment_id)
    if a is None:
        raise HTTPException(404, "Photo not found")
    existing = _latest_ai_check(db, a.id)
    if existing is not None and not again:
        return _ai_check_out(existing)
    helper = require_hive(hive)
    result = helper.check(storage.get(a.storage_key))  # the cleaned picture: no metadata
    c = AiCheck(attachment_id=a.id, provider=helper.provider, result=result, created_by=user.label)
    db.add(c)
    audit.record(
        db,
        actor=user.label,
        action="attachment.ai_checked",
        entity_type="report",
        entity_id=a.report.ref,
        attachment=str(a.id),
        ai_generated=result["ai_generated"],
    )
    db.commit()
    db.refresh(c)
    return _ai_check_out(c)


def _latest_ai_check(db: Session, attachment_id: uuid.UUID) -> AiCheck | None:
    return db.scalar(
        select(AiCheck)
        .where(AiCheck.attachment_id == attachment_id)
        .order_by(AiCheck.created_at.desc())
        .limit(1)
    )


def _ai_check_out(c: AiCheck | None) -> dict | None:
    if c is None:
        return None
    return {**c.result, "provider": c.provider, "checked_by": c.created_by, "checked_at": c.created_at}


@router.post(
    "/attachments/{attachment_id}/web-search",
    summary="Find where else a photo appears online (logged; reuses an earlier search unless again=true)",
)
def web_search(
    attachment_id: uuid.UUID,
    again: bool = Query(False, description="Search again even if it was searched before"),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    storage: Storage = Depends(get_storage),
    vision: GoogleVision | None = Depends(get_vision),
):
    a = db.get(Attachment, attachment_id)
    if a is None:
        raise HTTPException(404, "Photo not found")
    existing = _latest_search(db, a.id)
    if existing is not None and not again:
        return _search_out(existing)
    helper = require_vision(vision)
    result = helper.search(storage.get(a.storage_key))  # the cleaned photo: no metadata
    s = WebSearch(attachment_id=a.id, provider=helper.provider, result=result, created_by=user.label)
    db.add(s)
    audit.record(
        db,
        actor=user.label,
        action="attachment.web_searched",
        entity_type="report",
        entity_id=a.report.ref,
        attachment=str(a.id),
        pages=result["pages_total"],
    )
    db.commit()
    db.refresh(s)
    return _search_out(s)


def _video_out(v: Video, frames: list) -> dict:
    return {
        "id": str(v.id),
        "status": v.status,
        "kind": v.kind,
        "transcript_status": v.transcript_status,
        "transcript": v.transcript if v.transcript_status == "done" else None,
        "source": v.source,
        "freshness": v.freshness,
        "location_check": v.location_check,
        "has_location": v.location_encrypted is not None,
        "metadata": v.meta_summary,
        "has_full_metadata": v.meta_encrypted is not None,
        "duration_ms": v.duration_ms or v.declared.get("durationMs"),
        "width": v.width,
        "height": v.height,
        "size_bytes": v.size_bytes,
        "recorded_end": v.declared.get("recordedEnd"),
        "received_at": v.received_at,
        "error": v.error if v.status == "failed" else None,
        "url": f"/v1/desk/videos/{v.id}" if v.status == "ready" else None,
        "keyframes": frames,
    }


def _get_video(db: Session, video_id: uuid.UUID) -> Video:
    v = db.get(Video, video_id)
    if v is None:
        raise HTTPException(404, "Video not found")
    return v


@router.get("/videos/{video_id}", summary="Play a video (logged)")
def get_video(
    video_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    storage: Storage = Depends(get_storage),
):
    v = _get_video(db, video_id)
    if v.status != "ready" or not v.storage_key:
        raise HTTPException(409, "This video isn't ready yet")
    data = storage.get(v.storage_key)
    audit.record(
        db,
        actor=user.label,
        action="video.viewed",
        entity_type="report",
        entity_id=v.report.ref,
        video=str(v.id),
    )
    db.commit()
    return Response(
        content=data,
        media_type=v.mime or "video/mp4",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/videos/{video_id}/details",
    summary="Where the phone was while filming, and the video's full metadata (logged)",
)
def video_details(
    video_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    cipher: ContactCipher = Depends(get_cipher),
):
    v = _get_video(db, video_id)
    location = cipher.decrypt(v.location_encrypted)
    full = cipher.decrypt(v.meta_encrypted)
    if location is None and full is None:
        raise HTTPException(404, "No location or metadata was kept for this video")
    audit.record(
        db,
        actor=user.label,
        action="video.details_viewed",
        entity_type="report",
        entity_id=v.report.ref,
        video=str(v.id),
    )
    db.commit()
    return {
        "location": json.loads(location) if location else None,
        "declared": v.declared,
        **(json.loads(full) if full else {"exiftool": None, "content_credentials": None}),
    }


@router.get("/attachments/{attachment_id}", summary="Download a photo (logged)")
def get_attachment(
    attachment_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    storage: Storage = Depends(get_storage),
):
    a = db.get(Attachment, attachment_id)
    if a is None:
        raise HTTPException(404, "Photo not found")
    data = storage.get(a.storage_key)
    audit.record(
        db,
        actor=user.label,
        action="attachment.viewed",
        entity_type="attachment",
        entity_id=str(a.id),
        report=a.report.ref,
    )
    db.commit()
    return Response(
        content=data,
        media_type=a.mime,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/counties/summary", response_model=list[CountySummary], summary="Report counts per county")
def county_summary(db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    now = datetime.now(UTC)
    incidents = dict(
        db.execute(
            select(Report.county_code, func.count())
            .where(Report.kind == "incident", Report.created_at > now - timedelta(hours=72))
            .group_by(Report.county_code)
        ).all()
    )
    claims = dict(
        db.execute(
            select(Report.county_code, func.count())
            .where(Report.kind == "claim", Report.created_at > now - timedelta(days=30))
            .group_by(Report.county_code)
        ).all()
    )
    # Highest severity among each county's active alerts.
    rank = {"low": 1, "medium": 2, "high": 3}
    worst: dict[int, str] = {}
    active: dict[int, int] = {}
    for code, severity in db.execute(
        select(Alert.county_code, Alert.severity).where(Alert.status == "active")
    ).all():
        active[code] = active.get(code, 0) + 1
        if rank[severity] > rank.get(worst.get(code, ""), 0):
            worst[code] = severity
    counties = db.scalars(select(County).order_by(County.code)).all()
    return [
        CountySummary(
            code=c.code,
            county=c.name,
            incidents_72h=incidents.get(c.code, 0),
            claims_30d=claims.get(c.code, 0),
            active_alerts=active.get(c.code, 0),
            alert_severity=worst.get(c.code),
        )
        for c in counties
    ]
