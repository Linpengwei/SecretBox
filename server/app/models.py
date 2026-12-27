from __future__ import annotations

import json
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .schemas import VaultFieldPayload, fields_from_json
from .security import decrypt_text, encrypt_text

_PROVIDER_PREFIX = "secretbox:fernet:1:"


class AuditEvent(Base):
    """Server-side audit trail for vault access and AI usage.

    Actors: MCP/AI agents (`actor_type="agent"`), native clients
    (`actor_type="client"`), dashboard edits (`actor_type="dashboard"`), and
    the server itself (`actor_type="server"`). Detail payloads are scrubbed by
    `app.audit.safe_detail` before storage — search queries (which may BE a
    password in exact-match mode) and any secret-shaped key never land here.
    """

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    actor_type: Mapped[str] = mapped_column(String(32), default="server", index=True)
    actor: Mapped[str] = mapped_column(String(255), default="server")
    action: Mapped[str] = mapped_column(String(64), index=True)
    record_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    allowed: Mapped[bool] = mapped_column(Boolean, default=True)
    detail_json: Mapped[str] = mapped_column(Text, default="{}")


class ProviderConfig(Base):
    __tablename__ = "provider_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    base_url: Mapped[str] = mapped_column(String(500))
    stored_api_key: Mapped[str] = mapped_column("api_key", Text)
    model: Mapped[str] = mapped_column(String(200), default="gpt-4o-mini")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    @property
    def api_key(self) -> str:
        if not self.stored_api_key.startswith(_PROVIDER_PREFIX):
            raise ValueError("Unmigrated provider key")
        return decrypt_text(self.stored_api_key[len(_PROVIDER_PREFIX):])

    @api_key.setter
    def api_key(self, value: str) -> None:
        self.stored_api_key = _PROVIDER_PREFIX + encrypt_text(value)

    def migrate_api_key(self) -> None:
        if not self.stored_api_key.startswith(_PROVIDER_PREFIX):
            self.api_key = self.stored_api_key
        else:
            # Check the configured key on startup, even in an empty vault.
            _ = self.api_key


class VaultRecord(Base):
    __tablename__ = "vault_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    record_type: Mapped[str] = mapped_column(String(50), index=True)
    title: Mapped[str] = mapped_column(String(255))
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str] = mapped_column(Text)
    tags: Mapped[str] = mapped_column(Text, default="[]")
    fields_json: Mapped[str] = mapped_column(Text, default="{}")
    # Keep ciphertext outside the JSON searched with SQL LIKE. A random
    # ciphertext substring must never cause a record to be returned.
    hidden_fields_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    encrypted_password: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    password_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    # TOTP seed for the record's verification codes — Fernet ciphertext of a
    # JSON payload (secret/issuer/account/digits/period/algorithm). Nullable:
    # records without two-step verification store nothing here. Server-side
    # hash/fingerprint are deliberately omitted: the server never verifies
    # TOTP codes and never searches by seed.
    totp_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Permission matrix (read-only/hide-secret/re-auth/AI access level) —
    # the API enforces write protection and provider access. The device
    # enforces display and re-authentication. The owner can change permissions.
    permissions_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    @property
    def allows_ai_metadata(self) -> bool:
        if self.permissions_json is None:
            return False
        return json.loads(self.permissions_json).get("ai_access") in {"metadata", "metadata_and_tools"}

    def set_fields(self, template: str | None, fields: list[VaultFieldPayload]) -> None:
        metadata = []
        hidden = []
        for field in fields:
            data = field.model_dump(mode="json")
            if field.hidden:
                hidden.append([field.key, data.pop("value")])
            metadata.append(data)
        self.fields_json = json.dumps({"template_type": template, "fields": metadata}, ensure_ascii=False)
        self.hidden_fields_encrypted = encrypt_text(json.dumps(hidden)) if hidden else None

    def read_fields(self) -> tuple[str | None, list[VaultFieldPayload]]:
        template, fields = fields_from_json(self.fields_json)
        if self.hidden_fields_encrypted:
            values = json.loads(decrypt_text(self.hidden_fields_encrypted))
            for field, (key, value) in zip((f for f in fields if f.hidden), values, strict=True):
                if key != field.key or not isinstance(value, str):
                    raise ValueError("Invalid hidden field mapping")
                field.value = value
        return template, fields
