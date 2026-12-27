"""Owner inventory, deliberate sharing and recoverable removal."""
from __future__ import annotations

import json
import secrets

import pytest
from app.ai import ai_service
from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import ProviderConfig, VaultRecord
from fastapi.testclient import TestClient
from sqlalchemy import delete


@pytest.fixture
def owner(monkeypatch):
    token = secrets.token_urlsafe(32)
    monkeypatch.setattr(settings, "api_token", token)
    monkeypatch.setattr(settings, "audit_token", secrets.token_urlsafe(32))
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        with SessionLocal() as db:
            for model in (ProviderConfig, VaultRecord):
                db.execute(delete(model))
            db.commit()
        yield client
        with SessionLocal() as db:
            for model in (ProviderConfig, VaultRecord):
                db.execute(delete(model))
            db.commit()


def test_inventory_and_search_do_not_open_records_until_selected(owner, monkeypatch):
    secret = secrets.token_urlsafe(32)
    hidden = "secondary-hidden"
    seed = "JBSWY3DPEHPK3PXP"
    payload = {
        "name": "vault-selection", "primary_secret": secret, "totp": {"secret": seed},
        "fields": [{"key": "password", "label": "Secondary", "value": hidden}],
    }
    created = owner.post("/api/records", json=payload).json()
    path = "/api/records/" + created["id"]
    assert owner.get("/api/session").json() == {"access": "owner"}
    assert owner.get(path).json()["primary_secret"] == secret
    assert owner.get(path).json()["fields"][0]["value"] == hidden
    assert owner.get(path).json()["totp"]["secret"] == seed
    audit = {"Authorization": "Bearer " + settings.audit_token}
    for method in ("GET", "DELETE"):
        assert owner.request(method, path, headers=audit).status_code == 401
    assert owner.get("/api/trash", headers=audit).status_code == 401

    def no_decrypt(*args):
        pytest.fail("Browsing summaries must not decrypt record secrets")

    for name in ("decrypt_password", "decrypt_totp"):
        monkeypatch.setattr(f"app.main.{name}", no_decrypt)
    for response in (
        owner.get("/api/records?include_strength=false"),
        owner.post("/api/search", json={"query": secret, "include_secrets": False}),
        owner.post("/api/search", json={"query": "selection", "include_secrets": False}),
    ):
        assert response.is_success and created["id"] in response.text
        for value in (secret, seed, hidden, "password_fingerprint", "password_hash"):
            assert value not in response.text


def test_search_matches_visible_unicode_values_including_legacy_json(owner):
    row = owner.post("/api/records", json={
        "name": "Metadata lookup",
        "primary_secret": secrets.token_urlsafe(26),
        "tags": ["业务标签"],
        "fields": [
            {"key": "project", "label": "Project", "value": "仓储系统"},
            {"key": "private_key", "label": "Concealed", "value": "虚构密文"},
        ],
    }).json()

    def matches(query):
        response = owner.post("/api/search", json={"query": query, "include_secrets": False})
        assert response.is_success
        return [item["id"] for item in response.json()["results"]]

    for term in ("业务标签", "仓储系统"):
        assert matches(term) == [row["id"]]
    for term in ("hidden", "value_type", "false", "    ", "虚构密文", "a" * 60_000):
        assert matches(term) == []

    with SessionLocal() as db:
        record = db.get(VaultRecord, row["id"])
        record.tags = json.dumps(json.loads(record.tags), ensure_ascii=True)
        record.fields_json = json.dumps(json.loads(record.fields_json), ensure_ascii=True)
        db.commit()
        updated = record.updated_at
    with TestClient(app, headers=owner.headers):
        for term in ("仓储系统", "业务标签"):
            assert matches(term) == [row["id"]]
        with SessionLocal() as db:
            assert db.get(VaultRecord, row["id"]).updated_at == updated


def test_exact_title_wins_and_environment_hints_only_break_visible_ties(owner):
    def add(name, *tags, hidden=""):
        fields = [{"key": "host", "label": "Host", "hidden": True, "value": hidden}] if hidden else []
        response = owner.post("/api/records", json={
            "name": name, "tags": tags, "fields": fields, "primary_secret": secrets.token_urlsafe(26),
        })
        assert response.is_success
        return response.json()["id"]

    def matches(query):
        response = owner.post("/api/search", json={"query": query, "include_secrets": False})
        assert response.is_success
        return [item["id"] for item in response.json()["results"]]

    # "product" is not the prod environment. Concealed labels cannot break a tie.
    archive = add("Atlas", "product", hidden="localhost")
    production = add("Atlas", "prod")
    local = add("Atlas", "localhost")
    assert matches("本地 Atlas")[0] == local
    assert matches("生产 Atlas")[0] == production
    assert matches("本地") == []
    assert matches("生产") == []
    assert set(matches("Atlas")) == {archive, production, local}

    add("Build System Preview", "Build System")
    exact = add("Build System")
    assert matches("  BUILD SYSTEM  ")[0] == exact
    assert len(ai_service.query_tokens(" ".join(f"tag{i}" for i in range(50)))) == 24


