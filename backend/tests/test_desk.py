import json

from sqlalchemy import select, text

from app.db import get_engine, get_sessionmaker
from app.models import AuditEvent

from .helpers import claim, incident, jpeg_b64


def send(client, body) -> str:
    res = client.post("/v1/reports", content=json.dumps(body), headers={"Content-Type": "text/plain"})
    assert res.status_code == 201, res.text
    return res.json()["ref"]


def actions(ref: str) -> list[str]:
    with get_sessionmaker()() as s:
        q = select(AuditEvent).where(AuditEvent.entity_id == ref).order_by(AuditEvent.id)
        return [e.action for e in s.scalars(q)]


def test_desk_requires_a_valid_token(client):
    assert client.get("/v1/desk/reports").status_code == 401
    assert client.get("/v1/desk/reports", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_list_hides_contact_and_filters(client, desk_headers):
    inc = send(client, incident())
    cl = send(client, claim())
    rows = client.get("/v1/desk/reports", headers=desk_headers).json()
    assert [r["ref"] for r in rows] == [cl, inc]
    assert all("contact" not in r for r in rows)
    assert rows[1]["has_contact"] is True
    only_claims = client.get("/v1/desk/reports?kind=claim", headers=desk_headers).json()
    assert [r["ref"] for r in only_claims] == [cl]
    nairobi = client.get("/v1/desk/reports?county=Nairobi", headers=desk_headers).json()
    assert [r["ref"] for r in nairobi] == [inc]
    assert client.get("/v1/desk/reports?county=Atlantis", headers=desk_headers).status_code == 422


def test_contact_is_only_shown_on_request_and_logged(client, desk_headers):
    ref = send(client, incident())
    plain = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()
    assert plain["contact"] is None
    assert "report.contact_viewed" not in actions(ref)

    full = client.get(f"/v1/desk/reports/{ref}?include_contact=true", headers=desk_headers).json()
    assert full["contact"] == "0712 345 678"
    assert actions(ref) == ["report.created", "report.viewed", "report.contact_viewed", "report.viewed"]


def test_status_change_and_note_are_audited(client, desk_headers):
    ref = send(client, incident())
    res = client.patch(
        f"/v1/desk/reports/{ref}",
        headers=desk_headers,
        json={"status": "verifying", "note": "Called the reporter back."},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "verifying"
    assert body["notes"][0]["author"] == "tester" and body["notes"][0]["body"] == "Called the reporter back."
    assert {"report.status_changed", "report.note_added"} <= set(actions(ref))
    bad = client.patch(f"/v1/desk/reports/{ref}", headers=desk_headers, json={"status": "done"})
    assert bad.status_code == 422


def test_photo_download_and_seen_before(client, desk_headers):
    photo = {"name": "a.jpg", "data": jpeg_b64()}
    first = send(client, incident(photos=[photo]))
    second = send(client, claim(photos=[photo]))  # the same picture forwarded again
    detail = client.get(f"/v1/desk/reports/{second}", headers=desk_headers).json()
    att = detail["attachments"][0]
    assert att["seen_before"] == [first]
    img = client.get(att["url"], headers=desk_headers)
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert img.headers["cache-control"] == "private, no-store"
    assert client.get(att["url"]).status_code == 401


def test_county_summary(client, desk_headers):
    send(client, incident())
    send(client, claim())
    rows = {r["county"]: r for r in client.get("/v1/desk/counties/summary", headers=desk_headers).json()}
    assert len(rows) == 47
    assert rows["Nairobi"]["incidents_72h"] == 1 and rows["Kisumu"]["claims_30d"] == 1


def test_audit_log_cannot_be_changed(client):
    send(client, incident())
    with get_engine().connect() as conn:
        try:
            conn.execute(text("UPDATE audit_events SET actor = 'someone else'"))
            conn.commit()
            raise AssertionError("update should have been refused")
        except Exception as exc:  # the database trigger refuses it
            assert "append-only" in str(exc)
            conn.rollback()


def test_me_returns_label_and_team(client, desk_headers):
    res = client.get("/v1/desk/me", headers=desk_headers)
    assert res.status_code == 200
    assert res.json() == {
        "label": "tester",
        "team": ["amina@willow.test", "ed_a", "ed_b", "editor@willow.test", "tester"],
        "is_editor": False,
        "editors": ["Editor@Willow.test", "ed_a", "ed_b"],
        "claude": False,
        "web_search": False,
        "ai_check": False,
        "transcription": False,
        "name": None,
        "method": "code",
    }
    assert client.get("/v1/desk/me").status_code == 401


def test_search_total_and_assignment_filters(client, desk_headers):
    inc = send(client, incident(place="Kibera Olympic"))
    cl = send(client, claim())
    res = client.get("/v1/desk/reports?q=olympic", headers=desk_headers)
    assert [r["ref"] for r in res.json()] == [inc]
    assert res.headers["X-Total-Count"] == "1"
    assert client.get("/v1/desk/reports?q=100%25", headers=desk_headers).json() == []

    page = client.get("/v1/desk/reports?limit=1", headers=desk_headers)
    assert len(page.json()) == 1 and page.headers["X-Total-Count"] == "2"

    res = client.patch(f"/v1/desk/reports/{inc}", headers=desk_headers, json={"assigned_to": "tester"})
    assert res.status_code == 200 and res.json()["assigned_to"] == "tester"
    mine = client.get("/v1/desk/reports?assigned=tester", headers=desk_headers).json()
    assert [r["ref"] for r in mine] == [inc]
    unassigned = client.get("/v1/desk/reports?assigned=none", headers=desk_headers).json()
    assert [r["ref"] for r in unassigned] == [cl]

    bad = client.patch(f"/v1/desk/reports/{inc}", headers=desk_headers, json={"assigned_to": "stranger"})
    assert bad.status_code == 422
    res = client.patch(f"/v1/desk/reports/{inc}", headers=desk_headers, json={"assigned_to": ""})
    assert res.json()["assigned_to"] is None
    assert actions(inc).count("report.assigned") == 2
