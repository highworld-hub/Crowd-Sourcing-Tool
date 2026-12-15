import json

from .helpers import claim, incident

FC = "/v1/desk/factchecks"

READY = {
    "verdict": "false",
    "headline_en": "No, the malaria vaccine does not cause infertility",
    "explanation_en": "Trials in Kenya, Ghana and Malawi followed many children. No link was found.",
    "sources": [{"title": "WHO malaria vaccine Q&A", "url": "https://www.who.int/"}],
}


def send(client, body) -> str:
    res = client.post("/v1/reports", content=json.dumps(body), headers={"Content-Type": "text/plain"})
    assert res.status_code == 201, res.text
    return res.json()["ref"]


def start(client, headers, **body) -> dict:
    body = {"claim": "The malaria vaccine makes children infertile", **body}
    res = client.post(FC, headers=headers, json=body)
    assert res.status_code == 201, res.text
    return res.json()


def ready_for_approval(client, headers, **body) -> str:
    ref = start(client, headers, **body)["ref"]
    assert client.patch(f"{FC}/{ref}", headers=headers, json=READY).status_code == 200
    assert client.post(f"{FC}/{ref}/submit", headers=headers).status_code == 200
    return ref


def test_create_links_reports_and_moves_them_to_review(client, desk_headers):
    r1 = send(client, claim())
    r2 = send(client, claim(text="Watoto waliochanjwa malaria hawatazaa. Usiwapeleke!"))
    fc = start(client, desk_headers, topic="vaccines", report_refs=[r1, r2])
    assert fc["ref"].startswith("FC-")
    assert fc["status"] == "draft" and fc["harm"] == "high" and fc["approvals_needed"] == 1
    assert {r["ref"] for r in fc["linked_reports"]} == {r1, r2} and fc["reports"] == 2

    report = client.get(f"/v1/desk/reports/{r1}", headers=desk_headers).json()
    assert report["status"] == "sent_to_review"
    assert [f["ref"] for f in report["fact_checks"]] == [fc["ref"]]

    listed = client.get(f"{FC}?q=infertile", headers=desk_headers)
    assert [f["ref"] for f in listed.json()] == [fc["ref"]] and listed.headers["X-Total-Count"] == "1"
    assert listed.json()[0]["reports"] == 2


def test_link_and_unlink(client, desk_headers):
    fc = start(client, desk_headers)
    ref = send(client, claim())
    links = f"{FC}/{fc['ref']}/links"
    res = client.post(links, headers=desk_headers, json={"report_ref": ref.lower()})
    assert res.status_code == 200 and res.json()["reports"] == 1
    again = client.post(links, headers=desk_headers, json={"report_ref": ref})
    assert again.json()["reports"] == 1
    res = client.delete(f"{links}/{ref}", headers=desk_headers)
    assert res.status_code == 200 and res.json()["reports"] == 0
    missing = client.post(links, headers=desk_headers, json={"report_ref": "KA-000000-NONE"})
    assert missing.status_code == 404


def test_submit_needs_verdict_headline_explanation_and_a_source(client, desk_headers):
    ref = start(client, desk_headers)["ref"]
    res = client.post(f"{FC}/{ref}/submit", headers=desk_headers)
    assert res.status_code == 422 and "verdict" in res.json()["detail"]
    assert "source" in res.json()["detail"]

    bad_link = {"sources": [{"title": "x", "url": "ftp://x"}]}
    assert client.patch(f"{FC}/{ref}", headers=desk_headers, json=bad_link).status_code == 422

    no_sources = {**READY, "sources": []}
    client.patch(f"{FC}/{ref}", headers=desk_headers, json=no_sources)
    res = client.post(f"{FC}/{ref}/submit", headers=desk_headers)
    assert (
        res.status_code == 422
        and res.json()["detail"] == "Add at least one source before sending for approval"
    )

    client.patch(f"{FC}/{ref}", headers=desk_headers, json=READY)
    res = client.post(f"{FC}/{ref}/submit", headers=desk_headers)
    assert res.status_code == 200 and res.json()["status"] == "in_review"


