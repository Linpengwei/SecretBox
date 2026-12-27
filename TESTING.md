**English** · [简体中文](TESTING.zh-CN.md)

# Testing SecretBox

## Choose local checks

Start at the affected behavior. Expand coverage when several clients share a format or security boundary. The combined run is useful for cross-project work. A documentation typo does not need Xcode or Docker.

| Change | Useful checks from the repository root |
| --- | --- |
| Rules, guides, links | `git diff --check` and `python3 scripts/check-docs.py`. Check instructions against the code, both language versions and any changed command. |
| Apple session, storage or permissions | `./scripts/test-macos.sh unit`. Run iOS units for shared behavior and UI cases for the affected interaction. |
| Layout or navigation | `./scripts/test-macos.sh ui` or `./scripts/test-ios.sh ui`. Compare Mac snapshots for changed screens. |
| Server logic | Activate the [Python environment](#python-environment). Start with a focused test, for example `(cd server && python -m pytest tests/test_vault_lifecycle.py -q)`. |
| Dashboard | Run `server/tests/test_dashboard.py` with pytest and the [Chrome flow](#browser-and-client-contracts). |
| MCP permissions or setup | `(cd mcp-server && python -m pytest -q)`. Use the offline evaluation for search or tool changes. |
| Capture or search | Exercise affected parsers, [synthetic scenarios and quality floors](#security-coverage). Check both positive and negative cases. |
| Packaging or release automation | Run `python3 -m pytest -q scripts/test_release.py scripts/test_macos_signing.py`. Build the affected package and [rehearse the workflow](RELEASING.md#rehearse-a-release) when changing publication. |
| Shared API or storage | Run both sides and the [Swift contract](#browser-and-client-contracts). For server installation, migration or recovery work, also exercise [deployment](#deployment). |

A task is complete when its requested behavior works, the relevant checks pass or remaining limitations are stated, and the final diff contains only intended changes. Diagnose failures and address regressions. Report any blocked checks separately. Keep real data out of all test runs and reports.

## Python environment

CI covers Python 3.10 and 3.12. For development, use a fresh virtual environment in the repository root. The native service can use its own [runtime-only environment](server/README.md#run-locally).

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r server/requirements.lock
python -m pip install -r server/requirements.txt ruff==0.17.6
python -m pip check
./scripts/test.sh --python
```

The last command checks local documentation, runs Ruff, release, server and MCP pytest, five offline MCP scenarios and the persona suite in temporary storage. The macOS pasteboard integration runs on Mac. `./scripts/test.sh` defaults to this set on other platforms. On macOS it defaults to `--all`, which also runs both full Apple suites and the Swift contract. Browser and Docker checks are separate.

When updating runtime dependencies, edit [direct pins](server/requirements-runtime.txt) and regenerate [the lock](server/requirements.lock) from `server/` using the command at its top. Verify both Python versions. To reproduce the advisory audit, install `pip-audit==2.10.1` and run `pip-audit --progress-spinner off --require-hashes --disable-pip -r server/requirements.lock`. It queries an external advisory service.

## Apple platforms

Use macOS with Xcode 26.3+ and the iOS 26.2+ simulator runtime for iPhone tests. The wrappers use `/Applications/Xcode.app/Contents/Developer` unless `DEVELOPER_DIR` is set. Set `SECRETBOX_SIMULATOR` to an installed simulator name if it differs from `iPhone 17`. Use `SECRETBOX_DERIVED_DATA` for a custom build directory.

The synchronized folders contribute only `*.swift` files and the app’s `Assets.xcassets` catalog. Snapshot tests read baselines from the checkout. Git ignore rules alone cannot prevent local files from entering a build. When adding an app resource, review both target configurations and run `./scripts/build-macos.sh`. It accepts only `Assets.car` and `AppIcon.icns` under `Contents/Resources` and checks again after ZIP extraction with `--archive`. Update [the verifier](scripts/verify-macos.sh) for an intentional new resource. The Mac packaging script also rejects UI-test switches, coverage instrumentation and the local source path in the Release executable.

| Mode after `./scripts/test-macos.sh` or `./scripts/test-ios.sh` | Coverage |
| --- | --- |
| `unit` | App model, storage, permission, TOTP and shared capture suites |
| `ui` | Platform-specific XCUITest interactions |
| `functional` | Unit and UI suites |
| `full` (default) | Functional suites and, on Mac, snapshot comparisons |
| `sample` | One generated 50-sample persistence and classification test |
| `standalone` (Mac only) | Run unit and snapshot suites with the XCTest binary when the IDE test session cannot start. UI and documentation rendering stay separate. |
| `snapshots` / `docs` (Mac only) | Compare reviewed baselines or explicitly regenerate documentation screenshots |

XCTest discovers the cases. In Xcode's Test navigator, run a single case during iteration. A timeout enabling Mac UI automation means the host could not start the UI test. The wrapper retries that startup failure once. Assertion failures and zero executed cases fail the run. A simulator pass does not verify physical device authentication, Keychain access controls or camera capture.

If a Mac debug session leaves a stopped app, use Stop in Xcode. `./scripts/kill-stale-secretbox.sh` lists your stopped instances without touching them. Only for an abandoned session, `./scripts/kill-stale-secretbox.sh --kill PID` forcibly ends the selected process and discards unsaved work. Process age cannot distinguish an abandoned session from a breakpoint.

For [local recovery](README.md#back-up-a-local-vault), test with synthetic items and private test stores. Cover wrong keys, truncated files, authentication denial, a nonempty destination, failed and unverified writes, and removal of AI grants. Before release, verify a file on a second physical device. Compare secrets and TOTP settings privately. Keep the source vault intact.

### Snapshots and screenshots

Mac snapshots use a 2× bitmap, `en_US` and an explicit appearance. AppKit can draw text differently on a 1× display. For those views, the test uses a reviewed `-1x.png` baseline on a 1× window. Other views share one image across displays. The test chooses one reference before comparing pixels. [SnapshotLite](SecretBox/SecretBoxTests/SnapshotLite.swift) requires 98% pixel agreement and writes `*-failed.png` beside [reviewed images](SecretBox/SecretBoxTests/__Snapshots__/ViewSnapshotTests/). Compare each change visually. For an intended change, replace only that baseline and rerun comparisons. Keep masking and access assertions in behavioral tests. Do not lower tolerance to accept a regression.

`./scripts/test-macos.sh docs` writes the real SwiftUI views to [docs/screenshots](docs/screenshots/) with invented records. Regular tests exclude that writer. For an updated dashboard, pass `--screenshots "$(mktemp -d)"` to the browser script below, inspect `overview.png` and copy the reviewed image to `docs/screenshots/dashboard.png`. Never take documentation screenshots of a personal vault.

## Browser and client contracts

With the Python environment active, use installed Google Chrome for the browser test and Xcode on Mac for the Swift contract.

```sh
python -m pip install playwright==1.66.1
python scripts/test-dashboard.py
python scripts/test-apple-server.py
```

Each starts its own managed loopback server on a temporary port. Chrome covers owner and audit access, permissions, Trash, provider removal, script-like titles, redaction, mobile layout, sign-out and idle expiry. The contract compiles the production Swift model without Debug hooks, with injected in-memory stores, then checks vault switching, provider configuration, search, detail, edits and deletion over HTTP. Both use synthetic data and require no external model.

## Security coverage

- Server pytest ignores `DATABASE_URL` and uses a temporary SQLite database. A direct pytest run honors `SECRETBOX_TEST_DATABASE_URL` if present. **Leave it unset** unless it points to disposable storage. Tests erase fixture tables. The combined wrapper unsets it.
- Debug UI tests use in-memory vaults and private preferences and pasteboards. Keep `SECRETBOX_UI_TEST*` confined to isolated Debug launches. Exercise denial, cancellation, device lock, invalid storage and write failures when changing access or persistence.
- Use `SECRETBOX_KEYCHAIN_ACCOUNT=secretbox-fuzzy-eval python3 mcp-server/fuzzy_eval.py` for the offline stdio evaluation. The evaluator and child share the dedicated account and synthetic fixtures. Copies are simulated. An optional [live agent evaluation](mcp-server/README.md#test-without-personal-data) sends prompts externally and can incur charges.
- For provider, sharing and storage changes, use unique synthetic markers in passwords, hidden fields and setup keys. Verify both the intended owner view and absence from untrusted responses, model requests, logs and errors. Run tests for denied and missing records, credential-shaped queries and search misses.

### Capture and search

[Swift](SecretBox/SecretBoxTests/CaptureParserGoldenTests.swift) and [server tests](server/tests/test_capture_golden.py) read [the same corpus](testsets/capture_golden.json). Edit [edge cases](testsets/capture_edge_cases.json), [the fifty samples](server/docs/diverse_fifty_samples.json), [persona scenarios](testsets/persona200/scenarios_200.json) or authored cases in [the builder](testsets/build_capture_golden.py) as appropriate. Regenerate and review the diff. The builder preserves hand-maintained floors.

```sh
python3 testsets/build_capture_golden.py
(cd server && python -m pytest tests/test_capture_golden.py tests/test_redaction.py -q)
python3 server/scripts/run_persona_suite.py --out-dir "$(mktemp -d)"
```

Run the Apple unit suites for a shared fixture change. The corpus checks primary secrets, templates, secondary secrets, false positives, encoded leaks, idempotent scrubbing and deterministic Swift output. The [persona suite](testsets/persona200/README.md) measures first-paste success separately from storage and retrieval after any required correction. A result below [the checked-in floors](testsets/persona200/floors.json) fails. Raise floors when durable improvements are verified. Preserve existing cases when adding examples.

## Deployment

For the installer’s version checks and export safety, run `(cd server && python -m pytest tests/test_installer.py -q)` offline. For a full deployment, use a local Docker Engine 28+, Compose 2.20+ and Python 3.10+. The [smoke test](scripts/test-deployment.py) uses random project names, ephemeral loopback ports and synthetic credentials. It removes only its own containers, volumes and local test images. Do not point it at custom Compose files or production storage.

```sh
out=$(mktemp -d)
python3 scripts/package-server.py --version test --output "$out"
(cd "$out" && shasum -a 256 -c secretbox-server-test.tar.gz.sha256)
tar -xzf "$out/secretbox-server-test.tar.gz" -C "$out"
python3 scripts/test-deployment.py --root "$out/secretbox-server-test"
```

This checks readiness, non-root execution, unauthenticated denial, audit isolation, container replacement, token rotation, backup, refusal to overwrite, independent restore and log hygiene. For migration changes, run `(cd server && python -m pytest tests/test_manage.py tests/test_storage.py -q)` too. See [operator guidance](DEPLOYMENT.md) for the separate rollback procedure.

## Continuous integration

[Documentation](.github/workflows/docs.yml) checks local links and navigation on pull requests and pushes to `main`. [CI](.github/workflows/ci.yml) skips documentation-only changes. It tests the Python matrix, Chrome, Mac unit and ZIP packaging tests, MCP pasteboard, the Swift contract and installation from a reproducible server archive. The dependency audit is advisory. [Nightly Apple checks](.github/workflows/nightly.yml) run Mac functional tests, snapshots and the iOS simulator independently, retaining snapshot candidates when a comparison fails.

[Release](.github/workflows/release.yml) calls the same CI jobs with versioned filenames, adding Mac UI and snapshot tests. For a local ad-hoc packaging check, use a fresh directory on a Mac with Xcode. Leave signing credentials unset. The example uses build number 7 only for this local test.

```sh
out=$(mktemp -d)
zip="$out/SecretBox-v1.0-beta7-macos-universal.zip"
./scripts/build-macos.sh --universal --version 1.0 7 --archive "$zip" &&
./scripts/package-macos.sh "$zip" 1.0 7 "$out" &&
(cd "$out" && shasum -a 256 -c ./*.sha256)
```

Offline tests simulate the GitHub and Apple tools. They cover duplicate drafts, moving tags, invalid attestations, changed downloads, a wrong team, rejection, timeout, failed stapling and Gatekeeper denial. A normal [rehearsal](RELEASING.md#rehearse-a-release) uses no signing credentials. For signing changes, run a real notarized rehearsal once [signing is configured](RELEASING.md#configure-mac-signing). Only a tag push publishes and checks the public download on fresh Apple silicon and Intel runners.

To check a notarized DMG with its matching `.sha256` alongside, run `./scripts/verify-macos-dmg.sh "$image" "$version" "$build" "$team"` from a checkout of that revision. Use the numeric version (e.g. `1.0`) and the build number and ten-character team ID from the release notes. The script leaves the installed app unopened. Test first launch separately on a clean Mac using a browser download with system protections enabled. Use synthetic data for unlock and recovery.
