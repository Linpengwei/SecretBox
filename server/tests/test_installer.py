"""Exercise the Bash installer offline. No connection to a real container engine."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

CLI = Path(__file__).resolve().parents[2] / "scripts/secretbox"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="The Compose helper requires Bash")


@pytest.fixture
def installer(tmp_path):
    docker = tmp_path / "docker"
    docker.write_text("""#!/bin/sh
printf '%s\\n' "$*" >> commands
case "$*" in
  "info --format {{.ServerVersion}}") echo "$ENGINE" ;;
  "compose version"|"info --format Docker Engine"*|*" config --quiet"|*" down") ;;
  *" up --detach"*) echo started ;;
  *" port api 8000") echo 127.0.0.1:8801 ;;
  *" app.manage backup") printf partial; exit 1 ;;
  *" app.manage audit-token") echo synthetic ;;
  *) exit 2 ;;
esac
""")
    docker.chmod(0o700)

    def run(*args, version="28.0.0"):
        return subprocess.run(
            [CLI, *args], cwd=tmp_path, capture_output=True, text=True, timeout=5,
            env={"PATH": f"{tmp_path}:/usr/bin:/bin", "ENGINE": version},
        )

    return run


@pytest.mark.parametrize("version", ["27.5.1", "unknown", ""])
def test_doctor_and_start_reject_unverified_loopback_isolation(installer, tmp_path, version):
    for command in ("doctor", "up"):
        result = installer(command, version=version)
        assert result.returncode and "Docker Engine 28" in result.stderr
    assert " up " not in (tmp_path / "commands").read_text()
    assert installer("down", version=version).returncode == 0


@pytest.mark.parametrize("version", ["28.0.0", "29.4.1-ce", "v30.0.0"])
def test_installer_waits_for_readiness_and_reports_actual_port(installer, tmp_path, version):
    assert installer("doctor", version=version).returncode == 0
    result = installer("up", version=version)
    assert result.returncode == 0 and "http://127.0.0.1:8801/dashboard" in result.stdout
    assert " --wait " in (tmp_path / "commands").read_text()


def test_private_exports_never_publish_partial_output_or_follow_symlinks(installer, tmp_path):
    target = tmp_path / "saved copy"
    assert installer("backup", target).returncode != 0
    assert not target.exists() and not list(tmp_path.glob("saved copy.tmp.*"))
    link = tmp_path / "alias"
    link.symlink_to(target)
    assert installer("audit-token", link).returncode != 0
    assert not target.exists()
    result = installer("audit-token", target)
    assert result.returncode == 0 and not result.stdout
    assert target.read_text().strip() == "synthetic" and target.stat().st_mode & 0o077 == 0
    assert installer("audit-token", target).returncode != 0
