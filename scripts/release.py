#!/usr/bin/env python3
"""Plan, assemble and publish SecretBox release assets. Only a version tag can publish."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

# Retain the v1.0-beta6 naming convention and accept three-part versions.
NUMBER = r"(?:0|[1-9][0-9]{0,3})"
TAG = re.compile(rf"v({NUMBER}\.{NUMBER}(?:\.{NUMBER})?)(-(?:beta|rc)\.?[1-9][0-9]{{0,3}})?")


class Release:
    def __init__(self, tag: str, team: str):
        match = TAG.fullmatch(tag)
        if not match:
            raise ValueError("Expected vMAJOR.MINOR[.PATCH] with an optional -betaN or -rc.N suffix.")
        self.tag = tag
        self.version = match[1]
        self.preview = bool(match[2])
        if team and not re.fullmatch(r"[A-Z0-9]{10}", team):
            raise ValueError("Invalid MACOS_TEAM_ID.")
        if not self.preview and not team:
            raise ValueError("Stable releases require Developer ID signing and notarization.")
        self.team = team
        self.mac = f"SecretBox-{tag}-macos-universal.dmg"
        self.server = f"secretbox-server-{tag}.tar.gz"
        self.archives = (self.mac, self.server)
        self.inputs = {*self.archives, *(name + ".sha256" for name in self.archives)}
        self.assets = self.inputs | {"SHA256SUMS", "provenance.json"}

    def require_signing(self) -> None:
        if not self.team:
            raise ValueError("Publishing and notarized rehearsals require Developer ID signing. "
                             "Configure the MACOS_TEAM_ID repository variable and macos-signing environment.")

    def notes(self, repo: str, sha: str) -> str:
        url = f"https://github.com/{repo}"
        download = f"{url}/releases/download/{self.tag}"
        docs = f"{url}/blob/{sha}"
        signing = (
            f"**Developer ID Application · Apple notarized** · Team `{self.team}` · "
            f"Build `{os.environ['GITHUB_RUN_NUMBER']}`\n\n"
            "The DMG and app both have stapled tickets and passed Gatekeeper checks. "
            "磁盘映像和应用均已附加 Apple 公证票据，并通过 Gatekeeper 检查。"
            if self.team else
            "**Rehearsal only. Ad-hoc signature, no Apple notarization.** macOS may block this preview. "
            "Keep system protections on and use the source build if blocked.\n\n"
            "**仅供演练，临时签名，未经 Apple 公证。** 系统可能会阻止打开，请保留系统保护并改用源码构建。"
        )
        return f"""## Downloads · 下载安装

| Platform · 平台 | Installer · 安装包 | SHA-256 |
| --- | --- | --- |
| macOS 26+ · Apple silicon / Intel | [Universal DMG]({download}/{self.mac}) | [checksum]({download}/{self.mac}.sha256) |
| Server · Docker Engine 28+ / Compose 2.20+ | [Compose kit]({download}/{self.server}) | [checksum]({download}/{self.server}.sha256) |

{signing}

Download the installer and its checksum together. In the download folder, run the matching block.
Stop if verification fails. 下载所需安装包和对应校验文件，在下载目录执行相应命令。校验失败请停止安装。

**Mac** · Drag SecretBox into Applications. 将应用拖入“应用程序”。

```sh
shasum -a 256 -c {self.mac}.sha256 && open {self.mac}
```

**New server · 全新部署** · Bash, tar and a running Docker engine. First build needs network access.
首次构建需要联网。已有安装请先备份并阅读升级说明。

```sh
sha256sum -c {self.server}.sha256 &&
tar -xzf {self.server} &&
cd secretbox-server-{self.tag} &&
./scripts/secretbox doctor &&
./scripts/secretbox up
```

On Mac use `shasum -a 256` in place of `sha256sum`. See [deployment]({docs}/DEPLOYMENT.md) · [部署指南]({docs}/DEPLOYMENT.zh-CN.md).

Back up before replacing an existing installation. Upgrade client and server together. No independent security audit has been published.
升级前请备份，客户端和服务端配套更新。尚无独立安全审计报告。

