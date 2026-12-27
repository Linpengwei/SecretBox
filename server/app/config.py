from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEV_ENCRYPTION_KEY = "P4FA2Ab7sJ5jVJq7i6x0j1y3HfWwBPAJf0nl9M8B7V0="
DEV_FINGERPRINT_KEY = "secretbox-dev-fingerprint-key-not-for-production"


# Published by the previous Compose example. Recognized only for offline
# migration and to reject accidental reuse in manual deployments.
OLD_COMPOSE_ENCRYPTION_KEY = "8KOOjt0dP7xEx0_o5oIxUOGx2IkG4j9vV8u3suP2h5Q="
OLD_COMPOSE_FINGERPRINT_KEY = "local-dev-fingerprint-key"


def _is_set(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


# Only read files when explicitly requested. A missing or empty secret file
# must never silently switch the server to a different set of keys.
def _secret(name: str, default: str = "") -> str:
    path = os.environ.get(name + "_FILE")
    if path is not None:
        if name in os.environ:
            raise RuntimeError(f"Configure only one of {name} and {name}_FILE.")
        try:
            value = Path(path).read_text(encoding="utf-8").rstrip("\r\n")
        except (OSError, UnicodeError):
            raise RuntimeError(f"Cannot read {name}_FILE.") from None
    else:
        value = os.environ.get(name, default)
    if not value.strip() and (name in os.environ or path is not None):
        raise RuntimeError(f"{name} cannot be empty.")
    return value


@dataclass(slots=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./secretbox.db")
    ai_timeout_seconds: float = float(os.getenv("AI_TIMEOUT_SECONDS", "20"))
    server_host: str = os.getenv("SERVER_HOST", "127.0.0.1")
    server_port: int = int(os.getenv("SERVER_PORT", "8000"))
    encryption_key: str = field(default_factory=lambda: _secret("ENCRYPTION_KEY", DEV_ENCRYPTION_KEY), repr=False)
    fingerprint_key: str = field(default_factory=lambda: _secret("FINGERPRINT_KEY", DEV_FINGERPRINT_KEY), repr=False)
    api_token: str = field(default_factory=lambda: _secret("SECRETBOX_API_TOKEN"), repr=False)
    audit_token: str = field(default_factory=lambda: _secret("SECRETBOX_AUDIT_TOKEN"), repr=False)
    # `SECRETBOX_DEV=1` opts into the built-in development keys and the
    # tokenless development surface. Without it the server refuses to
    # start on the development keys.
    allow_dev_defaults: bool = _is_set("SECRETBOX_DEV")
    # `SECRETBOX_RATE_LIMIT=0` disables the per-client request limits
    # (benchmarks and scenario suites fire bursts on purpose).
    rate_limit_enabled: bool = os.getenv("SECRETBOX_RATE_LIMIT", "1").strip().lower() not in {"0", "false", "no", "off"}
    # Comma-separated list of origins allowed to make cross-origin browser
    # requests. Empty (the default) means same-origin only: the dashboard is
    # served by this server and native clients do not use CORS.
    cors_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in os.getenv("SECRETBOX_CORS_ORIGINS", "").split(",")
        if origin.strip()
    )


settings = Settings()
