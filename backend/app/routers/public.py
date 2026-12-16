"""Public endpoint: the report form posts here. No sign-in; protected by validation and rate limits."""

import base64
import binascii
import json
import logging
from datetime import UTC, datetime
from typing import NamedTuple

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import alerts, audit, photometa
from ..config import Settings, get_settings
from ..db import get_db
from ..images import CleanPhoto, PhotoError, clean_photo
from ..models import Attachment, Report
from ..notify import notify_alert, notify_incident
from ..ratelimit import RateLimiter, get_rate_limiter
from ..reference import COUNTY_CODE_BY_NAME
from ..refs import make_ref
from ..schemas import ReportIn
from ..security import ContactCipher, get_cipher, sender_hash
from ..storage import Storage, get_storage

log = logging.getLogger(__name__)
router = APIRouter(tags=["public"])


class Photo(NamedTuple):
    clean: CleanPhoto
    name: str | None
    file_date: datetime | None
    meta_summary: dict | None
    meta_full: dict | None


def _error(status: int, code: str, **extra) -> JSONResponse:
    return JSONResponse({"ok": False, "error": code, **extra}, status_code=status)


@router.post("/v1/reports", status_code=201, summary="Receive a report from the public form")
async def create_report(
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    limiter: RateLimiter = Depends(get_rate_limiter),
    storage: Storage = Depends(get_storage),
    cipher: ContactCipher = Depends(get_cipher),
):
    # The form sends JSON as text/plain (no CORS preflight), so the body is parsed by hand.
    body = await request.body()
    if len(body) > settings.max_body_bytes:
        return _error(413, "too_large")

    client = request.client.host if request.client else None
    sender = sender_hash(client, settings.ip_hash_salt)
    if not limiter.hit("global", settings.global_rate_limit_per_minute) or (
        sender and not limiter.hit(f"s:{sender}", settings.rate_limit_per_minute)
    ):
        return _error(429, "busy")

    try:
        report_in = ReportIn.model_validate_json(body)
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})
        return _error(422, "invalid", fields=fields)

    # Bot traps: answer as if all went well, save nothing.
    meta = report_in.meta
    if meta.hp or (meta.elapsedMs is not None and meta.elapsedMs < settings.min_fill_ms):
        return JSONResponse({"ok": True, "ref": make_ref(report_in.type)}, status_code=201)

    # Check every photo before saving anything.
    photos: list[Photo] = []
    received = datetime.now(UTC)
    for p in report_in.photos[: settings.max_photos]:
        try:
            raw = base64.b64decode(p.data, validate=True)
            clean = await run_in_threadpool(
                clean_photo, raw, max_bytes=settings.max_photo_bytes, max_edge=settings.max_photo_edge
            )
        except (binascii.Error, ValueError, PhotoError):
            return _error(422, "photo")
        # Read the original's metadata before it's gone: from the form's metadata sections, or from
        # the upload itself when a client sent the original file. Bad metadata never blocks a report.
        try:
            source = base64.b64decode(p.meta, validate=True) if p.meta else raw
        except (binascii.Error, ValueError):
            source = raw
        summary, full = await run_in_threadpool(photometa.analyse, source, report_in.county, received)
        photos.append(Photo(clean, p.name[:120] if p.name else None, p.takenAt, summary, full))

    ref, alert_change = await run_in_threadpool(_save, db, storage, cipher, report_in, photos, sender)
    if alert_change is not None:
        background.add_task(notify_alert, settings, alert_change)

    if report_in.type == "incident":
        background.add_task(
            notify_incident,
            settings,
            {
                "ref": ref,
                "county": report_in.county,
                "place": report_in.place,
                "category": report_in.category,
                "started": report_in.started,
                "affected": report_in.affected,
                "photos": len(photos),
                "text": report_in.text,
            },
        )
    return JSONResponse({"ok": True, "ref": ref}, status_code=201)


def _save(
    db: Session,
    storage: Storage,
    cipher: ContactCipher,
    r: ReportIn,
    photos: list[Photo],
    sender: str | None,
) -> tuple[str, alerts.AlertChange | None]:
    stored: list[str] = []
    for _attempt in range(5):
        ref = make_ref(r.type)
        if db.scalar(select(Report.id).where(Report.ref == ref)) is not None:
            continue
        report = Report(
            ref=ref,
            kind=r.type,
            source="web",
            lang=r.lang,
            county_code=COUNTY_CODE_BY_NAME[r.county],
            place=r.place,
            category=r.category,
            started=r.started,
            affected=r.affected,
            channel=r.channel,
            text=r.text,
            contact_encrypted=cipher.encrypt(r.contact),
            embedded_on=(r.meta.embeddedOn or "")[:120] or None,
            sender_hash=sender,
        )
        try:
            today = datetime.now(UTC)
            for i, (photo, name, file_date, meta_summary, meta_full) in enumerate(photos):
                key = f"reports/{today:%Y/%m}/{ref}-{i + 1}.jpg"
                storage.put(key, photo.data, "image/jpeg")
                stored.append(key)
                report.attachments.append(
                    Attachment(
                        position=i,
                        storage_key=key,
                        original_name=name,
                        mime="image/jpeg",
                        size_bytes=len(photo.data),
                        width=photo.width,
                        height=photo.height,
                        sha256=photo.sha256,
                        dhash=photo.dhash,
                        file_date=file_date,
                        meta_summary=meta_summary,
                        meta_encrypted=cipher.encrypt(json.dumps(meta_full)) if meta_full else None,
                    )
                )
            db.add(report)
            db.flush()
            audit.record(
                db, actor="public", action="report.created", entity_type="report", entity_id=ref,
                kind=r.type, county=r.county, photos=len(photos),
            )
            alert_change = alerts.place_report(db, report)
            db.commit()
            return ref, alert_change
        except IntegrityError:
            db.rollback()
            _cleanup(storage, stored)
            stored.clear()
            continue
        except Exception:
            db.rollback()
            _cleanup(storage, stored)
            raise
    raise RuntimeError("Could not allocate a unique reference number")


def _cleanup(storage: Storage, keys: list[str]) -> None:
    for key in keys:
        try:
            storage.delete(key)
        except Exception:
            log.warning("Could not remove orphaned file %s", key, exc_info=True)
