#!/usr/bin/env bash
# Check the downloaded disk image and a copy installed outside the mounted volume.
set -euo pipefail
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
fail() { echo "Invalid SecretBox installer: $*" >&2; exit 1; }

[[ $# == 4 && "$1" == *.dmg ]] || fail "usage: verify-macos-dmg.sh DMG VERSION BUILD TEAM_ID|ad-hoc"
image=$1
version=$2
build=$3
team=$4
[[ "$version" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ && "$build" =~ ^[1-9][0-9]*$ ]] || fail "invalid version or build"
[[ "$team" == ad-hoc || "$team" =~ ^[A-Z0-9]{10}$ ]] || fail "expected Apple team ID or explicit ad-hoc check"
[[ -f "$image" && ! -L "$image" && -f "$image.sha256" && ! -L "$image.sha256" ]] || fail "missing DMG or checksum"
name=$(basename "$image")
[[ "$name" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || fail "invalid DMG name"
expected=$(cd "$(dirname "$image")" && shasum -a 256 "$name")
[[ $(cat "$image.sha256") == "$expected" ]] || fail "DMG checksum mismatch"

hdiutil verify -quiet "$image"
if [[ "$team" == ad-hoc ]]; then
  team=''
else
  codesign --verify --strict "$image"
  signature=$(codesign --display --verbose=4 "$image" 2>&1)
  [[ "$signature" == *'Authority=Developer ID Application:'* && "$signature" == *'Timestamp='* ]] ||
    fail "missing timestamped Developer ID Application signature on the DMG"
  grep -Fxq "TeamIdentifier=$team" <<< "$signature" || fail "unexpected DMG signing team"
  xcrun stapler validate "$image"
  spctl --assess --type open --context context:primary-signature --verbose=2 "$image"
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/secretbox-install.XXXXXXXX")
mount="$work/mount"
app="$work/Applications/SecretBox.app"
mounted=false
cleanup() {
  if [[ "$mounted" == true ]]; then hdiutil detach -quiet "$mount" || return 1; fi
  rm -rf -- "$work"
}
trap cleanup EXIT
mkdir "$mount" "$work/Applications"
hdiutil attach -quiet -readonly -nobrowse -noautoopen -mountpoint "$mount" "$image"
mounted=true
[[ $(readlink "$mount/Applications") == /Applications ]] || fail "Applications shortcut"
cmp "$root/LICENSE" "$mount/LICENSE.txt"
[[ -d "$mount/SecretBox.app" && ! -L "$mount/SecretBox.app" ]] || fail "missing application"
ditto "$mount/SecretBox.app" "$app"
hdiutil detach -quiet "$mount"
mounted=false

"$root/scripts/verify-macos.sh" "$app" universal "$version" "$build" "$team"
if [[ -n "$team" ]]; then
  xcrun stapler validate "$app"
  syspolicy_check distribution "$app"
  spctl --assess --type execute --verbose=2 "$app"
  echo "Verified both stapled tickets and Gatekeeper assessments for team $team on $(uname -m)."
else
  echo "Ad-hoc rehearsal only. No Apple notarization or Gatekeeper approval."
fi
