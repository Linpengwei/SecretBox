"""Re-key a staged copy from the original, public Compose defaults."""
from __future__ import annotations

import hmac
import sqlite3

from cryptography.fernet import Fernet

from .config import OLD_COMPOSE_ENCRYPTION_KEY, OLD_COMPOSE_FINGERPRINT_KEY
from .security import encrypt_text, query_fingerprint
from .storage import StorageError


def rekey_legacy_database(db: sqlite3.Connection) -> None:
    columns = {row[1] for row in db.execute("PRAGMA table_info(vault_records)")}
    if "hidden_fields_encrypted" in columns or db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='secretbox_instance'"
    ).fetchone():
        raise StorageError("This is not a legacy database. Use restore with its original key export.")
    cipher = Fernet(OLD_COMPOSE_ENCRYPTION_KEY.encode())
    seed_column = "totp_encrypted" if "totp_encrypted" in columns else "NULL"
    with db:
        for row_id, ciphertext, fingerprint, totp in db.execute(
            f"SELECT id, encrypted_password, password_fingerprint, {seed_column} FROM vault_records"
        ):
            plaintext = cipher.decrypt(ciphertext.encode())
            expected = hmac.new(OLD_COMPOSE_FINGERPRINT_KEY.encode(), plaintext, "sha256").hexdigest()
            if not hmac.compare_digest(expected, fingerprint):
                raise StorageError("Legacy keys do not match. The source has not been changed.")
            value = plaintext.decode()
            db.execute(
                "UPDATE vault_records SET encrypted_password=?, password_fingerprint=? WHERE id=?",
                (encrypt_text(value), query_fingerprint(value), row_id),
            )
            if totp:
                db.execute(
                    "UPDATE vault_records SET totp_encrypted=? WHERE id=?",
                    (encrypt_text(cipher.decrypt(totp.encode()).decode()), row_id),
                )
