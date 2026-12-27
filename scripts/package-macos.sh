#!/usr/bin/env bash
# Use an isolated Mac for signing. Never launch the app or install an identity in the login keychain.
set -euo pipefail
set +x
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}
# Child processes only receive the specific arguments or files they need.
export -n MACOS_CERTIFICATE_BASE64 MACOS_CERTIFICATE_PASSWORD NOTARY_KEY_BASE64 NOTARY_KEY_ID NOTARY_ISSUER_ID
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
fail() { echo "Mac packaging failed: $*" >&2; exit 1; }

check_only=false
if [[ $# == 1 && "$1" == --check-signing ]]; then
  check_only=true
  output=${TMPDIR:-/tmp}
else
  [[ $# == 4 && "$1" == *.zip ]] || fail "usage: package-macos.sh ZIP VERSION BUILD OUTPUT_DIR | --check-signing"
  archive=$1
  version=$2
  build=$3
  name=$(basename "$archive" .zip)
  [[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || fail "invalid archive name"
  [[ -f "$archive" && ! -L "$archive" && -f "$archive.sha256" && ! -L "$archive.sha256" ]] || fail "missing ZIP or checksum"
  expected=$(cd "$(dirname "$archive")" && shasum -a 256 "./$name.zip")
  [[ $(cat "$archive.sha256") == "$expected" ]] || fail "ZIP checksum mismatch"
  mkdir -p "$4"
  output=$(cd "$4" && pwd)
  for file in "$output/$name.dmg" "$output/$name.dmg.sha256"; do
    [[ ! -e "$file" && ! -L "$file" ]] || fail "choose a new output path"
  done
fi

team=${MACOS_TEAM_ID:-}
uuid='^[[:xdigit:]]{8}-[[:xdigit:]]{4}-[[:xdigit:]]{4}-[[:xdigit:]]{4}-[[:xdigit:]]{12}$'
if [[ -z "$team" ]]; then
  [[ "$check_only" == false && -z "${MACOS_CERTIFICATE_BASE64:-}${MACOS_CERTIFICATE_PASSWORD:-}${NOTARY_KEY_BASE64:-}${NOTARY_KEY_ID:-}${NOTARY_ISSUER_ID:-}" ]] ||
    fail "MACOS_TEAM_ID is required for signing"
else
  [[ $team =~ ^[A-Z0-9]{10}$ ]] || fail "invalid Apple team ID"
  : "${MACOS_CERTIFICATE_BASE64:?Missing Developer ID Application certificate (MACOS_CERTIFICATE_BASE64)}"
  : "${MACOS_CERTIFICATE_PASSWORD:?Missing MACOS_CERTIFICATE_PASSWORD}"
  : "${NOTARY_KEY_BASE64:?Missing NOTARY_KEY_BASE64}"
  [[ "${NOTARY_KEY_ID:-}" =~ ^[A-Za-z0-9]+$ ]] || fail "missing or invalid NOTARY_KEY_ID"
  [[ "${NOTARY_ISSUER_ID:-}" =~ $uuid ]] || fail "expected team API key issuer UUID in NOTARY_ISSUER_ID"
fi

work=$(mktemp -d "$output/.secretbox-dmg.XXXXXXXX")
keychain=''
cleanup() {
  if [[ -n "$keychain" ]]; then security delete-keychain "$keychain" || true; fi
  rm -rf -- "$work"
}
trap cleanup EXIT

load_identity() {
  local password
  keychain="$work/temporary.keychain-db"
  password=$(openssl rand -hex 32)
  security create-keychain -p "$password" "$keychain"
  security set-keychain-settings -lut 3600 "$keychain"
  security unlock-keychain -p "$password" "$keychain"
  (umask 077
    printf '%s' "$MACOS_CERTIFICATE_BASE64" | /usr/bin/base64 --decode >"$work/developer.p12" || fail "invalid MACOS_CERTIFICATE_BASE64"
    printf '%s' "$NOTARY_KEY_BASE64" | /usr/bin/base64 --decode >"$work/AuthKey.p8" || fail "invalid NOTARY_KEY_BASE64"
  )
  unset MACOS_CERTIFICATE_BASE64 NOTARY_KEY_BASE64
  security import "$work/developer.p12" -f pkcs12 -k "$keychain" -P "$MACOS_CERTIFICATE_PASSWORD" -T /usr/bin/codesign >/dev/null ||
    fail "cannot import PKCS#12, check the export and MACOS_CERTIFICATE_PASSWORD"
  rm -f -- "$work/developer.p12"
  unset MACOS_CERTIFICATE_PASSWORD
  security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain" >/dev/null
  identity=$(security find-identity -v -p codesigning "$keychain" |
    awk -v team="($team)" '/Developer ID Application:/ && index($0,team) {print $2}')
  [[ $identity =~ ^[0-9A-Fa-f]{40}$ ]] || fail "expected one valid Developer ID Application identity with its private key for MACOS_TEAM_ID"
}

notary() {
  xcrun notarytool "$@" --key "$work/AuthKey.p8" --key-id "$NOTARY_KEY_ID" \
    --issuer "$NOTARY_ISSUER_ID" 2>"$work/notary.err"
}

if [[ "$check_only" == true ]]; then
  load_identity
  printf '%s\n' 'int main(void) { return 0; }' | xcrun clang -x c - -o "$work/probe"
  codesign --force --timestamp --options runtime --keychain "$keychain" --sign "$identity" "$work/probe"
  codesign --verify --strict "$work/probe"
  notary history --output-format json >/dev/null || fail "notary service authentication failed, check the team API key, key ID and issuer"
  echo "Verified Developer ID signing for $team and notary service access. No software submitted."
  exit 0
fi

volume="$work/volume"
app="$volume/SecretBox.app"
image="$work/$name.dmg"
ditto -x -k "$archive" "$work/input"
mkdir "$volume"
mv "$work/input/SecretBox.app" "$app"
"$root/scripts/verify-macos.sh" "$app" universal "$version" "$build"
ln -s /Applications "$volume/Applications"
cp "$root/LICENSE" "$volume/LICENSE.txt"

# Save the submission ID before waiting. Apple continues processing after a timeout.
notarize() {
  local target=$1 submission=$2 id status issue wait_failed=false
  notary submit "$submission" --no-wait --output-format json >"$work/submission.json" ||
    fail "could not submit $(basename "$target") to Apple, check signing credentials and network access"
  id=$(plutil -extract id raw "$work/submission.json")
  [[ "$id" =~ $uuid ]] || fail "missing Apple submission ID"
  echo "Apple notarization of $(basename "$target") submitted as $id"
  notary wait "$id" --timeout 20m --output-format json >"$work/result.json" || wait_failed=true
  status=$(plutil -extract status raw "$work/result.json" 2>/dev/null) || status=''
  if [[ "$status" == Invalid || "$status" == Rejected ]]; then
    if notary log "$id" >"$work/log.json" &&
       issue=$(plutil -extract issues.0.message raw "$work/log.json" 2>/dev/null); then
      printf 'First Apple diagnostic: %s\n' "${issue%%$'\n'*}" >&2
    fi
    fail "Apple did not accept $(basename "$target"), inspect notarytool log $id"
  fi
  if [[ "$wait_failed" == true || "$status" != Accepted ]]; then
    fail "waiting for Apple failed or timed out, check notarytool info $id before resubmitting"
  fi
  xcrun stapler staple "$target"
  xcrun stapler validate "$target"
}

if [[ -n "$team" ]]; then
  load_identity
  codesign --force --timestamp --options runtime --keychain "$keychain" --sign "$identity" "$app"
  "$root/scripts/verify-macos.sh" "$app" universal "$version" "$build" "$team"
  ditto -c -k --keepParent "$app" "$work/submit.zip"
  notarize "$app" "$work/submit.zip"
fi

hdiutil create -quiet -format UDZO -fs HFS+ -volname SecretBox -srcfolder "$volume" "$image"
if [[ -n "$team" ]]; then
  codesign --force --timestamp --identifier Hendrix.SecretBox.dmg --keychain "$keychain" --sign "$identity" "$image"
  codesign --verify --strict "$image"
  security delete-keychain "$keychain"
  keychain=''
  notarize "$image" "$image"
  rm -f -- "$work/AuthKey.p8"
fi
(cd "$work" && shasum -a 256 "$name.dmg" >"$name.dmg.sha256")
"$root/scripts/verify-macos-dmg.sh" "$image" "$version" "$build" "${team:-ad-hoc}"
ln "$image" "$output/$name.dmg"
ln "$image.sha256" "$output/$name.dmg.sha256"
echo "Verified universal disk image and checksum in $output"
