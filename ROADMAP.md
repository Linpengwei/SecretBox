**English** · [简体中文](ROADMAP.zh-CN.md)

# SecretBox roadmap

SecretBox serves developers and operators who need to find the right credential quickly and decide what an assistant may see. This roadmap tracks **source capabilities**. A checked item in the source can still be absent from [published builds](https://github.com/Linpengwei/SecretBox/releases). Dates depend on contributors and review.

| Priority | User outcome | State | Depends on |
| --- | --- | --- | --- |
| [Phases 0 and 1](#foundation) | Paste safely and retrieve a record predictably | Implemented, regression tested | Ongoing corpus maintenance |
| [Phase 2](#phase-2) | Recover the local vault and keep it protected while locked | In progress | Device and migration testing |
| [Phase 3](#phase-3) | Install and operate a private server, then scope access by identity | Single operator implemented, accounts planned | Threat model and upgrade path |
| [Phase 4](#phase-4) | Use two devices without giving the server decryption keys | Planned | Phases 2 and 3 |
| [Phase 5](#phase-5) | Approve which agent may use which credential | Adapter implemented, broker planned | Local key isolation and authenticated clients |
| [Phase 6](#phase-6) | Install a verified release and migrate from another manager | Automated packaging and release checks, device testing in progress | Per-platform release evidence |

**Next milestone.** A recoverable private beta. Prioritize cross-device recovery and migration, repeatable installation on a clean machine, and a verified release channel. A successful source build alone does not meet this milestone. Team sharing and automatic sync are separate work.

## Foundation

**Phases 0 and 1** established secret masking, a shared Swift capture engine, on-device TOTP, permission checks and bounded AI metadata. The Mac menu bar and iPhone flows use the same app model. The server retains a compatibility parser for direct API clients.

Both parsers must extract 303/303 primary secrets in [the shared corpus](testsets/capture_golden.json), reject all 38 negative cases and keep known secrets out of visible metadata. Swift must also preserve the additional secrets in all eight multi-secret cases.

The [200 server scenarios](testsets/persona200/report.md) now pass first-paste capture, round-trip storage and exact search **200/200 without corrections**. Template classification reaches 188/200 against the original labels. Local semantic search finds 179/200 within the expected rank. The server uses common environment labels in English and Chinese to break ties. Next, improve retrieval of ambiguous names and user-defined aliases without sharing queries by default. These are synthetic results. See [how to reproduce them](TESTING.md#security-coverage).

## Phase 2

### Protect and recover the local vault

- [x] Verify device ownership before opening the vault. Clear the app session on lock, cover iOS background snapshots and lock an idle Mac session.
- [x] Offer manual entry, on-device generation, concealed fields and permission checks for reveal, copy and editing. Keep drafts on failed saves.
- [x] [Encrypt and verify local backups](README.md#back-up-a-local-vault), restore to an empty vault and reset AI grants. Test wrong keys, truncated files and failed writes with synthetic records.
- [ ] Test recovery between two physical devices, including interrupted exports and documents stored with different file providers.
- [ ] Migrate the single Keychain entry to encrypted per-record storage with a device-protected key. Preserve older records and permissions across an interrupted migration. Coordinate the cutover with the [agent broker](#phase-5).

**Exit criteria.** Restore a synthetic vault on a second supported device, compare every field and TOTP setting, interrupt and resume the migration, and verify that a locked client or an independent Keychain reader cannot obtain plaintext. Exercise biometric denial, passcode fallback and key loss on hardware.

## Phase 3

### Operate a private server and separate identities

- [x] Provide [one-command startup](DEPLOYMENT.md), loopback publishing, health checks, owner and append-only audit tokens, rotation, backups, fresh restores and migration from the legacy Compose defaults.
- [x] Protect the dashboard, encrypt hidden fields and provider keys, disable provider use by default, support provider removal, and restore deleted server items from Trash.
- [ ] Test upgrades on clean Linux amd64 and arm64 hosts. Publish a versioned schema policy and retention plan for Trash, audit events and backups.
- [ ] Define users, sessions and scoped, revocable tokens. Bind audit identity to authentication and limit requests by principal. Evaluate OIDC and passkeys.
- [ ] Enforce tenant and collection permissions in every server operation, including search, aggregate reports, provider use, backup and recovery. Document administrator powers.

**Exit criteria.** A fresh host can restore an older supported snapshot and rotate access without losing records. A denial matrix proves anonymous, revoked, audit-only and cross-tenant requests reveal no protected data or existence. Run it on both the API and dashboard. Until then, each server is for **one trusted owner**.

## Phase 4

### End-to-end protection and offline sync

- [ ] Move encryption of passwords, TOTP seeds and hidden fields, exact lookup fingerprints and reuse analysis to clients. Document which metadata remains searchable on the server.
- [ ] Design device enrollment, key recovery and revocation before migrating existing records. Validate a migrated copy before retiring the old one.
- [ ] Add versioned updates, a durable outbox, incremental pull, deletion markers and visible conflict resolution.

**Exit criteria.** Inspect synthetic network captures and server storage for known plaintext, including exact lookup queries. Two devices must converge after offline edits, retries and delete/edit conflicts. Restore must preserve the ability to decrypt or stop with a clear recovery error. Current vault switching provides no synchronization.

## Phase 5

### Approval for agent actions

- [x] Deny access by default. Separate metadata from clipboard tools. Exercise every tool with synthetic records, including denials, hidden values and clipboard cleanup.
- [ ] Move Keychain access into a local broker. Bind clients to an identity and require approval per use by default. Let the user inspect and revoke grants scoped to an agent and item.
- [ ] Route copies through the unlocked app. Evaluate a command-line integration only after defining the trust boundary for child processes and logs.

**Exit criteria.** The adapter cannot open the vault directly. A locked app, rejected request or revoked grant yields no secret action. Trusted test transcripts, errors and logs contain none of the synthetic secrets. Verify that access decisions survive restarts and apply to concurrent requests.

## Phase 6

### Distribution and adoption

- [x] Build a verified local Mac ZIP and a minimal server archive from source. Verify archive checksums and test installation from extracted files in CI.
- [x] [Build both installers and publish from a version tag](RELEASING.md). Check both Mac architectures, mount the DMG, verify the tested server archive, sign build provenance and compare draft assets and published downloads. Rehearse on main without publishing.
- [x] Document the [upgrade boundary](BETA_NOTES.md), [server rollback](DEPLOYMENT.md#upgrade-and-roll-back) and [file verification](RELEASING.md#verify-a-download). Keep a public preview separate from Latest.
- [x] Separate ad-hoc rehearsals from public builds. Add a [Developer ID credential check](RELEASING.md#configure-mac-signing), Apple notarization, stapled tickets and Gatekeeper checks on a copied app.
- [ ] Protect the signing environment, configure Apple credentials and complete a notarized rehearsal. Verify the first signed public download and first launch on clean Apple silicon and Intel Macs.
- [ ] Validate migration and recovery with published builds. Confirm a working private security contact.
- [ ] Test iPhone delivery with TestFlight and verify hardware authentication and camera permissions.
- [ ] Add import previews for common password managers, duplicate handling, item history and AutoFill. Schedule sharing UI after server authorization is proven.

**Exit criteria.** A new user can verify, install, unlock, save, retrieve, upgrade and recover a test vault by following the public guide. Publish the tested platform matrix, known gaps and review status with the release.

## How to help

Good first contributions include a synthetic failed paste with a passing redaction test, keyboard and VoiceOver checks, or a clean-host installation report without tokens or logs. Start with [contributing](CONTRIBUTING.md) or a [proposal](https://github.com/Linpengwei/SecretBox/issues/new?template=feature_request.yml). Use [private reporting](SECURITY.md) for security concerns.

[MAUI](MAUI/README.md) stays frozen except for security defaults. Revisit additional platforms after the broker protocol stabilizes. Full metadata encryption remains a separate design decision. See the [earlier plan and completed work](https://github.com/Linpengwei/SecretBox/blob/f456fb3a9e7a8e5164d65a10d240a1cd532d1b68/ROADMAP.md) for project history.
