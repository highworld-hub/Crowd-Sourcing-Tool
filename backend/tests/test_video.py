"""Videos from the scene: announce with the report, upload with a one-time token, process, check."""

import json
import os
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta

import pytest

from app.config import get_settings
from app.photometa import read_exiftool

from .helpers import claim, incident
from .test_desk import actions

KISUMU = (-0.0917, 34.7680)


def make_video(
    seconds: int = 7, location: tuple[float, float] | None = None, created: datetime | None = None
) -> bytes:
    """A small MP4 with a moving test pattern and a tone, optionally with phone-style GPS and date."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "clip.mp4")
        args = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=640x360:rate=25:duration={seconds}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={seconds}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-shortest",
        ]
        if location:
            args += ["-metadata", f"location={location[0]:+08.4f}{location[1]:+09.4f}/"]
        if created:
            args += ["-metadata", f"creation_time={created.strftime('%Y-%m-%dT%H:%M:%SZ')}"]
        subprocess.run([*args, out], check=True, capture_output=True)
        with open(out, "rb") as f:
            return f.read()


def announce(client, video: dict, **report) -> dict:
    body = incident(county=report.pop("county", "Kisumu"), video=video, **report)
    res = client.post("/v1/reports", content=json.dumps(body), headers={"Content-Type": "text/plain"})
    assert res.status_code == 201, res.text
    return res.json()


def recorded_video(size: int, **extra) -> dict:
    now = datetime.now(UTC)
    return {
        "source": "recorded",
        "mime": "video/webm",
        "size": size,
        "durationMs": 7000,
        "recordedStart": (now - timedelta(seconds=127)).isoformat(),
        "recordedEnd": (now - timedelta(seconds=120)).isoformat(),
        "sentAt": now.isoformat(),
        **extra,
    }


def upload(client, answer: dict, data: bytes, content_type: str = "video/mp4", token: str | None = None):
    up = answer["video_upload"]
    return client.put(
        up["url"],
        content=data,
        headers={"Content-Type": content_type, "X-Upload-Token": token or up["token"]},
    )


def test_recorded_video_is_processed_with_freshness_location_and_keyframes(client, desk_headers):
    clip = make_video()
    answer = announce(
        client, recorded_video(len(clip), location={"lat": KISUMU[0], "lon": KISUMU[1], "accuracy": 12})
    )
    assert answer["video_upload"]["url"] == f"/v1/reports/{answer['ref']}/video"

    res = upload(client, answer, clip)
    assert res.status_code == 202, res.text  # processing runs right after the answer

    report = client.get(f"/v1/desk/reports/{answer['ref']}", headers=desk_headers).json()
    assert report["photos"] == 0 and report["video_count"] == 1 and report["attachments"] == []
    [v] = report["videos"]
    assert v["status"] == "ready" and v["source"] == "recorded"
    assert v["freshness"] == {"source": "recorded", "duration_s": 7.0, "sent_after_s": 120, "live": True}
    assert v["location_check"] == {"status": "matches", "county": "Kisumu", "accuracy_m": 12}
    assert v["has_location"] is True
    assert 6500 <= v["duration_ms"] <= 7500 and v["width"] == 640
    assert [f["frame_ms"] for f in v["keyframes"]] == [0, 3000, 6000]
    assert all(f["dhash"] and f["url"] for f in v["keyframes"])
    assert "34.76" not in json.dumps(v)  # no coordinates in the open summary
    # Recorded in the form: no "no camera data" note.
    assert not any("No camera data" in f["text"] for f in (v["metadata"] or {}).get("findings", []))

    played = client.get(v["url"], headers=desk_headers)
    assert played.status_code == 200 and played.headers["content-type"] == "video/mp4"
    assert played.content[4:8] == b"ftyp"
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(played.content)
        f.flush()
        tags = read_exiftool(open(f.name, "rb").read(), ".mp4", ("-api", "QuickTimeUTC=1"))
    assert not any("GPS" in k or "Location" in k for k in tags)  # the stored copy carries no location

    details = client.get(f"/v1/desk/videos/{v['id']}/details", headers=desk_headers).json()
    assert abs(details["location"]["lat"] - KISUMU[0]) < 1e-6 and details["location"]["accuracy"] == 12
    assert {
        "video.announced",
        "video.received",
        "video.processed",
        "video.viewed",
        "video.details_viewed",
    } <= set(actions(answer["ref"]))
    # Keyframes get the photo checks: they can be read by Claude or searched, and are fetched like photos.
    assert client.get(v["keyframes"][0]["url"], headers=desk_headers).status_code == 200


def test_upload_token_works_once_and_only_for_its_report(client):
    clip = make_video(seconds=3)
    answer = announce(client, recorded_video(len(clip)))
    assert upload(client, answer, clip, token="wrong").status_code == 404
    assert upload(client, answer, clip, content_type="text/plain").status_code == 415
    assert upload(client, answer, b"").status_code == 400
    assert upload(client, answer, clip).status_code == 202
    assert upload(client, answer, clip).status_code == 404  # used


def test_too_large_is_refused(client, monkeypatch):
    clip = make_video(seconds=3)
    answer = announce(client, recorded_video(len(clip)))
    monkeypatch.setenv("KWELI_MAX_VIDEO_BYTES", "1000")
    get_settings.cache_clear()
    try:
        assert upload(client, answer, clip).status_code == 413
        # A report announcing a video over the limit gets no upload link at all.
        assert "video_upload" not in announce(client, recorded_video(5000))
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_camera_app_video_metadata_is_checked(client, desk_headers):
    old = datetime.now(UTC) - timedelta(days=30)
    clip = make_video(seconds=4, location=KISUMU, created=old)
    answer = announce(client, {"source": "upload", "mime": "video/mp4", "size": len(clip)}, county="Nairobi")
    upload(client, answer, clip)
    v = client.get(f"/v1/desk/reports/{answer['ref']}", headers=desk_headers).json()["videos"][0]
    assert v["status"] == "ready" and v["freshness"] == {"source": "upload"}
    texts = " ".join(f["text"] for f in v["metadata"]["findings"])
    assert "in Kisumu, not Nairobi" in texts and "days before the report" in texts
    assert v["has_full_metadata"] is True
    details = client.get(f"/v1/desk/videos/{v['id']}/details", headers=desk_headers).json()
    assert details["location"] is None and details["exiftool"]


def test_a_broken_file_is_marked_failed_not_lost(client, desk_headers):
    answer = announce(client, recorded_video(100))
    assert upload(client, answer, b"this is not a video at all" * 4).status_code == 202
    report = client.get(f"/v1/desk/reports/{answer['ref']}", headers=desk_headers).json()
    v = report["videos"][0]
    assert v["status"] == "failed" and v["error"] and v["url"] is None
    assert report["text"]  # the report itself is safe


def test_claims_and_unsent_videos(client, desk_headers):
    body = claim(video=recorded_video(1000))
    res = client.post("/v1/reports", content=json.dumps(body), headers={"Content-Type": "text/plain"})
    assert "video_upload" not in res.json()  # videos are for incident reports

    answer = announce(client, recorded_video(1000))  # announced, never uploaded
    v = client.get(f"/v1/desk/reports/{answer['ref']}", headers=desk_headers).json()["videos"][0]
    assert v["status"] == "awaiting_upload" and v["url"] is None
    assert client.get(f"/v1/desk/videos/{v['id']}", headers=desk_headers).status_code == 409
    assert client.get(f"/v1/desk/videos/{v['id']}").status_code == 401


@pytest.mark.parametrize(
    ("end_offset", "expected"),
    [
        (60, {"sent_after_s": 60, "live": True}),
        (3600, {"sent_after_s": 3600, "live": False}),
        (-86400 * 30, {}),
    ],
)
def test_freshness_uses_the_phone_clock_only(end_offset, expected):
    from app.schemas import VideoIn
    from app.video import freshness

    sent = datetime(2020, 1, 1, tzinfo=UTC)  # a wrong phone clock doesn't matter: only the gap counts
    v = VideoIn(
        source="recorded",
        mime="video/webm",
        size=1,
        recordedEnd=sent - timedelta(seconds=end_offset),
        sentAt=sent,
    )
    out = freshness(v)
    assert {k: out[k] for k in ("sent_after_s", "live") if k in out} == expected
