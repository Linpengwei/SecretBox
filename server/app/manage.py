"""Single-operator entry point. Output streams never mix data with logs."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from cryptography.fernet import InvalidToken

from .storage import KEYS, TOKENS, ManagedStorage, StorageError, configure


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manage one private SecretBox installation.")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Initialize if empty, then start on loopback.")
    serve.add_argument("--port", default=8000, type=int)
    serve.add_argument("--container", action="store_true", help="Listen on the container network.")
    for name, description in {
        "init": "Create private local state if empty. Existing installations are verified.",
        "token": "Print the owner token. Keep it private.",
        "audit-token": "Print the append-only token for MCP audit.",
        "rotate-tokens": "Replace both access tokens. Restart the service to apply.",
        "backup": "Write a consistent live SQLite snapshot to stdout.",
        "export-keys": "Write only the recovery keys to stdout. Store separately.",
        "restore": "Read a key export followed by a snapshot from stdin. Fresh destination only.",
        "import-legacy": "Import a standalone old default Compose SQLite file from stdin into fresh state.",
    }.items():
        sub.add_parser(name, help=description)
    return parser.parse_args()


def run(args: argparse.Namespace) -> None:
    # An accidental mix of a managed home and manual settings must not open
    # the wrong database or silently fall back to development mode.
    manual = ["DATABASE_URL", "SECRETBOX_DEV", *KEYS, *TOKENS, *(name + "_FILE" for name in KEYS + TOKENS)]
    for name in manual:
        if name in os.environ:
            raise StorageError(f"Unset {name} for managed mode, or run uvicorn with manual configuration.")
    default = Path.home() / ".local" / "share" / "secretbox"
    home = os.environ.get("SECRETBOX_HOME", str(default)).strip()
    if not home:
        raise StorageError("SECRETBOX_HOME cannot be empty.")
    storage = ManagedStorage(Path(home))
    command = args.command
    if command in {"init", "serve"}:
        credentials = storage.initialize()
        configure(storage.db, credentials)
        if command == "init":
            from .maintenance import initialize_storage

            initialize_storage()
        else:
            import uvicorn

            uvicorn.run(
                "app.main:app", host="0.0.0.0" if args.container else "127.0.0.1",
                port=args.port, access_log=False, proxy_headers=False, server_header=False,
            )
    elif command in {"token", "audit-token"}:
        key = "SECRETBOX_API_TOKEN" if command == "token" else "SECRETBOX_AUDIT_TOKEN"
        print(storage.credentials()[key])
    elif command == "rotate-tokens":
        storage.rotate_tokens()
        print("Tokens replaced. Restart the API to apply.", file=sys.stderr)
    elif command in {"backup", "export-keys"}:
        if sys.stdout.isatty():
            raise StorageError("Redirect the output to a new private file.")
        if command == "backup":
            storage.backup(sys.stdout.buffer)
        else:
            credentials = storage.credentials()
            print(json.dumps({key: credentials[key] for key in KEYS}))
    else:
        if sys.stdin.isatty():
            raise StorageError("Pipe a snapshot into this command. See the restore guide.")
        storage.restore(sys.stdin.buffer, legacy=command == "import-legacy")
        print("Verified and installed a copy. Start the API and retrieve new tokens.", file=sys.stderr)


def main() -> int:
    os.umask(0o077)
    try:
        run(parse_args())
    except StorageError as error:
        print(f"SecretBox: {error}", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, InvalidToken, RuntimeError, TypeError, ValueError, KeyError):
        print("SecretBox: check available storage, permissions, database integrity and matching keys.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
