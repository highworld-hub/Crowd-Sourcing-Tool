"""Public endpoint: the report form posts here. No sign-in; protected by validation and rate limits."""

import base64
import binascii
import json
import logging
import os
import tempfile
from datetime import UTC, datetime
from typing import NamedTuple

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import alerts, audit, links, photometa
from .. import video as video_files
from ..config import Settings, get_settings
from ..db import get_db, get_sessionmaker
from ..images import CleanPhoto, PhotoError, clean_photo
from ..models import Attachment, Report, Video
from ..notify import notify_alert, notify_incident
from ..ratelimit import RateLimiter, get_rate_limiter
from ..reference import COUNTY_CODE_BY_NAME
from ..refs import make_ref
from ..schemas import ReportIn
from ..security import ContactCipher, get_cipher, hash_token, sender_hash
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

    answer = {"ok": True, "ref": ref}
    for field, kind in (("video", "video"), ("voice", "audio")):
        rec = getattr(report_in, field)
        if rec is None or rec.size > settings.max_video_bytes:
            continue
        if kind == "video" and report_in.type != "incident":
            continue  # videos from the scene are for incident reports
        token = await run_in_threadpool(_register_video, db, ref, rec, kind, cipher, settings)
        answer[f"{field}_upload"] = {"url": f"/v1/reports/{ref}/video", "token": token}
    return JSONResponse(answer, status_code=201)


def _register_video(db: Session, ref: str, v, kind: str, cipher: ContactCipher, settings: Settings) -> str:
    report = db.scalar(select(Report).where(Report.ref == ref))
    _video, token = video_files.register(db, report, v, cipher, settings, kind=kind)
    audit.record(
        db,
        actor="public",
        action="video.announced",
        entity_type="report",
        entity_id=ref,
        source=v.source,
        kind=kind,
    )
    db.commit()
    return token


@router.put("/v1/reports/{ref}/video", summary="Upload the video announced with a report (one-time token)")
async def upload_video(
    ref: str,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    limiter: RateLimiter = Depends(get_rate_limiter),
    storage: Storage = Depends(get_storage),
    cipher: ContactCipher = Depends(get_cipher),
):
    token = request.headers.get("x-upload-token", "")
    client = request.client.host if request.client else None
    sender = sender_hash(client, settings.ip_hash_salt)
    if sender and not limiter.hit(f"v:{sender}", settings.rate_limit_per_minute):
        return _error(429, "busy")
    if not (request.headers.get("content-type") or "").lower().startswith(("video/", "audio/")):
        return _error(415, "not_video")

    video = await run_in_threadpool(_video_for_token, db, ref, token)
    if video is None:
        return _error(404, "no_upload")

    # Stream to a temporary file, stopping at the size limit.
    fd, path = tempfile.mkstemp(prefix="kweli-upload-", suffix=".bin")
    size = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > settings.max_video_bytes:
                    raise ValueError("too_large")
                f.write(chunk)
    except ValueError:
        os.remove(path)
        return _error(413, "too_large")
    except Exception:  # the connection dropped mid-upload: the reporter can try again
        os.remove(path)
        return _error(400, "incomplete")
    if size == 0:
        os.remove(path)
        return _error(400, "empty")

    await run_in_threadpool(_mark_received, db, video.id, ref, size)
    background.add_task(_process_in_background, video.id, path, storage, cipher, settings)
    return JSONResponse({"ok": True, "status": "processing"}, status_code=202)


def _video_for_token(db: Session, ref: str, token: str) -> Video | None:
    if not token:
        return None
    video = db.scalar(
        select(Video)
        .join(Report, Video.report_id == Report.id)
        .where(Report.ref == ref, Video.upload_token_hash == hash_token(token))
    )
    if video is None or video.status != "awaiting_upload":
        return None
    if video.upload_expires_at is None or video.upload_expires_at < datetime.now(UTC):
        return None
    return video


def _mark_received(db: Session, video_id, ref: str, size: int) -> None:
    video = db.get(Video, video_id)
    video.status = "processing"
    video.upload_token_hash = None  # one upload per token
    video.received_at = datetime.now(UTC)
    audit.record(db, actor="public", action="video.received", entity_type="report", entity_id=ref, bytes=size)
    db.commit()


def _process_in_background(video_id, path: str, storage: Storage, cipher: ContactCipher, settings: Settings):
    with get_sessionmaker()() as db:
        video_files.process(db, video_id, path, storage, cipher, settings)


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
            **_link_fields(r),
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
                db,
                actor="public",
                action="report.created",
                entity_type="report",
                entity_id=ref,
                kind=r.type,
                county=r.county,
                photos=len(photos),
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


def _link_fields(r: ReportIn) -> dict:
    """Claims keep the link to the post or video; incidents don't use it."""
    if r.type != "claim" or not r.link:
        return {}
    d = links.describe(r.link)
    return {"link": d["link"], "link_canonical": d["canonical"], "link_platform": d["platform"]}
