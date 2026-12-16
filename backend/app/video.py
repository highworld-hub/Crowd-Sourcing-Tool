"""Videos from the scene: registration with the report, the upload, and processing.

1. The report says a video is coming (VideoIn). We save how fresh it is and, if the reporter allowed
   it, where the phone was (county check open, coordinates encrypted), and hand back a one-time
   upload token.
2. The form uploads the file with that token.
3. Processing (in the background): read the file's metadata (ExifTool), convert it to an MP4 without
   metadata that every browser plays (FFmpeg), and take keyframes. Keyframes are stored as photos of
   the report, so they get the same checks: seen before, Claude reading, reverse image search.

"Fresh" uses only the phone's own clock (when filming ended, and when Send was pressed), so a wrong
phone clock doesn't matter.
"""

import hashlib
import json
import logging
import os
import secrets
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from . import audit, photometa, transcribe
from .config import Settings
from .images import PhotoError, clean_photo
from .models import Attachment, Report, Video
from .schemas import VideoIn
from .security import ContactCipher, hash_token
from .storage import Storage

log = logging.getLogger(__name__)

FRESH_MINUTES = 15  # filmed this long before sending counts as "live"


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


# ---------- 1. Registration ----------


def freshness(v: VideoIn) -> dict:
    """How long before sending the video was filmed, on the phone's own clock."""
    out: dict = {"source": v.source}
    if v.durationMs:
        out["duration_s"] = round(v.durationMs / 1000, 1)
    if v.source == "recorded" and v.recordedEnd and v.sentAt:
        gap = (v.sentAt - v.recordedEnd).total_seconds()
        if -60 <= gap <= 7 * 86400:  # a sane gap; anything else means tampered or broken times
            out["sent_after_s"] = max(0, int(gap))
            out["live"] = gap <= FRESH_MINUTES * 60
    return out


def register(
    db: Session, report: Report, v: VideoIn, cipher: ContactCipher, settings: Settings, kind: str = "video"
) -> tuple[Video, str]:
    """Record that a video is coming; return it and the one-time upload token. Call before commit."""
    token = secrets.token_urlsafe(32)
    location_check, location_encrypted = None, None
    if v.location:
        location_check = photometa.gps_check(v.location.lat, v.location.lon, report.county.name)
        if v.location.accuracy is not None:
            location_check["accuracy_m"] = round(v.location.accuracy)
        location_encrypted = cipher.encrypt(json.dumps(v.location.model_dump(mode="json")))
    video = Video(
        report_id=report.id,
        status="awaiting_upload",
        source=v.source,
        kind=kind,
        declared=v.model_dump(mode="json", exclude={"location"}),
        freshness=freshness(v),
        location_check=location_check,
        location_encrypted=location_encrypted,
        upload_token_hash=hash_token(token),
        upload_expires_at=datetime.now(UTC) + timedelta(hours=settings.video_upload_hours),
    )
    db.add(video)
    return video, token


# ---------- 3. Processing ----------


def _run(args: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, check=False)


def probe(path: str) -> dict:
    out = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,width,height",
            "-of",
            "json",
            path,
        ],
        timeout=60,
    )
    try:
        data = json.loads(out.stdout or b"{}")
    except ValueError:
        data = {}
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    duration = float((data.get("format") or {}).get("duration") or 0)
    return {
        "has_video": video is not None,
        "has_audio": any(s.get("codec_type") == "audio" for s in data.get("streams", [])),
        "duration_ms": int(duration * 1000),
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
    }


def convert(src: str, dst: str, max_seconds: int) -> None:
    """MP4 (H.264 + AAC) for any browser, at most 1280 px, with all metadata removed."""
    out = _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            src,
            "-t",
            str(max_seconds),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-vf",
            "scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:"
            "force_divisible_by=2",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "64k",
            "-movflags",
            "+faststart",
            dst,
        ]
    )
    if out.returncode != 0 or not os.path.exists(dst):
        raise RuntimeError("convert: " + out.stderr.decode(errors="replace")[-400:])


def convert_audio(src: str, dst: str, max_seconds: int) -> None:
    """A voice note as M4A (AAC, mono), with all metadata removed."""
    out = _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            src,
            "-t",
            str(max_seconds),
            "-vn",
            "-map",
            "0:a:0",
            "-map_metadata",
            "-1",
            "-ac",
            "1",
            "-c:a",
            "aac",
            "-b:a",
            "48k",
            "-movflags",
            "+faststart",
            dst,
        ]
    )
    if out.returncode != 0 or not os.path.exists(dst):
        raise RuntimeError("convert: " + out.stderr.decode(errors="replace")[-400:])


def keyframes(src: str, folder: str, every_s: int, limit: int) -> list[tuple[int, bytes]]:
    """(time in ms, JPEG) for the first frame and one every few seconds."""
    pattern = os.path.join(folder, "frame_%03d.jpg")
    _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            src,
            "-vf",
            f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{every_s})'",
            "-fps_mode",
            "vfr",
            "-frames:v",
            str(limit),
            "-q:v",
            "3",
            pattern,
        ],
        timeout=120,
    )
    frames = []
    for i in range(limit):
        path = pattern % (i + 1)
        if not os.path.exists(path):
            break
        with open(path, "rb") as f:
            frames.append((i * every_s * 1000, f.read()))
    return frames


