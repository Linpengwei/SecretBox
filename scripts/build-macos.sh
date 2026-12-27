#!/usr/bin/env bash
# Build a local, ad-hoc signed app. Never change an installed app or start it.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}
derived="${SECRETBOX_DERIVED_DATA:-$root/.derived-release}"
app="$derived/Build/Products/Release/SecretBox.app"

usage() {
  echo "Usage: ./scripts/build-macos.sh [--archive NEW.zip]"
  echo "Build SecretBox.app for this Mac. Optionally create a verified local ZIP and SHA-256 file."
}

archive=
case "${1:-}" in
  "") ;;
  --help|-h) usage; exit 0 ;;
  --archive)
    [[ $# == 2 && "$2" == *.zip ]] || { usage >&2; exit 2; }
    archive=$2
    if [[ -e "$archive" || -L "$archive" || -e "$archive.sha256" || -L "$archive.sha256" ]]; then
      echo "Choose a new archive and checksum path." >&2
      exit 2
    fi
    ;;
  *) usage >&2; exit 2 ;;
esac

if [[ "$(uname -s)" != Darwin || ! -x "$DEVELOPER_DIR/usr/bin/xcodebuild" ]]; then
  echo "Use macOS with Xcode 26.3+, or set DEVELOPER_DIR to your Xcode Developer directory." >&2
  exit 2
fi

verify_release() {
  local target=$1 entitlements signature resources unexpected
  codesign --verify --deep --strict "$target"
  signature=$(codesign --display --verbose "$target" 2>&1)
  entitlements=$(codesign --display --entitlements - --xml "$target")
  if [[ "$signature" != *"runtime)"* || "$entitlements" == *"com.apple.security.get-task-allow"* ]]; then
    echo "Release requires the hardened runtime and must exclude debugger access." >&2
    exit 1
  fi
  # Xcode can copy ignored files from synchronized folders into the app.
  resources="$target/Contents/Resources"
  unexpected=$(cd "$resources" && find . -mindepth 1 ! \( -type f \( -path ./Assets.car -o -path ./AppIcon.icns \) \) -print)
  if [[ -n "$unexpected" || ! -f "$resources/Assets.car" || ! -f "$resources/AppIcon.icns" ]]; then
    echo "Unexpected app resources. Check target membership and the compiled asset catalog." >&2
    exit 1
  fi
  if LC_ALL=C grep -aqF -e SECRETBOX_UI_TEST -e __llvm_covmap -e __llvm_prf -e "$root/" "$target/Contents/MacOS/SecretBox"; then
    echo "Release binary contains UI-test switches, coverage instrumentation or local source paths." >&2
    exit 1
  fi
}

xcodebuild -quiet -project "$root/SecretBox/SecretBox.xcodeproj" -scheme SecretBox \
  -configuration Release -destination "platform=macOS,arch=$(uname -m)" \
  -derivedDataPath "$derived" CODE_SIGN_IDENTITY=- CODE_SIGN_STYLE=Manual \
  DEVELOPMENT_TEAM= ONLY_ACTIVE_ARCH=YES DEPLOYMENT_POSTPROCESSING=YES CLANG_COVERAGE_MAPPING=NO build
verify_release "$app"
printf 'Built and verified a local %s app at\n%s\n' "$(uname -m)" "$app"
printf 'Open this build with  open %q\n' "$app"
printf 'For regular use, copy SecretBox.app into Applications. This developer build is not notarized.\n'

if [[ -n "$archive" ]]; then
  output=$(dirname -- "$archive")
  name=$(basename -- "$archive")
  mkdir -p -- "$output"
  output=$(cd "$output" && pwd)
  stage=$(mktemp -d "$output/.secretbox-zip.XXXXXXXX")
  trap 'rm -rf -- "$stage"' EXIT
  ditto -c -k --norsrc --keepParent "$app" "$stage/$name"
  ditto -x -k "$stage/$name" "$stage/verify"
  verify_release "$stage/verify/SecretBox.app"
  (cd "$stage" && shasum -a 256 "./$name" >"$name.sha256")
  # Publish only complete files. A concurrent build cannot replace an archive.
  ln "$stage/$name" "$output/$name"
  ln "$stage/$name.sha256" "$output/$name.sha256"
  printf 'Verified ZIP and SHA-256 file saved in %s\n' "$output"
fi
