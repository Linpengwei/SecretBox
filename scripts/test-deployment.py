#!/usr/bin/env python3
"""Run the public quick start and a restore drill in two disposable projects."""
from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
CLI = "./scripts/secretbox"


class Project:
    def __init__(self, root: Path):
        self.root = root
        self.name = "sb-smoke-" + secrets.token_hex(8)
        self.env = dict(os.environ, COMPOSE_PROJECT_NAME=self.name, SECRETBOX_PORT="0")
        self.base = ""
        self.opener = build_opener(ProxyHandler({}))

    def run(self, *args: str, fail: bool = False) -> str:
        # Do not log stdout. It may contain generated access tokens.
        result = subprocess.run(args, env=self.env, cwd=self.root, capture_output=True, text=True, timeout=600)
        if bool(result.returncode) != fail:
            raise RuntimeError(f"{self.name} {args[0]} {args[1]} returned {result.returncode}: {result.stderr[-1800:]}")
        return result.stdout.strip()

    def compose(self, *args: str) -> str:
        return self.run("docker", "compose", "-p", self.name, "-f", str(self.root / "compose.yaml"), *args)

    def start(self) -> None:
        self.run(CLI, "up")
        address = self.compose("port", "api", "8000")
        assert address.startswith("127.0.0.1:")
        self.base = "http://" + address
        assert self.call("/ready") == {"status": "ready"}
        assert self.compose("exec", "-T", "api", "id", "-u") == "10001"
        self.compose("exec", "-T", "api", "python", "-c",
                     "import importlib.util; assert importlib.util.find_spec('pytest') is None")

    def call(self, path: str, token: str = "", payload: dict | None = None, status: int = 200):
        headers = {"content-type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = json.dumps(payload).encode() if payload is not None else None
        req = Request(self.base + path, headers=headers, data=data)
        try:
            response = self.opener.open(req, timeout=15)
        except HTTPError as exc:
            response = exc
        with response:
            assert response.status == status, (path, response.status, status)
            assert response.headers["cache-control"] == "no-store"
            return json.load(response)


def exercise(live: Project, copy: Project, out: Path) -> None:
    live.run(CLI, "doctor")
    live.start()
    print("First boot ready, loopback only, non-root", flush=True)
    owner = live.run(CLI, "token")
    owner_path = out / "owner.token"
    live.run(CLI, "token", str(owner_path))
    assert owner_path.read_text().strip() == owner
    live.run(CLI, "token", str(owner_path), fail=True)
    audit_path = out / "mcp.token"
    live.run(CLI, "audit-token", str(audit_path))
    audit = audit_path.read_text().strip()
    assert owner != audit and min(map(len, (owner, audit))) >= 32
    live.call("/api/records", status=401)
    live.call("/api/records", audit, status=401)
    live.call("/api/audit", audit, {"action": "smoke"}, 202)
    password = secrets.token_urlsafe(24)
    hidden = secrets.token_hex(12)
    record = live.call("/api/records", owner, {
        "name": "Synthetic smoke fixture", "primary_secret": password,
        "fields": [{"key": "client_secret", "label": "Hidden", "value": hidden}],
        "totp": {"secret": "JBSWY3DPEHPK3PXP"},
        "permissions": {"read_only": True, "ai_access": "none"},
    })
    inventory = json.dumps(live.call("/api/records", owner))
    assert all(value not in inventory for value in (password, hidden, record["totp"]["secret"]))
    live.run(CLI, "down")
    live.start()
    assert live.run(CLI, "token") == owner
    assert live.call("/api/search", owner, {"query": password})["results"][0]["id"] == record["id"]
    print("Owner / audit isolation and persistence across container replacement verified", flush=True)

    snapshot, keys = str(out / "copy.db"), str(out / "recovery.keys.json")
    live.run(CLI, "backup", snapshot)
    live.run(CLI, "export-keys", keys)
    for path in (owner_path, audit_path, Path(snapshot), Path(keys)):
        assert path.stat().st_mode & 0o077 == 0
    live.run(CLI, "backup", snapshot, fail=True)
    live.run(CLI, "export-keys", keys, fail=True)
    assert owner not in Path(keys).read_text() and audit not in Path(keys).read_text()
    live.run(CLI, "restore", snapshot, keys, fail=True)
    live.run(CLI, "rotate-tokens")
    live.base = "http://" + live.compose("port", "api", "8000")
    live.call("/api/records", owner, status=401)
    live.call("/api/audit", audit, {"action": "smoke"}, 401)
    assert live.call("/api/records", live.run(CLI, "token"))[0]["id"] == record["id"]
    print("Online backup, no-clobber and both token rotations verified", flush=True)

    copy.run(CLI, "restore", snapshot, keys)
    copy.start()
    copy.call("/api/records", owner, status=401)
    restored = copy.call("/api/search", copy.run(CLI, "token"), {"query": password})["results"]
    assert len(restored) == 1
    for field in ("id", "primary_secret", "fields", "totp", "permissions"):
        assert restored[0][field] == record[field], field
    for project in (live, copy):
        logs = project.run(CLI, "logs")
        assert all(value not in logs for value in (owner, audit, password, hidden, record["totp"]["secret"]))
    print("Fresh restore verified including hidden fields, TOTP, permissions and log hygiene", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Checkout or unpacked server artifact")
    root = parser.parse_args().root.resolve()
    live, copy = Project(root), Project(root)
    for project in (live, copy):
        config = json.loads(project.compose("config", "--format", "json"))
        # Only dispose resources owned by our randomly named projects.
        assert config["name"] == project.name
        assert all(v["name"].startswith(project.name + "_") for v in config["volumes"].values())
        assert config["services"]["api"]["volumes"][0]["type"] == "volume"
    with tempfile.TemporaryDirectory(prefix="sb-compose-") as directory:
        try:
            exercise(live, copy, Path(directory))
        finally:
            for project in (live, copy):
                project.compose("down", "--volumes", "--rmi", "local")


if __name__ == "__main__":
    main()
