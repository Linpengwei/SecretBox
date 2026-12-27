**English** · [简体中文](BETA_NOTES.zh-CN.md)

# SecretBox upgrade notes

## Upgrading from v1.0-beta6 and earlier

The earlier GitHub release is a client-only DMG. For the new format, choose matching Mac and server assets and [verify their origin](RELEASING.md#verify-a-download). Preserve the old app and data before upgrading. If the old build lacks a verified export, keep that installation intact and test the new build with synthetic data on a separate account. Cross-version Keychain access and physical-device recovery still need validation. Do not erase a vault to resolve an unexpected empty list or access prompt.

Use a [separate restored project for server rollback](DEPLOYMENT.md#upgrade-and-roll-back). The legacy importer supports only copies made with the old default Compose keys. For custom keys, retain the original deployment and keys until you have tested a separate migration.

- **Mac and iPhone** now ask for device authentication to unlock the vault. You can now [back up the local vault](README.md#back-up-a-local-vault) and verify the file and key before replacing a working install. A local vault stays on its device. Switching to a server does not copy or synchronize items.
- **Self-hosted installations** now require an owner token. Upgrade clients and servers together. Save a consistent snapshot and retain the original keys before starting. Previous Compose data needs an [explicit migration](DEPLOYMENT.md#migrate-an-older-server). An empty new vault may mean that the project or volume changed.
- **Server APIs** move deleted items to Trash. Browse with `include_secrets: false` for search. For [structured updates](server/README.md#api), send `primary_secret` alone to rotate a password. Supplying `fields` replaces the complete list. Review existing AI grants. Model-assisted operations require both request and record opt-in. Removing a provider from the dashboard stops new requests. Revoke old keys at the provider too.
- **MCP clients** should refresh their tool definitions. Password shape is no longer returned. Existing clipboard grants still need review, and reauthentication cannot be performed through the standalone adapter. Use a separate append-only token for optional [audit forwarding](mcp-server/README.md).

See the [current guide](README.md) for setup and the [security policy](SECURITY.md) for limitations. Keep macOS security protections enabled.

---

## Historical macOS builds

The sections below describe older instructions and results. They do not apply to a new installation.

## Capture engine update (2026-11-26, source only — no new beta artifact)

- One deterministic capture engine now drives Smart Preview, local save, editor reclassification and organization on macOS and iOS. Preview corrections are reapplied to the structured record; secondary secrets remain concealed fields.
- Server-mode capture uploads structured fields and the primary secret instead of raw `pasted_text`. TOTP still uses its dedicated encrypted channel. Editor-hidden fields stay hidden and render as secure inputs.
- Shared regression corpus: 341 cases (303 positive, 38 negative). macOS and iOS golden tests pass 303/303 primary secrets, 302/303 templates, 8/8 secondary cases, zero leaks/false positives, and twenty byte-identical runs off the main actor. Server 144 tests, MCP 34 tests and persona-200 floors pass.
- All 11 macOS UI tests pass (3 iPhone-navigation tests are skipped) and all seven iOS UI smoke chains pass. The two documentation screenshots were regenerated from isolated demo data. Ruff passes and the dedicated fuzzy evaluation passes 5/5.

## Beta 5 (2026-08-29)

- Build date: 2026-08-29; artifact `beta/SecretBox-v1.0-beta5-macos.zip` (Release, ad-hoc signed; not in the public repo)
- Source: main working tree including uncommitted fixes (see the Chinese notes for the full Beta 1→5 changelog)

### Manual acceptance checklist

1. Launch & login — any non-empty credentials (local demo login, no server auth yet)
2. Menu-bar quick capture — paste a credential snippet (samples in `server/docs/FREEFORM_SAMPLE_LIBRARY.md`), check the Smart Preview, save
3. Main-window search — keyword search, detail panes (Cluster Schema / Detected Context / Secret)
4. Copy password
5. Edit & re-cluster
6. Delete record (local only)
7. No plaintext under `~/Library/Containers/Hendrix.SecretBox/` (vault lives in the Keychain)
8. AI Organize wand
9. Settings — Server toggle (default off)

### Known limitations

- Login is a local demo; the server has no authentication
- Delete is local-only (no server DELETE endpoint yet)
- `ENCRYPTION_KEY` / `FINGERPRINT_KEY` are development defaults
- Keep Server mode off for beta testing; the server is not hardened

### Test status (2026-08-29)

| Suite | Result |
|---|---|
| Unit tests (SecretBoxAppModelTests) | 41/41 pass (macOS) |
| View snapshots (4 cases / 5 baselines) | pass |
| 50-sample classifier regression | pass (macOS + iOS simulator) |
| Release build + launch/quit | pass |
| UI automation (3 smoke chains) | blocked in sandboxed environments (testmanagerd timeout) — verify locally |

## Phase MP changes (2026-09-08, MFA + permissions, not yet packaged as a beta)

- **Per-item TOTP seamless MFA** (Bitwarden Integrated Authenticator equivalent): editor 两步验证 section (base32 seed / `otpauth://` URI / iOS QR scan; invalid input blocks saving; seed never echoed); detail-page live code with a 30-second countdown ring doubling as the copy button; quick-capture auto-detects `otpauth://` URIs; codes generated entirely client-side (RFC 6238 via CryptoKit).
- **Server TOTP sync**: new `totp_encrypted` (Fernet) column; create/update/search round-trips; Key URIs in `pasted_text` scrubbed server-side into the encrypted column (AI red line covered by a mocked-LLM test). Existing DBs migrate additively on startup.
- **Permission matrix** (Bitwarden-style granular access): read-only lock, hidden password, biometric re-prompt, three-level AI access; legacy `aiReadable` boolean auto-mapped with a mirror written back; MCP upgraded to five tools with levels + `copy_totp`; `permissions_json` synced (server-side enforcement awaits phase 2 auth).
- **iOS compilation fix**: snapshot infra gated with `#if canImport(AppKit)`; the test target now builds on iOS.
- **Test baselines**: server 38 pytest, MCP 29 pytest, macOS unit + snapshot (new `totp-code` / `totp-code-masked` baselines), iOS simulator unit + 50-sample regression all green.

## Phase 1 changes (2026-09-08, iOS usability)

- **Editor compact-layout rework**: scrollable form + pinned bottom action bar; stacked identity fields on compact widths; scroll-dismisses-keyboard; macOS unchanged (snapshot baselines untouched).
- **Settings adaptive width** (no more fixed 520 pt overflow on iPhone) + scrollable.
- **iOS detail page**: navigation title; status line as a floating bottom capsule (`.status` toolbar items never rendered on iPhone).
- **Latent-defect fixes**: keyboard-attached sheet-dismissal race (resign first responder first); the UI-test focus helper's macOS self-recursion.
- **iOS UI smoke suite**: step 4 added to `test-ios.sh` — 7 chains including the full capture→save→search→detail→copy flow; 4 menu-bar tests skip on iOS. All 11 macOS UI tests pass as well.

## Phase MB changes (2026-09-12, macOS menu bar quick access)

- **Menu bar panel 2.0** (`RecordVaultView`): compact header (record count + Dashboard shortcut) replacing the full-width button; hand-drawn 捕获/检索 toggle (a native `.segmented` picker degrades to a single-value capsule in offscreen renders — plain SwiftUI rows render identically everywhere); panel widened 290 → 320 pt with adaptive height.
- **Quick access (检索) mode**: vault search from the menu bar reusing the local ranked scorer (capped at 8); ↑/↓ selection, ↩ copies the password (TOTP for authenticator-only items), ⌘↩ reveals the record in the main window; row actions copy password / TOTP / AI reference (agent-visible records only) / open detail; recent list (last 5 uses, ids persisted); transient copy/save feedback capsule.
- **Capture mode**: 保存 disabled until a secret or `otpauth://` URI is detected; ⌘↩ / ⌘S save; "Saved · …" feedback; Smart Preview capped at 250 pt with its own scroll.
- **Security unchanged**: quick copies gate through `requestSecretUse` (requireReauth → LAContext); `aiAccess=none` records expose no AI-reference action; recents persist ids only.
- **Tests**: 8 new model unit tests; snapshot baselines `menu-bar-capture` / `menu-bar-search`; 3 new macOS UI chains (search→↩ copy with clipboard assertion, search→⌘↩ reveal, capture→⌘↩ save); docs promo screenshot `menubar-panels.png` (both modes side by side) via the regenerated `DocsScreenshotsTests` (which now seeds its vault after construction — UI-test init wipes the store).

## Phase 0 changes (2026-11-25, security hardening, not yet packaged as a beta)

The first round of the replanned `ROADMAP.md`. No new features; it closes leaks and removes traps.

- **Server is bound to loopback** (`docker-compose.yml` publishes on `127.0.0.1:8000` only) and runs as an unprivileged user. It refuses the development keys unless `SECRETBOX_DEV=1` is set, refuses cross-origin browser reads by default, validates upstream URLs, rate-limits the AI gateway and the audit ingest, and serves the dashboard with a CSP.
- **AI egress is a whitelist.** The model only receives metadata fields on an allowlist shared with the MCP server. Before this change a multi-secret paste, a percent-encoded URI password or a `.env` block could reach the model and be stored in plaintext.
- **Search no longer falls back to unrelated records** — a query that matched nothing used to return the first few records with their plaintext passwords.
- **API item views no longer carry `password_hash` / `password_fingerprint`.**
- **App: UI tests no longer touch your data.** A UI-test launch used to open and clear the real Keychain vault; it now gets an in-memory vault and private preferences, and the hooks are absent from release builds.
- **App: passwords are masked until revealed**, and revealing honors the re-auth permission. A copied password or verification code is marked concealed and leaves the clipboard after 30 seconds.
- **App: deterministic classification.** A paste used to be filed into a cluster chosen by dictionary order; ties now go to the more specific cluster, and a paste with no recognizable signal stays unclassified.
- **App: least-privilege AI sharing.** "Copy AI reference" and "Open to AI reading" grant metadata only; tool access is a separate choice.
- **App: no demo records outside UI tests.** An empty vault no longer offers a fake "Prod S3 Bucket" in search or the menu bar.

### Compatibility

- A client built before this change cannot talk to a server built after it: item views no longer include `password_hash` / `password_fingerprint`, which the old client required when decoding. A new client with an old server is fine. Update both together if you use server mode.
- Running the server bare now needs `SECRETBOX_DEV=1` (or real keys).
- An existing `data/` directory keeps working; on first start the server re-applies the current field scrub to stored records.
- Local vaults keep working: blobs written by older builds decode unchanged.
- `scripts/test-macos.sh` now runs every UI test, and several fail — see below and `TESTING.md`.

### Test status (2026-11-25)

| Suite | Result |
|---|---|
| Server pytest | 124/124 |
| MCP pytest | 34/34 |
| persona-200 with floors | pass (semantic 166/200, equal to the previous run) |
| macOS unit tests (model + TOTP) | 86/86 |
| View snapshots | 8/8 |
| macOS UI tests | 4 of 11 pass; the other 7 fail identically on the commit before this round — needs a run from a normal Terminal; 3 iPhone flows skipped |
| iOS simulator | not run in this round |

## Rollback

To test an earlier build, use its saved archive or build the intended revision in a separate worktree. Git ignores `beta/`, so it cannot restore those archives. For cleanup, review `git status --short` and the contents of `beta/` separately. Remove only disposable files created by this build and preserve unrelated work.
