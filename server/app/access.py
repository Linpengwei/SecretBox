"""Single-operator authentication, including an optional append-only audit token."""
from __future__ import annotations

import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import settings

# The static dashboard has no embedded data and collects a token in memory.
_PUBLIC_GET = frozenset({"/", "/dashboard", "/health", "/ready"})


def validate_access() -> None:
    if not settings.api_token and (not settings.allow_dev_defaults or settings.audit_token):
        raise RuntimeError("Set SECRETBOX_API_TOKEN or use the managed installer to generate it.")
    for name, value in [
        ("SECRETBOX_API_TOKEN", settings.api_token),
        ("SECRETBOX_AUDIT_TOKEN", settings.audit_token),
    ]:
        if value and (len(value) < 32 or not value.isascii() or not value.isprintable() or " " in value):
            raise RuntimeError(f"{name} must contain at least 32 printable ASCII characters without spaces.")
    if settings.audit_token and settings.api_token == settings.audit_token:
        raise RuntimeError("Owner and audit tokens must be different.")
    if any(token in {settings.encryption_key, settings.fingerprint_key}
           for token in (settings.api_token, settings.audit_token) if token):
        raise RuntimeError("Access tokens must be different from both storage keys.")
    if "*" in settings.cors_origins:
        raise RuntimeError("Set explicit SECRETBOX_CORS_ORIGINS, never a wildcard.")


def _authorized(scope: Scope) -> bool:
    if scope["method"] in {"GET", "HEAD"} and scope["path"] in _PUBLIC_GET:
        return True
    if not settings.api_token:
        return settings.allow_dev_defaults and not settings.audit_token
    values = Headers(scope=scope).getlist("authorization")
    if len(values) != 1:
        return False
    scheme, _, token = values[0].partition(" ")
    if scheme.lower() != "bearer" or not token.isascii():
        return False
    if secrets.compare_digest(token, settings.api_token):
        return True
    return bool(
        settings.audit_token
        and scope["method"] == "POST"
        and scope["path"] == "/api/audit"
        and secrets.compare_digest(token, settings.audit_token)
    )


class AccessMiddleware:
    """Check before reading the body, including for routes added in the future."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not _authorized(scope):
            response = JSONResponse(
                {"detail": "A valid SecretBox access token is required."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