def test_model_cannot_receive_a_paste_excerpt_via_the_derived_notes(owner, monkeypatch):
    marker = "local-excerpt-only"
    calls = []

    async def capture(**kwargs):
        calls.append(kwargs["user_prompt"])
        return "{}"

    monkeypatch.setattr(ai_service, "_chat_completion", capture)
    assert owner.put("/api/provider", json={"base_url": "http://127.0.0.1:9/v1", "api_key": "fixture"}).is_success
    result = owner.post("/api/records", json={
        "pasted_text": f"password=ExampleOnly42!\n{marker}",
        "name": "Metadata lookup",
        "allow_ai": True,
        "permissions": {"ai_access": "metadata"},
    })
    assert result.is_success
    assert marker in result.json()["notes"]
    assert owner.post("/api/search", json={"query": "lookup", "allow_ai": True}).is_success
    assert len(calls) == 2
    assert all(marker not in prompt and "ExampleOnly42!" not in prompt for prompt in calls)


def test_password_rotation_retains_omitted_fields_and_removal_requires_totp(owner):
    old, new, hidden = (secrets.token_urlsafe(26) for _ in range(3))
    item = owner.post("/api/records", json={
        "name": "Rotation fixture", "notes": "Keep this note", "tags": ["ops"], "template_type": "database",
        "primary_secret": old,
        "permissions": {"require_reauth": True},
        "fields": [{"key": "client_secret", "label": "Other credential", "value": hidden}],
    }).json()
    path = "/api/records/" + item["id"]
    rotated = owner.put(path, json={"primary_secret": new})
    assert rotated.status_code == 200
    for key in ("name", "notes", "tags", "template_type", "permissions", "fields"):
        assert rotated.json()[key] == item[key]
    assert owner.post("/api/search", json={"query": old}).json()["results"] == []
    assert owner.put(path, json={"remove_primary_secret": True}).status_code == 400
    assert owner.get(path).json()["primary_secret"] == new
    setup = {"secret": "JBSWY3DPEHPK3PXP"}
    assert owner.post("/api/records", json={"remove_primary_secret": True, "totp": setup}).status_code == 400
    assert owner.put(path, json={"totp": setup}).json()["primary_secret"] == new
    for conflicting in ({"primary_secret": new}, {"pasted_text": "password=unwanted"}, {"remove_totp": True}):
        assert owner.put(path, json={"remove_primary_secret": True, **conflicting}).status_code == 400
    response = owner.put(path, json={"remove_primary_secret": True})
    assert response.is_success and response.json()["primary_secret"] is None
    assert response.json()["totp"]["secret"] == setup["secret"]
    assert response.json()["fields"][0]["value"] == hidden
    assert owner.post("/api/search", json={"query": new}).json()["results"] == []
    assert owner.put(path, json={"remove_totp": True}).status_code == 400
    replaced = owner.put(path, json={"remove_totp": True, "primary_secret": new, "fields": []}).json()
    assert replaced["fields"] == [] and replaced["totp"] is None and replaced["primary_secret"] == new


def test_read_only_and_trash_survive_restarts(owner):
    name, secret = "only-in-trash", secrets.token_urlsafe(28)
    payload = {"name": name, "primary_secret": secret, "permissions": {"read_only": True}}
    record_id = owner.post("/api/records", json=payload).json()["id"]
    path = "/api/records/" + record_id
    restore = "/api/trash/" + record_id + "/restore"
    assert owner.put(path, json={"primary_secret": "replacement"}).status_code == 409
    assert owner.delete(path).status_code == 409
    assert owner.get(path).json()["primary_secret"] == secret
    assert owner.put(path + "/permissions", json={"read_only": False}).is_success
    assert owner.delete(path).json() == {"deleted": True}
    with TestClient(app, headers=owner.headers) as restarted:
        for method, route in (("GET", path), ("DELETE", path), ("PUT", path), ("PUT", path + "/permissions")):
            assert restarted.request(method, route, json={}).status_code == 404
        assert restarted.get("/api/records").json() == []
        for query in (name, secret):
            assert restarted.post("/api/search", json={"query": query}).json()["results"] == []
        assert restarted.get("/api/dashboard/overview").json()["records"]["total"] == 0
        for route in ("/api/dashboard/organization", "/api/dashboard/security"):
            assert name not in restarted.get(route).text
        trash = restarted.get("/api/trash").json()
        assert len(trash) == 1 and set(trash[0]) == {"id", "name", "deleted_at"}
        assert trash[0]["id"] == record_id
        assert restarted.post(restore, headers={"Authorization": "Bearer " + settings.audit_token}).status_code == 401
        assert restarted.post(restore).json() == {"restored": True}
        assert restarted.post(restore).status_code == 404
        assert restarted.get(path).json()["primary_secret"] == secret
        assert restarted.get("/api/trash").json() == []
        events = restarted.get("/api/audit").text
        assert secret not in events
        assert all(action in events for action in ("record_open", "record_restore", "record_trash"))


