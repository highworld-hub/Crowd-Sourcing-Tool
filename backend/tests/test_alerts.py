from sqlalchemy import text

from app.db import get_engine

from .helpers import claim, incident
from .test_desk import actions, send


def alerts_list(client, headers, **params):
    res = client.get("/v1/desk/alerts", headers=headers, params=params)
    assert res.status_code == 200, res.text
    return res.json()


def age_reports(hours: int) -> None:
    """Pretend every report so far arrived this many hours ago."""
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE reports SET created_at = now() - make_interval(hours => :h)"), {"h": hours})
        conn.execute(
            text(
                "UPDATE alerts SET first_report_at = now() - make_interval(hours => :h), "
                "last_report_at = now() - make_interval(hours => :h)"
            ),
            {"h": hours},
        )


def test_one_report_is_not_an_alert(client, desk_headers):
    send(client, incident())
    send(client, claim(county="Nairobi"))
    assert alerts_list(client, desk_headers) == []


def test_two_reports_of_one_kind_in_one_county_make_an_alert(client, desk_headers):
    first = send(client, incident(place="Mathare North", affected=12))
    send(client, incident(county="Kisumu"))  # other county
    send(client, incident(category="facility"))  # other kind
    second = send(client, incident(place="Huruma", affected=5))

    [alert] = alerts_list(client, desk_headers)
    assert alert["ref"].startswith("AL-")
    assert alert["county"] == "Nairobi" and alert["group"] == "people"
    assert alert["severity"] == "low" and alert["reports"] == 2 and alert["affected"] == 17
    assert alert["places"] == ["Mathare North", "Huruma"]
    assert actions(alert["ref"])[:3] == ["alert.created", "alert.report_added", "alert.report_added"]

    detail = client.get(f"/v1/desk/alerts/{alert['ref']}", headers=desk_headers).json()
    assert {r["ref"] for r in detail["linked_reports"]} == {first, second}
    report = client.get(f"/v1/desk/reports/{first}", headers=desk_headers).json()
    assert report["alert"]["ref"] == alert["ref"]


def test_severity_rises_with_more_reports(client, desk_headers):
    for _ in range(2):
        send(client, incident())
    assert alerts_list(client, desk_headers)[0]["severity"] == "low"
    send(client, incident())
    assert alerts_list(client, desk_headers)[0]["severity"] == "medium"
    send(client, incident())
    [alert] = alerts_list(client, desk_headers)
    assert alert["severity"] == "high" and alert["reports"] == 4
    assert actions(alert["ref"]).count("alert.severity_changed") == 2


def test_deaths_and_animals_rules(client, desk_headers):
    # One report of deaths is enough for a medium alert; a second makes it high.
    send(client, incident(category="deaths", county="Turkana"))
    [alert] = alerts_list(client, desk_headers)
    assert alert["severity"] == "medium" and alert["deaths"] == 1
    send(client, incident(category="deaths", county="Turkana"))
    assert alerts_list(client, desk_headers)[0]["severity"] == "high"

    # Deaths and illness in people are the same kind of alert.
    send(client, incident(category="illness", county="Turkana"))
    assert len(alerts_list(client, desk_headers, county="Turkana")) == 1

    # Two animal-illness reports start at medium.
    send(client, incident(category="animals", county="Garissa"))
    send(client, incident(category="animals", county="Garissa"))
    [animals] = alerts_list(client, desk_headers, county="Garissa")
    assert animals["group"] == "animals" and animals["severity"] == "medium"


def test_old_reports_dont_group(client, desk_headers):
    send(client, incident())
    age_reports(80)
    send(client, incident())
    assert alerts_list(client, desk_headers) == []


def test_quiet_alert_doesnt_grow_and_a_new_one_starts(client, desk_headers):
    send(client, incident())
    send(client, incident())
    age_reports(80)
    [old] = alerts_list(client, desk_headers)
    assert old["quiet"] is True

    send(client, incident())
    send(client, incident())
    rows = alerts_list(client, desk_headers)
    assert len(rows) == 2
    new = next(a for a in rows if a["ref"] != old["ref"])
    assert new["reports"] == 2 and new["quiet"] is False


