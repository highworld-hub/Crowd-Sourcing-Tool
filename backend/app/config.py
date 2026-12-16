"""Settings, read from environment variables prefixed KWELI_ (or a .env file)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KWELI_", env_file=".env", extra="ignore")

    env: str = "development"

    # Database (PostgreSQL with PostGIS)
    database_url: str = "postgresql+psycopg://kweli:kweli@localhost:5432/kweli"

    # Redis, used for rate limiting. Leave empty to use an in-process limiter (single server only).
    redis_url: str | None = None

    # Websites allowed to send reports from a browser (the report form's address).
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["https://highworld-hub.github.io", "http://localhost:8770"]
    )

    # Key that encrypts reporters' contact details at rest. Generate with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    contact_key: str

    # Desk access tokens, as "label:sha256-of-token". Interim until single sign-on with MFA.
    # Generate with: python -m app.tokens new <label>
    desk_tokens: list[str] = Field(default_factory=list)
    # Desk users (token labels) who are editors: they approve fact-checks and add corrections.
    desk_editors: list[str] = Field(default_factory=list)

    # File storage: "local" (a folder) or "s3" (MinIO on your own server, or any S3-compatible store).
    storage_backend: str = "local"
    storage_dir: str = "./data/uploads"
    s3_endpoint_url: str | None = None
    s3_bucket: str = "kweli-uploads"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str = "us-east-1"

    # Abuse protection
    rate_limit_per_minute: int = 20          # per sender
    global_rate_limit_per_minute: int = 600  # all senders together
    min_fill_ms: int = 3000                  # faster than this looks like a bot
    max_body_bytes: int = 20 * 1024 * 1024
    ip_hash_salt: str = "change-me"

    # Photos
    max_photos: int = 3
    max_photo_bytes: int = 4 * 1024 * 1024
    max_photo_edge: int = 4000

    # Optional email to the desk for new incident reports (no contact details are included).
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    notify_email: str | None = None

    # Claude (photo reading, story lead drafts). Leave the key empty to switch these features off.
    # Create a key at console.anthropic.com. Report text and photos are sent to Anthropic; contacts never are.
    anthropic_api_key: str | None = None
    claude_model: str = "claude-opus-5-5"

    # Google Cloud Vision (reverse image search: where else a photo appears online). Leave empty to
    # switch it off. Use an API key restricted to the Cloud Vision API. The cleaned photo (no metadata)
    # is sent to Google; nothing else from the report is.
    google_vision_api_key: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
