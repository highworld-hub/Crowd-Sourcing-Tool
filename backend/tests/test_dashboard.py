from sqlalchemy import text

from app.db import get_engine

from .helpers import claim, incident
from .test_desk import send
from .test_factchecks import FC, ready_for_approval

DASH = "/v1/desk/dashboard"


def set_age(ref: str, days: float) -> None:
    with get_engine().begin() as conn:
        conn.execute(
            text("UPDATE reports SET created_at = now() - make_interval(secs => :s) WHERE ref = :r"),
            {"s": days * 86400, "r": ref},
        )


def test_empty_dashboard(client, desk_headers):
    d = client.get(DASH, headers=desk_headers).json()
    assert d["active_alerts"] == 0 and d["claims_7d"] == 0 and d["median_days_to_verdict"] is None
    assert len(d["claims_per_day"]) == 30 and all(x["count"] == 0 for x in d["claims_per_day"])
    assert d["trending"] == [] and d["verdicts"] == {}


def test_headline_numbers_and_charts(client, desk_headers, editor_headers):
    # Two claims this week, one the week before, one older; an alert from two incidents.
    a = send(client, claim(channel="whatsapp"))
    b = send(client, claim(channel="facebook"))
    old = send(client, claim(channel="whatsapp"))
    older = send(client, claim(channel="radio"))
    set_age(old, 10)
    set_age(older, 20)
    send(client, incident())
    send(client, incident())

    # A fact-check linked to three of the claims, approved; first report 10 days before.
    fc = ready_for_approval(client, desk_headers, topic="vaccines", report_refs=[a, b, old])
    client.post(f"{FC}/{fc}/approve", headers=editor_headers["ed_a"])

    d = client.get(DASH, headers=desk_headers).json()
    assert d["active_alerts"] == 1 and d["alerts_by_severity"]["low"] == 1
    assert d["claims_7d"] == 2 and d["claims_prev_7d"] == 1
    assert d["claims_awaiting_verdict"] == 1  # the three linked to an approved fact-check have a verdict
    assert d["fact_checks_approved"] == 1 and d["verdict_sample"] == 1
    assert 9.9 <= d["median_days_to_verdict"] <= 10.1
    assert sum(x["count"] for x in d["claims_per_day"]) == 4
    assert d["channels"] == {"whatsapp": 2, "facebook": 1, "radio": 1}
    assert d["verdicts"] == {"false": 1}
    assert d["claim_stages"]["sent_to_review"] == 3 and d["claim_stages"]["new"] == 1
    [t] = d["trending"]
    assert t["ref"] == fc and t["this_week"] == 2 and t["last_week"] == 1
    assert d["unlinked_claims_7d"] == 0


def test_topic_filter(client, desk_headers, editor_headers):
    a = send(client, claim())
    send(client, claim())  # not linked to any fact-check
    ready_for_approval(client, desk_headers, topic="malaria", report_refs=[a])

    malaria = client.get(DASH, headers=desk_headers, params={"topic": "malaria"}).json()
    assert malaria["claims_7d"] == 1 and malaria["fact_checks_in_progress"] == 1
    vaccines = client.get(DASH, headers=desk_headers, params={"topic": "vaccines"}).json()
    assert vaccines["claims_7d"] == 0 and vaccines["trending"] == []
    everything = client.get(DASH, headers=desk_headers).json()
    assert everything["claims_7d"] == 2 and everything["unlinked_claims_7d"] == 1


def test_dashboard_needs_sign_in_and_valid_topic(client, desk_headers):
    assert client.get(DASH).status_code == 401
    assert client.get(DASH, headers=desk_headers, params={"topic": "x"}).status_code == 422
