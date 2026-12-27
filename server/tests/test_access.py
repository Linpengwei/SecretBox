"""Exercise the same middleware used by managed installs with synthetic tokens."""
from __future__ import annotations

import secrets

import pytest
from app.access import validate_access
from app.config import Settings, settings
from app.hardening import MAX_REQUEST_BYTES
from app.main import app
from fastapi.testclient import TestClient


@pytest.fixture
def tokens(monkeypatch):
    owner, audit = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    monkeypatch.setattr(settings, "api_token", owner)
    monkeypatch.setattr(settings, "audit_token", audit)
    return owner, audit


def _bearer(value):
    return {"Authorization": f"Bearer {value}"}


def test_only_public_shell_and_probes_do_not_require_auth(tokens):
    owner, audit = tokens
    with TestClient(app) as client:
        for path in ("/", "/dashboard", "/health", "/ready"):
            response = client.get(path)
            assert response.is_success
            assert owner not in response.text and audit not in response.text
        assert client.get("/ready").json() == {"status": "ready"}
        for route in app.routes:
            if route.path in {"/", "/dashboard", "/health", "/ready"}:
                continue
            for method in route.methods:
                for headers in ({}, _bearer("wrong"), {"Authorization": "Basic anything"}):
                    response = client.request(method, route.path, headers=headers)
                    assert response.status_code == 401, (method, route.path)
                    assert response.headers["www-authenticate"] == "Bearer"
                    assert response.headers["cache-control"] == "no-store"
        assert client.get("/api/records", headers=_bearer(owner)).is_success
        assert client.get("/api/records", params={"token": owner}).status_code == 401
        duplicate = [("Authorization", "Bearer " + token) for token in tokens]
        assert client.get("/api/records", headers=duplicate).status_code == 401


def test_audit_token_only_appends_events(tokens):
    owner, audit = tokens
    with TestClient(app) as client:
        headers = _bearer(audit)
        assert client.post("/api/audit", headers=headers, json={"action": "lookup"}).status_code == 202
        for path in ("/api/audit", "/api/records", "/api/provider", "/api/dashboard/overview"):
            assert client.get(path, headers=headers).status_code == 401
        for path in ("/api/search", "/api/records", "/ai/v1/chat/completions"):
            assert client.post(path, headers=headers, json={}).status_code == 401
        events = client.get("/api/audit", headers=_bearer(owner))
        assert owner not in events.text and audit not in events.text


def test_owner_can_disable_provider_without_revealing_the_key(tokens):
    owner, audit = tokens
    key = secrets.token_urlsafe(32)
    payload = {"base_url": "http://127.0.0.1:9797/v1", "model": "fixture", "api_key": key}
    with TestClient(app) as client:
        client.headers.update(_bearer(owner))
        for field in ("api_key", "model"):
            invalid = client.put("/api/provider", json={**payload, field: "   "})
            assert invalid.status_code == 422
            assert key not in invalid.text
        saved = client.put("/api/provider", json=payload)
        assert saved.is_success and saved.json()["configured"] is True
        assert key not in saved.text
        assert client.delete("/api/provider", headers=_bearer(audit)).status_code == 401
        assert client.get("/api/ai/status").json()["enabled"] is True
        for _ in range(2):
            removed = client.delete("/api/provider")
            assert removed.json()["configured"] is False
            assert key not in removed.text
        assert client.get("/api/ai/status").json()["enabled"] is False
        assert client.get("/api/provider").json()["base_url"] is None
        assert client.post("/ai/v1/chat/completions", json={"messages": []}).status_code == 503
        history = client.get("/api/audit", params={"action": "provider_remove"})
        assert history.json()["events"]
        assert key not in history.text


def test_validation_errors_never_echo_bad_input(tokens):
    with TestClient(app) as client:
        marker = "invalid-secret-" + secrets.token_hex(12)
        for payload in ({"totp": {"secret": marker}}, {"fields": [marker]}):
            response = client.post("/api/records", headers=_bearer(tokens[0]), json=payload)
            assert response.status_code == 422
            assert marker not in response.text


def test_streaming_request_is_bounded(tokens):
    def chunks():
        yield b"x" * MAX_REQUEST_BYTES
        yield b"1"
    with TestClient(app) as client:
        response = client.post("/api/search", content=chunks(), headers=_bearer(tokens[0]))
        assert response.status_code == 413


def test_token_configuration_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "allow_dev_defaults", False)
    for token in ("", "short", "x" * 40 + " ", "é" * 50):
        monkeypatch.setattr(settings, "api_token", token)
        with pytest.raises(RuntimeError, match="SECRETBOX_API_TOKEN"):
            validate_access()
    monkeypatch.setattr(settings, "api_token", secrets.token_urlsafe(32))
    monkeypatch.setattr(settings, "audit_token", settings.api_token)
    with pytest.raises(RuntimeError, match="different"):
        validate_access()
    monkeypatch.setattr(settings, "audit_token", settings.encryption_key)
    with pytest.raises(RuntimeError, match="storage keys"):
        validate_access()
    monkeypatch.setattr(settings, "audit_token", "")
    monkeypatch.setattr(settings, "cors_origins", ("*",))
    with pytest.raises(RuntimeError, match="wildcard"):
        validate_access()


def test_secret_files_are_explicit_and_never_in_repr(tmp_path, monkeypatch):
    token = secrets.token_urlsafe(32)
    path = tmp_path / "token"
    monkeypatch.setenv("SECRETBOX_API_TOKEN_FILE", str(path))
    with pytest.raises(RuntimeError, match="Cannot read"):
        Settings()
    path.write_text("\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="empty"):
        Settings()
    path.write_text(token + "\n", encoding="utf-8")
    configured = Settings()
    assert configured.api_token == token
    assert token not in repr(configured)
    monkeypatch.setenv("SECRETBOX_API_TOKEN", token)
    with pytest.raises(RuntimeError, match="only one"):
        Settings()
