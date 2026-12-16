"""AI-generated image checks (Hive) and transcription of recordings, with both services replaced by fakes."""

import io
import json
import os
import subprocess
import tempfile
import urllib.error

import pytest

from app import aicheck, transcribe
from app.aicheck import AiCheckUnavailable, Hive, get_hive, summarise, verdict_words
from app.config import get_settings

from .helpers import claim, incident, jpeg_b64
from .test_desk import actions, send
from .test_video import make_video, recorded_video, upload

# Shaped like the sample in Hive's documentation (status[0].response.output[0].classes).
HIVE_ANSWER = {
    "status": [
        {
            "status": {"code": "0", "message": "SUCCESS"},
            "response": {
                "input": {"media": {"type": "PHOTO"}},
                "output": [
                    {
                        "classes": [
                            {"class": "ai_generated", "score": 0.962},
                            {"class": "not_ai_generated", "score": 0.038},
                            {"class": "midjourney", "score": 0.81},
                            {"class": "dalle", "score": 0.05},
                            {"class": "none", "score": 0.02},
                            {"class": "deepfake", "score": 0.0},
                        ],
                        "algorithmic_tags": {"c2pa": {"claim_generator": "Midjourney"}},
                    }
                ],
            },
        }
    ]
}


def test_hive_answer_is_summarised():
    s = summarise(HIVE_ANSWER)
    assert s == {
        "ai_generated": 0.962,
        "deepfake": 0.0,
        "likely_source": {"name": "midjourney", "score": 0.81},
        "inconclusive": False,
        "c2pa": {"claim_generator": "Midjourney"},
    }
    low = json.loads(json.dumps(HIVE_ANSWER))
    low["status"][0]["response"]["output"][0]["classes"] = [
        {"class": "ai_generated", "score": 0.04},
        {"class": "none", "score": 0.9},
        {"class": "dalle", "score": 0.1},
    ]
    assert summarise(low)["likely_source"] is None  # no generator named below 30%
    assert (
        verdict_words(0.95) == "very likely AI-generated" and verdict_words(0.05) == "likely not AI-generated"
    )
    with pytest.raises(AiCheckUnavailable):
        summarise({"status": []})


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_hive_request_shape(monkeypatch):
    sent = {}

    def fake_urlopen(request, timeout):
        sent["url"], sent["headers"], sent["body"] = (
            request.full_url,
            dict(request.header_items()),
            request.data,
        )
        return _Resp(json.dumps(HIVE_ANSWER).encode())

    monkeypatch.setattr(aicheck.urllib.request, "urlopen", fake_urlopen)
    assert Hive("secret").check(b"\xff\xd8jpeg")["ai_generated"] == 0.962
    assert sent["url"] == "https://api.thehive.ai/api/v2/task/sync"
    assert sent["headers"]["Authorization"] == "token secret"
    assert b'name="media"' in sent["body"] and b"\xff\xd8jpeg" in sent["body"]


@pytest.mark.parametrize(("code", "message"), [(401, "refused"), (429, "limit"), (500, r"error \(500\)")])
def test_hive_errors(monkeypatch, code, message):
    def fail(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "x", {}, None)

    monkeypatch.setattr(aicheck.urllib.request, "urlopen", fail)
    with pytest.raises(AiCheckUnavailable, match=message):
        Hive("k").check(b"x")


class FakeHive:
    provider = "hive-ai-generated-detection"

    def __init__(self):
        self.calls = 0

    def check(self, image: bytes) -> dict:
        self.calls += 1
        return summarise(HIVE_ANSWER)


def test_ai_check_on_a_photo_is_saved_reused_and_logged(client, desk_headers):
    fake = FakeHive()
    client.app.dependency_overrides[get_hive] = lambda: fake
    try:
        ref = send(client, incident(photos=[{"name": "a.jpg", "data": jpeg_b64()}]))
        att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]
        assert att["ai_check"] is None
        res = client.post(f"/v1/desk/attachments/{att['id']}/ai-check", headers=desk_headers)
        assert res.status_code == 200 and res.json()["ai_generated"] == 0.962
        client.post(f"/v1/desk/attachments/{att['id']}/ai-check", headers=desk_headers)
        assert fake.calls == 1  # reused
        shown = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0][
            "ai_check"
        ]
        assert shown["likely_source"]["name"] == "midjourney" and shown["checked_by"] == "tester"
        assert "attachment.ai_checked" in actions(ref)
    finally:
        client.app.dependency_overrides.clear()


def test_ai_check_is_off_without_a_key(client, desk_headers):
    ref = send(client, incident(photos=[{"name": "a.jpg", "data": jpeg_b64()}]))
    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]["id"]
    res = client.post(f"/v1/desk/attachments/{att}/ai-check", headers=desk_headers)
    assert res.status_code == 503 and "KWELI_HIVE_API_KEY" in res.json()["detail"]


