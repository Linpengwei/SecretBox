#!/usr/bin/env bash
# Shared xcodebuild entry point. XCTest discovers suites and methods. The
# platform-specific UI tests compile only on the platform they exercise.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
platform=${1:-macos}
mode=${2:-full}
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}
cd "$root/SecretBox"

case "$platform" in
  macos)
    destination="platform=macOS,arch=$(uname -m)"
    derived="$root/.derived"
    ;;
  ios)
    destination="platform=iOS Simulator,name=${SECRETBOX_SIMULATOR:-iPhone 17}"
    derived="$root/.derived-ios"
    ;;
  *) echo "Choose macos or ios." >&2; exit 2 ;;
esac

# Keep XCTest attachments. Avoid collecting machine-wide diagnostics on a personal vault host.
derived="${SECRETBOX_DERIVED_DATA:-$derived}"
common=(-collect-test-diagnostics never -project SecretBox.xcodeproj -scheme SecretBox -destination "$destination"
        -parallel-testing-enabled NO -derivedDataPath "$derived")
units=(-only-testing:SecretBoxTests -skip-testing:SecretBoxTests/DocsScreenshotsTests)
ui=(-only-testing:SecretBoxUITests)
case "$mode" in
  full) selection=("${units[@]}" "${ui[@]}") ;;
  unit|functional)
    selection=("${units[@]}")
    if [[ "$platform" == macos ]]; then selection+=(-skip-testing:SecretBoxTests/ViewSnapshotTests); fi
    if [[ "$mode" == functional ]]; then selection+=("${ui[@]}"); fi
    ;;
  ui) selection=("${ui[@]}") ;;
  standalone)
    [[ "$platform" == macos ]] || { echo "Standalone XCTest requires macOS." >&2; exit 2; }
    ;;
  snapshots)
    [[ "$platform" == macos ]] || { echo "Snapshots require macOS." >&2; exit 2; }
    selection=(-only-testing:SecretBoxTests/ViewSnapshotTests)
    ;;
  docs)
    [[ "$platform" == macos ]] || { echo "Documentation rendering requires macOS." >&2; exit 2; }
    export TEST_RUNNER_SECRETBOX_DOCS_RENDER=1
    selection=(-only-testing:SecretBoxTests/DocsScreenshotsTests)
    ;;
  sample) selection=(-only-testing:SecretBoxTests/SecretBoxAppModelTests/testDiverseFiftySampleSetPersistAndClassify) ;;
  *) echo "Choose full, functional, unit, ui, standalone, snapshots, docs, or sample." >&2; exit 2 ;;
esac

work=$(mktemp -d "${TMPDIR:-/tmp}/secretbox-xctest.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
log="$work/output.log"
echo "Testing $platform ($mode) on $destination"
# An unavailable IDE test session can block even non-UI tests. This opt-in
# path uses the same Debug build and the Xcode XCTest runner. No UI actions,
# credentials from the caller's environment or documentation writes.
if [[ "$mode" == standalone ]]; then
  xcodebuild "${common[@]}" build-for-testing
  app="$derived/Build/Products/Debug/SecretBox.app/Contents"
  platform_dir="$DEVELOPER_DIR/Platforms/MacOSX.platform/Developer"
  env -i PATH=/usr/bin:/bin HOME="$HOME" USER="$USER" TMPDIR="${TMPDIR:-/tmp}" \
    DEVELOPER_DIR="$DEVELOPER_DIR" LLVM_PROFILE_FILE="$work/coverage-%p.profraw" DYLD_LIBRARY_PATH="$app/MacOS:$platform_dir/usr/lib" \
    DYLD_FRAMEWORK_PATH="$platform_dir/Library/Frameworks" \
    "$DEVELOPER_DIR/usr/bin/xctest" -XCTest All "$app/PlugIns/SecretBoxTests.xctest" 2>&1 | tee "$log"
  grep -Eq 'Executed [1-9][0-9]* test' "$log" || { echo "No XCTest cases ran." >&2; exit 1; }
  exit 0
fi

run_tests() {
  local status=0
  xcodebuild "${common[@]}" test "${selection[@]}" 2>&1 | tee "$log" || status=$?
  if grep -Eq 'Sandbox restriction|testmanagerd.control was invalidated' "$log"; then
    echo "XCTest automation is unavailable. Run in a normal Terminal or Xcode session." >&2
    return 2
  fi
  if [[ "$status" -eq 0 ]] && ! grep -Eq 'Executed [1-9][0-9]* test' "$log"; then
    echo "No executed XCTest cases were reported." >&2
    return 1
  fi
  return "$status"
}

if run_tests; then
  exit 0
else
  status=$?
fi
# Never hide assertions with a retry. Only retry a missing automation host.
if grep -q 'Timed out while enabling automation mode' "$log" && ! grep -q 'Test Case .* failed' "$log"; then
  echo "XCTest automation timed out. Retrying once."
  run_tests
else
  exit "$status"
fi
