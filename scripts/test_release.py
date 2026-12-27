"""Offline release checks. No network access, signing identities or installed app."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from scripts import release

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = "v1.0-beta8"
TEAM = "ABCD123456"
REPO = "example/SecretBox"
SHA = "1" * 40


@pytest.mark.parametrize("tag", ["v1.0-beta6", "v2.1.0-beta.7", "v2.1.1-rc1"])
def test_preview_version(tag):
    plan = release.Release(tag, "")
    assert plan.preview and plan.version == tag[1:].split("-")[0]
    assert plan.mac == f"SecretBox-{tag}-macos-universal.dmg"
    assert plan.server == f"secretbox-server-{tag}.tar.gz"


@pytest.mark.parametrize("tag", [
    "main", "v1", "v1.02.3", "v1.0-preview", "v1.0-beta0", "v1.0-rc.01",
    "v1.0/other", "v1.0;echo", "v1.0\nteam=other", "--version", "v１.0",
])
def test_only_release_identifiers_can_reach_workflow_outputs(tag):
    with pytest.raises(ValueError):
        release.Release(tag, TEAM)


def test_stable_requires_signing_and_invalid_signing_cannot_downgrade():
    with pytest.raises(ValueError, match="Developer ID"):
        release.Release("v1.0.0", "")
    with pytest.raises(ValueError, match="MACOS_TEAM_ID"):
        release.Release(PREVIEW, "broken")


@pytest.mark.parametrize(("event", "notarize", "team", "expected"), [
    ("workflow_dispatch", "false", TEAM, ""),
    ("workflow_dispatch", "false", "", ""),
    ("workflow_dispatch", "true", TEAM, TEAM),
    ("workflow_dispatch", "true", "", None),
    ("push", "", "", None),
    ("push", "", TEAM, TEAM),
])
def test_release_plan_never_downgrades_a_requested_signature(event, notarize, team, expected):
    result = subprocess.run(
        [sys.executable, ROOT / "scripts/release.py", "plan", PREVIEW],
        env={"PATH": os.environ["PATH"], "GITHUB_EVENT_NAME": event, "MACOS_TEAM_ID": team, "NOTARIZE": notarize},
        text=True, capture_output=True, timeout=10,
    )
    if expected is None:
        assert result.returncode and "MACOS_TEAM_ID" in result.stderr and not result.stdout
    else:
        assert result.returncode == 0 and f"team={expected}" in result.stdout.splitlines()


def test_ad_hoc_preview_must_not_reach_a_public_draft(tmp_path, monkeypatch):
    plan = release.Release(PREVIEW, "")
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_REF", f"refs/tags/{PREVIEW}")
    monkeypatch.setattr(release, "gh", lambda *args: pytest.fail("unexpected GitHub operation"))
    notes = plan.notes(REPO, SHA)
    assert "no Apple notarization" in notes and "仅供演练" in notes
    with pytest.raises(ValueError, match="Developer ID"):
        release.publish(plan, tmp_path, REPO, SHA)


def test_server_kit_reproduces_and_contains_only_regular_public_inputs(tmp_path):
    def package(directory):
        return subprocess.run([sys.executable, ROOT / "scripts/package-server.py", "--version", PREVIEW,
                               "--output", directory], capture_output=True, text=True, timeout=10)

    first, second = tmp_path / "one", tmp_path / "two"
    plan = release.Release(PREVIEW, "")
    assert package(first).returncode == package(second).returncode == 0
    archive = first / plan.server
    data = archive.read_bytes()
    assert data == (second / plan.server).read_bytes()
    checksum = first / (plan.server + ".sha256")
    assert checksum.read_text() == f"{hashlib.sha256(data).hexdigest()}  {plan.server}\n"
    with tarfile.open(archive) as tar:
        prefix = f"secretbox-server-{PREVIEW}/"
        files = {"LICENSE", "DEPLOYMENT.md", "DEPLOYMENT.zh-CN.md", "compose.yaml", "scripts/secretbox",
                 "server/Dockerfile", "server/.dockerignore", "server/docker-compose.yml",
                 "server/requirements.lock", "server/requirements-runtime.txt", "server/app/static/dashboard.html"}
        files.update(str(p.relative_to(ROOT)) for p in (ROOT / "server/app").glob("*.py"))
        assert tar.getnames() == [prefix + name for name in sorted(files)]
        for item in tar:
            name = item.name.removeprefix(prefix)
            assert item.isfile() and item.mtime == 0 and item.uid == item.gid == 0
            assert item.mode == (0o755 if name == "scripts/secretbox" else 0o644)
            assert tar.extractfile(item).read() == (ROOT / name).read_bytes()
    assert package(first).returncode != 0 and archive.read_bytes() == data
    third = tmp_path / "three"
    third.mkdir()
    (third / checksum.name).symlink_to(third / "missing")
    assert package(third).returncode != 0 and not (third / archive.name).exists()


def inputs(plan, folder):
    for name in plan.archives:
        data = name.encode()
        (folder / name).write_bytes(data)
        (folder / (name + ".sha256")).write_text(f"{hashlib.sha256(data).hexdigest()}  {name}\n")


@pytest.mark.parametrize("issue", ["corrupt", "missing", "extra", "redirect", "symlink", "empty"])
def test_assembly_checks_exact_filenames_and_contents(tmp_path, issue):
    plan = release.Release(PREVIEW, "")
    inputs(plan, tmp_path)
    mac, server = tmp_path / plan.mac, tmp_path / plan.server
    if issue == "corrupt":
        mac.write_bytes(b"changed")
    elif issue == "missing":
        server.unlink()
    elif issue == "extra":
        (tmp_path / ".env").touch()
    elif issue == "redirect":
        (tmp_path / (plan.mac + ".sha256")).write_text(f"{release.digest(mac)}  ../other\n")
    elif issue == "symlink":
        mac.unlink()
        mac.symlink_to(server)
    else:
        server.write_bytes(b"")
    with pytest.raises(ValueError):
        release.prepare(plan, tmp_path, REPO, SHA)
    assert not (tmp_path / "SHA256SUMS").exists()


@pytest.mark.parametrize("issue", [
    "successful-preview", "successful-stable", "manual", "moved-before", "existing", "moved-after",
    "manifest", "provenance", "draft", "published",
])
def test_release_sequence_never_replaces_a_release_or_publishes_a_bad_draft(
    tmp_path, monkeypatch, issue,
):
    plan = release.Release("v1.0.0" if issue == "successful-stable" else PREVIEW, TEAM)
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_RUN_NUMBER", "8")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch" if issue == "manual" else "push")
    monkeypatch.setenv("GITHUB_REF", f"refs/tags/{plan.tag}")
    inputs(plan, tmp_path)
    release.prepare(plan, tmp_path, REPO, SHA)
    notes = (tmp_path / "RELEASE.md").read_text()
    assert "Apple notarized" in notes and "已附加 Apple 公证票据" in notes
    assert "no Apple notarization" not in notes and TEAM in notes and "Build `8`" in notes
    assert all(f"/download/{plan.tag}/{name}" in notes for name in plan.inputs)
    (tmp_path / "provenance.json").write_text("{}")
    if issue == "manifest":
        (tmp_path / "SHA256SUMS").write_text("changed")

    events = []

    def gh(*args):
        if args[:2] == ("attestation", "verify"):
            assert "--source-digest" in args and SHA in args and f"refs/tags/{plan.tag}" in args
            if issue == "provenance":
                raise subprocess.CalledProcessError(1, ["gh"])
            events.append("verified")
            return ""
        if args[0] == "api" and "/commits/refs/tags/" in args[1]:
            return "0" * 40 if issue == "moved-before" or (issue == "moved-after" and "draft" in events) else SHA
        if args[0] == "api" and "--paginate" in args:
            return "v1.0-beta6\n" + plan.tag if issue == "existing" else "v1.0-beta6"
        if args[:2] == ("release", "create"):
            assert "--draft" in args and "--verify-tag" in args
            assert f"--prerelease={str(plan.preview).lower()}" in args
            assert {Path(x).name for x in args if x.startswith(str(tmp_path))} == plan.assets | {"RELEASE.md"}
            events.append("draft")
            return ""
        if args[:2] == ("release", "view"):
            assets = [{"name": n, "state": "uploaded", "digest": "sha256:" + release.digest(tmp_path / n)}
                      for n in plan.assets]
            if issue == "draft":
                assets[0]["digest"] = "wrong"
            return json.dumps({"databaseId": 55, "isDraft": True, "isPrerelease": plan.preview,
                               "tagName": plan.tag, "assets": assets})
        if args[0] == "api" and "PATCH" in args:
            assert f"repos/{REPO}/releases/55" in args and "draft=false" in args
            assert ("make_latest=false" if plan.preview else "make_latest=legacy") in args
            events.append("published")
            return "url"
        assert args[:2] == ("release", "download")
        out = Path(args[args.index("--dir") + 1])
        for name in plan.assets:
            shutil.copyfile(tmp_path / name, out / name)
        if issue == "published":
            (out / plan.server).write_bytes(b"changed")
        events.append("downloaded")
        return ""

    monkeypatch.setattr(release, "gh", gh)
    if issue.startswith("successful"):
        release.publish(plan, tmp_path, REPO, SHA)
        assert events == ["verified", "draft", "published", "downloaded"]
    else:
        with pytest.raises((ValueError, subprocess.CalledProcessError)):
            release.publish(plan, tmp_path, REPO, SHA)
        assert ("draft" in events) == (issue in {"moved-after", "draft", "published"})
        assert ("published" in events) == (issue == "published")


def test_mac_packaging_fails_before_signing_with_bad_input_or_missing_credentials(tmp_path):
    archive = tmp_path / "test.zip"
    archive.write_bytes(b"fixture")
    sidecar = tmp_path / "test.zip.sha256"
    sidecar.write_text("invalid")
    command = [ROOT / "scripts/package-macos.sh", archive, "1.0", "1", tmp_path]
    env = {"PATH": os.environ["PATH"], "MACOS_TEAM_ID": TEAM}
    result = subprocess.run(command, env=env, text=True, capture_output=True, timeout=5)
    assert result.returncode and "checksum mismatch" in result.stderr
    sidecar.write_text(f"{release.digest(archive)}  ./test.zip\n")
    result = subprocess.run(command, env=env, text=True, capture_output=True, timeout=5)
    assert result.returncode and "Missing Developer ID" in result.stderr
    partial = {"PATH": env["PATH"], "NOTARY_KEY_BASE64": "unused"}
    result = subprocess.run(command, env=partial, text=True, capture_output=True, timeout=5)
    assert result.returncode and "MACOS_TEAM_ID is required" in result.stderr
    assert not list(tmp_path.glob("*.dmg"))
