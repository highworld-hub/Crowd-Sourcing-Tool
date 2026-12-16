"""Sign in with Microsoft, with Microsoft replaced by fakes: no network, no real accounts."""

import json
import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import text

from app import microsoft as ms
from app.config import get_settings
from app.db import get_engine
from app.microsoft import Microsoft, SignInFailed, check_claims, get_microsoft
from app.security import SESSION_PREFIX

DESK = "https://highworld-hub.github.io/desk/"  # an allowed origin in the test settings
TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


class FakeMicrosoft:
    """Stands in for Microsoft: returns whoever the test says signed in."""

    def __init__(self):
        self.who = {"email": "amina@willow.test", "name": "Amina W.", "oid": "x"}
        self.fail = None
        self.seen = {}

    def authorize_url(self, state, nonce, challenge):
        self.seen = {"state": state, "nonce": nonce, "challenge": challenge}
        return f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/authorize?state={state}"

    def redeem(self, code, verifier, nonce):
        if self.fail:
            raise SignInFailed(self.fail)
        assert nonce == self.seen["nonce"] and verifier
        return self.who


@pytest.fixture
def fake(client):
    f = FakeMicrosoft()
    client.app.dependency_overrides[get_microsoft] = lambda: f
    yield f
    client.app.dependency_overrides.clear()


def sign_in(client, fake) -> dict:
    """Run the whole browser round trip; return the desk app's landing params."""
    start = client.get("/v1/auth/microsoft/start", params={"return_to": DESK}, follow_redirects=False)
    assert start.status_code == 303 and start.headers["location"].startswith(
        "https://login.microsoftonline.com/"
    )
    back = client.get(
        "/v1/auth/microsoft/callback",
        params={"state": fake.seen["state"], "code": "from-microsoft"},
        follow_redirects=False,
    )
    assert back.status_code == 303
    location = back.headers["location"]
    assert location.startswith(DESK + "#/login?")
    return {k: v[0] for k, v in parse_qs(location.split("#/login?", 1)[1]).items()}


def audit_actions() -> list[str]:
    with get_engine().connect() as c:
        return [r[0] for r in c.execute(text("select action from audit_events order by id"))]


def test_config_shows_what_is_offered(client, fake):
    assert client.get("/v1/auth/config").json() == {"microsoft": False, "access_codes": True}


def test_member_signs_in_uses_the_desk_and_signs_out(client, fake):
    landed = sign_in(client, fake)
    assert "handoff" in landed and "error" not in landed

    res = client.post("/v1/auth/exchange", json={"code": landed["handoff"]})
    assert res.status_code == 200, res.text
    token = res.json()["token"]
    assert token.startswith(SESSION_PREFIX) and res.json()["email"] == "amina@willow.test"
    # The one-time code can't be used twice.
    assert client.post("/v1/auth/exchange", json={"code": landed["handoff"]}).status_code == 401

    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/v1/desk/me", headers=headers).json()
    assert me["label"] == "amina@willow.test" and me["name"] == "Amina W." and me["method"] == "microsoft"
    assert me["is_editor"] is False

    assert client.post("/v1/auth/logout", headers=headers).json() == {"ok": True}
    assert client.get("/v1/desk/me", headers=headers).status_code == 401
    assert audit_actions()[-2:] == ["auth.signed_in", "auth.signed_out"]


def test_editor_email_matches_whatever_the_case(client, fake):
    fake.who = {"email": "editor@willow.test", "name": "Ed", "oid": "y"}
    token = client.post("/v1/auth/exchange", json={"code": sign_in(client, fake)["handoff"]}).json()["token"]
    assert client.get("/v1/desk/me", headers={"Authorization": f"Bearer {token}"}).json()["is_editor"] is True


def test_people_not_on_the_team_are_refused(client, fake):
    fake.who = {"email": "someone@willow.test", "name": "S", "oid": "z"}
    assert sign_in(client, fake) == {"error": "not_a_member"}
    assert audit_actions()[-1] == "auth.refused"