def transcribe_recording(db: Session, video: Video, path: str, settings: Settings) -> None:
    """Write down what's said. Never raises: a failed transcript leaves the recording playable."""
    try:
        result = transcribe.transcribe_file(path, settings, hint=video.report.lang)
        video.transcript = result
        video.transcript_status = "done"
        audit.record(
            db,
            actor="system",
            action="video.transcribed",
            entity_type="report",
            entity_id=video.report.ref,
            video=str(video.id),
            language=result["language"],
        )
    except Exception as exc:
        video.transcript_status = "failed"
        video.transcript = {"error": str(exc)[:300]}
    db.commit()


def process(
    db: Session, video_id, raw_path: str, storage: Storage, cipher: ContactCipher, settings: Settings
) -> None:
    """Turn an uploaded file into a playable MP4 plus keyframes. Never raises: failures are recorded."""
    video = db.get(Video, video_id)
    if video is None:
        return
    report = video.report
    work = tempfile.mkdtemp(prefix="kweli-video-")
    stored: list[str] = []
    try:
        if not ffmpeg_available():
            raise RuntimeError("FFmpeg is not installed on the server")
        info = probe(raw_path)
        audio_only = video.kind == "audio"
        if audio_only and not info["has_audio"]:
            raise RuntimeError("no sound in the file")
        if not audio_only and not info["has_video"]:
            raise RuntimeError("no video stream in the file")

        # Metadata of the original file (dates, device, GPS from the phone's camera app).
        with open(raw_path, "rb") as f:
            raw = f.read()
        summary, full = photometa.analyse_video(
            raw,
            report.county.name,
            video.received_at or datetime.now(UTC),
            recorded_in_form=video.source == "recorded",
        )

        ext, mime = ("m4a", "audio/mp4") if audio_only else ("mp4", "video/mp4")
        mp4 = os.path.join(work, f"out.{ext}")
        (convert_audio if audio_only else convert)(raw_path, mp4, settings.max_video_seconds)
        out_info = probe(mp4)
        with open(mp4, "rb") as f:
            data = f.read()
        key = f"videos/{datetime.now(UTC):%Y/%m}/{report.ref}-{str(video.id)[:8]}.{ext}"
        storage.put(key, data, mime)
        stored.append(key)

        position = 100 + 20 * len([v for v in report.videos if v.id != video.id])
        frames = (
            []
            if audio_only
            else keyframes(mp4, work, settings.keyframe_every_seconds, settings.max_keyframes)
        )
        for i, (ms, jpeg) in enumerate(frames):
            try:
                photo = clean_photo(jpeg, max_bytes=settings.max_photo_bytes, max_edge=1280)
            except PhotoError:
                continue
            fkey = f"videos/{datetime.now(UTC):%Y/%m}/{report.ref}-{str(video.id)[:8]}-f{i + 1}.jpg"
            storage.put(fkey, photo.data, "image/jpeg")
            stored.append(fkey)
            db.add(
                Attachment(
                    report_id=report.id,
                    position=position + i,
                    storage_key=fkey,
                    original_name=f"Video frame at {ms // 1000}s",
                    mime="image/jpeg",
                    size_bytes=len(photo.data),
                    width=photo.width,
                    height=photo.height,
                    sha256=photo.sha256,
                    dhash=photo.dhash,
                    video_id=video.id,
                    frame_ms=ms,
                )
            )

        video.storage_key = key
        video.mime = mime
        wants_transcript = settings.transcription != "off" and out_info["has_audio"]
        video.transcript_status = "pending" if wants_transcript else None
        video.size_bytes = len(data)
        video.duration_ms = out_info["duration_ms"] or info["duration_ms"]
        video.width, video.height = out_info["width"], out_info["height"]
        video.sha256 = hashlib.sha256(data).hexdigest()
        video.meta_summary = summary
        video.meta_encrypted = cipher.encrypt(json.dumps(full)) if full else None
        video.status = "ready"
        video.processed_at = datetime.now(UTC)
        audit.record(
            db,
            actor="system",
            action="video.processed",
            entity_type="report",
            entity_id=report.ref,
            video=str(video.id),
            duration_ms=video.duration_ms,
        )
        db.commit()  # playable now; the transcript follows

        if wants_transcript:
            transcribe_recording(db, video, mp4, settings)
    except Exception as exc:  # recorded for the desk, never raised into the web server
        db.rollback()
        for key in stored:
            try:
                storage.delete(key)
            except Exception:
                pass
        video = db.get(Video, video_id)
        if video is not None:
            video.status = "failed"
            video.error = str(exc)[:500]
            video.processed_at = datetime.now(UTC)
            db.commit()
        log.warning("Video %s failed: %s", video_id, exc)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        try:
            os.remove(raw_path)  # the original, with its metadata, is never kept
        except OSError:
            pass
