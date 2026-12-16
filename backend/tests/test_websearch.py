"""Reverse image search, with Google replaced by fakes: no network, no key, no cost."""

import io
import json
import urllib.error

import pytest

from app import websearch
from app.websearch import GoogleVision, WebSearchUnavailable, get_vision, summarise

from .helpers import incident, jpeg_b64
from .test_desk import actions, send

VISION_ANSWER = {
    "webEntities": [{"entityId": "/m/1", "score": 0.91, "description": "Cholera"}, {"score": 0.4}],
    "fullMatchingImages": [{"url": "https://news.example.com/img/a.jpg"}],
    "partialMatchingImages": [{"url": "https://blog.example.org/b.jpg"}],
    "pagesWithMatchingImages": [
        {
            "url": "https://blog.example.org/post",
            "pageTitle": "Old <b>flood</b> photos",
            "partialMatchingImages": [{"url": "https://blog.example.org/b.jpg"}],
        },
        {
            "url": "https://www.news.example.com/2019/outbreak",
            "pageTitle": "2019 outbreak",
            "fullMatchingImages": [{"url": "https://news.example.com/img/a.jpg"}],
        },
        {"url": "javascript:alert(1)", "pageTitle": "bad"},
    ],
    "visuallySimilarImages": [{"url": "https://x.example/c.jpg"}, {"url": "ftp://nope"}],
    "bestGuessLabels": [{"label": "flooded street"}],
}


def test_summary_keeps_what_the_desk_needs_and_drops_unsafe_links():
    s = summarise(VISION_ANSWER)
    assert s["best_guess"] == ["flooded street"]
    assert s["entities"] == [{"name": "Cholera", "score": 0.91}]
    assert [p["match"] for p in s["pages"]] == ["full", "partial"]  # exact matches first
    assert s["pages"][0] == {
        "url": "https://www.news.example.com/2019/outbreak",
        "site": "news.example.com",
        "title": "2019 outbreak",
        "match": "full",
    }
    assert s["pages"][1]["title"] == "Old flood photos"
    assert s["pages_total"] == 2 and s["full_matches"] == 1 and s["partial_matches"] == 1
    assert s["similar"] == ["https://x.example/c.jpg"]
    assert summarise({})["pages"] == []


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_request_shape_and_key_stays_out_of_the_address(monkeypatch):
    sent = {}

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["headers"] = dict(request.header_items())
        sent["body"] = json.loads(request.data)
        return _Response(json.dumps({"responses": [{"webDetection": VISION_ANSWER}]}).encode())

    monkeypatch.setattr(websearch.urllib.request, "urlopen", fake_urlopen)
    result = GoogleVision("secret-key").search(b"\xff\xd8jpeg")
    assert result["pages_total"] == 2
    assert sent["url"] == websearch.VISION_URL and "secret-key" not in sent["url"]
    assert sent["headers"]["X-goog-api-key"] == "secret-key"
    req = sent["body"]["requests"][0]
    assert req["features"] == [{"type": "WEB_DETECTION", "maxResults": 30}]
    assert req["image"]["content"]


@pytest.mark.parametrize(
    ("code", "message"), [(403, "refused the request"), (429, "limit was reached"), (500, r"error \(500\)")]
)
def test_google_errors_become_plain_messages(monkeypatch, code, message):
    def fail(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "x", {}, None)

    monkeypatch.setattr(websearch.urllib.request, "urlopen", fail)
    with pytest.raises(WebSearchUnavailable, match=message):
        GoogleVision("k").search(b"x")


class FakeVision:
    provider = "google-vision-web-detection"

    def __init__(self):
        self.calls = []

    def search(self, image: bytes) -> dict:
        self.calls.append(image)
        return summarise(VISION_ANSWER)


@pytest.fixture
def fake(client):
    f = FakeVision()
    client.app.dependency_overrides[get_vision] = lambda: f
    yield f
    client.app.dependency_overrides.clear()


def test_search_is_saved_reused_and_logged(client, desk_headers, fake):
    ref = send(client, incident(photos=[{"name": "a.jpg", "data": jpeg_b64()}]))
    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]
    assert att["web_search"] is None

    res = client.post(f"/v1/desk/attachments/{att['id']}/web-search", headers=desk_headers)
    assert res.status_code == 200, res.text
    assert res.json()["pages"][0]["match"] == "full" and res.json()["searched_by"] == "tester"
    assert fake.calls[0][:2] == b"\xff\xd8"  # the cleaned photo

    shown = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]["web_search"]
    assert shown["best_guess"] == ["flooded street"]
    client.post(f"/v1/desk/attachments/{att['id']}/web-search", headers=desk_headers)
    assert len(fake.calls) == 1  # reused, not searched (or paid for) twice
    client.post(f"/v1/desk/attachments/{att['id']}/web-search?again=true", headers=desk_headers)
    assert len(fake.calls) == 2
    assert actions(ref).count("attachment.web_searched") == 2


def test_without_a_key_search_is_off(client, desk_headers):
    assert client.get("/v1/desk/me", headers=desk_headers).json()["web_search"] is False
    ref = send(client, incident(photos=[{"name": "a.jpg", "data": jpeg_b64()}]))
    att = client.get(f"/v1/desk/reports/{ref}", headers=desk_headers).json()["attachments"][0]["id"]
    res = client.post(f"/v1/desk/attachments/{att}/web-search", headers=desk_headers)
    assert res.status_code == 503 and "KWELI_GOOGLE_VISION_API_KEY" in res.json()["detail"]
    assert client.post(f"/v1/desk/attachments/{att}/web-search").status_code == 401
