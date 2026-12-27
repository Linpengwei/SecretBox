"""Exercise the real packaging scripts with offline stand-ins for the Apple tools."""
import base64
import os
import subprocess
from pathlib import Path

import pytest

from scripts import release

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "scripts/package-macos.sh"
VERIFY = ROOT / "scripts/verify-macos-dmg.sh"
TEAM = "ABCD123456"
CREDENTIALS = {
    "MACOS_CERTIFICATE_BASE64": base64.b64encode(b"fixture-p12").decode(),
    "MACOS_CERTIFICATE_PASSWORD": "fixture-passphrase",
    "NOTARY_KEY_BASE64": base64.b64encode(b"fixture-p8").decode(),
    "NOTARY_KEY_ID": "FAKEKEY123",
    "NOTARY_ISSUER_ID": "00000000-0000-0000-0000-000000000001",
}

# Keep the test boundary at the tool invocations, including error exits, without
# installing a certificate, calling Apple or touching any existing application.
TOOLS = "security codesign xcrun plutil ditto lipo hdiutil syspolicy_check spctl"
STAND_IN = r"""#!/bin/bash
set -eu
tool=$(basename "$0")
if env | grep -Eq '^(MACOS_CERTIFICATE_|NOTARY_)'; then echo leaked >>"$TMPDIR/events"; exit 10; fi
case "$tool $1" in
  "security find-identity")
    team=$MACOS_TEAM_ID
    if [[ $scenario == identity ]]; then team=OTHER12345; fi
    printf '1) %040d "Developer ID Application: Fixture (%s)"\n' 1 "$team" ;;
  "security delete-keychain") echo deleted >>"$TMPDIR/events" ;;
  "security import") test "$(cat "$2")" = fixture-p12 ;;
  "security "*) ;;
  "xcrun clang") touch "${!#}" ;;
  "xcrun notarytool")
    echo "$2" >>"$TMPDIR/events"
    case $2 in
      history) if [[ $scenario == auth ]]; then echo fixture-private-error >&2; exit 1; fi ;;
      submit) [[ "$3" == *.zip || "$3" == *.dmg ]] ;;
      wait) if [[ $scenario == timeout ]]; then exit 1; fi ;;
    esac ;;
  "xcrun stapler")
    echo "$2-${3##*.}" >>"$TMPDIR/events"
    if [[ $scenario == ticket && "$2" == validate && "$3" == *.dmg ]]; then exit 1; fi ;;
  "ditto -x") cp -R "$TMPDIR/input" "$4" ;;
  "ditto -c") touch "$5" ;;
  "ditto "*) cp -R "$1" "$2" ;;
  "plutil -extract")
    case $2 in
      CFBundleIdentifier) echo Hendrix.SecretBox ;;
      CFBundleExecutable) echo SecretBox ;;
      CFBundleShortVersionString) echo 1.0 ;;
      CFBundleVersion) echo 8 ;;
      id) echo 'aaaaaaaa-0000-0000-0000-000000000002' ;;
      status) if [[ $scenario == rejected ]]; then echo Invalid; else echo Accepted; fi ;;
      issues.0.message) echo "Fixture diagnostic" ;;
      *) exit 1 ;;
    esac ;;
  "lipo -archs") echo "arm64 x86_64" ;;
  "codesign --force")
    [[ " $* " == *' --timestamp '* ]]
    echo sign >>"$TMPDIR/events"
    touch "$TMPDIR/signed" ;;
  "codesign --verify") ;;
  "codesign --display")
    echo 'flags=0x10000(runtime)'
    if [[ -f "$TMPDIR/signed" ]]; then
      team=$MACOS_TEAM_ID
      if [[ $scenario == dmg-team && "${!#}" == *.dmg ]]; then team=OTHER12345; fi
      echo "Authority=Developer ID Application: Fixture"
      echo "TeamIdentifier=$team"
      if [[ $scenario != timestamp ]]; then echo "Timestamp=fixture"; fi
    else
      echo 'Signature=adhoc'
    fi ;;
  "hdiutil create")
    cp -R "$(dirname "${!#}")/volume" "$TMPDIR/volume"
    echo image >"${!#}" ;;
  "hdiutil verify") ;;
  "hdiutil attach")
    cp -R "$TMPDIR/volume/." "${@: -2:1}"
    touch "$TMPDIR/mounted" ;;
  "hdiutil detach") rm "$TMPDIR/mounted" ;;
  "syspolicy_check distribution")
    [[ "$2" == */Applications/SecretBox.app && ! -e "$TMPDIR/mounted" ]]
    echo installed >>"$TMPDIR/events"
    [[ $scenario != distribution ]] ;;
  "spctl --assess")
    echo "assess-$3" >>"$TMPDIR/events"
    [[ $scenario != "deny-$3" ]] ;;
  *) echo "Unexpected tool $tool $1" >&2; exit 1 ;;
esac
"""


