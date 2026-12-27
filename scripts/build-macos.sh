#!/usr/bin/env bash
# Never change an installed app or start it. Developer ID signing is a separate release step.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}
derived="${SECRETBOX_DERIVED_DATA:-$root/.derived-release}"
app="$derived/Build/Products/Release/SecretBox.app"

usage() {
  echo "Usage: ./scripts/build-macos.sh [--universal] [--version VERSION BUILD] [--archive NEW.zip]"
  echo "Build for this Mac or both Mac architectures. Optionally create a verified ZIP and SHA-256 file."
}

archive=''
version=''
build=''
arch=$(uname -m)
while (( $# )); do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --universal) arch=universal; shift ;;
    --version)
      [[ $# -ge 3 && "$2" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ && "$3" =~ ^[1-9][0-9]*$ ]] || { usage >&2; exit 2; }
      version=$2
      build=$3
      shift 3
      ;;
    --archive)
      [[ $# -ge 2 && "$2" == *.zip ]] || { usage >&2; exit 2; }
      archive=$2
      if [[ -e "$archive" || -L "$archive" || -e "$archive.sha256" || -L "$archive.sha256" ]]; then
        echo "Choose a new archive and checksum path." >&2
        exit 2
      fi
      shift 2
      ;;
    *) usage >&2; exit 2 ;;
  esac
done

if [[ "$(uname -s)" != Darwin || ! -x "$DEVELOPER_DIR/usr/bin/xcodebuild" ]]; then
  echo "Use macOS with Xcode 26.3+, or set DEVELOPER_DIR to your Xcode Developer directory." >&2
  exit 2
fi

options=(-destination "platform=macOS,arch=$arch" ONLY_ACTIVE_ARCH=YES)
if [[ "$arch" == universal ]]; then
  options=(-destination generic/platform=macOS ONLY_ACTIVE_ARCH=NO "ARCHS=arm64 x86_64")
fi
if [[ -n "$version" ]]; then
  options+=("MARKETING_VERSION=$version" "CURRENT_PROJECT_VERSION=$build")
fi

xcodebuild -quiet -project "$root/SecretBox/SecretBox.xcodeproj" -scheme SecretBox \
  -configuration Release "${options[@]}" -derivedDataPath "$derived" \
  CODE_SIGN_IDENTITY=- CODE_SIGN_STYLE=Manual DEVELOPMENT_TEAM= \
  DEPLOYMENT_POSTPROCESSING=YES CLANG_COVERAGE_MAPPING=NO build
"$root/scripts/verify-macos.sh" "$app" "$arch" "$version" "$build"
printf 'Built and verified a local %s app at\n%s\n' "$arch" "$app"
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
  "$root/scripts/verify-macos.sh" "$stage/verify/SecretBox.app" "$arch" "$version" "$build"
  (cd "$stage" && shasum -a 256 "./$name" >"$name.sha256")
  # Publish only complete files. A concurrent build cannot replace an archive.
  ln "$stage/$name" "$output/$name"
  ln "$stage/$name.sha256" "$output/$name.sha256"
  printf 'Verified ZIP and SHA-256 file saved in %s\n' "$output"
fi
