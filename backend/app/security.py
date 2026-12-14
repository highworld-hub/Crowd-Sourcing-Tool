"""Desk access tokens, contact-detail encryption and sender hashing."""

import hashlib
import hmac
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import Settings, get_settings

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class DeskUser:
    label: str


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def require_desk_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> DeskUser:
    """Interim desk sign-in: a bearer token checked against KWELI_DESK_TOKENS.

    Replace with single sign-on and MFA before the desk is used by more than a few people.
    """
    if creds is None or creds.scheme.lower() != "bearer" or not creds.credentials:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign-in required", {"WWW-Authenticate": "Bearer"})
    presented = hash_token(creds.credentials)
    for entry in settings.desk_tokens:
        label, _, expected = entry.partition(":")
        if expected and hmac.compare_digest(presented, expected):
            return DeskUser(label=label)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign-in required", {"WWW-Authenticate": "Bearer"})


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