def test_removing_someone_from_the_team_locks_them_out_at_once(client, fake, monkeypatch):
    token = client.post("/v1/auth/exchange", json={"code": sign_in(client, fake)["handoff"]}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/v1/desk/me", headers=headers).status_code == 200
    monkeypatch.setenv("KWELI_DESK_MEMBERS", json.dumps(["editor@willow.test"]))
    get_settings.cache_clear()
    try:
        assert client.get("/v1/desk/me", headers=headers).status_code == 401
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_expired_session_is_refused(client, fake):
    token = client.post("/v1/auth/exchange", json={"code": sign_in(client, fake)["handoff"]}).json()["token"]
    with get_engine().begin() as c:
        c.execute(text("update desk_sessions set expires_at = now() - interval '1 minute'"))
    assert client.get("/v1/desk/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_microsoft_refusals_go_back_to_the_desk(client, fake):
    fake.fail = "wrong_organisation"
    assert sign_in(client, fake) == {"error": "wrong_organisation"}
    # Cancelled at Microsoft:
    client.get("/v1/auth/microsoft/start", params={"return_to": DESK}, follow_redirects=False)
    back = client.get(
        "/v1/auth/microsoft/callback",
        params={"state": fake.seen["state"], "error": "access_denied"},
        follow_redirects=False,
    )
    assert back.headers["location"].endswith("#/login?error=cancelled")


def test_bad_state_return_address_and_replay_are_refused(client, fake):
    res = client.get(
        "/v1/auth/microsoft/start", params={"return_to": "https://evil.example/"}, follow_redirects=False
    )
    assert res.status_code == 400  # never sends people to a site we don't serve
    assert (
        client.get("/v1/auth/microsoft/callback", params={"state": "made-up", "code": "c"}).status_code == 400
    )
    sign_in(client, fake)
    replay = client.get("/v1/auth/microsoft/callback", params={"state": fake.seen["state"], "code": "c"})
    assert replay.status_code == 400  # each sign-in completes once


def test_access_codes_can_be_switched_off(client, desk_headers, monkeypatch):
    assert client.get("/v1/desk/me", headers=desk_headers).status_code == 200
    monkeypatch.setenv("KWELI_ACCESS_CODES_ENABLED", "false")
    get_settings.cache_clear()
    try:
        assert client.get("/v1/desk/me", headers=desk_headers).status_code == 401
        assert client.get("/v1/auth/config").json()["access_codes"] is False
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_without_microsoft_setup_start_says_so(client):
    res = client.get("/v1/auth/microsoft/start", params={"return_to": DESK}, follow_redirects=False)
    assert res.status_code == 503 and "isn't set up" in res.text


# ---------- The real Microsoft client, against a fake token endpoint and a test signing key ----------


def _signed_id_token(key, **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0",
        "aud": CLIENT,
        "tid": TENANT,
        "nonce": "n-123",
        "iat": now,
        "exp": now + 3600,
        "preferred_username": "Amina@Willow.test",
        "name": "Amina W.",
        "oid": "object-id",
    }
    claims.update(overrides)
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})


@pytest.fixture
def real_client(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    m = Microsoft(TENANT, CLIENT, "secret", "http://localhost:8000/v1/auth/microsoft/callback")
    m._keys = type(
        "Keys", (), {"get_signing_key_from_jwt": lambda self, t: type("K", (), {"key": key.public_key()})()}
    )()
    sent = {}

    def answer_with(id_token):
        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"id_token": id_token}).encode()

        def fake_urlopen(request, timeout):
            sent["url"] = request.full_url
            sent["body"] = parse_qs(request.data.decode())
            return Resp()

        monkeypatch.setattr(ms.urllib.request, "urlopen", fake_urlopen)

    return m, key, answer_with, sent


def test_real_client_checks_signature_and_claims(real_client):
    m, key, answer_with, sent = real_client
    answer_with(_signed_id_token(key))
    who = m.redeem("the-code", "the-verifier", "n-123")
    assert who["email"] == "amina@willow.test" and who["name"] == "Amina W."
    assert sent["url"] == f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/token"
    assert sent["body"]["code_verifier"] == ["the-verifier"] and sent["body"]["client_secret"] == ["secret"]

    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    answer_with(_signed_id_token(other_key))  # forged: signed with someone else's key
    with pytest.raises(SignInFailed, match="bad_token"):
        m.redeem("c", "v", "n-123")
    answer_with(_signed_id_token(key, exp=int(time.time()) - 600))  # expired
    with pytest.raises(SignInFailed, match="bad_token"):
        m.redeem("c", "v", "n-123")
    answer_with(_signed_id_token(key))
    with pytest.raises(SignInFailed, match="bad_token"):
        m.redeem("c", "v", "a-different-nonce")  # replayed into another sign-in


def test_authorize_url_uses_pkce_and_our_tenant():
    m = Microsoft(TENANT, CLIENT, "secret", "http://localhost:8000/v1/auth/microsoft/callback")
    q = parse_qs(urlparse(m.authorize_url("s", "n", "c")).query)
    assert q["code_challenge_method"] == ["S256"] and q["scope"] == ["openid profile email"]
    assert q["client_id"] == [CLIENT] and q["state"] == ["s"] and q["nonce"] == ["n"]


def test_claims_from_another_organisation_are_refused():
    base = {
        "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0",
        "aud": CLIENT,
        "tid": TENANT,
        "nonce": "n",
        "preferred_username": "a@b.c",
    }
    assert check_claims(base, TENANT, CLIENT, "n")["email"] == "a@b.c"
    with pytest.raises(SignInFailed, match="wrong_organisation"):
        check_claims({**base, "tid": "other"}, TENANT, CLIENT, "n")
    with pytest.raises(SignInFailed, match="no_email"):
        check_claims({**base, "preferred_username": ""}, TENANT, CLIENT, "n")
