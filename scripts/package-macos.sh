#!/usr/bin/env bash
# Turn the tested universal ZIP into a drag-to-install disk image. Never launch the app.
set -euo pipefail
set +x
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
fail() { echo "Mac packaging failed: $*" >&2; exit 1; }

[[ $# == 4 && "$1" == *.zip ]] || fail "usage: package-macos.sh ZIP VERSION BUILD OUTPUT_DIR"
archive=$1
version=$2
build=$3
name=$(basename "$archive" .zip)
[[ $name =~ ^[A-Za-z0-9._-]+$ ]] || fail "invalid archive name"
[[ -f "$archive" && ! -L "$archive" && -f "$archive.sha256" && ! -L "$archive.sha256" ]] || fail "missing ZIP or checksum"
expected=$(cd "$(dirname "$archive")" && shasum -a 256 "./$name.zip")
[[ $(cat "$archive.sha256") == "$expected" ]] || fail "ZIP checksum mismatch"

mkdir -p "$4"
output=$(cd "$4" && pwd)
for file in "$output/$name.dmg" "$output/$name.dmg.sha256"; do
  [[ ! -e "$file" && ! -L "$file" ]] || fail "choose a new output path"
done
team=${MACOS_TEAM_ID:-}
if [[ -z "$team" && -n "${MACOS_CERTIFICATE_BASE64:-}${NOTARY_KEY_BASE64:-}" ]]; then
  fail "MACOS_TEAM_ID is required when signing credentials are present"
fi
if [[ -n "$team" ]]; then
  [[ $team =~ ^[A-Z0-9]{10}$ ]] || fail "invalid Apple team ID"
  : "${MACOS_CERTIFICATE_BASE64:?Missing Developer ID Application certificate}"
  : "${MACOS_CERTIFICATE_PASSWORD:?Missing certificate password}"
  : "${NOTARY_KEY_BASE64:?Missing App Store Connect team API key}"
  : "${NOTARY_KEY_ID:?Missing key ID}" "${NOTARY_ISSUER_ID:?Missing issuer ID}"
fi

work=$(mktemp -d "$output/.secretbox-dmg.XXXXXXXX")
volume="$work/volume"
mount="$work/mounted"
app="$volume/SecretBox.app"
image="$work/$name.dmg"
mounted=false
keychain=''
cleanup() {
  rm -f -- "$work/developer.p12" "$work/AuthKey.p8"
  if [[ -n "$keychain" ]]; then security delete-keychain "$keychain" || true; fi
  if [[ "$mounted" == true ]]; then hdiutil detach "$mount" -quiet || return 1; fi
  rm -rf -- "$work"
}
trap cleanup EXIT

ditto -x -k "$archive" "$work/input"
mkdir "$volume" "$mount"
mv "$work/input/SecretBox.app" "$app"
"$root/scripts/verify-macos.sh" "$app" universal "$version" "$build"
ln -s /Applications "$volume/Applications"
cp "$root/LICENSE" "$volume/LICENSE.txt"

# Signing is isolated from compilation. The runner only needs this keychain
# for the lifetime of this script. A failed notarization cannot downgrade a build.
sign_and_staple() {
  local target=$1 submission=$2
  if [[ "$target" == "$app" ]]; then
    codesign --force --timestamp --options runtime --keychain "$keychain" --sign "$identity" "$app"
    ditto -c -k --keepParent "$app" "$submission"
  else
    codesign --force --timestamp --keychain "$keychain" --sign "$identity" "$target"
  fi
  xcrun notarytool submit "$submission" --key "$work/AuthKey.p8" --key-id "$NOTARY_KEY_ID" \
    --issuer "$NOTARY_ISSUER_ID" --wait --timeout 20m --output-format json >"$work/result.json"
  [[ $(plutil -extract status raw "$work/result.json") == Accepted ]] || fail "Apple did not accept the submission"
  xcrun stapler staple "$target"
  xcrun stapler validate "$target"
}

if [[ -n "$team" ]]; then
  keychain="$work/temporary.keychain-db"
  password=$(openssl rand -hex 32)
  security create-keychain -p "$password" "$keychain"
  security set-keychain-settings -lut 3600 "$keychain"
  security unlock-keychain -p "$password" "$keychain"
  printf '%s' "$MACOS_CERTIFICATE_BASE64" | /usr/bin/base64 -D >"$work/developer.p12"
  printf '%s' "$NOTARY_KEY_BASE64" | /usr/bin/base64 -D >"$work/AuthKey.p8"
  security import "$work/developer.p12" -k "$keychain" -P "$MACOS_CERTIFICATE_PASSWORD" -T /usr/bin/codesign >/dev/null
  rm -f -- "$work/developer.p12"
  unset MACOS_CERTIFICATE_BASE64 MACOS_CERTIFICATE_PASSWORD NOTARY_KEY_BASE64
  security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain" >/dev/null
  identity=$(security find-identity -v -p codesigning "$keychain" |
    awk -v team="($team)" '/Developer ID Application:/ && index($0,team) {print $2}')
  [[ $identity =~ ^[0-9A-Fa-f]{40}$ ]] || fail "expected one matching Developer ID Application identity"
  sign_and_staple "$app" "$work/submit.zip"
fi

hdiutil create -quiet -format UDZO -fs HFS+ -volname SecretBox -srcfolder "$volume" "$image"
if [[ -n "$team" ]]; then
  sign_and_staple "$image" "$image"
  rm -f -- "$work/AuthKey.p8"
  codesign --verify --strict "$image"
  spctl --assess --type open --context context:primary-signature "$image"
fi
hdiutil verify -quiet "$image"
hdiutil attach -quiet -readonly -nobrowse -noautoopen -mountpoint "$mount" "$image"
mounted=true
[[ $(readlink "$mount/Applications") == /Applications ]] || fail "Applications shortcut"
cmp "$root/LICENSE" "$mount/LICENSE.txt"
"$root/scripts/verify-macos.sh" "$mount/SecretBox.app" universal "$version" "$build" "$team"
if [[ -n "$team" ]]; then
  xcrun stapler validate "$mount/SecretBox.app"
  spctl --assess --type execute "$mount/SecretBox.app"
fi
hdiutil detach -quiet "$mount"
mounted=false
(cd "$work" && shasum -a 256 "$name.dmg" >"$name.dmg.sha256")
ln "$image" "$output/$name.dmg"
ln "$image.sha256" "$output/$name.dmg.sha256"
echo "Verified universal disk image and checksum in $output"