def test_one_editor_approves_even_high_harm(client, desk_headers, editor_headers):
    a = editor_headers["ed_a"]
    ref = start(client, desk_headers, topic="vaccines")["ref"]
    client.patch(f"{FC}/{ref}", headers=desk_headers, json=READY)

    assert client.post(f"{FC}/{ref}/approve", headers=a).status_code == 409  # still a draft
    client.post(f"{FC}/{ref}/submit", headers=desk_headers)
    assert client.post(f"{FC}/{ref}/approve", headers=desk_headers).status_code == 403  # not an editor
    assert client.get(f"{FC}/{ref}", headers=a).json()["can_approve"] is True

    done = client.post(f"{FC}/{ref}/approve", headers=a).json()
    assert done["status"] == "approved" and done["approved_at"]
    assert [x["by"] for x in done["approved_by"]] == ["ed_a"]
    assert client.post(f"{FC}/{ref}/approve", headers=editor_headers["ed_b"]).status_code == 409
    assert client.patch(f"{FC}/{ref}", headers=desk_headers, json={"verdict": "true"}).status_code == 409
    assert done["history"][0]["action"] == "fact_check.approved"


def test_author_cannot_approve_own_fact_check(client, editor_headers):
    a, b = editor_headers["ed_a"], editor_headers["ed_b"]
    ref = ready_for_approval(client, a, topic="zoonotic")
    assert client.get(f"{FC}/{ref}", headers=a).json()["can_approve"] is False
    assert client.post(f"{FC}/{ref}/approve", headers=a).status_code == 403
    assert client.post(f"{FC}/{ref}/approve", headers=b).json()["status"] == "approved"


def test_expert_consultation_is_optional_and_saved(client, desk_headers, editor_headers):
    ref = start(client, desk_headers)["ref"]
    expert = {
        "expert_name": "Dr. A. Mwangi, paediatrician, Kisumu",
        "expert_note": "Confirmed no fertility link.",
    }
    res = client.patch(f"{FC}/{ref}", headers=desk_headers, json={**READY, **expert}).json()
    assert res["expert_name"] == expert["expert_name"] and res["expert_note"] == expert["expert_note"]
    cleared = client.patch(
        f"{FC}/{ref}", headers=desk_headers, json={"expert_name": "", "expert_note": ""}
    ).json()
    assert cleared["expert_name"] is None and cleared["expert_note"] is None
    client.post(f"{FC}/{ref}/submit", headers=desk_headers)
    assert client.post(f"{FC}/{ref}/approve", headers=editor_headers["ed_a"]).json()["status"] == "approved"


def test_editing_while_waiting_keeps_it_unapproved(client, desk_headers):
    ref = ready_for_approval(client, desk_headers, topic="vaccines")
    res = client.patch(f"{FC}/{ref}", headers=desk_headers, json={"verdict": "misleading"}).json()
    assert res["approvals"] == 0 and res["status"] == "in_review"
    assert res["history"][0]["action"] == "fact_check.edited"


def test_send_back_and_corrections(client, desk_headers, editor_headers):
    a, b = editor_headers["ed_a"], editor_headers["ed_b"]
    ref = ready_for_approval(client, desk_headers, topic="other")
    assert client.post(f"{FC}/{ref}/send-back", headers=a, json={"note": ""}).status_code == 422
    back = client.post(f"{FC}/{ref}/send-back", headers=a, json={"note": "Cite the KEMRI trial."}).json()
    assert back["status"] == "draft" and back["history"][0]["details"]["note"] == "Cite the KEMRI trial."

    client.post(f"{FC}/{ref}/submit", headers=desk_headers)
    client.post(f"{FC}/{ref}/approve", headers=b)
    corrections = f"{FC}/{ref}/corrections"
    assert client.post(corrections, headers=desk_headers, json={"note": "Typo fixed"}).status_code == 403
    fixed = client.post(
        corrections, headers=a, json={"note": "New study changes the picture.", "verdict": "context"}
    ).json()
    assert fixed["verdict"] == "context"
    assert fixed["corrections"][0]["verdict_from"] == "false" and fixed["corrections"][0]["by"] == "ed_a"


def test_fact_checks_need_sign_in_and_valid_input(client, desk_headers):
    assert client.get(FC).status_code == 401
    assert client.post(FC, headers=desk_headers, json={"claim": "x"}).status_code == 422
    bad_topic = {"claim": "A real claim", "topic": "astrology"}
    assert client.post(FC, headers=desk_headers, json=bad_topic).status_code == 422
    assert client.get(f"{FC}?verdict=maybe", headers=desk_headers).status_code == 422
    assert client.get(f"{FC}/FC-000000-NONE", headers=desk_headers).status_code == 404
    ref = send(client, incident())
    unknown_report = {"claim": "Some claim", "report_refs": [ref, "IN-1"]}
    assert client.post(FC, headers=desk_headers, json=unknown_report).status_code == 404
