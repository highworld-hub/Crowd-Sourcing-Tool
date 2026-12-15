from .helpers import claim, incident, jpeg_b64
from .test_desk import actions, send
from .test_factchecks import FC, ready_for_approval

LEADS = "/v1/desk/leads"


def start(client, headers, **body) -> dict:
    res = client.post(LEADS, headers=headers, json=body)
    assert res.status_code == 201, res.text
    return res.json()


def approved_fact_check(client, desk_headers, editor_headers, **body) -> str:
    ref = ready_for_approval(client, desk_headers, topic="vaccines", **body)
    assert client.post(f"{FC}/{ref}/approve", headers=editor_headers["ed_a"]).status_code == 200
    return ref


def test_start_from_scratch_and_edit(client, desk_headers):
    lead = start(client, desk_headers, title="Water shortages in Mathare")
    assert lead["ref"].startswith("SL-") and lead["status"] == "draft"
    assert lead["verification"] == "unverified" and lead["reports"] == 0

    res = client.patch(
        f"{LEADS}/{lead['ref']}",
        headers=desk_headers,
        json={
            "summary": "Line one.\nLine two.",
            "county": "Nairobi",
            "topic": "cholera",
            "verification": "partly_confirmed",
            "sources": [{"title": "MoH cholera advice", "url": "https://www.health.go.ke/"}],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["summary"] == "Line one.\nLine two." and body["county"] == "Nairobi"
    assert body["topic"] == "cholera" and body["verification"] == "partly_confirmed"
    assert actions(lead["ref"]) == ["lead.created", "lead.edited"]

    bad = client.patch(f"{LEADS}/{lead['ref']}", headers=desk_headers, json={"verification": "maybe"})
    assert bad.status_code == 422
    bad = client.patch(
        f"{LEADS}/{lead['ref']}", headers=desk_headers, json={"sources": [{"title": "x", "url": "ftp://x"}]}
    )
    assert bad.status_code == 422


def test_start_from_alert_takes_its_reports_and_county(client, desk_headers):
    send(client, incident(place="Mathare North", affected=12))
    send(client, incident(place="Huruma", affected=5))
    alert = client.get("/v1/desk/alerts", headers=desk_headers).json()[0]["ref"]

    lead = start(client, desk_headers, alert_ref=alert)
    assert lead["alert_ref"] == alert and lead["county"] == "Nairobi" and lead["reports"] == 2
    detail = client.get(f"/v1/desk/alerts/{alert}", headers=desk_headers).json()
    assert detail["story_leads"][0]["ref"] == lead["ref"]


def test_template_fills_only_empty_parts_and_keeps_reports_private(client, desk_headers):
    a = send(
        client, incident(place="Mathare North", affected=12, text="John Kamau at house 14 is very sick.")
    )
    b = send(client, incident(place="Huruma", affected=5, contact=""))
    client.patch(f"/v1/desk/reports/{a}", headers=desk_headers, json={"status": "confirmed"})
    lead = start(client, desk_headers, report_ref=a, title="My own headline")
    ref = lead["ref"]
    assert (
        client.put(f"{LEADS}/{ref}/material", headers=desk_headers, json={"report_refs": [a, b]}).status_code
        == 200
    )

    body = client.post(f"{LEADS}/{ref}/template", headers=desk_headers).json()
    assert body["title"] == "My own headline"  # not overwritten
    assert body["verification"] == "partly_confirmed"
    assert "2 reports of illness in people from Nairobi (Mathare North, Huruma)" in body["summary"]
    assert "1 of them confirmed" in body["summary"]
    assert "Mathare North: several people sick, about 12 affected (confirmed by the desk" in body["known"]
    assert "No diagnosis has been confirmed" in body["unknown"]
    assert a in body["reporter_followup"] and b not in body["reporter_followup"]
    assert "999 or 112" in body["advice"]
    everything = str(
        [body[k] for k in ("title", "summary", "known", "unknown", "reporter_followup", "angles", "advice")]
    )
    assert "Kamau" not in everything and "0712" not in everything  # report text and contacts stay out

    # Running it again changes nothing that's been filled.
    client.patch(f"{LEADS}/{ref}", headers=desk_headers, json={"summary": "Edited by the desk"})
    again = client.post(f"{LEADS}/{ref}/template", headers=desk_headers).json()
    assert again["summary"] == "Edited by the desk"
    assert "lead.template_filled" in actions(ref)


def test_template_needs_material(client, desk_headers):
    ref = start(client, desk_headers)["ref"]
    assert client.post(f"{LEADS}/{ref}/template", headers=desk_headers).status_code == 422


def test_fact_checks_as_material(client, desk_headers, editor_headers):
    report = send(client, claim(county="Kisumu"))
    draft = client.post(FC, headers=desk_headers, json={"claim": "Unfinished", "topic": "other"}).json()[
        "ref"
    ]
    fc = approved_fact_check(client, desk_headers, editor_headers, report_refs=[report])

    # Starting from the claim report brings its approved fact-check along.
    lead = start(client, desk_headers, report_ref=report)
    assert lead["fact_checks"] == 1 and lead["linked_fact_checks"][0]["ref"] == fc

    # Only approved fact-checks can be ticked.
    res = client.put(
        f"{LEADS}/{lead['ref']}/material", headers=desk_headers, json={"fact_check_refs": [draft]}
    )
    assert res.status_code == 422
    assert client.post(LEADS, headers=desk_headers, json={"fact_check_ref": draft}).status_code == 422

    only_fc = start(client, desk_headers, fact_check_ref=fc)
    body = client.post(f"{LEADS}/{only_fc['ref']}/template", headers=desk_headers).json()
    assert body["verification"] == "fact_checked" and body["topic"] == "vaccines"
    assert body["title"] == "No, the malaria vaccine does not cause infertility"
    assert body["sources"] == [{"title": "WHO malaria vaccine Q&A", "url": "https://www.who.int/"}]
    assert f"Fact-check {fc}: False" in body["known"]

    options = client.get(f"{LEADS}/{only_fc['ref']}/options", headers=desk_headers).json()
    assert [f["ref"] for f in options["fact_checks"]] == [fc]


def test_options_offer_recent_incidents(client, desk_headers):
    nairobi = send(client, incident())
    kisumu = send(client, incident(county="Kisumu"))
    send(client, claim(county="Nairobi"))
    ref = start(client, desk_headers, report_ref=nairobi)["ref"]

    options = client.get(f"{LEADS}/{ref}/options", headers=desk_headers).json()
    assert [r["ref"] for r in options["reports"]] == [nairobi]  # the lead's county, incidents only
    every = client.get(f"{LEADS}/{ref}/options?all_counties=true", headers=desk_headers).json()
    assert {r["ref"] for r in every["reports"]} == {nairobi, kisumu}


def test_flagged_photo_must_come_from_a_ticked_report(client, desk_headers):
    with_photo = send(client, incident(photos=[{"name": "a.jpg", "mime": "image/jpeg", "data": jpeg_b64()}]))
    other = send(
        client, incident(county="Kisumu", photos=[{"name": "b.jpg", "data": jpeg_b64(color=(9, 9, 9))}])
    )
    photo = client.get(f"/v1/desk/reports/{with_photo}", headers=desk_headers).json()["attachments"][0]["id"]
    other_photo = client.get(f"/v1/desk/reports/{other}", headers=desk_headers).json()["attachments"][0]["id"]
    ref = start(client, desk_headers, report_ref=with_photo)["ref"]

    url = f"{LEADS}/{ref}"
    assert client.patch(url, headers=desk_headers, json={"photo_id": other_photo}).status_code == 422
    assert client.patch(url, headers=desk_headers, json={"photo_id": "nonsense"}).status_code == 422
    body = client.patch(
        url, headers=desk_headers, json={"photo_id": photo, "photo_note": "Queue outside"}
    ).json()
    assert body["photo"]["report_ref"] == with_photo and len(body["photo_options"]) == 1

    brief = client.post(f"{url}/brief", headers=desk_headers).json()["text"]
    assert (
        f"Photo 1 from report {with_photo}. Queue outside" in brief
        and "faces, names and house numbers" in brief
    )

    # Unticking the report drops the photo.
    assert (
        client.put(f"{url}/material", headers=desk_headers, json={"report_refs": [other]}).json()["photo"]
        is None
    )


def test_brief_send_and_reopen(client, desk_headers):
    a = send(client, incident())
    ref = start(client, desk_headers, report_ref=a)["ref"]
    url = f"{LEADS}/{ref}"

    res = client.post(f"{url}/sent", headers=desk_headers)
    assert res.status_code == 422 and "working headline" in res.json()["detail"]
    client.post(f"{url}/template", headers=desk_headers)

    brief = client.post(f"{url}/brief", headers=desk_headers).json()["text"]
    assert brief.startswith(f"KWELI AFYA STORY LEAD {ref}\n")
    assert "Not for publication as written" in brief and "WHAT WE KNOW" in brief
    assert f"Kweli Afya reports (via the desk): {a}" in brief
    assert "0712" not in brief and "Mathare North" in brief

    sent = client.post(f"{url}/sent", headers=desk_headers).json()
    assert sent["status"] == "sent" and sent["sent_by"] == "tester"
    assert client.patch(url, headers=desk_headers, json={"title": "x"}).status_code == 409
    assert client.get(LEADS, headers=desk_headers, params={"status": "sent"}).headers["X-Total-Count"] == "1"

    back = client.post(f"{url}/reopen", headers=desk_headers).json()
    assert back["status"] == "draft" and back["sent_at"] is None
    assert client.post(f"{url}/reopen", headers=desk_headers).status_code == 409
    assert actions(ref)[-3:] == ["lead.copied", "lead.sent", "lead.reopened"]

    report = client.get(f"/v1/desk/reports/{a}", headers=desk_headers).json()
    assert report["story_leads"][0]["ref"] == ref


def test_list_search_and_auth(client, desk_headers):
    start(client, desk_headers, title="Cholera rumours in Kisumu")
    start(client, desk_headers, title="Something else")
    res = client.get(LEADS, headers=desk_headers, params={"q": "cholera"})
    assert res.headers["X-Total-Count"] == "1" and res.json()[0]["title"] == "Cholera rumours in Kisumu"
    assert client.get(LEADS).status_code == 401
    assert client.get(LEADS, headers=desk_headers, params={"status": "x"}).status_code == 422
    assert client.get(f"{LEADS}/SL-000000-ZZZZ", headers=desk_headers).status_code == 404
    assert client.post(LEADS, headers=desk_headers, json={"alert_ref": "AL-000000-ZZZZ"}).status_code == 404
