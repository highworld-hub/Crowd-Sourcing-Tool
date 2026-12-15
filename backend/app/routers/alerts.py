"""Outbreak alerts on the desk. Alerts are created automatically (see app/alerts.py); the desk reviews
them, records when the county health team was told, adjusts which reports belong, and closes them.
Every step is written to the audit log.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from .. import alerts, audit
from ..db import get_db
from ..models import Alert, AlertReport, AuditEvent, Report, StoryLead
from ..reference import ALERT_GROUPS, ALERT_SEVERITIES, ALERT_STATUSES, COUNTY_CODE_BY_NAME
from ..schemas import AlertDetail, AlertNote, AlertSummary, LinkIn
from ..security import DeskUser, require_desk_user
from .desk import _summary as report_summary

router = APIRouter(prefix="/v1/desk/alerts", tags=["alerts"])


def _summary(a: Alert) -> dict:
    reports = list(a.reports)
    live = alerts.counted(reports)
    places = list(dict.fromkeys(r.place.strip() for r in live if r.place and r.place.strip()))
    return {
        "ref": a.ref,
        "status": a.status,
        "severity": a.severity,
        "group": a.group,
        "county": a.county.name,
        "reports": len(live),
        "reports_total": len(reports),
        "deaths": sum(1 for r in live if r.category == "deaths"),
        "affected": sum(r.affected or 0 for r in live),
        "confirmed": sum(1 for r in live if r.status == "confirmed"),
        "places": places[:10],
        "first_report_at": a.first_report_at,
        "last_report_at": a.last_report_at,
        "quiet": a.last_report_at < datetime.now(UTC) - alerts.WINDOW,
        "county_informed_at": a.county_informed_at,
        "county_informed_by": a.county_informed_by,
        "created_at": a.created_at,
        "closed_at": a.closed_at,
    }


def _get(db: Session, ref: str) -> Alert:
    a = db.scalar(select(Alert).where(Alert.ref == ref).options(selectinload(Alert.reports)))
    if a is None:
        raise HTTPException(404, "Alert not found")
    return a


def _detail(db: Session, a: Alert) -> AlertDetail:
    history = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "alert", AuditEvent.entity_id == a.ref)
        .order_by(AuditEvent.id.desc())
        .limit(100)
    ).all()
    return AlertDetail(
        **_summary(a),
        county_informed_note=a.county_informed_note,
        closed_by=a.closed_by,
        close_note=a.close_note,
        linked_reports=[report_summary(r) for r in reversed(a.reports)],
        history=[
            {"at": e.at, "actor": e.actor, "action": e.action, "details": e.details or {}} for e in history
        ],
        story_leads=[
            {"ref": s.ref, "status": s.status, "title": s.title}
            for s in db.scalars(
                select(StoryLead).where(StoryLead.alert_id == a.id).order_by(StoryLead.created_at.desc())
            )
        ],
    )


def _reload(db: Session, ref: str) -> AlertDetail:
    db.commit()
    db.expire_all()
    return _detail(db, _get(db, ref))


@router.get("", response_model=list[AlertSummary], summary="List alerts, most serious first")
def list_alerts(
    response: Response,
    status: str = Query("active", description="active, closed or all"),
    county: str | None = Query(None),
    severity: str | None = Query(None),
    group: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    query = select(Alert)
    if status != "all":
        if status not in ALERT_STATUSES:
            raise HTTPException(422, "status must be active, closed or all")
        query = query.where(Alert.status == status)
    if county:
        if county not in COUNTY_CODE_BY_NAME:
            raise HTTPException(422, "unknown county")
        query = query.where(Alert.county_code == COUNTY_CODE_BY_NAME[county])
    if severity:
        if severity not in ALERT_SEVERITIES:
            raise HTTPException(422, "unknown severity")
        query = query.where(Alert.severity == severity)
    if group:
        if group not in ALERT_GROUPS:
            raise HTTPException(422, "unknown kind")
        query = query.where(Alert.group == group)
    response.headers["X-Total-Count"] = str(db.scalar(select(func.count()).select_from(query.subquery())))
    order = case({"high": 0, "medium": 1, "low": 2}, value=Alert.severity)
    rows = db.scalars(
        query.options(selectinload(Alert.reports))
        .order_by(Alert.status, order, Alert.last_report_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [_summary(a) for a in rows]


@router.get("/{ref}", response_model=AlertDetail, summary="One alert with its reports and history")
def get_alert(ref: str, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    return _detail(db, _get(db, ref))


@router.post("/{ref}/informed", response_model=AlertDetail, summary="Record that the county team was told")
def county_informed(
    ref: str,
    body: AlertNote,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    a = _get(db, ref)
    a.county_informed_at = datetime.now(UTC)
    a.county_informed_by = user.label
    a.county_informed_note = body.note
    audit.record(
        db,
        actor=user.label,
        action="alert.county_informed",
        entity_type="alert",
        entity_id=a.ref,
        note=body.note,
    )
    return _reload(db, ref)


@router.post("/{ref}/close", response_model=AlertDetail, summary="Close an alert, with the reason")
def close_alert(
    ref: str,
    body: AlertNote,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    a = _get(db, ref)
    if a.status == "closed":
        raise HTTPException(409, "This alert is already closed")
    a.status = "closed"
    a.closed_at = datetime.now(UTC)
    a.closed_by = user.label
    a.close_note = body.note
    audit.record(
        db, actor=user.label, action="alert.closed", entity_type="alert", entity_id=a.ref, note=body.note
    )
    return _reload(db, ref)


@router.post("/{ref}/reopen", response_model=AlertDetail, summary="Reopen a closed alert")
def reopen_alert(ref: str, db: Session = Depends(get_db), user: DeskUser = Depends(require_desk_user)):
    a = _get(db, ref)
    if a.status != "closed":
        raise HTTPException(409, "This alert is already active")
    a.status = "active"
    a.closed_at = a.closed_by = a.close_note = None
    audit.record(db, actor=user.label, action="alert.reopened", entity_type="alert", entity_id=a.ref)
    return _reload(db, ref)


@router.post("/{ref}/reports", response_model=AlertDetail, summary="Add a report the grouping missed")
def add_report(
    ref: str,
    body: LinkIn,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    a = _get(db, ref)
    report = db.scalar(select(Report).where(Report.ref == body.report_ref.strip().upper()))
    if report is None:
        raise HTTPException(404, f"Report {body.report_ref} not found")
    if report.kind != "incident":
        raise HTTPException(422, "Only incident reports can be added to an alert")
    if report.county_code != a.county_code:
        raise HTTPException(422, f"That report is from {report.county.name}, not {a.county.name}")
    current = alerts.alert_for_report(db, report)
    if current is not None:
        if current.id == a.id:
            return _detail(db, a)
        raise HTTPException(409, f"That report is already in alert {current.ref}")
    alerts.add_report(db, a, report, user.label)
    alerts.refresh(db, a, user.label)
    return _reload(db, ref)


@router.delete(
    "/{ref}/reports/{report_ref}", response_model=AlertDetail, summary="Remove a wrongly grouped report"
)
def remove_report(
    ref: str,
    report_ref: str,
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    a = _get(db, ref)
    report = db.scalar(select(Report).where(Report.ref == report_ref))
    link = db.get(AlertReport, (a.id, report.id)) if report is not None else None
    if link is None:
        raise HTTPException(404, "That report isn't in this alert")
    db.delete(link)
    audit.record(
        db,
        actor=user.label,
        action="alert.report_removed",
        entity_type="alert",
        entity_id=a.ref,
        report=report.ref,
    )
    alerts.refresh(db, a, user.label)
    return _reload(db, ref)
