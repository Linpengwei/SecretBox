from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .access import AccessMiddleware, validate_access
from .ai import ai_service
from .audit import event_view, list_events, log_event
from .audit import stats as audit_stats
from .config import settings
from .database import engine, get_db
from .hardening import (
    MAX_REQUEST_BYTES,
    BodySizeLimitMiddleware,
    SecurityHeadersMiddleware,
    assert_production_keys,
    assert_safe_upstream_url,
    audit_ingest_rate_limit,
    dashboard_content_security_policy,
    gateway_rate_limit,
)
from .maintenance import initialize_storage
from .models import ProviderConfig, VaultRecord
from .risk import audit_vault, organization_report, password_strength
from .schemas import (
    AIGatewayStatusView,
    AuditEventIngest,
    ProviderSettingsPayload,
    ProviderSettingsView,
    RecordPermissionsPayload,
    SearchRequest,
    SearchResponse,
    TOTPPayload,
    VaultFieldPayload,
    VaultItemCreateRequest,
    VaultItemView,
    fields_from_json,
)
from .security import (
    decrypt_password,
    decrypt_totp,
    encrypt_totp,
    protect_password,
    query_fingerprint,
    scrub_totp_uris,
)

logger = logging.getLogger("secretbox.server")

_DASHBOARD_HTML = (Path(__file__).resolve().parent / "static" / "dashboard.html").read_text(encoding="utf-8")


@asynccontextmanager
async def lifespan(_: FastAPI) -> None:
    # Fail fast on the development keys before any table is touched.
    assert_production_keys()
    validate_access()
    initialize_storage()
    logger.info("SecretBox server ready")
    yield


app = FastAPI(title="SecretBox Server", version="0.4.0", lifespan=lifespan)
app.add_middleware(BodySizeLimitMiddleware, max_bytes=MAX_REQUEST_BYTES)
app.add_middleware(AccessMiddleware)
if settings.cors_origins:
    # No wildcard: with `allow_origins=["*"]` any web page the operator opens
    # could read this server's responses (search returns plaintext) through
    # the browser. Cross-origin callers must be listed explicitly.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-SecretBox-Actor"],
    )
app.add_middleware(
    SecurityHeadersMiddleware,
    headers={
        "Content-Security-Policy": dashboard_content_security_policy(_DASHBOARD_HTML),
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
    },
)


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    # Pydantic includes the original input, even for secrets and invalid JSON.
    return JSONResponse(status_code=422, content={"detail": "Invalid request. Check the fields and their formats."})


