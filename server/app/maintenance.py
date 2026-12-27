"""Transactional upgrades and validation for startup and offline restore."""
from __future__ import annotations

import json
import logging
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from .ai import ai_service
from .database import Base, SessionLocal, engine, migrate_sqlite
from .models import ProviderConfig, VaultRecord
from .schemas import RecordPermissionsPayload, TOTPPayload
from .security import decrypt_password, decrypt_text, query_fingerprint

logger = logging.getLogger("secretbox.maintenance")


def initialize_storage() -> None:
    try:
        with engine.begin() as connection:
            if connection.dialect.name == "sqlite":
                # Python sqlite3 does not start transactions for DDL by
                # default. A wrong key must roll back schema changes too.
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            Base.metadata.create_all(bind=connection)
            migrate_sqlite(connection)
            with Session(bind=connection) as session:
                rescrub_stored_fields(session)
    except Exception:
        # Validation errors may contain input values or SQL parameters.
        raise RuntimeError(
            "Vault could not be opened. Check storage, database version and both original keys. "
            "No migration was committed."
        ) from None


def rescrub_stored_fields(session: Session | None = None) -> int:
    """Upgrade legacy fields, preserving user notes and record age. Verify
    all encrypted values and fingerprints before committing any changes.
    """
    if session is None:
        with SessionLocal() as owned:
            return rescrub_stored_fields(owned)

    for provider in session.scalars(select(ProviderConfig)):
        provider.migrate_api_key()
    changed = 0
    for record in session.scalars(select(VaultRecord)):
        secret = decrypt_password(record.encrypted_password)
        if not secrets.compare_digest(query_fingerprint(secret), record.password_fingerprint):
            raise ValueError("Invalid fingerprint")
        seed = None
        if record.totp_encrypted:
            seed = TOTPPayload.model_validate_json(decrypt_text(record.totp_encrypted)).secret
        if record.permissions_json:
            RecordPermissionsPayload.model_validate_json(record.permissions_json)
        template, fields = record.read_fields()
        cleaned = ai_service.sanitize_fields(fields, secret, seed)
        legacy = "fields" not in json.loads(record.fields_json or "{}")
        unprotected = not record.hidden_fields_encrypted and any(field.hidden for field in fields)
        # Old JSON used ASCII escapes, so a Chinese tag or field did
        # not reach SQL LIKE even when the visible value matched the query.
        normalized = False
        for attribute in ("tags", "fields_json"):
            raw = getattr(record, attribute)
            if raw and "\\u" in raw:
                value = json.dumps(json.loads(raw), ensure_ascii=False)
                if value != raw:
                    setattr(record, attribute, value)
                    normalized = True
        if cleaned != fields or legacy or unprotected:
            record.set_fields(template, cleaned)
        elif not normalized:
            continue
        if any(f.hidden and record.username == f.value for f in cleaned):
            record.username = None
        # SQLAlchemy's onupdate would otherwise reset the age for risk reports.
        if record.updated_at is not None:
            flag_modified(record, "updated_at")
        changed += 1
    session.commit()
    if changed:
        logger.info("Upgraded fields on %d vault record(s).", changed)
    return changed