def test_status_changes_change_severity(client, desk_headers):
    a = send(client, incident())
    b = send(client, incident())
    [alert] = alerts_list(client, desk_headers)
    assert alert["severity"] == "low"

    res = client.patch(f"/v1/desk/reports/{a}", headers=desk_headers, json={"status": "confirmed"})
    assert res.status_code == 200
    assert alerts_list(client, desk_headers)[0]["severity"] == "medium"

    # False alarms don't count.
    client.patch(f"/v1/desk/reports/{a}", headers=desk_headers, json={"status": "false_alarm"})
    [alert] = alerts_list(client, desk_headers)
    assert alert["severity"] == "low" and alert["reports"] == 1 and alert["reports_total"] == 2

    # With both marked false alarm, nothing counts.
    client.patch(f"/v1/desk/reports/{b}", headers=desk_headers, json={"status": "false_alarm"})
    assert alerts_list(client, desk_headers)[0]["reports"] == 0


def test_inform_close_and_reopen(client, desk_headers):
    send(client, incident())
    send(client, incident())
    ref = alerts_list(client, desk_headers)[0]["ref"]

    assert (
        client.post(f"/v1/desk/alerts/{ref}/informed", headers=desk_headers, json={"note": " "}).status_code
        == 422
    )
    res = client.post(
        f"/v1/desk/alerts/{ref}/informed",
        headers=desk_headers,
        json={"note": "Called the county disease surveillance coordinator"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["county_informed_by"] == "tester" and body["county_informed_at"]

    res = client.post(
        f"/v1/desk/alerts/{ref}/close", headers=desk_headers, json={"note": "County team handled it"}
    )
    assert res.status_code == 200 and res.json()["status"] == "closed"
    assert alerts_list(client, desk_headers) == []
    assert len(alerts_list(client, desk_headers, status="closed")) == 1
    assert (
        client.post(f"/v1/desk/alerts/{ref}/close", headers=desk_headers, json={"note": "x"}).status_code
        == 409
    )

    # A closed alert doesn't take new reports: they start their own.
    send(client, incident())
    send(client, incident())
    assert len(alerts_list(client, desk_headers)) == 1

    res = client.post(f"/v1/desk/alerts/{ref}/reopen", headers=desk_headers)
    assert res.status_code == 200 and res.json()["status"] == "active" and res.json()["close_note"] is None
    assert actions(ref)[-3:] == ["alert.county_informed", "alert.closed", "alert.reopened"]


def test_add_and_remove_reports_by_hand(client, desk_headers):
    send(client, incident())
    send(client, incident())
    ref = alerts_list(client, desk_headers)[0]["ref"]
    facility = send(client, incident(category="facility"))
    elsewhere = send(client, incident(county="Kisumu"))
    a_claim = send(client, claim(county="Nairobi"))

    url = f"/v1/desk/alerts/{ref}/reports"
    assert client.post(url, headers=desk_headers, json={"report_ref": elsewhere}).status_code == 422
    assert client.post(url, headers=desk_headers, json={"report_ref": a_claim}).status_code == 422
    assert client.post(url, headers=desk_headers, json={"report_ref": "IN-000000-ZZZZ"}).status_code == 404
    res = client.post(url, headers=desk_headers, json={"report_ref": facility.lower()})
    assert res.status_code == 200 and res.json()["reports"] == 3 and res.json()["severity"] == "medium"

    res = client.delete(f"{url}/{facility}", headers=desk_headers)
    assert res.status_code == 200 and res.json()["reports"] == 2 and res.json()["severity"] == "low"
    assert client.delete(f"{url}/{facility}", headers=desk_headers).status_code == 404
    assert "alert.report_removed" in actions(ref)


def test_county_summary_shows_alerts(client, desk_headers):
    send(client, incident(category="deaths", county="Turkana"))
    rows = {r["county"]: r for r in client.get("/v1/desk/counties/summary", headers=desk_headers).json()}
    assert rows["Turkana"]["active_alerts"] == 1 and rows["Turkana"]["alert_severity"] == "medium"
    assert rows["Nairobi"]["active_alerts"] == 0 and rows["Nairobi"]["alert_severity"] is None


def test_alerts_need_sign_in_and_valid_filters(client, desk_headers):
    assert client.get("/v1/desk/alerts").status_code == 401
    assert client.get("/v1/desk/alerts", headers=desk_headers, params={"status": "x"}).status_code == 422
    assert client.get("/v1/desk/alerts", headers=desk_headers, params={"severity": "x"}).status_code == 422
    assert client.get("/v1/desk/alerts/AL-000000-ZZZZ", headers=desk_headers).status_code == 404
