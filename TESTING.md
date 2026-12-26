**English** · [简体中文](TESTING.zh-CN.md)

# Testing

## Choose local checks

Start with the behavior at risk. Combine rows for cross-component changes and expand coverage for regressions, release work or a requested full run. CI coverage does not set a minimum local suite.

| Change | Checks to run from the repository root |
|---|---|
| Docs or agent instructions only | Review the diff, links, commands and paired translations. Run `git diff --check`. No app build or pytest needed. |
| Scripts or workflows | Check syntax and exercise the affected path with disposable inputs. Verify test selection against the source when changing a suite list. |
| Python | Run Ruff on changed paths (`ruff check .` for repository-wide lint) and the relevant pytest cases below. |
| App logic or UI | Select the affected model, TOTP or UI tests on the relevant platform. Use snapshots for layout and behavioral assertions for permissions, masking and clipboard actions. |
| Capture or search | Run `CaptureParserGoldenTests` for Swift capture and model tests for app search. For server parsing or search run relevant pytest cases and [persona-200](#persona-200-scenario-suite-server). Shared corpus changes need both Swift and `test_capture_golden.py`. |
| Security or shared contracts | Test both sides of the change, including allowed, denied, missing and leak cases as applicable. See [security coverage](#security-coverage). Keep quality floors and review snapshot changes. |

### Focused runs

For server tests install `server/requirements.txt`. Several tests delete entire tables. `server/tests/conftest.py` honors `SECRETBOX_TEST_DATABASE_URL` first, then `DATABASE_URL`. Clear both for the test process to get a disposable database. Narrow `tests` to a file or pytest node ID as needed.

```bash
(cd server && env -u DATABASE_URL -u SECRETBOX_TEST_DATABASE_URL python3 -m pytest tests)
(cd mcp-server && python3 -m pytest test_secretbox_mcp.py)
```

Select a Swift suite or method with `-only-testing`. For iOS use `platform=iOS Simulator,name=iPhone 17` and `.derived-ios`. For the macOS classifier regression alone use `./scripts/test-sample-set-macos.sh`.

```bash
xcodebuild -project SecretBox/SecretBox.xcodeproj -scheme SecretBox \
  -destination "platform=macOS,arch=$(uname -m)" -derivedDataPath .derived \
  -parallel-testing-enabled NO test -only-testing:SecretBoxTests/TOTPEngineTests
```

### Automated coverage

- [CI](.github/workflows/ci.yml) runs on pull requests and pushes to `main`. It checks Ruff, server and MCP pytest, persona-200 floors and the macOS model, capture and TOTP suites. The dependency audit is advisory.
- [Nightly](.github/workflows/nightly.yml) runs the macOS and iOS scripts on a schedule or manual dispatch. Both jobs are advisory. The macOS script includes machine-specific snapshots and UI automation.

## macOS app

Run the macOS regression suite with:

```bash
./scripts/test-macos.sh
```

What it does:

- `build-for-testing`
- runs the unit suites: `SecretBoxAppModelTests` (which includes the 50-sample classifier regression), `CaptureParserGoldenTests`, `TOTPEngineTests`, `ViewSnapshotTests`
- runs `testDiverseFiftySampleSetPersistAndClassify` on its own
- runs every UI test in `SecretBoxUITests` one by one
- retries a UI test once if macOS automation times out
- checks that the number of entries in `UI_TESTS` matches the test count in `SecretBoxUITests.swift`. Update the list when adding, renaming or removing tests. The count check cannot detect stale names.

On macOS, 11 UI tests run and 3 are skipped: `testCaptureSaveSearchDetailCopyFlow`, `testCaptureWithOTPAuthShowsLiveCodeAndCopies` and `testReadOnlyPermissionLocksEditing` drive the iPhone navigation (back button, swipe scrolling) and run in the iOS script.

**Test isolation.** A UI-test launch (`SECRETBOX_UI_TEST=1`) gets an in-memory vault and a private preferences suite, and the test hooks are compiled out of release builds. Before phase 0, the UI-tested app opened the real Keychain item and cleared it on every launch — verified: the UI-tested process carries `SECRETBOX_UI_TEST=1` but not `XCTestConfigurationFilePath`, which is what the old store selection keyed on. After the change, some thirty UI-test launches left the real vault item and the real preferences byte-for-byte unchanged.

If `Sandbox restriction` or `testmanagerd.control was invalidated` blocks XCTest, retry in an available authorized Terminal or Xcode session. If that is unavailable, run independent checks and report the specific tests still unverified.

If UI element matches fail, check for another instance with the same bundle ID. A live app can confuse XCUITest. For a frozen debug session, stop it in Xcode (⌘.). Use `./scripts/kill-stale-secretbox.sh` only for abandoned sessions. It force-quits matching suspended processes, including ones paused at breakpoints.

**Keep a few GB of disk free.** Each test run writes a result bundle of tens of MB under `.derived/Logs/Test/`. On a nearly full disk the run fails in misleading ways: `xcodebuild` dies with `Trace/BPT trap`, the database-backed suites fail with disk errors, and tests fail that have nothing wrong with them.

### Current state of the macOS UI tests (2026-11-26)

The complete `./scripts/test-macos.sh` passes: **11 macOS UI tests pass and 3 iPhone-navigation tests are skipped**, alongside the build, all unit/golden/TOTP/snapshot suites and the 50-sample regression. The UI phase now uses an explicit native-architecture destination (`platform=macOS,arch=$(uname -m)`), avoiding the earlier multiple-destination automation initialization timeout.

The earlier failures were fixed at their actual boundaries: preview queries use `menubar.preview` as a `ScrollView`; the preview model no longer truncates fields before the view's expand/collapse logic; status text checks both accessibility `label` and `value`; the macOS Settings button exposes `toolbar.settings` and the test handles its nested match; the quick-capture presentation wait is 15 seconds. `testMenuBarSmokeFlowCanSaveAndOpenDashboard`'s stale title expectation was corrected earlier.

**Snapshot tolerance is 2 % of pixels.** A changed caption or a masked password changes far less than that and passes unnoticed — `editor-capture` kept passing after its caption was rewritten. Treat snapshots as layout checks; behavior that matters is asserted at the model level (for example `displayedSecret` / `toggleSecretReveal` for password masking).

## iOS simulator

```bash
./scripts/test-ios.sh
```

Verifies an iOS simulator runtime exists, then on `iPhone 17`: `build-for-testing` → unit tests → 50-sample classifier regression → **7 UI smoke chains** (login / seeded search / capture sheet / capture→save→search→detail→copy-password / otpauth capture→live TOTP code→copy / read-only permission lock / settings sheet). Menu-bar tests skip on iOS via `XCTSkip`. The snapshot suite (`ViewSnapshotTests` + `SnapshotLite`) is macOS-only and compiles out on iOS via `#if canImport(AppKit)`.

The capture/model unit suites and `CaptureParserGoldenTests` have now run on the iOS simulator and pass. All seven UI smoke chains also pass in this round. The quick-capture test waits up to 15 seconds for the sheet to appear because the 5-second wait raced presentation; an accessibility-hierarchy check confirmed the sheet and fields were present. The iOS-only AppKit import and `Duration` conversion issues found by the build are fixed; macOS behavior is unchanged.

UI-test notes: sheets that hold text input get their keyboard dismissed (scroll on `editor.scroll`) before tapping pinned action buttons — taps can silently drop while the keyboard-avoidance animation is live; `focusAndType` retries focus until the keyboard appears.

## Security coverage

- `SecretBoxTests/CaptureParserGoldenTests.swift` — the shared 341-case corpus (303 positive, 38 negative): primary and secondary secrets, templates, zero leaks/false positives, and twenty byte-identical structured-output runs, all executed in detached tasks off the main actor. Regenerate the JSON with `python3 testsets/build_capture_golden.py`; add new edge cases to `testsets/capture_edge_cases.json`, not directly to the generated file.
- `SecretBoxTests/TOTPEngineTests.swift` — RFC 6238 Appendix B vectors (SHA1 8-digit set, SHA256, 6-digit truncation), base32 tolerance matrix, `otpauth://` parsing matrix (minimal/full/invalid/hotp-rejected), period boundary rotation, `secondsRemaining` invariants.
- `SecretBoxAppModelTests.swift` — TOTP round-trips, permission persistence, read-only lock, `ReauthGate` injection, AI access levels (the legacy `aiReadable` mirror is fail-closed: metadata-only does not set it), menu-bar quick access, and the phase 0 additions: zero-signal and tied pastes classify deterministically, an empty vault never surfaces demo records outside UI tests, secrets are masked until revealed and a denied gate keeps them masked, editing or deleting a record masks again, copied secrets are marked concealed and clear themselves without clobbering a later copy, vault blobs from older builds still decode.
- `server/tests/test_redaction.py` — the AI red line as a whitelist: six real leak shapes (multi-secret paste, percent-encoded URI password, `.env` block, natural-language handoff, JDBC URL, glued code) assert that no secret reaches storage or any prompt; model output cannot introduce secret-class fields; a credential-shaped query never reaches the model; no-match search returns nothing; API views carry no hash or fingerprint; startup re-scrub; the server and MCP allowlists are identical.
- `server/tests/test_hardening.py` — development keys need an explicit opt-in; unsafe upstream URLs are refused (metadata, link-local, tunnelled spellings); gateway and audit ingest rate limits; request body cap; CSP pins the dashboard's inline script by hash; cross-origin browser reads are refused by default.
- `server/tests/test_api.py`, `test_dashboard.py` — TOTP ciphertext-only storage, permission round-trips, dashboard endpoints, audit redaction, AI gateway contract.
- `mcp-server/test_secretbox_mcp.py` — three-level access resolution, RFC 6238 vector for the stdlib generator, `copy_totp` clipboard-only + seed red line, optional audit reporting.
- `mcp-server/fuzzy_eval.py` — five real-agent fuzzy scenarios against a dedicated synthetic Keychain account: 5/5 passed, including denied-record invisibility, clipboard correctness and no transcript secret leakage. The account was restored after the run.
- `testsets/persona200/` — 200 paste-and-search scenarios; `floors.json` holds the headline metrics the suite must not fall below.
- `server/tests/test_capture_golden.py` — frozen server extraction floors plus the absolute scrub and idempotence invariants over the same 341-case corpus. Negative cases are excluded from the frozen parser's extraction counts; the app engine owns the zero-false-positive requirement.

## Snapshot baselines

`SecretBoxTests/__Snapshots__/ViewSnapshotTests/`: `login-light`, `login-dark`, `editor-capture`, `menu-bar-capture`, `menu-bar-search`, `search-seeded`, `totp-code`, `totp-code-masked`, and `detail-secret-masked` (the detail pane's masked password row). A missing baseline is recorded and the test fails once. Inspect the image before accepting it, then rerun to compare.

## Documentation screenshots

`SecretBoxTests/DocsScreenshotsTests` renders `docs/screenshots/*.png` from deterministic demo data (InMemoryRecordStore, fake credentials only) when `SECRETBOX_DOCS_RENDER=1` is set. The committed images are real-app Retina captures, so the generator does not overwrite them by default.

On 2026-11-26 `vault-main.png` and `quick-capture.png` were regenerated from isolated demo data. The password is masked until revealed and the capture preview uses the current wording. The other pre-existing captures were restored; only these two files changed.

## persona-200 scenario suite (server)

The suite runs 200 synthetic paste-and-search scenarios in-process against SQLite. For routine checks, put the database and reports in a fresh temporary directory. A metric below `testsets/persona200/floors.json` fails the run.

```bash
python3 server/scripts/run_persona_suite.py --out-dir "$(mktemp -d)"
```

Omit `--out-dir` only to refresh the tracked `results_200.json` and `report.md` in [testsets/persona200](testsets/persona200/README.md). The runner also leaves a database there. An explicit `--db` path is deleted before use. Use only disposable paths. A diagnostic run with `--no-floors` cannot establish that the floors passed.

## Combined regression

```bash
env -u DATABASE_URL -u SECRETBOX_TEST_DATABASE_URL ./scripts/test.sh
```

This already runs the macOS script, lint when available, server and MCP pytest, and persona-200 with floors. Check the log for skipped lint. Run `./scripts/test-ios.sh` separately for iOS coverage.
