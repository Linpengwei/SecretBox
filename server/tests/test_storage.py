"""Legacy SQLite upgrades, effective access and redacted projections."""
from __future__ import annotations

import json
import secrets
import sqlite3

import pytest
from app import database, maintenance
from app.ai import ai_service
from app.audit import safe_detail
from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import ProviderConfig, VaultRecord
from app.security import decrypt_totp, encrypt_totp, protect_password, query_fingerprint
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

SEED = "JBSWY3DPEHPK3PXP"


@pytest.fixture
def api():
    with TestClient(app) as client:
        with SessionLocal() as db:
            db.execute(delete(VaultRecord))
            db.execute(delete(ProviderConfig))
            db.commit()
        yield client
        with SessionLocal() as db:
            db.execute(delete(ProviderConfig))
            db.execute(delete(VaultRecord))
            db.commit()


def test_hidden_values_are_only_returned_to_owner_and_never_projected(api, monkeypatch):
    marker = "hidden-" + secrets.token_hex(12)
    key = secrets.token_urlsafe(32)
    prompts = []

    async def reply(**kwargs):
        prompts.append(kwargs["user_prompt"])
        return json.dumps({"fields": [{"key": "host", "label": "Host", "value": "replacement"}]})

    monkeypatch.setattr(ai_service, "_chat_completion", reply)
    with SessionLocal() as db:
        db.add(ProviderConfig(base_url="https://example.invalid/v1", api_key=key))
        db.commit()
        provider = db.get(ProviderConfig, 1)
        assert provider.api_key == key and key not in provider.stored_api_key
    payload = {
        "name": "storage probe",
        "allow_ai": True,
        "permissions": {"ai_access": "metadata"},
        "notes": f"probe {marker}",
        "tags": [marker],
        "primary_secret": secrets.token_urlsafe(16),
        "fields": [
            {"key": "host", "label": "Host", "hidden": True, "value": marker},
            {"key": "username", "label": "User", "value": marker, "semantic": "password"},
            {"key": "region", "label": "Region", "value": "public-" + marker},
        ],
    }
    result = api.post("/api/records", json=payload).json()
    record_id = result["id"]
    for view in (result, api.put(f"/api/records/{record_id}", json=payload).json(),
                 api.post("/api/search", json={"query": "storage probe", "allow_ai": True}).json()["results"][0]):
        assert view["subtitle"] is None
        fields = {f["key"]: f for f in view["fields"]}
        assert fields["host"]["value"] == fields["username"]["value"] == marker
        assert marker not in fields["region"]["value"]
    assert prompts and marker not in str(prompts) and key not in str(prompts)
    with SessionLocal() as db:
        row = db.get(VaultRecord, record_id)
        assert row.hidden_fields_encrypted
        assert marker not in str(vars(row))
        assert not row.username
    for path in ("/api/records", "/api/dashboard/overview", "/api/audit"):
        view = api.get(path)
        assert view.status_code == 200 and marker not in view.text
    payload["permissions"] = {"ai_access": "none"}
    prompts.clear()
    assert api.put(f"/api/records/{record_id}", json=payload).is_success
    assert api.post("/api/search", json={"query": "storage probe", "allow_ai": True}).json()["results"]
    assert not prompts


def test_uri_only_record_never_uses_the_seed_as_password(api):
    uri = f"otpauth://totp/Demo:owner?secret={SEED}"
    for form in ({"pasted_text": uri}, {"primary_secret": uri}, {"totp": {"secret": SEED}}):
        record = api.post("/api/records", json={"name": "code only", **form}).json()
        assert record["primary_secret"] is None and record.pop("totp")["secret"] == SEED
        assert SEED not in str(record)
        with SessionLocal() as db:
            row = db.get(VaultRecord, record["id"])
            assert SEED not in str(vars(row))
            assert row.password_fingerprint != query_fingerprint(SEED)
        path = "/api/records/" + record["id"]
        assert api.put(path, json={"name": "renewed"}).json()["totp"]["secret"] == SEED
        assert api.put(path, json={"remove_totp": True}).status_code == 400
    for item in api.get("/api/records").json():
        assert item["strength"]["score"] is None and not item["strength"]["reused"]
    assert api.post("/api/search", json={"query": SEED}).json() == {"results": []}
    assert api.post("/api/records", json={"pasted_text": "otpauth://totp/a?secret=bad!"}).status_code == 400
    assert api.post("/api/records", json={"totp": {"secret": "--------"}}).status_code == 422


