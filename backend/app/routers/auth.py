"""Desk sign-in: Sign in with Microsoft, one-time handoff to the desk app, and sign-out.

1. The desk app sends the browser to GET /v1/auth/microsoft/start?return_to=<desk address>.
2. We remember the sign-in (state, nonce, PKCE) and send the browser to Microsoft.
3. Microsoft checks the password and two-factor sign-in, then sends the browser to our callback.
4. We swap Microsoft's code for the person's identity, check they're on KWELI_DESK_MEMBERS, and
   send the browser back to the desk with a one-time code in the address fragment.
5. The desk app swaps that code (POST /v1/auth/exchange) for a desk session token, kept in the tab.

Refusals and sign-ins are written to the audit log.
"""

import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import audit
from ..config import Settings, get_settings
from ..db import get_db
from ..microsoft import Microsoft, SignInFailed, get_microsoft, new_pkce
from ..models import AuthRequest, DeskSession, LoginHandoff
from ..security import SESSION_PREFIX, DeskUser, bearer, hash_token, require_desk_user

router = APIRouter(prefix="/v1/auth", tags=["sign-in"])

REQUEST_TTL = timedelta(minutes=10)
HANDOFF_TTL = timedelta(seconds=90)


class ExchangeIn(BaseModel):
    code: str = Field(min_length=10, max_length=200)


def _allowed_return(url: str, settings: Settings) -> bool:
    """Only send people back to a desk address we serve, never anywhere else."""
    p = urlparse(url)
    return p.scheme in ("http", "https") and f"{p.scheme}://{p.netloc}" in settings.allowed_origins


def _back_to_desk(return_to: str, **params: str) -> RedirectResponse:
    base = return_to.split("#", 1)[0]
    query = "&".join(f"{k}={quote(v)}" for k, v in params.items())
    return RedirectResponse(f"{base}#/login?{query}", status_code=303)


def _plain_page(message: str, status_code: int = 400) -> HTMLResponse:
    html = (
        "<!doctype html><meta charset=utf-8><title>Kweli Afya sign-in</title>"
        "<body style='font-family:system-ui;max-width:32rem;margin:4rem auto;padding:0 1rem'>"
        f"<h1>Sign-in didn't work</h1><p>{message}</p>"
        "<p>Go back to the desk and choose <b>Sign in with Microsoft</b> again.</p></body>"
    )
    return HTMLResponse(html, status_code=status_code)


@router.get("/config", summary="Which sign-in methods the desk should offer")
def auth_config(settings: Settings = Depends(get_settings)):
    return {"microsoft": settings.microsoft_enabled, "access_codes": settings.access_codes_enabled}


@router.get("/microsoft/start", summary="Begin Sign in with Microsoft (a browser visit, not a fetch)")
def microsoft_start(
    return_to: str = Query(..., max_length=300),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    microsoft: Microsoft | None = Depends(get_microsoft),
):
    if microsoft is None:
        return _plain_page("Sign in with Microsoft isn't set up on this server.", 503)
    if not _allowed_return(return_to, settings):
        return _plain_page("That desk address isn't allowed.")
    db.execute(delete(AuthRequest).where(AuthRequest.created_at < datetime.now(UTC) - REQUEST_TTL))
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier, challenge = new_pkce()
    db.add(AuthRequest(state=state, nonce=nonce, code_verifier=verifier, return_to=return_to))
    db.commit()
    return RedirectResponse(microsoft.authorize_url(state, nonce, challenge), status_code=303)


@router.get("/microsoft/callback", summary="Microsoft sends the browser back here")
def microsoft_callback(
    state: str = Query("", max_length=100),
    code: str | None = Query(None, max_length=4000),
    error: str | None = Query(None, max_length=200),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    microsoft: Microsoft | None = Depends(get_microsoft),
):
    req = db.get(AuthRequest, state) if state else None
    if req is None or req.created_at < datetime.now(UTC) - REQUEST_TTL:
        return _plain_page("The sign-in took too long or was already used.")
    db.delete(req)  # each sign-in can be completed once
    db.commit()
    if microsoft is None:
        return _plain_page("Sign in with Microsoft isn't set up on this server.", 503)
    if error or not code:
        # The person cancelled, or Microsoft refused (for example, two-factor sign-in wasn't completed).
        return _back_to_desk(
            req.return_to, error="cancelled" if error == "access_denied" else "microsoft_refused"
        )

    try:
        who = microsoft.redeem(code, req.code_verifier, req.nonce)
    except SignInFailed as e:
        audit.record(
            db,
            actor="system",
            action="auth.refused",
            entity_type="auth",
            entity_id="microsoft",
            reason=e.code,
        )
        db.commit()
        return _back_to_desk(req.return_to, error=e.code)

    if who["email"] not in settings.members:
        audit.record(
            db,
            actor=who["email"],
            action="auth.refused",
            entity_type="auth",
            entity_id="microsoft",
            reason="not_a_member",
        )
        db.commit()
        return _back_to_desk(req.return_to, error="not_a_member")

    handoff = secrets.token_urlsafe(32)
    db.add(
        LoginHandoff(
            code_hash=hash_token(handoff),
            email=who["email"],
            name=(who.get("name") or "")[:200] or None,
            expires_at=datetime.now(UTC) + HANDOFF_TTL,
        )
    )
    db.commit()
    return _back_to_desk(req.return_to, handoff=handoff)


@router.post("/exchange", summary="Swap the one-time sign-in code for a desk session")
def exchange(body: ExchangeIn, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    now = datetime.now(UTC)
    h = db.get(LoginHandoff, hash_token(body.code))
    if h is None or h.used_at is not None or h.expires_at <= now or h.email not in settings.members:
        raise HTTPException(401, "That sign-in link has expired. Sign in again.")
    h.used_at = now
    token = SESSION_PREFIX + secrets.token_urlsafe(40)
    expires = now + timedelta(hours=settings.session_hours)
    db.add(
        DeskSession(
            token_hash=hash_token(token),
            email=h.email,
            name=h.name,
            method="microsoft",
            expires_at=expires,
            last_seen_at=now,
        )
    )
    audit.record(db, actor=h.email, action="auth.signed_in", entity_type="auth", entity_id="microsoft")
    db.execute(delete(LoginHandoff).where(LoginHandoff.expires_at < now - timedelta(days=1)))
    db.commit()
    return {"token": token, "email": h.email, "name": h.name, "expires_at": expires}


@router.post("/logout", summary="Sign out: ends this desk session")
def logout(
    user: DeskUser = Depends(require_desk_user),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    if user.method != "code" and creds is not None:
        s = db.scalar(select(DeskSession).where(DeskSession.token_hash == hash_token(creds.credentials)))
        if s is not None and s.revoked_at is None:
            s.revoked_at = datetime.now(UTC)
            audit.record(
                db, actor=user.label, action="auth.signed_out", entity_type="auth", entity_id="microsoft"
            )
            db.commit()
    return {"ok": True}
