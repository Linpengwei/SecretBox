#!/usr/bin/env bash
# Check the build product, the copy in the ZIP and the app on the mounted DMG.
set -euo pipefail
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
app=${1:?Expected SecretBox.app}
expected=${2:?Expected arm64, x86_64 or universal}
version=${3:-}
build=${4:-}
team=${5:-}
binary="$app/Contents/MacOS/SecretBox"
info="$app/Contents/Info.plist"

fail() { echo "Invalid SecretBox app: $*" >&2; exit 1; }

codesign --verify --deep --strict --all-architectures "$app"
[[ -d "$app" && ! -L "$app" && -x "$binary" && ! -L "$binary" ]] || fail "missing app or executable"
[[ $(plutil -extract CFBundleIdentifier raw "$info") == Hendrix.SecretBox ]] || fail "bundle identifier"
[[ $(plutil -extract CFBundleExecutable raw "$info") == SecretBox ]] || fail "executable name"
if [[ -n "$version" ]]; then
  [[ $(plutil -extract CFBundleShortVersionString raw "$info") == "$version" ]] || fail "version"
  [[ $(plutil -extract CFBundleVersion raw "$info") == "$build" ]] || fail "build number"
fi

archs=$(lipo -archs "$binary")
if [[ "$expected" == universal ]]; then
  [[ "$archs" == 'arm64 x86_64' || "$archs" == 'x86_64 arm64' ]] || fail "expected both Mac architectures"
else
  [[ "$archs" == "$expected" ]] || fail "expected $expected"
fi
for cpu in $archs; do
  signature=$(codesign --display --architecture "$cpu" --verbose=4 "$app" 2>&1)
  entitlements=$(codesign --display --architecture "$cpu" --entitlements - --xml "$app")
  [[ "$signature" == *'runtime)'* && "$entitlements" != *'com.apple.security.get-task-allow'* ]] ||
    fail "$cpu requires the hardened runtime and must exclude debugger access"
  if [[ -n "$team" ]]; then
    [[ "$signature" == *'Authority=Developer ID Application:'* && "$signature" == *'Timestamp='* ]] ||
      fail "expected a timestamped Developer ID Application signature on $cpu"
    grep -Fxq "TeamIdentifier=$team" <<< "$signature" || fail "unexpected signing team on $cpu"
  else
    [[ "$signature" == *'Signature=adhoc'* ]] || fail "expected a local ad-hoc signature"
  fi
done

# Synchronized folders can contribute ignored files. Check after each transfer.
if [[ -z "$team" ]]; then
  # Only the executable and Xcode's bundle metadata may accompany the assets.
  extra=$(cd "$app" && find . ! -type d ! \( -type f \( \
    -path ./Contents/Info.plist -o -path ./Contents/PkgInfo -o -path ./Contents/MacOS/SecretBox \
    -o -path ./Contents/_CodeSignature/CodeResources -o -path './Contents/Resources/*' \) \) -print)
  [[ -z "$extra" ]] || fail "unexpected files in the build product"
fi
resources="$app/Contents/Resources"
unexpected=$(cd "$resources" && find . -mindepth 1 ! \( -type f \( -path ./Assets.car -o -path ./AppIcon.icns \) \) -print)
[[ -z "$unexpected" && -f "$resources/Assets.car" && -f "$resources/AppIcon.icns" ]] || fail "unexpected resources"
if LC_ALL=C grep -aqF -e SECRETBOX_UI_TEST -e __llvm_covmap -e __llvm_prf -e "$root/" -e '/Users/runner/work/' "$binary"; then
  fail "UI-test switches, coverage instrumentation or local source paths in the Release executable"
fi