def run(tmp_path, scenario, *, check=False):
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in TOOLS.split():
        executable = tools / tool
        executable.write_text(STAND_IN)
        executable.chmod(0o755)
    env = {
        "PATH": f"{tools}:/usr/bin:/bin", "MACOS_TEAM_ID": TEAM, **CREDENTIALS,
        "scenario": scenario, "TMPDIR": str(tmp_path),
    }
    args = ["--check-signing"]
    if not check:
        archive = tmp_path / "fixture.zip"
        archive.write_bytes(b"fixture")
        (tmp_path / "fixture.zip.sha256").write_text(f"{release.digest(archive)}  ./fixture.zip\n")
        app = tmp_path / "input/SecretBox.app/Contents"
        (app / "MacOS").mkdir(parents=True)
        (app / "Resources").mkdir()
        (app / "Resources/Assets.car").touch()
        (app / "Resources/AppIcon.icns").touch()
        (app / "MacOS/SecretBox").touch(mode=0o755)
        args = [archive, "1.0", "8", tmp_path]
    result = subprocess.run([PACKAGE, *args], env=env, capture_output=True, text=True, timeout=20)
    events = (tmp_path / "events").read_text().splitlines()
    assert "leaked" not in events and "deleted" in events
    for value in (*CREDENTIALS.values(), "fixture-private-error"):
        assert value not in result.stdout + result.stderr
    assert not list(tmp_path.glob(".secretbox-dmg.*"))
    assert not list(tmp_path.glob("secretbox-install.*"))
    assert not (tmp_path / "mounted").exists()
    if result.returncode:
        assert not list(tmp_path.glob("*.dmg*"))
    return result, events


@pytest.mark.parametrize("scenario", ["ok", "auth"])
def test_credential_check_signs_probe_without_submitting_software(tmp_path, scenario):
    result, events = run(tmp_path, scenario, check=True)
    assert events == ["sign", "history", "deleted"]
    assert (result.returncode == 0) == (scenario == "ok")
    assert not list(tmp_path.glob("*.dmg*"))


def test_signing_verifies_both_tickets_and_assesses_the_installed_copy(tmp_path):
    result, events = run(tmp_path, "ok")
    assert result.returncode == 0, result.stderr
    assert events == [
        "sign", "submit", "wait", "staple-app", "validate-app", "sign", "deleted",
        "submit", "wait", "staple-dmg", "validate-dmg", "validate-dmg", "assess-open",
        "validate-app", "installed", "assess-execute",
    ]
    assert (tmp_path / "fixture.dmg.sha256").read_text() == f"{release.digest(tmp_path / 'fixture.dmg')}  fixture.dmg\n"


@pytest.mark.parametrize("scenario", [
    "identity", "timestamp", "rejected", "timeout", "ticket", "dmg-team", "deny-open", "distribution", "deny-execute",
])
def test_no_installers_on_apple_or_policy_failure(tmp_path, scenario):
    result, events = run(tmp_path, scenario)
    assert result.returncode
    if scenario == "rejected":
        assert "Fixture diagnostic" in result.stderr and "staple-app" not in events
    if scenario == "timeout":
        assert "notarytool info aaaaaaaa-" in result.stderr and "staple-app" not in events
    if scenario in {"identity", "timestamp"}:
        assert "submit" not in events


@pytest.mark.parametrize("name", list(CREDENTIALS))
def test_partial_signing_secrets_cannot_enable_ad_hoc_fallback(tmp_path, name):
    archive = tmp_path / "fixture.zip"
    archive.write_bytes(b"fixture")
    (tmp_path / "fixture.zip.sha256").write_text(f"{release.digest(archive)}  ./fixture.zip\n")
    result = subprocess.run(
        [PACKAGE, archive, "1.0", "8", tmp_path], env={"PATH": os.environ["PATH"], name: CREDENTIALS[name]},
        capture_output=True, text=True, timeout=5,
    )
    assert result.returncode and "MACOS_TEAM_ID" in result.stderr


def test_installer_verification_rejects_modified_image_before_mount(tmp_path):
    image = tmp_path / "fixture.dmg"
    image.write_bytes(b"fixture")
    (tmp_path / "fixture.dmg.sha256").write_text(f"{release.digest(image)}  fixture.dmg\n")
    image.write_bytes(b"modified")
    result = subprocess.run([VERIFY, image, "1.0", "8", TEAM], capture_output=True, text=True, timeout=5)
    assert result.returncode and "DMG checksum mismatch" in result.stderr