[Install or build on Mac]({docs}/README.md#get-started) · [Mac 安装与构建]({docs}/README.zh-CN.md#快速开始) · [Upgrade notes]({docs}/BETA_NOTES.md) · [升级说明]({docs}/BETA_NOTES.zh-CN.md) · [Verify provenance]({docs}/RELEASING.md) · [来源验证]({docs}/RELEASING.zh-CN.md)

[Source · 源码 `{sha[:12]}`]({url}/commit/{sha}) · [Build and test results · 构建与测试]({url}/actions/runs/{os.environ['GITHUB_RUN_ID']})
"""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_files(folder: Path, names: set[str]) -> None:
    if {p.name for p in folder.iterdir()} != names:
        raise ValueError("Missing or unexpected release files.")
    for name in names:
        path = folder / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Expected a nonempty regular file: {name}")


def checksums(release: Release, folder: Path) -> bytes:
    lines = []
    for name in release.archives:
        line = f"{digest(folder / name)}  {name}\n".encode("ascii")
        if (folder / (name + ".sha256")).read_bytes() != line:
            raise ValueError(f"Checksum mismatch for {name}")
        lines.append(line)
    return b"".join(lines)


def prepare(release: Release, folder: Path, repo: str, sha: str) -> None:
    check_files(folder, release.inputs)
    (folder / "SHA256SUMS").write_bytes(checksums(release, folder))
    (folder / "RELEASE.md").write_text(release.notes(repo, sha), encoding="utf-8")


def gh(*args: str) -> str:
    return subprocess.check_output(["gh", *args], text=True).strip()


def publish(release: Release, folder: Path, repo: str, sha: str) -> None:
    tag = release.tag
    if os.environ["GITHUB_EVENT_NAME"] != "push" or os.environ["GITHUB_REF"] != f"refs/tags/{tag}":
        raise ValueError("Publishing requires the matching tag push.")
    release.require_signing()
    check_files(folder, release.assets | {"RELEASE.md"})
    if (folder / "SHA256SUMS").read_bytes() != checksums(release, folder):
        raise ValueError("Checksum manifest mismatch.")
    if (folder / "RELEASE.md").read_text(encoding="utf-8") != release.notes(repo, sha):
        raise ValueError("Release notes do not match this build.")

    # The write-capable job independently authenticates the manifest from the
    # read-only build. Never execute a file from a downloaded artifact here.
    gh("attestation", "verify", str(folder / "SHA256SUMS"), "--repo", repo,
       "--bundle", str(folder / "provenance.json"), "--signer-workflow", f"{repo}/.github/workflows/release.yml",
       "--source-digest", sha, "--source-ref", f"refs/tags/{tag}")

    def check_tag() -> None:
        if gh("api", f"repos/{repo}/commits/refs/tags/{tag}", "--jq", ".sha") != sha:
            raise ValueError("The tag has moved since the build started.")

    check_tag()
    existing = gh("api", f"repos/{repo}/releases", "--paginate", "--jq", ".[].tag_name")
    if tag in existing.splitlines():
        raise ValueError("A draft or release already exists. No assets were replaced.")

    # Only publish a complete draft, even on repositories with immutable releases.
    assets = [str(folder / name) for name in sorted(release.assets)]
    gh("release", "create", tag, "--repo", repo, "--verify-tag", "--draft", "--title", f"SecretBox {tag}",
       "--notes-file", str(folder / "RELEASE.md"), f"--prerelease={str(release.preview).lower()}", *assets)
    draft = json.loads(gh("release", "view", tag, "--repo", repo, "--json", "databaseId,isDraft,isPrerelease,assets,tagName"))
    expected = {name: "sha256:" + digest(folder / name) for name in release.assets}
    uploaded = {asset["name"]: asset["digest"] for asset in draft["assets"]}
    if (not draft["isDraft"] or draft["tagName"] != tag or draft["isPrerelease"] != release.preview
            or uploaded != expected or any(asset["state"] != "uploaded" for asset in draft["assets"])):
        raise ValueError("Remote draft verification failed. Inspect the draft before retrying.")
    check_tag()
    url = gh("api", "--method", "PATCH", f"repos/{repo}/releases/{draft['databaseId']}",
             "-F", "draft=false", "-f", "make_latest=false" if release.preview else "make_latest=legacy",
             "--jq", ".html_url")
    print(url, flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        gh("release", "download", tag, "--repo", repo, "--dir", tmp)
        check_files(Path(tmp), release.assets)
        for name in release.assets:
            if digest(Path(tmp) / name) != digest(folder / name):
                raise ValueError(f"Published download mismatch: {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "prepare", "publish"))
    parser.add_argument("tag")
    parser.add_argument("--dir", type=Path, default=Path("dist"))
    args = parser.parse_args()
    try:
        team = os.environ.get("MACOS_TEAM_ID", "")
        event = os.environ.get("GITHUB_EVENT_NAME")
        notarize = os.environ.get("NOTARIZE", "").lower() == "true"
        if args.command == "plan" and event == "workflow_dispatch" and not notarize:
            team = ""  # Ordinary rehearsals never request the signing environment.
        release = Release(args.tag, team)
        if args.command == "plan":
            if event == "push" or notarize:
                release.require_signing()
            print(f"tag={release.tag}\nversion={release.version}\nteam={release.team}")
            print(f"mac={release.mac}\nserver={release.server}")
            return
        repo, sha = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"]
        if args.command == "prepare":
            prepare(release, args.dir, repo, sha)
        else:
            publish(release, args.dir, repo, sha)
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