@app.get("/ready")
def ready() -> dict[str, str]:
    try:
        with engine.connect() as connection:
            connection.execute(select(VaultRecord.id).limit(1)).close()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Storage unavailable.") from None
    return {"status": "ready"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/dashboard")


@app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
def dashboard() -> HTMLResponse:
    html = _DASHBOARD_HTML
    if settings.allow_dev_defaults and not settings.api_token:
        html = html.replace('data-development="false"', 'data-development="true"')
    return HTMLResponse(html)


@app.get("/api/session")
def session_status() -> dict[str, str]:
    """Verify an owner connection without fetching vault contents."""
    return {"access": "owner" if settings.api_token else "development"}


# ---------------------------------------------------------------------------
# AI gateway: clients (and the macOS/iOS app's "use server AI" option) send
# OpenAI-compatible chat requests here; the server attaches its own upstream
# key and forwards. The client never sees the provider key.
# ---------------------------------------------------------------------------


@app.get("/api/ai/status", response_model=AIGatewayStatusView)
def ai_status(db: Session = Depends(get_db)) -> AIGatewayStatusView:
    provider = db.get(ProviderConfig, 1)
    if provider is None:
        return AIGatewayStatusView(enabled=False)
    return AIGatewayStatusView(enabled=True, model=provider.model, base_url=provider.base_url)


@app.post("/ai/v1/chat/completions", dependencies=[Depends(gateway_rate_limit)])
async def ai_gateway_chat_completions(request: Request, db: Session = Depends(get_db)) -> dict:
    actor = (request.headers.get("x-secretbox-actor") or "client")[:255]
    provider = db.get(ProviderConfig, 1)
    if provider is None:
        log_event(
            db, action="ai_chat", actor=actor, actor_type="client", allowed=False,
            detail={"reason": "gateway not configured"},
        )
        raise HTTPException(
            status_code=503,
            detail="AI gateway is not configured. Set the provider via PUT /api/provider or the dashboard AI tab.",
        )
    # Belt and braces: the row was validated when it was stored, but a row
    # written by hand must not turn into a request to a metadata service.
    try:
        assert_safe_upstream_url(provider.base_url, resolve=False)
    except ValueError as error:
        log_event(
            db, action="ai_chat", actor=actor, actor_type="client", allowed=False,
            detail={"reason": "unsafe upstream", "error_type": "UnsafeUpstream"},
        )
        raise HTTPException(status_code=502, detail=str(error)) from error

    try:
        body = await request.json()
    except Exception:
        # A malformed body is the client's error; the parser traceback is noise.
        raise HTTPException(status_code=400, detail="Request body must be JSON.") from None
    if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
        raise HTTPException(status_code=400, detail="OpenAI-compatible body with a `messages` array is required.")
    if body.get("stream"):
        raise HTTPException(status_code=400, detail="Streaming is not supported by the gateway; send stream=false.")
    # The server-configured model is enforced for every forwarded call —
    # clients cannot pick an arbitrary (or costlier) upstream model.
    forwarded_body = {**body, "model": provider.model}

    try:
        result = await ai_service.forward_chat_completion(provider=provider, payload=forwarded_body)
    except httpx.HTTPStatusError as error:
        log_event(
            db, action="ai_chat", actor=actor, actor_type="client", allowed=False,
            detail={"reason": "upstream error", "status": error.response.status_code},
        )
        raise HTTPException(status_code=502, detail=f"Upstream AI provider returned {error.response.status_code}.") from error
    except httpx.HTTPError as error:
        log_event(
            db, action="ai_chat", actor=actor, actor_type="client", allowed=False,
            detail={"reason": "upstream unreachable", "error_type": type(error).__name__},
        )
        raise HTTPException(status_code=504, detail="Upstream AI provider could not be reached.") from error
    except ValueError:
        log_event(db, action="ai_chat", actor=actor, actor_type="client", allowed=False,
                  detail={"reason": "invalid upstream response"})
        raise HTTPException(status_code=502, detail="Invalid response from upstream AI provider.") from None

    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    log_event(
        db, action="ai_chat", actor=actor, actor_type="client", allowed=True,
        detail={
            "model": provider.model,
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
        },
    )
    return result


# ---------------------------------------------------------------------------
# Audit trail. `POST /api/audit` is the ingest point for agent-side tools
# (e.g. the MCP server reporting every tool call); the GETs power the
# dashboard's Agent Audit tab.
# ---------------------------------------------------------------------------


@app.get("/api/audit")
def list_audit_events(
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None),
    actor_type: str | None = Query(default=None),
    allowed: bool | None = Query(default=None),
) -> dict:
    events = list_events(db, limit=limit, offset=offset, action=action, actor_type=actor_type, allowed=allowed)
    return {
        "events": [event_view(event) for event in events],
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/audit/stats")
def audit_stats_endpoint(db: Session = Depends(get_db)) -> dict:
    return audit_stats(db)


@app.post("/api/audit", status_code=202, dependencies=[Depends(audit_ingest_rate_limit)])
def ingest_audit_event(payload: AuditEventIngest, db: Session = Depends(get_db)) -> dict:
    event = log_event(
        db,
        action=payload.action,
        actor=payload.actor,
        actor_type=payload.actor_type,
        record_id=payload.record_id,
        allowed=payload.allowed,
        detail=payload.detail,
        occurred_at=payload.occurred_at,
    )
    return {"accepted": True, "id": event.id}


# ---------------------------------------------------------------------------
# Dashboard data endpoints (overview / security review / organization).
# ---------------------------------------------------------------------------


@app.get("/api/dashboard/overview")
def dashboard_overview(db: Session = Depends(get_db)) -> dict:
    records = list(db.scalars(active_records()))
    provider = db.get(ProviderConfig, 1)
    organization = organization_report(records)
    return {
        "records": {
            "total": len(records),
            "by_type": organization["by_type"],
            "by_template": organization["by_template"],
            "top_tags": organization["top_tags"],
            "totp_enabled": sum(1 for record in records if record.totp_encrypted),
            "duplicates": len(organization["duplicate_titles"]),
        },
        "ai": {
            "configured": provider is not None,
            "model": provider.model if provider else None,
        },
        "audit_stats": audit_stats(db),
    }


@app.get("/api/dashboard/security")
def dashboard_security(db: Session = Depends(get_db)) -> dict:
    records = list(db.scalars(active_records()))
    report = audit_vault(records)
    report.pop("records", None)  # the per-record table lives on the records tab
    return report


@app.get("/api/dashboard/organization")
def dashboard_organization(db: Session = Depends(get_db)) -> dict:
    records = list(db.scalars(active_records()))
    return organization_report(records)


# ---------------------------------------------------------------------------
# Records inventory + per-record permission matrix management (dashboard).
# ---------------------------------------------------------------------------


def active_records():
    return select(VaultRecord).where(VaultRecord.deleted_at.is_(None))


def active_record(db: Session, record_id: str, *, writing: bool = False) -> VaultRecord:
    record = db.scalar(active_records().where(VaultRecord.id == record_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")
    if writing and record.permissions_json and json.loads(record.permissions_json).get("read_only"):
        raise HTTPException(status_code=409, detail="This record is read-only.")
    return record


@app.get("/api/records/{record_id}", response_model=VaultItemView)
def get_record(record_id: str, db: Session = Depends(get_db)) -> VaultItemView:
    record = active_record(db, record_id)
    view = build_item_view(record, include_secret=True)
    log_event(db, action="record_open", actor="api", record_id=record_id)
    return view


@app.delete("/api/records/{record_id}")
def trash_record(record_id: str, db: Session = Depends(get_db)) -> dict:
    record = active_record(db, record_id, writing=True)
    record.deleted_at = datetime.now(timezone.utc)
    log_event(db, action="record_trash", actor="api", record_id=record_id)
    return {"deleted": True}


@app.get("/api/trash")
def list_trash(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(
        select(VaultRecord.id, VaultRecord.title, VaultRecord.deleted_at)
        .where(VaultRecord.deleted_at.is_not(None)).order_by(VaultRecord.deleted_at.desc())
    )
    return [
        {"id": key, "name": name, "deleted_at": deleted_at.replace(tzinfo=timezone.utc)}
        for key, name, deleted_at in rows
    ]


@app.post("/api/trash/{record_id}/restore")
def restore_record(record_id: str, db: Session = Depends(get_db)) -> dict:
    record = db.get(VaultRecord, record_id)
    if record is None or record.deleted_at is None:
        raise HTTPException(status_code=404, detail="Record not found in Trash.")
    record.deleted_at = None
    log_event(db, action="record_restore", actor="api", record_id=record_id)
    return {"restored": True}


@app.get("/api/records")
def list_records(include_strength: bool = True, db: Session = Depends(get_db)) -> list[dict]:
    records = db.scalars(active_records().order_by(VaultRecord.updated_at.desc(), VaultRecord.id)).all()
    if not include_strength:
        return [build_item_view(record).model_dump(mode="json") for record in records]
    fingerprint_counts: dict[str, int] = {}
    for record in records:
        fingerprint_counts[record.password_fingerprint] = fingerprint_counts.get(record.password_fingerprint, 0) + 1
    items: list[dict] = []
    for record in records:
        view = build_item_view(record, include_secret=False)
        try:
            password = decrypt_password(record.encrypted_password)
            strength = password_strength(password).as_dict() if password else {
                "score": None, "label": "no password", "reasons": [],
            }
        except Exception:
            strength = {"score": None, "label": "unknown", "reasons": ["could not be decrypted with the current key"]}
        strength["reused"] = strength["score"] is not None and fingerprint_counts.get(record.password_fingerprint, 1) > 1
        items.append(
            {
                **view.model_dump(mode="json"),
                "totp_enabled": bool(record.totp_encrypted),
                "updated_at": record.updated_at,
                "strength": strength,
            }
        )
    return items


@app.put("/api/records/{record_id}/permissions", response_model=VaultItemView)
def update_record_permissions(
    record_id: str,
    payload: RecordPermissionsPayload,
    db: Session = Depends(get_db),
) -> VaultItemView:
    record = active_record(db, record_id)
    record.permissions_json = json.dumps(payload.model_dump(mode="json"))
    db.commit()
    db.refresh(record)
    log_event(
        db,
        action="permissions_update",
        actor_type="dashboard",
        actor="dashboard",
        record_id=record.id,
        detail={
            "ai_access": payload.ai_access,
            "read_only": payload.read_only,
            "hide_secret": payload.hide_secret,
            "require_reauth": payload.require_reauth,
        },
    )
    return build_item_view(record)


@app.get("/api/provider", response_model=ProviderSettingsView)
def get_provider(db: Session = Depends(get_db)) -> ProviderSettingsView:
    provider = db.get(ProviderConfig, 1)
    if provider is None:
        return ProviderSettingsView(configured=False)
    return ProviderSettingsView(configured=True, base_url=provider.base_url, model=provider.model)


@app.delete("/api/provider", response_model=ProviderSettingsView)
def remove_provider(db: Session = Depends(get_db)) -> ProviderSettingsView:
    """Stop future provider requests. Revocation at the provider is separate."""
    provider = db.get(ProviderConfig, 1)
    if provider is not None:
        db.delete(provider)
        db.commit()
        log_event(db, action="provider_remove", actor="api", allowed=True)
    return ProviderSettingsView(configured=False)


@app.put("/api/provider", response_model=ProviderSettingsView)
def put_provider(payload: ProviderSettingsPayload, db: Session = Depends(get_db)) -> ProviderSettingsView:
    if not payload.api_key.strip() or not payload.model.strip():
        raise HTTPException(status_code=422, detail="A provider key and model are required.")
    # The base URL is stored and later requested with the API key attached;
    # refuse anything that is not a plausible model endpoint before storing.
    try:
        assert_safe_upstream_url(payload.base_url)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    provider = db.get(ProviderConfig, 1)
    if provider is None:
        provider = ProviderConfig(id=1, base_url=payload.base_url, api_key=payload.api_key, model=payload.model)
        db.add(provider)
    else:
        provider.base_url = payload.base_url
        provider.api_key = payload.api_key
        provider.model = payload.model
    db.commit()
    log_event(db, action="provider_update", actor="api", allowed=True, detail={"model": provider.model})
    return ProviderSettingsView(configured=True, base_url=provider.base_url, model=provider.model)


@app.post("/api/records", response_model=VaultItemView)
async def create_record(payload: VaultItemCreateRequest, db: Session = Depends(get_db)) -> VaultItemView:
    return await _save_record(db, payload, VaultRecord(), creating=True)


@app.put("/api/records/{record_id}", response_model=VaultItemView)
async def update_record(record_id: str, payload: VaultItemCreateRequest, db: Session = Depends(get_db)) -> VaultItemView:
    record = active_record(db, record_id, writing=True)
    return await _save_record(db, payload, record, creating=False)


def _preserve_omitted_metadata(payload: VaultItemCreateRequest, record: VaultRecord) -> VaultItemCreateRequest:
    """A password rotation must not discard a hidden field or reset the title."""
    supplied = payload.model_fields_set
    current = {
        "name": record.title, "notes": record.description,
        "item_type": record.record_type, "tags": json.loads(record.tags),
    }
    if "fields" not in supplied or "template_type" not in supplied:
        current["template_type"], current["fields"] = record.read_fields()
    return payload.model_copy(update={key: value for key, value in current.items() if key not in supplied})


async def _save_record(
    db: Session, payload: VaultItemCreateRequest, record: VaultRecord, *, creating: bool,
) -> VaultItemView:
    # Route Key URIs before parsing, including pastes consisting of a URI alone.
    text, embedded = scrub_totp_uris(payload.pasted_text or "")
    explicit, primary_uri = scrub_totp_uris(payload.primary_secret or "")
    uri_count = sum(value.lower().count("otpauth://") for value in (payload.pasted_text or "", payload.primary_secret or ""))
    if uri_count and (uri_count != 1 or payload.totp or payload.remove_totp or not (embedded or primary_uri)):
        raise HTTPException(status_code=400, detail="Provide a single valid two-step verification URI.")
    if payload.remove_totp and payload.totp:
        raise HTTPException(status_code=400, detail="Cannot add and remove verification at the same time.")
    totp = payload.totp.model_dump(mode="json") if payload.totp else (embedded or primary_uri)
    if not totp and not payload.remove_totp and record.totp_encrypted:
        totp = decrypt_totp(record.totp_encrypted)
    seed = str(totp["secret"]) if totp else None
    if payload.remove_primary_secret and (creating or not totp or payload.primary_secret or payload.pasted_text):
        raise HTTPException(status_code=400, detail="To remove a password, retain verification and omit the password and paste.")
    if not creating and not payload.pasted_text:
        payload = _preserve_omitted_metadata(payload, record)
    # Only the dedicated TOTP field and the two capture inputs can carry
    # setup data. Reject misplaced URIs before metadata reaches storage.
    metadata = payload.model_dump_json(exclude={"totp", "pasted_text", "primary_secret"}).lower()
    if "otpauth://" in metadata or (seed and seed.lower().rstrip("=") in metadata):
        raise HTTPException(status_code=400, detail="Use the two-step verification field for setup keys.")
    if seed and seed.lower().rstrip("=") in text.lower():
        raise HTTPException(status_code=400, detail="Remove the duplicate setup key from the paste.")
    parsed = ai_service.parse_pasted_secret(text)
    existing = "" if creating else decrypt_password(record.encrypted_password)
    secret = "" if payload.remove_primary_secret else (explicit or parsed.primary_secret or existing)
    if seed and seed.lower().rstrip("=") in secret.lower():
        raise HTTPException(status_code=400, detail="Keep the two-step verification seed separate from the password.")
    if not secret and not totp:
        raise HTTPException(status_code=400, detail="Provide a password, secret or two-step verification setup key.")
    merged = ai_service._merge_fields(parsed.fields, payload.fields)
    fields = ai_service.sanitize_fields(merged, secret, seed)
    if payload.permissions is not None:
        record.permissions_json = payload.permissions.model_dump_json()
    provider = db.get(ProviderConfig, 1) if payload.allow_ai and record.allows_ai_metadata else None
    enriched = await ai_service.enrich_item(
        provider=provider,
        item_type=payload.item_type if payload.fields or payload.template_type or payload.name else parsed.item_type,
        template_type=payload.template_type or parsed.template_type,
        name=payload.name or parsed.name,
        primary_secret=secret,
        notes=payload.notes or parsed.notes,
        tags=payload.tags or parsed.tags,
        fields=fields,
        totp_seed=seed,
    )

    record.record_type = enriched.item_type
    record.title = enriched.name
    record.username = field_value(enriched.fields, "username")
    record.description = enriched.notes
    record.tags = json.dumps(enriched.tags, ensure_ascii=False)
    record.set_fields(enriched.template_type, enriched.fields)
    if creating or secret != existing:
        # Empty string is a sentinel for TOTP-only records. Never use the seed
        # as a password, verifier or search fingerprint.
        protected = protect_password(secret)
        record.encrypted_password = protected.encrypted_password
        record.password_hash = protected.password_hash
        record.password_fingerprint = protected.password_fingerprint
    record.totp_encrypted = encrypt_totp(totp) if totp else None
    db.add(record)
    db.flush()
    log_event(
        db, action="record_create" if creating else "record_update", actor="api",
        record_id=record.id, detail={"item_type": record.record_type, "title": record.title},
    )
    return build_item_view(record, include_secret=True)


@app.post("/api/search", response_model=SearchResponse)
async def search_records(payload: SearchRequest, db: Session = Depends(get_db)) -> SearchResponse:
    fingerprint = query_fingerprint(payload.query)
    exact_matches = list(db.scalars(active_records().where(VaultRecord.password_fingerprint == fingerprint).limit(payload.limit)))
    if exact_matches:
        # The query text is deliberately absent from the audit detail: in this
        # branch the query IS the plaintext password.
        log_event(
            db, action="search", actor="api",
            detail={"mode": "exact_fingerprint", "results": len(exact_matches)},
        )
        return SearchResponse(
            results=[
                build_item_view(match, include_secret=payload.include_secrets, match_reason="exact secret fingerprint match")
                for match in exact_matches
            ]
        )

    # Even a simple password from a trashed record is not a semantic
    # query. It must not be passed to a provider or match unrelated items.
    if db.scalar(select(VaultRecord.id).where(VaultRecord.password_fingerprint == fingerprint).limit(1)):
        log_event(db, action="search", actor="api", detail={"mode": "exact_fingerprint", "results": 0})
        return SearchResponse(results=[])

    # Only the exact-match path needs to support opaque, very long inputs.
    # SQLite limits LIKE patterns, and whitespace alone matches JSON syntax.
    query = payload.query.strip()
    if not query or len(query) > 4096:
        log_event(db, action="search", actor="api", detail={"mode": "semantic", "results": 0})
        return SearchResponse(results=[])

    # `%` and `_` are LIKE wildcards: unescaped, a query of "%" would match the
    # whole vault. They only ever match themselves.
    searchable_columns = (
        VaultRecord.description,
        VaultRecord.title,
        VaultRecord.record_type,
        VaultRecord.username,
        VaultRecord.tags,
        VaultRecord.fields_json,
    )
    # Recall the whole phrase first so common search terms cannot crowd
    # out a more specific match. The second pass allows natural language.
    term_groups = [[query.lower()]]
    if tokens := ai_service.query_tokens(query):
        term_groups.append(tokens)
    candidates: list[VaultRecord] = []
    seen_ids: set[str] = set()
    # SQL narrows the scan. Confirm matches against the actual values before
    # selecting up to 200 candidates per pass. JSON keys like "hidden" and
    # "value_type" must not match every record or reach the provider.
    for terms in term_groups:
        statement = active_records().where(or_(*(
            column.ilike(f"%{_escape_like(token)}%", escape="\\")
            for token in terms for column in searchable_columns
        )))
        matches = 0
        for record in db.scalars(statement.execution_options(yield_per=64)):
            if record.id in seen_ids:
                continue
            document = ai_service.search_document(record)
            if not any(term in part for term in terms for part in document):
                continue
            seen_ids.add(record.id)
            candidates.append(record)
            matches += 1
            if matches == 200:
                break
    if not candidates:
        # Nothing matched. There is deliberately no "return something anyway"
        # fallback: results carry plaintext, so an unrelated record must never
        # be handed out for a query that did not match it.
        log_event(db, action="search", actor="api", detail={"mode": "semantic", "results": 0})
        return SearchResponse(results=[])
    provider = db.get(ProviderConfig, 1) if payload.allow_ai else None
    ranked = await ai_service.rerank_candidates(provider=provider, query=payload.query, candidates=candidates)
    candidates_by_id = {candidate.id: candidate for candidate in candidates}
    ordered_results = []
    for record_id, reason in ranked:
        candidate = candidates_by_id.get(record_id)
        if candidate is None:
            continue
        ordered_results.append(build_item_view(candidate, include_secret=payload.include_secrets, match_reason=reason))
        if len(ordered_results) >= payload.limit:
            break
    log_event(
        db, action="search", actor="api",
        detail={"mode": "semantic", "results": len(ordered_results)},
    )
    return SearchResponse(results=ordered_results)


def _escape_like(text: str) -> str:
    """Escape SQL LIKE wildcards (and the escape character) so user input can
    only match itself."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_item_view(
    record: VaultRecord,
    *,
    include_secret: bool = False,
    match_reason: str | None = None,
) -> VaultItemView:
    template_type, fields = record.read_fields() if include_secret else fields_from_json(record.fields_json)
    totp = None
    if include_secret and record.totp_encrypted:
        totp_data = decrypt_totp(record.totp_encrypted)
        if totp_data is not None:
            totp = TOTPPayload(**totp_data)
    permissions = None
    if record.permissions_json:
        try:
            permissions = RecordPermissionsPayload(**json.loads(record.permissions_json))
        except Exception:
            permissions = None
    if not include_secret:
        # Inventory and permission updates are metadata-only views.
        fields = [field for field in fields if not field.hidden and field.key != "source_excerpt"]
    return VaultItemView(
        id=record.id,
        item_type=record.record_type,
        template_type=template_type,
        name=record.title,
        subtitle=field_value(fields, "username") or field_value(fields, "host") or field_value(fields, "service"),
        notes=record.description,
        tags=json.loads(record.tags or "[]"),
        fields=fields,
        primary_secret=(decrypt_password(record.encrypted_password) or None) if include_secret else None,
        totp=totp,
        permissions=permissions,
        created_at=record.created_at,
        match_reason=match_reason,
    )


def field_value(fields: list[VaultFieldPayload], key: str) -> str | None:
    for field in fields:
        if not field.hidden and (field.key == key or field.semantic == key):
            return field.value or None
    return None
