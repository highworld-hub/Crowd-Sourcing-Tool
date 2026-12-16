import json

import pytest

from app.links import BadLink, canonical, clean, describe, platform_of

from .helpers import claim, incident
from .test_desk import send


@pytest.mark.parametrize(
    ("pasted", "platform", "standard"),
    [
        (
            "https://www.tiktok.com/@kenya.health/video/7312?is_from_webapp=1&sender_device=pc",
            "tiktok",
            "https://tiktok.com/@kenya.health/video/7312",
        ),
        ("vm.tiktok.com/ZMabc123/", "tiktok", "https://vm.tiktok.com/ZMabc123"),
        (
            "https://m.facebook.com/story.php?story_fbid=123&id=456&mibextid=xyz",
            "facebook",
            "https://facebook.com/story.php?id=456&story_fbid=123",
        ),
        ("https://youtu.be/dQw4w9WgXcQ?si=tracking", "youtube", "https://youtube.com/watch?v=dQw4w9WgXcQ"),
        (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&feature=share",
            "youtube",
            "https://youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        ("https://twitter.com/MOH_Kenya/status/99?s=20", "x", "https://x.com/MOH_Kenya/status/99"),
        ("https://www.instagram.com/reel/Cabc/?igsh=xyz", "instagram", "https://instagram.com/reel/Cabc"),
        ("https://chat.whatsapp.com/AbCdEf", "whatsapp", "https://chat.whatsapp.com/AbCdEf"),
        (
            "https://www.standardmedia.co.ke/health/article/123?utm_source=fb",
            "other",
            "https://standardmedia.co.ke/health/article/123",
        ),
    ],
)
def test_links_are_recognised_and_standardised(pasted, platform, standard):
    d = describe(pasted)
    assert d["platform"] == platform and d["canonical"] == standard


def test_bad_links_are_refused_and_passwords_dropped():
    for bad in [
        "javascript:alert(1)",
        "ftp://x.com/a",
        "not a link",
        "https://localhost/x",
        "x" * 600 + ".com",
    ]:
        with pytest.raises(BadLink):
            clean(bad)
    assert clean("https://user:secret@example.com/post") == "https://example.com/post"
    assert platform_of("https://web.facebook.com/x") == "facebook"
    assert canonical("https://WWW.TikTok.com/@a/video/1/") == "https://tiktok.com/@a/video/1"


def test_claim_link_is_kept_and_matched_across_reports(client, desk_headers):
    a = send(client, claim(link="https://www.tiktok.com/@x/video/42?is_from_webapp=1"))
    b = send(client, claim(link="tiktok.com/@x/video/42"))
    c = send(client, claim(link="https://www.tiktok.com/@x/video/43"))
    d = send(client, incident(link="https://www.tiktok.com/@x/video/42"))  # incidents don't keep links

    report = client.get(f"/v1/desk/reports/{a}", headers=desk_headers).json()
    assert report["link"] == "https://www.tiktok.com/@x/video/42?is_from_webapp=1"
    assert report["link_platform"] == "tiktok" and report["same_link"] == [b]
    assert client.get(f"/v1/desk/reports/{c}", headers=desk_headers).json()["same_link"] == []
    assert client.get(f"/v1/desk/reports/{d}", headers=desk_headers).json()["link"] is None

    found = client.get("/v1/desk/reports", headers=desk_headers, params={"q": "video/42"}).json()
    assert {r["ref"] for r in found} == {a, b}


def test_a_bad_link_is_refused_with_its_field(client):
    body = claim(link="javascript:alert(1)")
    res = client.post("/v1/reports", content=json.dumps(body), headers={"Content-Type": "text/plain"})
    assert res.status_code == 422 and res.json()["fields"] == ["link"]
    ok = client.post(
        "/v1/reports", content=json.dumps(claim(link="  ")), headers={"Content-Type": "text/plain"}
    )
    assert ok.status_code == 201  # an empty box is fine
