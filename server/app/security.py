from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlparse

from argon2 import PasswordHasher
from cryptography.fernet import Fernet

from .config import settings
from .schemas import TOTPPayload

password_hasher = PasswordHasher()
fernet = Fernet(settings.encryption_key.encode("utf-8"))

# otpauth:// Key URIs carry the TOTP seed in clear; any occurrence in pasted
# text must be routed to the encrypted column, never into AI context.
_TOTP_URI_PATTERN = re.compile(r"otpauth://\S+", re.IGNORECASE)


@dataclass(slots=True)
class ProtectedSecret:
    encrypted_password: str
    password_hash: str
    password_fingerprint: str


def protect_password(password: str) -> ProtectedSecret:
    password_hash = password_hasher.hash(password)
    password_fingerprint = query_fingerprint(password)
    encrypted_password = encrypt_text(password)
    return ProtectedSecret(
        encrypted_password=encrypted_password,
        password_hash=password_hash,
        password_fingerprint=password_fingerprint,
    )


def encrypt_text(plaintext: str) -> str:
    return fernet.encrypt(plaintext.encode()).decode("ascii")


def decrypt_text(ciphertext: str) -> str:
    return fernet.decrypt(ciphertext.encode("ascii")).decode()


def decrypt_password(encrypted_password: str) -> str:
    return decrypt_text(encrypted_password)


def query_fingerprint(query: str) -> str:
    return hmac.new(
        settings.fingerprint_key.encode("utf-8"),
        query.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def encrypt_totp(payload: dict[str, object]) -> str:
    """Fernet-encrypt a TOTP payload dict for the `totp_encrypted` column."""
    return encrypt_text(json.dumps(payload))


def decrypt_totp(encrypted: str) -> dict[str, object] | None:
    try:
        return json.loads(decrypt_text(encrypted))
    except Exception:
        return None


def scrub_totp_uris(text: str) -> tuple[str, dict[str, object] | None]:
    """Strip every `otpauth://` Key URI from `text` so the seed cannot leak
    into stored notes/fields or the AI service. Returns the scrubbed text and
    (only for the first URI) a normalized payload dict ready for
    `encrypt_totp`; unparsable URIs are still removed from the text.
    """
    match = _TOTP_URI_PATTERN.search(text)
    if match is None:
        return text, None

    scrubbed = _TOTP_URI_PATTERN.sub("", text).strip()
    return scrubbed, parse_totp_uri(match.group(0))


def parse_totp_uri(uri: str) -> dict[str, object] | None:
    """Parse a `otpauth://totp/...` Key URI into a TOTP payload dict.
    Counter-based hotp URIs and anything without a valid base32 secret are
    rejected (None)."""
    try:
        parsed = urlparse(uri)
    except ValueError:
        return None
    if parsed.scheme.lower() != "otpauth" or parsed.netloc.lower() != "totp" or parsed.fragment:
        return None

    label = unquote(parsed.path.lstrip("/"))
    issuer: str | None = None
    account: str | None = None
    if label:
        if ":" in label:
            issuer, _, account = label.partition(":")
            issuer = issuer or None
            account = account or None
        else:
            account = label

    # Match the Apple client. Do not guess a different algorithm or period
    # for a malformed URI, or accept two conflicting setup keys.
    params = {}
    try:
        for key, value in parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=64):
            key = key.lower()
            if key not in {"secret", "issuer", "algorithm", "period", "digits"}:
                continue
            if key in params:
                return None
            params[key] = value
        return TOTPPayload(
            secret=params.get("secret", ""),
            issuer=params.get("issuer") or issuer,
            account=account,
            digits=int(params.get("digits", "6")),
            period=int(params.get("period", "30")),
            algorithm=params.get("algorithm", "SHA1").upper(),
        ).model_dump(mode="json")
    except ValueError:
        return None
