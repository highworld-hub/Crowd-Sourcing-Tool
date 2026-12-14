"""Optional email to the desk about new incident reports. Contact details are never included."""

import logging
import smtplib
from email.message import EmailMessage

from .config import Settings

log = logging.getLogger(__name__)


def notify_incident(settings: Settings, summary: dict) -> None:
    if not (settings.smtp_host and settings.notify_email and settings.smtp_from):
        return
    msg = EmailMessage()
    msg["Subject"] = f"Kweli Afya: new incident report {summary['ref']} ({summary['county']})"
    msg["From"] = settings.smtp_from
    msg["To"] = settings.notify_email
    lines = [
        f"Reference: {summary['ref']}",
        f"County: {summary['county']}" + (f" · {summary['place']}" if summary.get("place") else ""),
        f"Category: {summary.get('category') or 'not given'}",
        f"Started: {summary.get('started') or 'not given'}",
        f"Affected: {summary.get('affected') or 'not given'}",
        f"Photos: {summary.get('photos', 0)}",
        "",
        summary["text"],
        "",
        "This report is unverified. Open the desk to follow up.",
    ]
    msg.set_content("\n".join(lines))
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
            s.starttls()
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_password or "")
            s.send_message(msg)
    except Exception:
        log.exception("Incident notification email failed for %s", summary["ref"])
