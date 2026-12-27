"""Private, paired application state for the managed single-operator service.

This module must be usable before app.config is imported. Only the service
process receives credentials. Compose and the process command line never do.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import BinaryIO

from cryptography.fernet import Fernet

KEYS = ("ENCRYPTION_KEY", "FINGERPRINT_KEY")
TOKENS = ("SECRETBOX_API_TOKEN", "SECRETBOX_AUDIT_TOKEN")


class StorageError(Exception):
    """A safe, operator-facing error with no paths, keys or SQLite contents."""


def _new_credentials() -> dict[str, str]:
    return {
        "ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
        "FINGERPRINT_KEY": secrets.token_urlsafe(32),
        **{key: secrets.token_urlsafe(32) for key in TOKENS},
    }


def _load(raw: bytes, names: tuple[str, ...]) -> dict[str, str]:
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) != set(names):
        raise StorageError("Unexpected key file format. Use the original export.")
    for value in data.values():
        if not isinstance(value, str) or len(value) < 32 or not value.isascii() or not value.isprintable() or " " in value:
            raise StorageError("Invalid key file. Restore the original key file.")
    if len(set(data.values())) != len(data):
        raise StorageError("Credentials must be independent.")
    return data


def _write_keys(path: Path, credentials: dict[str, str], *, replace: bool = False) -> None:
    # A full disk or interrupted write must leave the previous tokens usable.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write((json.dumps(credentials) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            if replace:
                os.replace(tmp, path)
            else:
                os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def _open_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=10)


def _verify(db: sqlite3.Connection, credentials: dict[str, str], *, initialize: bool = False) -> None:
    # Even an empty database needs to detect a mismatched or missing volume.
    cipher = Fernet(credentials["ENCRYPTION_KEY"].encode())
    digest = hashlib.sha256(credentials["FINGERPRINT_KEY"].encode()).digest()
    if initialize:
        db.execute("CREATE TABLE secretbox_instance (proof BLOB NOT NULL)")
        db.execute("INSERT INTO secretbox_instance VALUES (?)", (cipher.encrypt(digest),))
        db.commit()
    row = db.execute("SELECT proof FROM secretbox_instance").fetchone()
    if not row or not secrets.compare_digest(cipher.decrypt(row[0]), digest):
        raise StorageError("Data and keys do not belong to the same installation.")


def _check_snapshot(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise StorageError("SQLite integrity check failed.")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vault_records'").fetchone():
        raise StorageError("The input is not a SecretBox vault.")


def configure(path: Path, credentials: dict[str, str]) -> None:
    if "?" in str(path):
        raise StorageError("Choose a SECRETBOX_HOME path without a question mark.")
    os.environ.update(credentials, DATABASE_URL=f"sqlite:///{path}")


class ManagedStorage:
    def __init__(self, home: Path):
        self.home = home.expanduser().resolve()
        self.db = self.home / "data" / "secretbox.db"
        self.keys = self.home / "keys" / "instance.json"

    def credentials(self) -> dict[str, str]:
        if not self.db.is_file() or not self.keys.is_file():
            raise StorageError("Incomplete state. Reattach both original volumes or restore into a new installation.")
        if self.keys.stat().st_mode & 0o077:
            raise StorageError("The key file must be private to its owner (chmod 600).")
        data = _load(self.keys.read_bytes(), KEYS + TOKENS)
        with closing(_open_readonly(self.db)) as db:
            _verify(db, data)
        return data

    def _require_empty(self) -> None:
        for path in (self.db.parent, self.keys.parent):
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
            if any(path.iterdir()):
                raise StorageError("Destination is not empty. Use a fresh project or SECRETBOX_HOME for restore.")

    def initialize(self) -> dict[str, str]:
        if self.db.exists() or self.keys.exists():
            return self.credentials()
        self._require_empty()
        data = _new_credentials()
        with tempfile.TemporaryDirectory(dir=self.db.parent) as directory:
            staged = Path(directory) / self.db.name
            with closing(sqlite3.connect(staged)) as db:
                _verify(db, data, initialize=True)
            self._install(staged, data)
        return data

    def _install(self, staged: Path, data: dict[str, str]) -> None:
        # Atomic no-clobber links, on each destination's own filesystem. A
        # crash between links leaves incomplete state and startup fails closed.
        os.link(staged, self.db)
        try:
            _write_keys(self.keys, data)
        except Exception:
            self.db.unlink()
            raise

    def rotate_tokens(self) -> None:
        data = self.credentials()
        data.update({key: secrets.token_urlsafe(32) for key in TOKENS})
        _write_keys(self.keys, data, replace=True)

    def backup(self, output: BinaryIO) -> None:
        data = self.credentials()
        with tempfile.TemporaryDirectory(dir=self.db.parent) as directory:
            snapshot = Path(directory) / "backup.db"
            with closing(_open_readonly(self.db)) as src, closing(sqlite3.connect(snapshot)) as dest:
                src.backup(dest)
                _check_snapshot(dest)
                _verify(dest, data)
            with snapshot.open("rb") as stream:
                shutil.copyfileobj(stream, output)

    def restore(self, source: BinaryIO, *, legacy: bool = False) -> None:
        self._require_empty()
        data = _new_credentials()
        if not legacy:
            data.update(_load(source.readline(4096), KEYS))
        with tempfile.TemporaryDirectory(dir=self.db.parent) as directory:
            staged = Path(directory) / self.db.name
            with staged.open("xb") as stream:
                shutil.copyfileobj(source, stream)
            configure(staged, data)
            with closing(sqlite3.connect(staged)) as db:
                _check_snapshot(db)
                if legacy:
                    from .legacy import rekey_legacy_database

                    rekey_legacy_database(db)
                _verify(db, data, initialize=legacy)
            # Import only after configuring the staging copy. Validate every
            # record before publishing the new files. Never touch the source.
            from .database import engine
            from .maintenance import initialize_storage

            try:
                initialize_storage()
            finally:
                engine.dispose()
            with closing(sqlite3.connect(staged)) as db:
                db.execute("PRAGMA journal_mode=DELETE")
                db.execute("VACUUM")
                _check_snapshot(db)
            self._install(staged, data)
