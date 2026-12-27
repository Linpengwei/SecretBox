#!/usr/bin/env bash
# One portable Python suite, with full Apple checks when requested.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
mode=${1:-}
if [[ -z "$mode" ]]; then
  if [[ "$(uname -s)" == Darwin ]]; then mode=--all; else mode=--python; fi
fi
case "$mode" in
  --python) ;;
  --all) [[ "$(uname -s)" == Darwin ]] || { echo "Apple checks need macOS and Xcode." >&2; exit 2; } ;;
  *) echo "Usage: ./scripts/test.sh [--python|--all]" >&2; exit 2 ;;
esac

if [[ -z "${VIRTUAL_ENV:-}" && -x .venv/bin/python3 ]]; then
  export PATH="$PWD/.venv/bin:$PATH"
fi
echo "Running $mode using $(python3 --version)"
python3 scripts/check-docs.py
python3 -m ruff check .
python3 -m pytest -q scripts/test_release.py scripts/test_macos_signing.py
(cd server && unset SECRETBOX_TEST_DATABASE_URL && python3 -m pytest tests -q)
(cd mcp-server && python3 -m pytest -q)
SECRETBOX_KEYCHAIN_ACCOUNT=secretbox-fuzzy-eval python3 mcp-server/fuzzy_eval.py
out=$(mktemp -d "${TMPDIR:-/tmp}/secretbox-persona.XXXXXXXX")
trap 'rm -rf -- "$out"' EXIT
python3 server/scripts/run_persona_suite.py --out-dir "$out"

if [[ "$mode" == --all ]]; then
  ./scripts/test-macos.sh
  ./scripts/test-ios.sh
  python3 scripts/test-apple-server.py
fi
