"""Sign in with Microsoft (Entra ID, the sign-in behind Microsoft 365), using OpenID Connect.

The API is a "confidential client": it holds the client secret and swaps Microsoft's one-time code
for an ID token itself, so no secret ever reaches the browser. PKCE, state and nonce protect the
round trip. The ID token's signature is checked against Microsoft's published keys, and it must come
from your own tenant (organisation), for this app, and not be expired.

Two-factor sign-in is enforced by Microsoft (Security defaults or a Conditional Access policy), not here.
"""

import base64
import hashlib
import json
import logging
import secrets
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache

import jwt
from fastapi import Depends

from .config import Settings, get_settings

log = logging.getLogger(__name__)

LOGIN = "https://login.microsoftonline.com"


class SignInFailed(Exception):
    """Sign-in didn't work. `code` is a short reason the desk app can explain."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def new_pkce() -> tuple[str, str]:
    """(verifier, challenge) for PKCE."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def check_claims(claims: dict, tenant_id: str, client_id: str, nonce: str) -> dict:
    """Who signed in, after checking the token is ours. Raises SignInFailed otherwise."""
    if claims.get("tid", "").lower() != tenant_id.lower():
        raise SignInFailed("wrong_organisation")
    if claims.get("iss") != f"{LOGIN}/{tenant_id}/v2.0":
        raise SignInFailed("bad_token")
    if claims.get("aud") != client_id or claims.get("nonce") != nonce:
        raise SignInFailed("bad_token")
    email = (claims.get("email") or claims.get("preferred_username") or "").strip().lower()
    if "@" not in email:
        raise SignInFailed("no_email")
    return {"email": email, "name": claims.get("name"), "oid": claims.get("oid")}


class Microsoft:
    def __init__(self, tenant_id: str, client_id: str, client_secret: str, redirect_uri: str):
        self.tenant_id = tenant_id
        self.client_id = client_id
        self._secret = client_secret
        self.redirect_uri = redirect_uri
        self._keys = jwt.PyJWKClient(f"{LOGIN}/{tenant_id}/discovery/v2.0/keys", cache_keys=True)

    def authorize_url(self, state: str, nonce: str, challenge: str) -> str:
        query = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "response_type": "code",
                "redirect_uri": self.redirect_uri,
                "response_mode": "query",
                "scope": "openid profile email",
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "prompt": "select_account",
            }
        )
        return f"{LOGIN}/{self.tenant_id}/oauth2/v2.0/authorize?{query}"

    def redeem(self, code: str, verifier: str, nonce: str) -> dict:
        """Swap Microsoft's one-time code for a checked identity: {"email", "name", "oid"}."""
        body = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self._secret,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "code_verifier": verifier,
                "scope": "openid profile email",
            }
        ).encode()
        request = urllib.request.Request(
            f"{LOGIN}/{self.tenant_id}/oauth2/v2.0/token",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                tokens = json.loads(response.read())
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read()).get("error", "")
            except ValueError:
                detail = ""
            log.warning("Microsoft token exchange failed: %s %s", e.code, detail)
            raise SignInFailed("microsoft_refused") from None
        except (urllib.error.URLError, TimeoutError, ValueError):
            raise SignInFailed("microsoft_unreachable") from None

        id_token = tokens.get("id_token")
        if not id_token:
            raise SignInFailed("bad_token")
        try:
            key = self._keys.get_signing_key_from_jwt(id_token)
            claims = jwt.decode(
                id_token,
                key.key,
                algorithms=["RS256"],
                audience=self.client_id,
                options={"require": ["exp", "iat", "aud", "iss", "tid"]},
                leeway=60,
            )
        except jwt.PyJWTError as e:
            log.warning("Microsoft ID token rejected: %s", type(e).__name__)
            raise SignInFailed("bad_token") from None
        return check_claims(claims, self.tenant_id, self.client_id, nonce)


@lru_cache
def _client(tenant_id: str, client_id: str, client_secret: str, redirect_uri: str) -> Microsoft:
    return Microsoft(tenant_id, client_id, client_secret, redirect_uri)


def get_microsoft(settings: Settings = Depends(get_settings)) -> Microsoft | None:
    if not settings.microsoft_enabled:
        return None
    redirect = settings.public_api_url.rstrip("/") + "/v1/auth/microsoft/callback"
    return _client(settings.ms_tenant_id, settings.ms_client_id, settings.ms_client_secret, redirect)
