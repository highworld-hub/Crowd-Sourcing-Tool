import io
import json
import re

from PIL import Image
from sqlalchemy import select

from app.config import get_settings
from app.db import get_sessionmaker
from app.models import Attachment, AuditEvent, Report
from app.ratelimit import RateLimiter, get_rate_limiter
from app.storage import get_storage

from .helpers import claim, incident, jpeg_b64

REF = re.compile(r"^(IN|KA)-\d{6}-[A-HJ-NP-Z2-9]{4}$")


def post(client, body, **kw):
    # Sent exactly as the form sends it: JSON as text/plain.
    return client.post(
        "/v1/reports", content=json.dumps(body), headers={"Content-Type": "text/plain;charset=utf-8"}, **kw
    )


def db():
    return get_sessionmaker()()


def test_incident_is_saved_with_encrypted_contact(client):
    res = post(client, incident())
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["ok"] is True and REF.match(data["ref"]) and data["ref"].startswith("IN-")

    with db() as s:
        r = s.scalar(select(Report).where(Report.ref == data["ref"]))
        assert r.kind == "incident" and r.county.name == "Nairobi" and r.place == "Mathare North"
        assert r.category == "illness" and r.started == "today" and r.affected == 12
        assert r.status == "new" and r.embedded_on == "willowhealthmedia.org"
        assert r.contact_encrypted and b"0712" not in bytes(r.contact_encrypted)
        assert r.sender_hash and "testclient" not in r.sender_hash
        events = s.scalars(select(AuditEvent).where(AuditEvent.entity_id == data["ref"])).all()
        assert [e.action for e in events] == ["report.created"]


def test_claim_ignores_incident_fields(client):
    res = post(client, claim(category="deaths", place="Somewhere", affected=5))
    assert res.status_code == 201, res.text
    ref = res.json()["ref"]
    assert ref.startswith("KA-")
    with db() as s:
        r = s.scalar(select(Report).where(Report.ref == ref))
        assert r.lang == "sw" and r.channel == "facebook"
        assert r.category is None and r.place is None and r.affected is None
        assert r.contact_encrypted is None


def test_validation_errors(client):
    assert post(client, incident(consent=False)).status_code == 422
    assert post(client, incident(county="Atlantis")).status_code == 422
    assert post(client, incident(text="short")).status_code == 422
    assert post(client, incident(type="rumour")).status_code == 422
    bad = client.post("/v1/reports", content="not json", headers={"Content-Type": "text/plain"})
    assert bad.status_code == 422 and bad.json()["error"] == "invalid"
    with db() as s:
        assert s.scalar(select(Report.id)) is None


def test_bot_traps_answer_ok_but_save_nothing(client):
    trapped = (incident(meta={"hp": "spam.example", "elapsedMs": 40000}), incident(meta={"elapsedMs": 800}))
    for body in trapped:
        res = post(client, body)
        assert res.status_code == 201 and res.json()["ok"] is True
    with db() as s:
        assert s.scalar(select(Report.id)) is None


def test_photo_is_saved_cleaned_and_fingerprinted(client):
    photo = {"name": "IMG_1.jpg", "mime": "image/jpeg", "data": jpeg_b64(exif_model="TestCam 9")}
    res = post(client, incident(photos=[photo]))
    assert res.status_code == 201, res.text
    ref = res.json()["ref"]
    with db() as s:
        a = s.scalar(select(Attachment).join(Report).where(Report.ref == ref))
        assert a.mime == "image/jpeg" and a.width == 800 and a.height == 600
        assert len(a.sha256) == 64 and len(a.dhash) == 16
        stored = get_storage().get(a.storage_key)
    img = Image.open(io.BytesIO(stored))
    assert img.format == "JPEG"
    assert len(img.getexif()) == 0, "metadata must be stripped"


def test_non_image_photo_is_rejected(client):
    import base64

    fake = base64.b64encode(b"%PDF-1.7 not a photo").decode()
    res = post(client, incident(photos=[{"name": "x.jpg", "data": fake}]))
    assert res.status_code == 422 and res.json()["error"] == "photo"
    res = post(client, incident(photos=[{"name": "x.jpg", "data": "!!not base64!!"}]))
    assert res.status_code == 422
    with db() as s:
        assert s.scalar(select(Report.id)) is None


def test_rate_limit(client):
    settings = get_settings().model_copy(update={"rate_limit_per_minute": 2})
    client.app.dependency_overrides[get_settings] = lambda: settings
    limiter = RateLimiter(None)
    client.app.dependency_overrides[get_rate_limiter] = lambda: limiter
    codes = [post(client, incident()).status_code for _ in range(3)]
    client.app.dependency_overrides.clear()
    assert codes == [201, 201, 429]


def test_cors_allows_the_form_origin_only(client):
    ok = client.post(
        "/v1/reports", content=json.dumps(incident()),
        headers={"Content-Type": "text/plain", "Origin": "https://highworld-hub.github.io"},
    )
    assert ok.headers.get("access-control-allow-origin") == "https://highworld-hub.github.io"
    other = client.post(
        "/v1/reports", content=json.dumps(incident()),
        headers={"Content-Type": "text/plain", "Origin": "https://evil.example"},
    )
    assert "access-control-allow-origin" not in other.headers


def test_health(client):
    assert client.get("/health").json() == {"ok": True, "db": True}
