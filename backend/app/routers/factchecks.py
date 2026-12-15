"""Fact-checks: the desk's internal verdicts on claims, approved by an editor.

Flow: draft -> in_review -> approved.
- Anyone on the desk can create a fact-check, edit it and link reports of the same claim to it.
- "Send for approval" needs a verdict, an English headline, an English explanation and a source.
- An editor (KWELI_DESK_EDITORS) approves. The person who created it can't approve it.
- Editing the content while waiting for approval clears it, so the editor approves the final text.
- Once approved it is locked; editors add dated corrections instead.
- Consulting a health expert is optional and recorded in expert_name and expert_note.
Every step is written to the audit log.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import audit
from ..config import Settings, get_settings
from ..db import get_db
from ..models import AuditEvent, FactCheck, FactCheckReport, Report
from ..reference import DEFAULT_HARM, FACT_CHECK_STATUSES, TOPICS, VERDICTS
from ..refs import make_ref
from ..schemas import (
    CorrectionIn,
    FactCheckCreate,
    FactCheckDetail,
    FactCheckSummary,
    FactCheckUpdate,
    LinkIn,
    ReviewNote,
)
from ..security import DeskUser, require_desk_user
from .desk import _summary as report_summary

router = APIRouter(prefix="/v1/desk/factchecks", tags=["fact-checks"])

CONTENT_FIELDS = (
    "claim",
    "topic",
    "harm",
    "verdict",
    "headline_en",
    "headline_sw",
    "explanation_en",
    "explanation_sw",
    "sources",
    "expert_name",
    "expert_note",
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _needed(fc: FactCheck) -> int:
    return 1  # one editor approval


def _count_reports(db: Session, fc_ids: list) -> dict:
    if not fc_ids:
        return {}
    return dict(
        db.execute(
            select(FactCheckReport.fact_check_id, func.count())
            .where(FactCheckReport.fact_check_id.in_(fc_ids))
            .group_by(FactCheckReport.fact_check_id)
        ).all()
    )


def _summary(fc: FactCheck, reports: int) -> dict:
    return {
        "ref": fc.ref,
        "status": fc.status,
        "claim": fc.claim,
        "topic": fc.topic,
        "harm": fc.harm,
        "verdict": fc.verdict,
        "headline_en": fc.headline_en,
        "approvals": len(fc.approvals or []),
        "approvals_needed": _needed(fc),
        "reports": reports,
        "created_by": fc.created_by,
        "created_at": fc.created_at,
        "updated_at": fc.updated_at,
        "approved_at": fc.approved_at,
    }


def _is_editor(user: DeskUser, settings: Settings) -> bool:
    return user.label in settings.desk_editors


def _require_editor(user: DeskUser, settings: Settings) -> None:
    if not _is_editor(user, settings):
        raise HTTPException(403, "Only editors can do this")


def _get(db: Session, ref: str) -> FactCheck:
    fc = db.scalar(select(FactCheck).where(FactCheck.ref == ref).options(selectinload(FactCheck.reports)))
    if fc is None:
        raise HTTPException(404, "Fact-check not found")
    return fc


def _can_approve(fc: FactCheck, user: DeskUser, settings: Settings) -> bool:
    return (
        fc.status == "in_review"
        and _is_editor(user, settings)
        and user.label != fc.created_by
        and user.label not in {a["by"] for a in fc.approvals or []}
    )


def _detail(db: Session, fc: FactCheck, user: DeskUser, settings: Settings) -> FactCheckDetail:
    history = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "fact_check", AuditEvent.entity_id == fc.ref)
        .order_by(AuditEvent.id.desc())
        .limit(100)
    ).all()
    return FactCheckDetail(
        **_summary(fc, len(fc.reports)),
        headline_sw=fc.headline_sw,
        explanation_en=fc.explanation_en,
        explanation_sw=fc.explanation_sw,
        sources=fc.sources or [],
        expert_name=fc.expert_name,
        expert_note=fc.expert_note,
        approved_by=fc.approvals or [],
        corrections=fc.corrections or [],
        linked_reports=[report_summary(r) for r in fc.reports],
        history=[
            {"at": e.at, "actor": e.actor, "action": e.action, "details": e.details or {}} for e in history
        ],
        can_approve=_can_approve(fc, user, settings),
    )


def _link(db: Session, fc: FactCheck, report: Report, user: DeskUser) -> bool:
    exists = db.get(FactCheckReport, (fc.id, report.id))
    if exists:
        return False
    db.add(FactCheckReport(fact_check_id=fc.id, report_id=report.id, linked_by=user.label))
    audit.record(
        db,
        actor=user.label,
        action="fact_check.report_linked",
        entity_type="fact_check",
        entity_id=fc.ref,
        report=report.ref,
    )
    # A report waiting for the desk is now being handled by this fact-check.
    if report.status in ("new", "verifying"):
        audit.record(
            db,
            actor=user.label,
            action="report.status_changed",
            entity_type="report",
            entity_id=report.ref,
            old=report.status,
            new="sent_to_review",
            fact_check=fc.ref,
        )
        report.status = "sent_to_review"
    return True


def _report_by_ref(db: Session, ref: str) -> Report:
    report = db.scalar(select(Report).where(Report.ref == ref))
    if report is None:
        raise HTTPException(404, f"Report {ref} not found")
    return report


@router.get("", response_model=list[FactCheckSummary], summary="List fact-checks, newest first")
def list_fact_checks(
    response: Response,
    status: str | None = Query(None),
    topic: str | None = Query(None),
    verdict: str | None = Query(None),
    q: str | None = Query(None, max_length=100, description="Search reference, claim and headline"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    query = select(FactCheck)
    if status:
        if status not in FACT_CHECK_STATUSES:
            raise HTTPException(422, "unknown status")
        query = query.where(FactCheck.status == status)
    if topic:
        if topic not in TOPICS:
            raise HTTPException(422, "unknown topic")
        query = query.where(FactCheck.topic == topic)
    if verdict:
        if verdict not in VERDICTS:
            raise HTTPException(422, "unknown verdict")
        query = query.where(FactCheck.verdict == verdict)
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(
            or_(FactCheck.ref.ilike(like), FactCheck.claim.ilike(like), FactCheck.headline_en.ilike(like))
        )
    response.headers["X-Total-Count"] = str(db.scalar(select(func.count()).select_from(query.subquery())))
    rows = db.scalars(query.order_by(FactCheck.updated_at.desc()).limit(limit).offset(offset)).all()
    counts = _count_reports(db, [fc.id for fc in rows])
    return [_summary(fc, counts.get(fc.id, 0)) for fc in rows]


@router.post("", response_model=FactCheckDetail, status_code=201, summary="Start a fact-check")
def create_fact_check(
    body: FactCheckCreate,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    reports = [_report_by_ref(db, ref) for ref in dict.fromkeys(body.report_refs)]
    fc = None
    for _ in range(5):
        ref = make_ref("factcheck")
        if db.scalar(select(FactCheck.id).where(FactCheck.ref == ref)) is None:
            fc = FactCheck(
                ref=ref,
                claim=body.claim,
                topic=body.topic,
                harm=body.harm or DEFAULT_HARM[body.topic],
                status="draft",
                sources=[],
                approvals=[],
                corrections=[],
                created_by=user.label,
            )
            break
    if fc is None:
        raise HTTPException(503, "Couldn't create a reference number. Try again.")
    db.add(fc)
    db.flush()
    audit.record(
        db,
        actor=user.label,
        action="fact_check.created",
        entity_type="fact_check",
        entity_id=fc.ref,
        topic=fc.topic,
        harm=fc.harm,
    )
    for report in reports:
        _link(db, fc, report, user)
    db.commit()
    db.expire_all()
    return _detail(db, _get(db, fc.ref), user, settings)


@router.get("/{ref}", response_model=FactCheckDetail, summary="One fact-check with its reports and history")
def get_fact_check(
    ref: str,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    return _detail(db, _get(db, ref), user, settings)


@router.patch("/{ref}", response_model=FactCheckDetail, summary="Edit a draft or in-review fact-check")
def update_fact_check(
    ref: str,
    change: FactCheckUpdate,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    fc = _get(db, ref)
    if fc.status == "approved":
        raise HTTPException(409, "This fact-check is approved. Add a correction instead.")
    changed = []
    for field in CONTENT_FIELDS:
        if field not in change.model_fields_set:
            continue
        value = getattr(change, field)
        if field == "sources":
            value = [s.model_dump() for s in value or []]
        elif isinstance(value, str):
            value = value or None
        if field in ("claim", "topic", "harm") and value is None:
            raise HTTPException(422, f"{field} can't be empty")
        if value != getattr(fc, field):
            setattr(fc, field, value)
            changed.append(field)
    if changed:
        cleared = fc.status == "in_review" and bool(fc.approvals)
        if cleared:
            fc.approvals = []
        audit.record(
            db,
            actor=user.label,
            action="fact_check.edited",
            entity_type="fact_check",
            entity_id=fc.ref,
            fields=changed,
            approvals_cleared=cleared,
        )
        db.commit()
        db.expire_all()
        fc = _get(db, ref)
    return _detail(db, fc, user, settings)


@router.post("/{ref}/links", response_model=FactCheckDetail, summary="Link a report of this claim")
def link_report(
    ref: str,
    body: LinkIn,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    fc = _get(db, ref)
    if _link(db, fc, _report_by_ref(db, body.report_ref.strip().upper()), user):
        db.commit()
        db.expire_all()
        fc = _get(db, ref)
    return _detail(db, fc, user, settings)


@router.delete("/{ref}/links/{report_ref}", response_model=FactCheckDetail, summary="Unlink a report")
def unlink_report(
    ref: str,
    report_ref: str,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    fc = _get(db, ref)
    report = _report_by_ref(db, report_ref)
    link = db.get(FactCheckReport, (fc.id, report.id))
    if link is not None:
        db.delete(link)
        audit.record(
            db,
            actor=user.label,
            action="fact_check.report_unlinked",
            entity_type="fact_check",
            entity_id=fc.ref,
            report=report.ref,
        )
        db.commit()
        db.expire_all()
        fc = _get(db, ref)
    return _detail(db, fc, user, settings)


@router.post("/{ref}/submit", response_model=FactCheckDetail, summary="Send for editor approval")
def submit_for_review(
    ref: str,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    fc = _get(db, ref)
    if fc.status != "draft":
        raise HTTPException(409, "Only drafts can be sent for review")
    missing = [
        label
        for label, value in (
            ("a verdict", fc.verdict),
            ("an English headline", fc.headline_en),
            ("an English explanation", fc.explanation_en),
            ("at least one source", fc.sources),
        )
        if not value
    ]
    if missing:
        raise HTTPException(422, "Add " + ", ".join(missing) + " before sending for approval")
    fc.status = "in_review"
    fc.approvals = []
    audit.record(
        db, actor=user.label, action="fact_check.submitted", entity_type="fact_check", entity_id=fc.ref
    )
    db.commit()
    db.expire_all()
    return _detail(db, _get(db, ref), user, settings)


@router.post("/{ref}/approve", response_model=FactCheckDetail, summary="Approve (editors)")
def approve(
    ref: str,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    _require_editor(user, settings)
    fc = _get(db, ref)
    if fc.status != "in_review":
        raise HTTPException(409, "Only fact-checks in review can be approved")
    if user.label == fc.created_by:
        raise HTTPException(403, "You started this fact-check, so another editor must approve it")
    if user.label in {a["by"] for a in fc.approvals or []}:
        raise HTTPException(409, "You have already approved this fact-check")
    fc.approvals = [*(fc.approvals or []), {"by": user.label, "at": _now()}]
    done = len(fc.approvals) >= _needed(fc)
    if done:
        fc.status = "approved"
        fc.approved_at = datetime.now(UTC)
    audit.record(
        db,
        actor=user.label,
        action="fact_check.approved" if done else "fact_check.approval_added",
        entity_type="fact_check",
        entity_id=fc.ref,
        approvals=len(fc.approvals),
        needed=_needed(fc),
    )
    db.commit()
    db.expire_all()
    return _detail(db, _get(db, ref), user, settings)


@router.post("/{ref}/send-back", response_model=FactCheckDetail, summary="Return to the desk (editors)")
def send_back(
    ref: str,
    body: ReviewNote,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    _require_editor(user, settings)
    fc = _get(db, ref)
    if fc.status != "in_review":
        raise HTTPException(409, "Only fact-checks in review can be sent back")
    if not body.note:
        raise HTTPException(422, "Say what needs to change")
    fc.status = "draft"
    fc.approvals = []
    audit.record(
        db,
        actor=user.label,
        action="fact_check.sent_back",
        entity_type="fact_check",
        entity_id=fc.ref,
        note=body.note,
    )
    db.commit()
    db.expire_all()
    return _detail(db, _get(db, ref), user, settings)


@router.post("/{ref}/corrections", response_model=FactCheckDetail, summary="Correct an approved fact-check")
def add_correction(
    ref: str,
    body: CorrectionIn,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    settings: Settings = Depends(get_settings),
):
    _require_editor(user, settings)
    fc = _get(db, ref)
    if fc.status != "approved":
        raise HTTPException(409, "Corrections are for approved fact-checks. Edit the draft instead.")
    entry = {"by": user.label, "at": _now(), "note": body.note}
    if body.verdict and body.verdict != fc.verdict:
        entry.update(verdict_from=fc.verdict, verdict_to=body.verdict)
        fc.verdict = body.verdict
    fc.corrections = [*(fc.corrections or []), entry]
    audit.record(
        db,
        actor=user.label,
        action="fact_check.corrected",
        entity_type="fact_check",
        entity_id=fc.ref,
        **{k: v for k, v in entry.items() if k not in ("by", "at")},
    )
    db.commit()
    db.expire_all()
    return _detail(db, _get(db, ref), user, settings)
