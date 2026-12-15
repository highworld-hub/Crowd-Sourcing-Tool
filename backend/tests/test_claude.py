"""Claude features, with a fake Claude: no network, no API key, no cost."""

from types import SimpleNamespace

import pytest

from app.claude import Claude, ClaudeUnavailable, LeadDraft, PhotoReading, get_claude

from .helpers import incident, jpeg_b64
from .test_desk import actions, send

READING = {
    "description": "A queue of people outside a small clinic.",
    "visible_text": "MATHARE NORTH HEALTH CENTRE",
    "matches_report": "consistent",
    "matches_report_why": "A busy clinic fits reports of many sick people.",
    "time_and_place_clues": "Daylight; sign names a Nairobi facility.",
    "reuse_or_editing_signs": "",
    "identifying_details": ["Faces of people in the queue"],
    "checks_to_do": ["Call the health centre"],
}
DRAFT = {
    "title": "Many people seek care for diarrhoea in Mathare",
    "summary": "Two unverified reports describe people with diarrhoea and vomiting in Mathare.",
    "known": "- Reports of diarrhoea and vomiting (IN-...)",
    "unknown": "- The cause.",
    "reporter_followup": "Ask when it started.",
    "angles": "- Water supply in the area.",
    "advice": "- Go to a health facility; call 999 or 112 in an emergency.",
}


class FakeClaude:
    model = "claude-opus-5-5"

    def __init__(self):
        self.photo_calls = []
        self.lead_calls = []
        self.fail = None

    def read_photo(self, image: bytes, context: str) -> PhotoReading:
        if self.fail:
            raise ClaudeUnavailable(self.fail)
        self.photo_calls.append((image, context))
        return PhotoReading(**READING)

    def draft_lead(self, material: str) -> LeadDraft:
        self.lead_calls.append(material)
        return LeadDraft(**DRAFT)


@pytest.fixture
def fake(client):
    f = FakeClaude()
    client.app.dependency_overrides[get_claude] = lambda: f
    yield f
    client.app.dependency_overrides.clear()


def photo_report(client, **kw) -> str:
    return send(client, incident(photos=[{"name": "a.jpg", "mime": "image/jpeg", "data": jpeg_b64()}], **kw))


def test_read_photo_saves_reading_and_never_sends_contacts(client, desk_headers, fake):
    ref = photo_report(client, text="People queueing at the health centre with diarrhoea.")
    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]
    assert att["reading"] is None

    res = client.post(f"/v1/desk/attachments/{att['id']}/read", headers=desk_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["visible_text"] == "MATHARE NORTH HEALTH CENTRE" and body["read_by"] == "tester"
    image, context = fake.photo_calls[0]
    assert image[:2] == b"\xff\xd8"  # the cleaned JPEG
    assert "People queueing" in context and "Nairobi" in context
    assert "0712" not in context  # contact details never go to Claude

    # Shown on the report, and not read (or paid for) twice.
    again = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]
    assert again["reading"]["matches_report"] == "consistent"
    client.post(f"/v1/desk/attachments/{att['id']}/read", headers=desk_headers)
    assert len(fake.photo_calls) == 1
    client.post(f"/v1/desk/attachments/{att['id']}/read?again=true", headers=desk_headers)
    assert len(fake.photo_calls) == 2
    assert actions(ref).count("attachment.read_by_claude") == 2


def test_claude_errors_are_shown_plainly(client, desk_headers, fake):
    ref = photo_report(client)
    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]["id"]
    fake.fail = "Claude declined to answer this one. Check it by hand."
    res = client.post(f"/v1/desk/attachments/{att}/read", headers=desk_headers)
    assert res.status_code == 503 and "declined" in res.json()["detail"]


def test_without_a_key_claude_is_off(client, desk_headers):
    assert client.get("/v1/desk/me", headers=desk_headers).json()["claude"] is False
    ref = photo_report(client)
    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]["id"]
    res = client.post(f"/v1/desk/attachments/{att}/read", headers=desk_headers)
    assert res.status_code == 503 and "KWELI_ANTHROPIC_API_KEY" in res.json()["detail"]
    lead = client.post("/v1/desk/leads", headers=desk_headers, json={"report_ref": ref}).json()["ref"]
    assert client.post(f"/v1/desk/leads/{lead}/draft", headers=desk_headers).status_code == 503


def test_draft_lead_fills_empty_parts_from_material(client, desk_headers, fake):
    ref = photo_report(client, text="Many neighbours sick since Monday.")
    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]["id"]
    client.post(f"/v1/desk/attachments/{att}/read", headers=desk_headers)
    lead = client.post(
        "/v1/desk/leads", headers=desk_headers, json={"report_ref": ref, "title": "Mine"}
    ).json()

    res = client.post(f"/v1/desk/leads/{lead['ref']}/draft", headers=desk_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["title"] == "Mine"  # the desk's own text is kept
    assert body["summary"] == DRAFT["summary"] and body["advice"] == DRAFT["advice"]
    material = fake.lead_calls[0]
    assert "Many neighbours sick since Monday." in material
    assert "A queue of people outside a small clinic." in material  # the photo reading
    assert "(unverified)" in material and "0712" not in material
    assert "lead.claude_drafted" in actions(lead["ref"])

    empty = client.post("/v1/desk/leads", headers=desk_headers, json={}).json()["ref"]
    assert client.post(f"/v1/desk/leads/{empty}/draft", headers=desk_headers).status_code == 422


class _FakeMessages:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def _claude_with(response) -> tuple[Claude, _FakeMessages]:
    c = Claude("test-key", "claude-opus-5-5")
    messages = _FakeMessages(response)
    c._client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return c, messages


def test_request_shape_and_refusals():
    import json

    ok = SimpleNamespace(
        stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(READING))]
    )
    c, messages = _claude_with(ok)
    assert c.read_photo(b"\xff\xd8jpeg", "context").visible_text == READING["visible_text"]
    kw = messages.kwargs
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["messages"][0]["content"][0]["type"] == "image"

    refused = SimpleNamespace(stop_reason="refusal", content=[])
    c, _ = _claude_with(refused)
    with pytest.raises(ClaudeUnavailable, match="declined"):
        c.read_photo(b"x", "context")