@pytest.fixture
def legacy(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(maintenance, "engine", engine)
    protected = protect_password("fixture-password")
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE vault_records (
              id TEXT PRIMARY KEY, record_type TEXT, title TEXT, username TEXT,
              description TEXT, tags TEXT, fields_json TEXT, encrypted_password TEXT,
              password_hash TEXT, password_fingerprint TEXT UNIQUE, totp_encrypted TEXT,
              permissions_json TEXT, created_at DATETIME, updated_at DATETIME
            );
            CREATE TABLE provider_configs (
              id INTEGER PRIMARY KEY, base_url TEXT, api_key TEXT, model TEXT, updated_at DATETIME
            );
            INSERT INTO provider_configs VALUES (1, 'https://example.invalid', 'legacy-api-key', 'model', NULL);
        """)
        db.execute("""
            INSERT INTO vault_records VALUES (
              'sample', 'secret', 'Demo', NULL, 'note', '[]', ?, ?, ?, ?, ?, ?, '2024-01-01', '2024-02-01'
            )""", (
            json.dumps({"client_secret": "secondary", "record_type": "redis"}),
            protected.encrypted_password, protected.password_hash, protected.password_fingerprint,
            encrypt_totp({"secret": SEED}), json.dumps({"ai_access": "none", "read_only": True}),
        ))
    yield path, engine
    engine.dispose()


def test_legacy_unique_constraint_upgrade_is_lossless_and_repeatable(legacy):
    _, engine = legacy
    for _ in range(2):
        maintenance.initialize_storage()
        with Session(engine) as db:
            row = db.get(VaultRecord, "sample")
            assert decrypt_totp(row.totp_encrypted)["secret"] == SEED
            assert json.loads(row.permissions_json)["read_only"] and not row.allows_ai_metadata
            assert row.updated_at.date().isoformat() == "2024-02-01"
            assert row.read_fields()[1][0].value == "secondary"
            assert "secondary" not in row.fields_json
            assert db.get(ProviderConfig, 1).api_key == "legacy-api-key"
            assert db.get(ProviderConfig, 1).stored_api_key != "legacy-api-key"
            assert not db.connection().exec_driver_sql(
                "SELECT name FROM pragma_index_list('vault_records') WHERE origin = 'u'"
            ).all()


def test_mismatch_rolls_back_even_ddl(legacy, monkeypatch):
    path, _ = legacy
    monkeypatch.setattr(settings, "fingerprint_key", secrets.token_urlsafe(32))
    with pytest.raises(RuntimeError, match="both original keys"):
        maintenance.initialize_storage()
    with sqlite3.connect(path) as db:
        assert "hidden_fields_encrypted" not in {r[1] for r in db.execute("PRAGMA table_info(vault_records)")}
        assert db.execute("SELECT api_key FROM provider_configs").fetchone() == ("legacy-api-key",)
        assert db.execute("SELECT count(*) FROM vault_records").fetchone() == (1,)


def test_audit_recursively_distinguishes_counts_from_credentials():
    detail = safe_detail({"prompt_tokens": 3, "name": "copy", "nested": [
        {"Authorization": "sensitive", "clientSecret": "sensitive", "completion_tokens": "sensitive"},
    ]})
    assert "sensitive" not in str(detail)
    assert detail["name"] == "copy" and detail["prompt_tokens"] == 3
