"""Test setup. Needs a PostgreSQL database with PostGIS, given by TEST_DATABASE_URL.

Locally:  docker compose up -d db   then   pytest
On GitHub, the backend workflow starts one for you.
"""

import json
import os
import tempfile

import pytest
from cryptography.fernet import Fernet

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://kweli:kweli@localhost:5432/kweli_test")
DESK_TOKEN = "test-desk-token"

# Settings are read once, so the environment must be set before the app is imported.
os.environ.update(
    {
        "KWELI_ENV": "test",
        "KWELI_DATABASE_URL": TEST_DB,
        "KWELI_CONTACT_KEY": Fernet.generate_key().decode(),
        "KWELI_STORAGE_BACKEND": "local",
        "KWELI_STORAGE_DIR": tempfile.mkdtemp(prefix="kweli-test-uploads-"),
        "KWELI_ALLOWED_ORIGINS": '["https://highworld-hub.github.io"]',
        "KWELI_RATE_LIMIT_PER_MINUTE": "1000",
        "KWELI_GLOBAL_RATE_LIMIT_PER_MINUTE": "10000",
        "KWELI_TRANSCRIPTION": "off",  # tests never download the speech model; see test_media_checks.py
    }
)
os.environ.pop("KWELI_REDIS_URL", None)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.security import hash_token  # noqa: E402

EDITOR_TOKENS = {"ed_a": "test-editor-a", "ed_b": "test-editor-b"}
os.environ["KWELI_DESK_TOKENS"] = json.dumps(
    [f"tester:{hash_token(DESK_TOKEN)}"]
    + [f"{label}:{hash_token(token)}" for label, token in EDITOR_TOKENS.items()]
)
os.environ["KWELI_DESK_EDITORS"] = json.dumps([*EDITOR_TOKENS, "Editor@Willow.test"])
# Work emails allowed in with Microsoft sign-in (see tests/test_auth.py).
os.environ["KWELI_DESK_MEMBERS"] = json.dumps(["amina@willow.test", "Editor@Willow.test"])
get_settings.cache_clear()

from app.main import create_app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    here = os.path.dirname(os.path.dirname(__file__))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "TRUNCATE videos, desk_sessions, login_handoffs, auth_requests, "
                "story_lead_reports, story_lead_fact_checks, "
                "story_leads, alert_reports, alerts, "
                "fact_check_reports, fact_checks, desk_notes, attachments, "
                "reports, audit_events RESTART IDENTITY CASCADE"
            )
        )


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def desk_headers():
    return {"Authorization": f"Bearer {DESK_TOKEN}"}


@pytest.fixture
def editor_headers():
    """Headers for the two editors, ed_a and ed_b."""
    return {label: {"Authorization": f"Bearer {token}"} for label, token in EDITOR_TOKENS.items()}
