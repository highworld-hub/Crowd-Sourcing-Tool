"""Desk dashboard: headline numbers and the figures behind the charts, in one call.

Claim reports have no topic of their own: a claim gets one when it is linked to a fact-check.
So the topic filter counts only claims linked to a fact-check of that topic.
"""

import statistics
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Alert, FactCheck, FactCheckReport, Report, StoryLead
from ..reference import TOPICS
from ..schemas import Dashboard
from ..security import DeskUser, require_desk_user

router = APIRouter(prefix="/v1/desk/dashboard", tags=["dashboard"])

_NAIROBI = ZoneInfo("Africa/Nairobi")
# Claim report statuses that still need a verdict.
AWAITING = ("new", "verifying", "sent_to_review")


def _claims(topic: str | None) -> Select:
    """Claim reports, narrowed to one fact-check topic if given."""
    q = select(Report).where(Report.kind == "claim")
    if topic:
        linked = (
            select(FactCheckReport.report_id)
            .join(FactCheck, FactCheck.id == FactCheckReport.fact_check_id)
            .where(FactCheck.topic == topic)
        )
        q = q.where(Report.id.in_(linked))
    return q


def _count(db: Session, q: Select) -> int:
    return db.scalar(select(func.count()).select_from(q.subquery())) or 0


def _grouped(db: Session, q: Select, column) -> dict:
    sub = q.subquery()
    col = sub.c[column.key]
    return {k or "unknown": n for k, n in db.execute(select(col, func.count()).group_by(col)).all()}


@router.get("", response_model=Dashboard, summary="Headline numbers and chart data")
def dashboard(
    topic: str | None = Query(None, description="Narrow claim figures to one fact-check topic"),
    db: Session = Depends(get_db),
    user: DeskUser = Depends(require_desk_user),
):
    if topic and topic not in TOPICS:
        raise HTTPException(422, "unknown topic")
    now = datetime.now(UTC)
    week, prev_week, month = now - timedelta(days=7), now - timedelta(days=14), now - timedelta(days=30)
    claims = _claims(topic)

    # Headline numbers
    alerts = dict(
        db.execute(
            select(Alert.severity, func.count()).where(Alert.status == "active").group_by(Alert.severity)
        ).all()
    )
    claims_7d = _count(db, claims.where(Report.created_at > week))
    claims_prev = _count(db, claims.where(Report.created_at > prev_week, Report.created_at <= week))
    has_verdict = (
        select(FactCheckReport.report_id)
        .join(FactCheck, FactCheck.id == FactCheckReport.fact_check_id)
        .where(FactCheck.status == "approved")
    )
    awaiting = _count(db, claims.where(Report.status.in_(AWAITING), ~Report.id.in_(has_verdict)))

    fcs = select(FactCheck)
    if topic:
        fcs = fcs.where(FactCheck.topic == topic)
    approved = list(db.scalars(fcs.where(FactCheck.status == "approved")))
    first_report = (
        dict(
            db.execute(
                select(FactCheckReport.fact_check_id, func.min(Report.created_at))
                .join(Report, Report.id == FactCheckReport.report_id)
                .where(FactCheckReport.fact_check_id.in_([f.id for f in approved]))
                .group_by(FactCheckReport.fact_check_id)
            ).all()
        )
        if approved
        else {}
    )
    days = [
        (f.approved_at - first_report[f.id]).total_seconds() / 86400
        for f in approved
        if f.approved_at and f.id in first_report
    ]

    # Claim reports per day, last 30 days (Nairobi dates), zeros included.
    per_day: dict[date, int] = {}
    last_month = claims.where(Report.created_at > month).subquery()
    for (created,) in db.execute(select(last_month.c.created_at)):
        d = created.astimezone(_NAIROBI).date()
        per_day[d] = per_day.get(d, 0) + 1
    today = now.astimezone(_NAIROBI).date()
    series = [
        {"date": (today - timedelta(days=i)).isoformat(), "count": per_day.get(today - timedelta(days=i), 0)}
        for i in range(29, -1, -1)
    ]

    # Trending: fact-checks with the most claim reports linked this week, against last week.
    this_w = func.count().filter(Report.created_at > week)
    last_w = func.count().filter(Report.created_at > prev_week, Report.created_at <= week)
    trend_q = (
        select(FactCheck, this_w, last_w)
        .join(FactCheckReport, FactCheckReport.fact_check_id == FactCheck.id)
        .join(Report, Report.id == FactCheckReport.report_id)
        .where(Report.kind == "claim", Report.created_at > prev_week)
        .group_by(FactCheck.id)
        .order_by(this_w.desc(), last_w.desc())
        .limit(8)
    )
    if topic:
        trend_q = trend_q.where(FactCheck.topic == topic)
    trending = [
        {
            "ref": f.ref,
            "claim": f.claim,
            "headline_en": f.headline_en,
            "verdict": f.verdict,
            "status": f.status,
            "topic": f.topic,
            "this_week": a,
            "last_week": b,
        }
        for f, a, b in db.execute(trend_q).all()
        if a or b
    ]
    unlinked = claims.where(Report.created_at > week, ~Report.id.in_(select(FactCheckReport.report_id)))

    recent = claims.where(Report.created_at > month)
    return Dashboard(
        topic=topic,
        active_alerts=sum(alerts.values()),
        alerts_by_severity={s: alerts.get(s, 0) for s in ("high", "medium", "low")},
        claims_7d=claims_7d,
        claims_prev_7d=claims_prev,
        claims_awaiting_verdict=awaiting,
        fact_checks_approved=len(approved),
        fact_checks_in_progress=_count(db, fcs.where(FactCheck.status != "approved")),
        median_days_to_verdict=round(statistics.median(days), 1) if days else None,
        verdict_sample=len(days),
        story_leads_draft=_count(db, select(StoryLead).where(StoryLead.status == "draft")),
        story_leads_sent_30d=_count(db, select(StoryLead).where(StoryLead.sent_at > month)),
        claims_per_day=series,
        trending=trending,
        unlinked_claims_7d=0 if topic else _count(db, unlinked),
        claim_stages=_grouped(db, recent, Report.status),
        verdicts=_grouped(
            db, select(FactCheck).where(FactCheck.id.in_([f.id for f in approved])), FactCheck.verdict
        )
        if approved
        else {},
        channels=_grouped(db, recent, Report.channel),
    )