# ---------- Transcription ----------


@pytest.fixture
def transcription_on(monkeypatch):
    """Transcription switched on, with the speech model replaced by a fake."""
    calls = []

    def fake_transcribe(path, settings, hint=None):
        calls.append(path)
        return {
            "text": "Watu wengi wanaharisha hapa Kondele tangu jana.",
            "language": "sw",
            "language_probability": 0.93,
            "segments": [
                {"start": 0.0, "end": 3.1, "text": "Watu wengi wanaharisha hapa Kondele tangu jana."}
            ],
            "model": "faster-whisper small",
        }

    monkeypatch.setenv("KWELI_TRANSCRIPTION", "local")
    get_settings.cache_clear()
    monkeypatch.setattr(transcribe, "transcribe_file", fake_transcribe)
    yield calls
    monkeypatch.undo()
    get_settings.cache_clear()


def make_voice_note(seconds: int = 3) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "note.webm")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=300:duration={seconds}",
                "-c:a",
                "libopus",
                out,
            ],
            check=True,
            capture_output=True,
        )
        with open(out, "rb") as f:
            return f.read()


def test_video_sound_is_transcribed_and_searchable(client, desk_headers, transcription_on):
    clip = make_video(seconds=3)
    answer = send_with(client, incident(county="Kisumu", video=recorded_video(len(clip))))
    assert upload(client, {"video_upload": answer["video_upload"]}, clip).status_code == 202
    v = client.get(f"/v1/desk/reports/{answer['ref']}", headers=desk_headers).json()["videos"][0]
    assert v["status"] == "ready" and v["kind"] == "video"
    assert v["transcript_status"] == "done" and v["transcript"]["language"] == "sw"
    assert "Kondele" in v["transcript"]["text"]
    assert "video.transcribed" in actions(answer["ref"])
    found = client.get("/v1/desk/reports", headers=desk_headers, params={"q": "wanaharisha"}).json()
    assert [r["ref"] for r in found] == [answer["ref"]]


def test_voice_notes_on_any_report(client, desk_headers, transcription_on):
    note = make_voice_note()
    voice = {**recorded_video(len(note)), "mime": "audio/webm"}
    answer = send_with(client, claim(voice=voice, video=recorded_video(1000)))
    assert "voice_upload" in answer and "video_upload" not in answer  # claims: voice notes yes, videos no
    res = client.put(
        answer["voice_upload"]["url"],
        content=note,
        headers={"Content-Type": "audio/webm", "X-Upload-Token": answer["voice_upload"]["token"]},
    )
    assert res.status_code == 202
    report = client.get(f"/v1/desk/reports/{answer['ref']}", headers=desk_headers).json()
    [v] = report["videos"]
    assert v["kind"] == "audio" and v["status"] == "ready" and v["keyframes"] == [] and v["width"] is None
    assert v["transcript_status"] == "done"
    played = client.get(v["url"], headers=desk_headers)
    assert played.headers["content-type"] == "audio/mp4"


def test_a_failed_transcript_leaves_the_recording_playable(
    client, desk_headers, transcription_on, monkeypatch
):
    def broken(path, settings, hint=None):
        raise transcribe.TranscriptionFailed("model missing")

    monkeypatch.setattr(transcribe, "transcribe_file", broken)
    clip = make_video(seconds=3)
    answer = send_with(client, incident(video=recorded_video(len(clip))))
    upload(client, {"video_upload": answer["video_upload"]}, clip)
    v = client.get(f"/v1/desk/reports/{answer['ref']}", headers=desk_headers).json()["videos"][0]
    assert v["status"] == "ready" and v["transcript_status"] == "failed" and v["transcript"] is None


def test_no_transcript_when_switched_off(client, desk_headers):
    clip = make_video(seconds=3)
    answer = send_with(client, incident(video=recorded_video(len(clip))))
    upload(client, {"video_upload": answer["video_upload"]}, clip)
    v = client.get(f"/v1/desk/reports/{answer['ref']}", headers=desk_headers).json()["videos"][0]
    assert v["status"] == "ready" and v["transcript_status"] is None


@pytest.mark.skipif(not os.environ.get("RUN_WHISPER"), reason="downloads the speech model; set RUN_WHISPER=1")
def test_real_whisper_model_runs(tmp_path):
    path = tmp_path / "note.webm"
    path.write_bytes(make_voice_note(2))
    out = transcribe.transcribe_file(str(path), get_settings())
    assert set(out) == {"text", "language", "language_probability", "segments", "model"}


def send_with(client, body: dict) -> dict:
    res = client.post("/v1/reports", content=json.dumps(body), headers={"Content-Type": "text/plain"})
    assert res.status_code == 201, res.text
    return res.json()
