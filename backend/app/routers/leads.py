"""Story leads: internal briefs for the Willow Health Media newsroom. Nothing is published from here.

Flow: draft -> sent (marked as sent to the newsroom); reopen to edit again.
- Start from an alert, a report, an approved fact-check, or from scratch.
- Tick source material: incident reports (the last 7 days are offered) and approved fact-checks.
- "Fill from template" fills empty parts of the brief from the ticked material (app/leads.py).
- "Copy brief" returns the whole brief as plain text, and is logged.
Every step is written to the audit log.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import alerts as alert_rules
from .. import audit
from ..claude import Claude, get_claude, require_claude
from ..db import get_db
from ..leads import brief_text, claude_material, template, verification_for
from ..models import (
    Alert,
    Attachment,
    AuditEvent,
    FactCheck,
    FactCheckReport,
    PhotoReading,
    Report,
    StoryLead,
    StoryLeadFactCheck,
    StoryLeadReport,
)
from ..reference import COUNTY_CODE_BY_NAME, LEAD_MATERIAL_DAYS, LEAD_STATUSES
from ..refs import make_ref
from ..schemas import BriefOut, LeadCreate, LeadDetail, LeadOptions, LeadSummary, LeadUpdate, MaterialIn
from ..security import DeskUser, require_desk_user
from .desk import _summary as report_summary

router = APIRouter(prefix="/v1/desk/leads", tags=["story leads"])

TEXT_FIELDS = ("title", "summary", "known", "unknown", "reporter_followup", "angles", "advice", "photo_note")


def _fc_link(f: FactCheck) -> dict:
    return {
        "ref": f.ref,
        "status": f.status,
        "verdict": f.verdict,
        "headline_en": f.headline_en,
        "claim": f.claim,
    }


def _summary(lead: StoryLead) -> dict:
    return {
        "ref": lead.ref,
        "status": lead.status,
        "verification": lead.verification,
        "county": lead.county.name if lead.county else None,
        "topic": lead.topic,
        "title": lead.title,
        "summary": lead.summary,
        "reports": len(lead.reports),
        "fact_checks": len(lead.fact_checks),
        "alert_ref": lead.alert.ref if lead.alert else None,
        "created_by": lead.created_by,
        "created_at": lead.created_at,
        "updated_at": lead.updated_at,
        "sent_at": lead.sent_at,
        "sent_by": lead.sent_by,
    }


def _get(db: Session, ref: str) -> StoryLead:
    lead = db.scalar(
        select(StoryLead)
        .where(StoryLead.ref == ref)
        .options(
            selectinload(StoryLead.reports).selectinload(Report.attachments),
            selectinload(StoryLead.fact_checks),
            selectinload(StoryLead.photo).selectinload(Attachment.report),
        )
    )
    if lead is None:
        raise HTTPException(404, "Story lead not found")
    return lead


def _photo(a: Attachment, report_ref: str) -> dict:
    return {
        "id": str(a.id),
        "report_ref": report_ref,
        "position": a.position,
        "url": f"/v1/desk/attachments/{a.id}",
    }


def _detail(db: Session, lead: StoryLead) -> LeadDetail:
    history = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "story_lead", AuditEvent.entity_id == lead.ref)
        .order_by(AuditEvent.id.desc())
        .limit(100)
    ).all()
    return LeadDetail(
        **_summary(lead),
        known=lead.known,
        unknown=lead.unknown,
        reporter_followup=lead.reporter_followup,
        angles=lead.angles,
        advice=lead.advice,
        sources=lead.sources or [],
        photo=_photo(lead.photo, lead.photo.report.ref) if lead.photo is not None else None,
        photo_options=[_photo(a, r.ref) for r in lead.reports for a in r.attachments],
        photo_note=lead.photo_note,
        linked_reports=[report_summary(r) for r in reversed(lead.reports)],
        linked_fact_checks=[_fc_link(f) for f in lead.fact_checks],
        history=[
            {"at": e.at, "actor": e.actor, "action": e.action, "details": e.details or {}} for e in history
        ],
    )


def _reload(db: Session, ref: str) -> LeadDetail:
    db.commit()
    db.expire_all()
    return _detail(db, _get(db, ref))


def _require_draft(lead: StoryLead) -> None:
    if lead.status != "draft":
        raise HTTPException(409, "This lead was sent to the newsroom. Reopen it to make changes.")


def _report(db: Session, ref: str) -> Report:
    r = db.scalar(select(Report).where(Report.ref == ref.strip().upper()))
    if r is None:
        raise HTTPException(404, f"Report {ref} not found")
    return r


def _approved_fc(db: Session, ref: str) -> FactCheck:
    f = db.scalar(select(FactCheck).where(FactCheck.ref == ref.strip().upper()))
    if f is None:
        raise HTTPException(404, f"Fact-check {ref} not found")
    if f.status != "approved":
        raise HTTPException(422, f"Fact-check {f.ref} isn't approved yet, so it can't be used in a lead")
    return f


@router.get("", response_model=list[LeadSummary], summary="List story leads, most recently changed first")
def list_leads(
    response: Response,
    status: str | None = Query(None, description="draft or sent"),
    county: str | None = Query(None),
    q: str | None = Query(None, max_length=100, description="Search reference, headline and summary"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    query = select(StoryLead)
    if status:
        if status not in LEAD_STATUSES:
            raise HTTPException(422, "status must be draft or sent")
        query = query.where(StoryLead.status == status)
    if county:
        if county not in COUNTY_CODE_BY_NAME:
            raise HTTPException(422, "unknown county")
        query = query.where(StoryLead.county_code == COUNTY_CODE_BY_NAME[county])
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(
            or_(StoryLead.ref.ilike(like), StoryLead.title.ilike(like), StoryLead.summary.ilike(like))
        )
    response.headers["X-Total-Count"] = str(db.scalar(select(func.count()).select_from(query.subquery())))
    rows = db.scalars(
        query.options(selectinload(StoryLead.reports), selectinload(StoryLead.fact_checks))
        .order_by(StoryLead.updated_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [_summary(lead) for lead in rows]


@router.post("", response_model=LeadDetail, status_code=201, summary="Start a story lead")
def create_lead(body: LeadCreate, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    reports: list[Report] = []
    fcs: list[FactCheck] = []
    alert = None
    county_code = None
    if body.alert_ref:
        alert = db.scalar(
            select(Alert)
            .where(Alert.ref == body.alert_ref.strip().upper())
            .options(selectinload(Alert.reports))
        )
        if alert is None:
            raise HTTPException(404, "Alert not found")
        reports = alert_rules.counted(list(alert.reports)) or list(alert.reports)
        county_code = alert.county_code
    if body.report_ref:
        r = _report(db, body.report_ref)
        if r not in reports:
            reports.append(r)
        county_code = county_code or r.county_code
    if body.fact_check_ref:
        fcs.append(_approved_fc(db, body.fact_check_ref))
    # Approved fact-checks of the chosen reports come along too.
    if reports:
        for f in db.scalars(
            select(FactCheck)
            .join(FactCheckReport, FactCheckReport.fact_check_id == FactCheck.id)
            .where(FactCheckReport.report_id.in_([r.id for r in reports]), FactCheck.status == "approved")
        ).unique():
            if f not in fcs:
                fcs.append(f)

    lead = None
    for _ in range(5):
        ref = make_ref("lead")
        if db.scalar(select(StoryLead.id).where(StoryLead.ref == ref)) is None:
            lead = StoryLead(
                ref=ref,
                status="draft",
                verification=verification_for(reports, len(fcs)),
                county_code=county_code,
                title=(body.title or "").strip() or None,
                sources=[],
                alert_id=alert.id if alert else None,
                created_by=user.label,
            )
            break
    if lead is None:
        raise HTTPException(503, "Couldn't create a reference number. Try again.")
    db.add(lead)
    db.flush()
    for r in reports:
        db.add(StoryLeadReport(lead_id=lead.id, report_id=r.id))
    for f in fcs:
        db.add(StoryLeadFactCheck(lead_id=lead.id, fact_check_id=f.id))
    audit.record(
        db,
        actor=user.label,
        action="lead.created",
        entity_type="story_lead",
        entity_id=lead.ref,
        alert=alert.ref if alert else None,
        reports=[r.ref for r in reports],
        fact_checks=[f.ref for f in fcs],
    )
    return _reload(db, lead.ref)


@router.get("/{ref}", response_model=LeadDetail, summary="One story lead with its material and history")
def get_lead(ref: str, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    return _detail(db, _get(db, ref))


@router.get("/{ref}/options", response_model=LeadOptions, summary="Material that can be ticked")
def material_options(
    ref: str,
    county: str | None = Query(
        None, description="Only reports from this county. Default: the lead's county."
    ),
    all_counties: bool = Query(False),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    lead = _get(db, ref)
    since = datetime.now(UTC) - timedelta(days=LEAD_MATERIAL_DAYS)
    query = select(Report).where(
        Report.kind == "incident", Report.created_at > since, Report.status != "rejected"
    )
    code = COUNTY_CODE_BY_NAME.get(county or "") or (None if all_counties else lead.county_code)
    if code:
        query = query.where(Report.county_code == code)
    recent = list(
        db.scalars(
            query.options(selectinload(Report.attachments)).order_by(Report.created_at.desc()).limit(100)
        )
    )
    reports = list(lead.reports) + [r for r in recent if r not in lead.reports]
    approved = list(
        db.scalars(
            select(FactCheck)
            .where(FactCheck.status == "approved")
            .order_by(FactCheck.approved_at.desc())
            .limit(50)
        )
    )
    fcs = list(lead.fact_checks) + [f for f in approved if f not in lead.fact_checks]
    return LeadOptions(reports=[report_summary(r) for r in reports], fact_checks=[_fc_link(f) for f in fcs])


@router.put("/{ref}/material", response_model=LeadDetail, summary="Set the ticked material")
def set_material(
    ref: str, body: MaterialIn, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)
):
    lead = _get(db, ref)
    _require_draft(lead)
    reports = [_report(db, r) for r in dict.fromkeys(x.strip().upper() for x in body.report_refs)]
    fcs = [_approved_fc(db, f) for f in dict.fromkeys(x.strip().upper() for x in body.fact_check_refs)]
    old_r, old_f = {r.ref for r in lead.reports}, {f.ref for f in lead.fact_checks}
    new_r, new_f = {r.ref for r in reports}, {f.ref for f in fcs}
    if old_r == new_r and old_f == new_f:
        return _detail(db, lead)
    db.execute(delete(StoryLeadReport).where(StoryLeadReport.lead_id == lead.id))
    db.execute(delete(StoryLeadFactCheck).where(StoryLeadFactCheck.lead_id == lead.id))
    for r in reports:
        db.add(StoryLeadReport(lead_id=lead.id, report_id=r.id))
    for f in fcs:
        db.add(StoryLeadFactCheck(lead_id=lead.id, fact_check_id=f.id))
    # A flagged photo must come from a ticked report.
    if lead.photo is not None and lead.photo.report.ref not in new_r:
        lead.photo_id = None
    audit.record(
        db,
        actor=user.label,
        action="lead.material_changed",
        entity_type="story_lead",
        entity_id=lead.ref,
        added=sorted((new_r - old_r) | (new_f - old_f)),
        removed=sorted((old_r - new_r) | (old_f - new_f)),
    )
    return _reload(db, ref)


@router.patch("/{ref}", response_model=LeadDetail, summary="Edit the brief")
def update_lead(
    ref: str, change: LeadUpdate, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)
):
    lead = _get(db, ref)
    _require_draft(lead)
    changed = []
    sent = change.model_fields_set
    for field in TEXT_FIELDS:
        if field in sent:
            value = getattr(change, field) or None
            if value != getattr(lead, field):
                setattr(lead, field, value)
                changed.append(field)
    if "verification" in sent and change.verification and change.verification != lead.verification:
        lead.verification = change.verification
        changed.append("verification")
    if "county" in sent:
        code = COUNTY_CODE_BY_NAME.get(change.county or "")
        if code != lead.county_code:
            lead.county_code = code
            changed.append("county")
    if "topic" in sent and (change.topic or None) != lead.topic:
        lead.topic = change.topic or None
        changed.append("topic")
    if "sources" in sent:
        value = [s.model_dump() for s in change.sources or []]
        if value != (lead.sources or []):
            lead.sources = value
            changed.append("sources")
    if "photo_id" in sent:
        photo_id = None
        if change.photo_id:
            try:
                photo_id = uuid.UUID(change.photo_id)
            except ValueError:
                raise HTTPException(422, "photo_id isn't valid") from None
            photo = db.get(Attachment, photo_id)
            if photo is None or photo.report_id not in {r.id for r in lead.reports}:
                raise HTTPException(422, "Flag a photo from one of the lead's ticked reports")
        if photo_id != lead.photo_id:
            lead.photo_id = photo_id
            changed.append("photo")
    if not changed:
        return _detail(db, lead)
    audit.record(
        db,
        actor=user.label,
        action="lead.edited",
        entity_type="story_lead",
        entity_id=lead.ref,
        fields=changed,
    )
    return _reload(db, ref)


@router.post(
    "/{ref}/template", response_model=LeadDetail, summary="Fill empty parts from the ticked material"
)
def fill_from_template(ref: str, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    lead = _get(db, ref)
    _require_draft(lead)
    if not lead.reports and not lead.fact_checks:
        raise HTTPException(422, "Tick at least one report or fact-check first")
    suggested = template(lead)
    filled = []
    for field, value in suggested.items():
        if field == "verification":
            if value != lead.verification:
                lead.verification = value
                filled.append(field)
        elif field == "county":
            if lead.county_code is None:
                lead.county_code = COUNTY_CODE_BY_NAME[value]
                filled.append(field)
        elif field == "sources":
            if not lead.sources:
                lead.sources = value
                filled.append(field)
        elif not getattr(lead, field):
            setattr(lead, field, value)
            filled.append(field)
    if not filled:
        return _detail(db, lead)
    audit.record(
        db,
        actor=user.label,
        action="lead.template_filled",
        entity_type="story_lead",
        entity_id=lead.ref,
        fields=filled,
    )
    return _reload(db, ref)


@router.post("/{ref}/draft", response_model=LeadDetail, summary="Draft empty parts with Claude")
def draft_with_claude(
    ref: str,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
    claude: Claude | None = Depends(get_claude),
):
    lead = _get(db, ref)
    _require_draft(lead)
    if not lead.reports and not lead.fact_checks:
        raise HTTPException(422, "Tick at least one report or fact-check first")
    helper = require_claude(claude)
    attachment_ids = [a.id for r in lead.reports for a in r.attachments]
    readings = {}
    if attachment_ids:
        for p in db.scalars(
            select(PhotoReading)
            .where(PhotoReading.attachment_id.in_(attachment_ids))
            .order_by(PhotoReading.created_at)
        ):
            readings[p.attachment_id] = p.result  # latest wins
    draft = helper.draft_lead(claude_material(lead, readings))

    filled = []
    verification = verification_for(lead.reports, sum(1 for f in lead.fact_checks if f.status == "approved"))
    if verification != lead.verification:
        lead.verification = verification
        filled.append("verification")
    for field, value in draft.model_dump().items():
        if value.strip() and not getattr(lead, field):
            setattr(lead, field, value.strip())
            filled.append(field)
    audit.record(
        db, actor=user.label, action="lead.claude_drafted", entity_type="story_lead", entity_id=lead.ref,
        fields=filled, model=helper.model,
    )
    return _reload(db, ref)


@router.post("/{ref}/brief", response_model=BriefOut, summary="The brief as plain text, to copy (logged)")
def copy_brief(ref: str, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    lead = _get(db, ref)
    audit.record(db, actor=user.label, action="lead.copied", entity_type="story_lead", entity_id=lead.ref)
    db.commit()
    return BriefOut(text=brief_text(lead))


@router.post("/{ref}/sent", response_model=LeadDetail, summary="Mark as sent to the newsroom")
def mark_sent(ref: str, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    lead = _get(db, ref)
    _require_draft(lead)
    missing = [
        label
        for label, value in (("a working headline", lead.title), ("a summary", lead.summary))
        if not value
    ]
    if missing:
        raise HTTPException(422, "Add " + " and ".join(missing) + " before sending to the newsroom")
    lead.status = "sent"
    lead.sent_at = datetime.now(UTC)
    lead.sent_by = user.label
    audit.record(db, actor=user.label, action="lead.sent", entity_type="story_lead", entity_id=lead.ref)
    return _reload(db, ref)


@router.post("/{ref}/reopen", response_model=LeadDetail, summary="Reopen a sent lead to edit it")
def reopen(ref: str, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    lead = _get(db, ref)
    if lead.status != "sent":
        raise HTTPException(409, "This lead is already a draft")
    lead.status = "draft"
    lead.sent_at = lead.sent_by = None
    audit.record(db, actor=user.label, action="lead.reopened", entity_type="story_lead", entity_id=lead.ref)
    return _reload(db, ref)
