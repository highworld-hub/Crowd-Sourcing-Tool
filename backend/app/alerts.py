"""Outbreak alerts: group incident reports of one kind from one county that arrive close together.

Rules
- Kinds (alert groups) come from the report category; reports of deaths count as illness in people.
- A new incident report joins the county's active alert of the same kind if that alert had a report
  in the last 72 hours. Otherwise, if another incident report of the same kind came from the county in
  the last 72 hours and isn't already in an alert, the two start a new alert. A single report of
  deaths starts an alert on its own.
- Severity, counting only reports not marked false alarm or rejected:
    high    4 or more reports, or 2 or more reports of deaths
    medium  3 reports, 2 animal-illness reports, any report of deaths, or any confirmed report
    low     anything else
- Alerts stay active until the desk closes them.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import audit
from .models import Alert, AlertReport, Report
from .reference import (
    ALERT_GROUP_BY_CATEGORY,
    ALERT_GROUPS,
    ALERT_SEVERITIES,
    ALERT_WINDOW_HOURS,
    COUNTIES,
    NOT_COUNTED_STATUSES,
)
from .refs import make_ref

WINDOW = timedelta(hours=ALERT_WINDOW_HOURS)
GROUP_LABELS = {
    "people": "illness in people",
    "animals": "animal illness",
    "water": "water problems",
    "facility": "health service problems",
    "other": "other events",
}


@dataclass
class AlertChange:
    """What happened to an alert, for the desk email. kind is "new" or "raised"."""

    kind: str
    ref: str
    county: str
    group: str
    severity: str
    reports: int
    deaths: int
    affected: int


def group_for(category: str | None) -> str:
    return ALERT_GROUP_BY_CATEGORY.get(category or "other", "other")


def categories_in(group: str) -> list[str]:
    return [c for c, g in ALERT_GROUP_BY_CATEGORY.items() if g == group]


def counted(reports: list[Report]) -> list[Report]:
    return [r for r in reports if r.status not in NOT_COUNTED_STATUSES]


def severity_of(group: str, reports: list[Report]) -> str:
    live = counted(reports)
    n = len(live)
    deaths = sum(1 for r in live if r.category == "deaths")
    if n >= 4 or deaths >= 2:
        return "high"
    if n >= 3 or (group == "animals" and n >= 2) or deaths >= 1 or any(r.status == "confirmed" for r in live):
        return "medium"
    return "low"


def _rank(severity: str) -> int:
    return ALERT_SEVERITIES.index(severity)


def _lock(db: Session, county_code: int, group: str) -> None:
    """Serialise grouping per county and kind, so two reports arriving together make one alert."""
    key = 7_340_000 + county_code * 10 + ALERT_GROUPS.index(group)
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": key})


def _reports_of(db: Session, alert: Alert) -> list[Report]:
    return list(
        db.scalars(
            select(Report)
            .join(AlertReport, AlertReport.report_id == Report.id)
            .where(AlertReport.alert_id == alert.id)
            .order_by(Report.created_at)
        )
    )


def _change(kind: str, alert: Alert, reports: list[Report]) -> AlertChange:
    live = counted(reports)
    return AlertChange(
        kind=kind,
        ref=alert.ref,
        county=COUNTIES[alert.county_code],
        group=alert.group,
        severity=alert.severity,
        reports=len(live),
        deaths=sum(1 for r in live if r.category == "deaths"),
        affected=sum(r.affected or 0 for r in live),
    )


def refresh(db: Session, alert: Alert, actor: str = "system") -> AlertChange | None:
    """Recompute severity and time span. Returns a change when the severity went up."""
    db.flush()
    reports = _reports_of(db, alert)
    if reports:
        alert.first_report_at = min(r.created_at for r in reports)
        alert.last_report_at = max(r.created_at for r in reports)
    new = severity_of(alert.group, reports)
    old = alert.severity
    if new == old:
        return None
    alert.severity = new
    audit.record(
        db,
        actor=actor,
        action="alert.severity_changed",
        entity_type="alert",
        entity_id=alert.ref,
        old=old,
        new=new,
    )
    return _change("raised", alert, reports) if _rank(new) > _rank(old) else None


def add_report(db: Session, alert: Alert, report: Report, actor: str) -> None:
    db.add(AlertReport(alert_id=alert.id, report_id=report.id, added_by=actor))
    audit.record(
        db,
        actor=actor,
        action="alert.report_added",
        entity_type="alert",
        entity_id=alert.ref,
        report=report.ref,
    )


def alert_for_report(db: Session, report: Report) -> Alert | None:
    return db.scalar(
        select(Alert)
        .join(AlertReport, AlertReport.alert_id == Alert.id)
        .where(AlertReport.report_id == report.id)
    )


def place_report(db: Session, report: Report) -> AlertChange | None:
    """Put a newly saved incident report into an alert if it belongs in one. Call before commit."""
    if report.kind != "incident":
        return None
    db.flush()
    group = group_for(report.category)
    _lock(db, report.county_code, group)
    now = datetime.now(UTC)

    alert = db.scalar(
        select(Alert)
        .where(
            Alert.status == "active",
            Alert.county_code == report.county_code,
            Alert.group == group,
            Alert.last_report_at > now - WINDOW,
        )
        .order_by(Alert.last_report_at.desc())
        .limit(1)
    )
    if alert is not None:
        add_report(db, alert, report, "system")
        return refresh(db, alert)

    in_an_alert = select(AlertReport.report_id)
    loose = list(
        db.scalars(
            select(Report).where(
                Report.id != report.id,
                Report.kind == "incident",
                Report.county_code == report.county_code,
                Report.category.in_(categories_in(group))
                if group != "other"
                else (Report.category.is_(None) | (Report.category == "other")),
                Report.created_at > now - WINDOW,
                Report.status.not_in(NOT_COUNTED_STATUSES),
                Report.id.not_in(in_an_alert),
            )
        )
    )
    if not loose and report.category != "deaths":
        return None

    members = [*loose, report]
    alert = None
    for _ in range(5):
        ref = make_ref("alert")
        if db.scalar(select(Alert.id).where(Alert.ref == ref)) is None:
            alert = Alert(
                ref=ref,
                county_code=report.county_code,
                group=group,
                severity=severity_of(group, members),
                status="active",
                first_report_at=now,
                last_report_at=now,
            )
            break
    if alert is None:
        raise RuntimeError("Could not allocate a unique alert reference")
    db.add(alert)
    db.flush()
    audit.record(
        db,
        actor="system",
        action="alert.created",
        entity_type="alert",
        entity_id=alert.ref,
        county=COUNTIES[alert.county_code],
        group=group,
        severity=alert.severity,
    )
    for r in members:
        add_report(db, alert, r, "system")
    refresh(db, alert)
    return _change("new", alert, members)


def report_changed(db: Session, report: Report, actor: str) -> AlertChange | None:
    """A report's status changed: its alert's severity may change too."""
    alert = alert_for_report(db, report)
    if alert is None or alert.status != "active":
        return None
    return refresh(db, alert, actor)
