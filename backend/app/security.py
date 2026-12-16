"""Desk access tokens, contact-detail encryption and sender hashing."""

import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .db import get_db
from .models import DeskSession

bearer = HTTPBearer(auto_error=False)


SESSION_PREFIX = "kws_"  # desk session tokens from Microsoft sign-in start with this
_SEEN_EVERY = timedelta(minutes=5)


@dataclass(frozen=True)
class DeskUser:
    label: str  # work email for Microsoft sign-in, or the access-code label
    name: str | None = None
    method: str = "code"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _refuse() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign-in required", {"WWW-Authenticate": "Bearer"})


def require_desk_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> DeskUser:
    """Every desk request needs a bearer token: a Microsoft sign-in session, or (while
    KWELI_ACCESS_CODES_ENABLED is on) a personal access code from KWELI_DESK_TOKENS.

    A session stops working when it expires, when the person signs out, or as soon as their email is
    taken off KWELI_DESK_MEMBERS.
    """
    if creds is None or creds.scheme.lower() != "bearer" or not creds.credentials:
        raise _refuse()
    token = creds.credentials
    presented = hash_token(token)

    if token.startswith(SESSION_PREFIX):
        s = db.scalar(select(DeskSession).where(DeskSession.token_hash == presented))
        now = datetime.now(UTC)
        if s is None or s.revoked_at is not None or s.expires_at <= now or s.email not in settings.members:
            raise _refuse()
        if s.last_seen_at is None or now - s.last_seen_at > _SEEN_EVERY:
            s.last_seen_at = now
            db.commit()
        return DeskUser(label=s.email, name=s.name, method=s.method)

    if settings.access_codes_enabled:
        for entry in settings.desk_tokens:
            label, _, expected = entry.partition(":")
            if expected and hmac.compare_digest(presented, expected):
                return DeskUser(label=label)
    raise _refuse()


class ContactCipher:
    """Encrypts reporters' contact details so a database copy alone does not reveal them."""

    def __init__(self, key: str):
        self._f = Fernet(key.encode() if isinstance(key, str) else key)

    def encrypt(self, value: str) -> bytes | None:
        return self._f.encrypt(value.encode()) if value else None

    def decrypt(self, blob: bytes | None) -> str | None:
        if not blob:
            return None
        try:
            return self._f.decrypt(bytes(blob)).decode()
        except InvalidToken:
            return None


def get_cipher(settings: Settings = Depends(get_settings)) -> ContactCipher:
    return ContactCipher(settings.contact_key)


def sender_hash(address: str | None, salt: str) -> str | None:
    if not address:
        return None
    return hmac.new(salt.encode(), address.encode(), hashlib.sha256).hexdigest()
