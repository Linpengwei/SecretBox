"""Exercise the operator CLI as separate processes, never with the user's home."""
from __future__ import annotations

import hmac
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from app.config import OLD_COMPOSE_ENCRYPTION_KEY, OLD_COMPOSE_FINGERPRINT_KEY
from app.storage import KEYS, TOKENS
from cryptography.fernet import Fernet


def manage(home, command, data=b"", *, fail=False, custom=None):
    env = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT") if name in os.environ}
    env.update(SECRETBOX_HOME=str(home), **(custom or {}))
    result = subprocess.run(
        [sys.executable, "-m", "app.manage", command],
        cwd=Path(__file__).resolve().parents[1], input=data, capture_output=True, env=env, timeout=20,
    )
    assert bool(result.returncode) == fail, result.stderr
    assert b"Traceback" not in result.stderr
    if fail:
        assert not result.stdout
    return result.stdout


def test_init_backup_rotation_and_empty_vault_pairing(tmp_path):
    a, b, c = [tmp_path / name for name in "abc"]
    manage(a, "init")
    first = manage(a, "token")
    assert len(first.strip()) >= 32
    assert (a / "keys/instance.json").stat().st_mode & 0o077 == 0
    assert (a / "data/secretbox.db").stat().st_mode & 0o077 == 0
    manage(a, "init")
    assert first == manage(a, "token")
    manage(b, "init")
    assert first != manage(b, "token")
    db, keys = manage(a, "backup"), manage(a, "export-keys")
    assert set(json.loads(keys)) == set(KEYS)
    assert not set(json.loads(keys)) & set(TOKENS)
    manage(c, "restore", manage(b, "export-keys") + db, fail=True)
    manage(c, "restore", keys + db[:128], fail=True)
    manage(c, "restore", keys + db)
    assert manage(c, "export-keys") == keys
    assert manage(c, "token") != first
    manage(c, "restore", keys + db, fail=True)
    manage(a, "rotate-tokens")
    assert manage(a, "token") != first and manage(a, "export-keys") == keys


@pytest.mark.parametrize("missing", ["data/secretbox.db", "keys/instance.json"])
def test_partial_install_cannot_silently_initialize(tmp_path, missing):
    manage(tmp_path, "init")
    target = tmp_path / missing
    target.rename(tmp_path / "removed")
    manage(tmp_path, "init", fail=True)
    assert not target.exists()


def test_manual_credentials_cannot_override_managed_state(tmp_path):
    for name in ("DATABASE_URL", "SECRETBOX_DEV", "SECRETBOX_API_TOKEN_FILE"):
        manage(tmp_path, "init", fail=True, custom={name: "1"})
    assert not list(tmp_path.iterdir())


def test_import_default_compose_into_fresh_state(tmp_path):
    old, new = tmp_path / "old.db", tmp_path / "new"
    secret = b"not-a-real-password"
    otp = b'{"secret":"JBSWY3DPEHPK3PXP"}'
    cipher = Fernet(OLD_COMPOSE_ENCRYPTION_KEY.encode())
    fingerprint = hmac.new(OLD_COMPOSE_FINGERPRINT_KEY.encode(), secret, "sha256").hexdigest()
    with sqlite3.connect(old) as db:
        db.execute("""CREATE TABLE vault_records (
            id TEXT PRIMARY KEY, record_type TEXT, title TEXT, username TEXT,
            description TEXT, tags TEXT, fields_json TEXT, encrypted_password TEXT,
            password_hash TEXT, password_fingerprint TEXT, totp_encrypted TEXT,
            permissions_json TEXT, created_at DATETIME, updated_at DATETIME
        )""")
        db.execute("""INSERT INTO vault_records VALUES (
            'id', 'secret', 'demo', NULL, 'note', '[]', '{}', ?, 'hash', ?, ?,
            '{"read_only":true}', '2024-01-01', '2024-01-01')""",
                   (cipher.encrypt(secret).decode(), fingerprint, cipher.encrypt(otp).decode()))
    original = old.read_bytes()
    manage(new, "import-legacy", original)
    manage(new, "init")
    keys = json.loads(manage(new, "export-keys"))
    assert keys["ENCRYPTION_KEY"] != OLD_COMPOSE_ENCRYPTION_KEY
    cipher = Fernet(keys["ENCRYPTION_KEY"].encode())
    with sqlite3.connect(new / "data/secretbox.db") as db:
        password, new_fp, seed, permissions = db.execute(
            "SELECT encrypted_password, password_fingerprint, totp_encrypted, permissions_json FROM vault_records"
        ).fetchone()
    assert cipher.decrypt(password.encode()) == secret
    assert cipher.decrypt(seed.encode()) == otp
    assert json.loads(permissions)["read_only"] is True
    assert new_fp == hmac.new(keys["FINGERPRINT_KEY"].encode(), secret, "sha256").hexdigest() != fingerprint
    assert old.read_bytes() == original
    manage(new, "import-legacy", original, fail=True)
    manage(tmp_path / "third", "import-legacy", manage(new, "backup"), fail=True)
