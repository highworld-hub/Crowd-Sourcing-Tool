"""Kweli Afya API application."""

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from .aicheck import AiCheckUnavailable
from .claude import ClaudeUnavailable
from .config import get_settings
from .db import get_db
from .routers import alerts, auth, dashboard, desk, factchecks, leads, public
from .websearch import WebSearchUnavailable


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Kweli Afya API",
        version="0.1.0",
        description="Report intake and verification desk API for Kweli Afya by Willow Health Media.",
        docs_url="/docs" if settings.env != "production" else None,
        redoc_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Authorization", "X-Upload-Token"],
        expose_headers=["X-Total-Count"],
        max_age=600,
    )

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    @app.get("/health", tags=["ops"], summary="Is the API up and can it reach the database?")
    def health(db: Session = Depends(get_db)):
        try:
            db.execute(text("select 1"))
        except Exception:
            return JSONResponse({"ok": False, "db": False}, status_code=503)
        return {"ok": True, "db": True}

    @app.exception_handler(ClaudeUnavailable)
    @app.exception_handler(WebSearchUnavailable)
    @app.exception_handler(AiCheckUnavailable)
    async def outside_service_unavailable(request, exc: Exception):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    app.include_router(public.router)
    app.include_router(auth.router)
    app.include_router(desk.router)
    app.include_router(factchecks.router)
    app.include_router(alerts.router)
    app.include_router(leads.router)
    app.include_router(dashboard.router)
    return app


app = create_app()