def test_provider_needs_request_opt_in_and_record_consent(owner, monkeypatch):
    sent = []

    async def provider(**kwargs):
        sent.append(kwargs["user_prompt"])
        return "{}"

    monkeypatch.setattr(ai_service, "_chat_completion", provider)
    with SessionLocal() as db:
        db.add(ProviderConfig(base_url="https://example.invalid", api_key="test"))
        db.commit()
    payload = {"name": "consent probe", "primary_secret": secrets.token_urlsafe(22), "allow_ai": True}
    key = owner.post("/api/records", json=payload).json()["id"]
    path = "/api/records/" + key
    assert not sent
    payload["permissions"] = {"ai_access": "metadata"}
    assert owner.put(path, json={**payload, "allow_ai": False}).is_success
    assert owner.post("/api/search", json={"query": "consent"}).is_success
    assert not sent
    assert owner.put(path, json=payload).is_success
    assert sent
    sent.clear()
    assert owner.post("/api/search", json={"query": "consent", "allow_ai": True}).is_success
    assert sent and payload["primary_secret"] not in str(sent)


def test_ambiguous_or_invalid_otp_capture_is_rejected(owner):
    uri = "otpauth://totp/Test?secret=JBSWY3DPEHPK3PXP"
    for value in ("otpauth://totp/broken", uri + " " + uri):
        response = owner.post("/api/records", json={"pasted_text": value, "primary_secret": "example"})
        assert response.status_code == 400 and value not in response.text
    assert not owner.get("/api/records").json()


def test_ambiguous_authenticator_parameters_cannot_create_an_item(owner):
    seed = "JBSWY3DPEHPK3PXP"
    uri = "otpauth://totp/Test?secret=" + seed
    for suffix in ("&Secret=" + seed, "&algorithm=unknown", "&period=5", "&digits=x", "&digits=6&digits=7",
                   "&period=", "#fragment"):
        response = owner.post("/api/records", json={"pasted_text": uri + suffix})
        assert response.status_code == 400 and seed not in response.text
    assert owner.get("/api/records").json() == []
    response = owner.post("/api/records", json={"pasted_text": uri + "&period=45&algorithm=sha256"})
    assert response.status_code == 200
    assert response.json()["totp"]["algorithm"] == "SHA256"
    assert response.json()["totp"]["period"] == 45


def test_setup_links_and_seed_copies_in_metadata_are_refused(owner):
    seed = "JBSWY3DPEHPK3PXP"
    uri = "OTPAuth://totp/Test?secret=" + seed
    for metadata in (
        {"fields": [{"key": "url", "label": "Link", "value": uri}]},
        {"name": uri},
        {"notes": uri},
        {"tags": [uri]},
        {"totp": {"secret": seed}, "notes": seed.lower()},
        {"totp": {"secret": seed}, "primary_secret": seed.lower()},
    ):
        response = owner.post("/api/records", json={"primary_secret": "synthetic", **metadata})
        assert response.status_code == 400 and seed.lower() not in response.text.lower()
    assert not owner.get("/api/records").json()


def test_hidden_literal_and_field_metadata_survive_a_restart(owner, monkeypatch):
    hidden = "password=do-not-rewrite"
    secret = secrets.token_urlsafe(24)
    prompts = []

    async def provider(**kwargs):
        prompts.append(kwargs["user_prompt"])
        return json.dumps({
            "notes": "otpauth://totp/test?secret=JBSWY3DPEHPK3PXP",
            "fields": [
                {"key": "location", "label": secret, "value": "eu", "section": hidden},
                {"key": "host", "label": "Password", "value": "untrusted"},
            ],
        })

    monkeypatch.setattr(ai_service, "_chat_completion", provider)
    with SessionLocal() as db:
        db.add(ProviderConfig(base_url="https://example.invalid", api_key="test"))
        db.commit()
    payload = {
        "name": "warehouse",
        "primary_secret": secret, "allow_ai": True, "permissions": {"ai_access": "metadata"},
        "fields": [{"key": "dr", "label": hidden, "value": hidden, "hidden": True, "section": secret}],
    }
    item = owner.post("/api/records", json=payload).json()
    assert prompts and hidden not in str(prompts)
    assert "untrusted" not in str(item) and "JBSWY3DPEHPK3PXP" not in str(item)
    with TestClient(app, headers=owner.headers) as restarted:
        detail = restarted.get("/api/records/" + item["id"]).json()
        fields = {field["key"]: field for field in detail["fields"]}
        assert fields["dr"].pop("value") == hidden
        assert hidden not in str(fields) and secret not in str(fields)
        with SessionLocal() as db:
            row = db.get(VaultRecord, item["id"])
            assert hidden not in str(vars(row)) and secret not in str(vars(row))
        prompts.clear()
        for query in ("warehouse " + hidden, "warehouse " + secret, "warehouse Billing2026!Db",
                      "warehouse otpauth://totp/example?secret=JBSWY3DPEHPK3PXP"):
            assert restarted.post("/api/search", json={"query": query, "allow_ai": True}).json()["results"]
        assert not prompts
