**English** · [简体中文](README.zh-CN.md)

# SecretBox

**The AI-native password manager — for teams and individuals.** Store credentials once; humans *and* AI agents use them without plaintext ever entering a conversation, a terminal, or a model's context. Think "1Password, reimagined for the age of AI agents".

## The problem we solve

AI coding agents and chat assistants constantly need credentials — database URLs, API keys, service passwords. Today that means pasting plaintext into chats, terminals, and config files, where it leaks into logs, session transcripts, and vendor pipelines. Letting an AI agent anywhere near production secrets has been a non-starter — until now.

## How SecretBox fixes it

- **Agents see metadata, not secrets.** The built-in MCP server lets Claude Code / OpenCode / Codex search your vault and read redacted details (name, type, host, the shape of the secret). Plaintext is structurally impossible in any response.
- **Secrets travel by clipboard.** When an agent genuinely needs the password or the current two-step code, `copy_password` / `copy_totp` place it on the clipboard for the human to paste — it never passes through the conversation.
- **Paste a reference, not the secret.** The "Copy AI reference" button copies a `<secretbox-credential id=…>` snippet that is safe to paste into any chat; the agent resolves it through the MCP server in one call.
- **Every record carries an AI permission level** — denied (default) / metadata / metadata + tools. Denied records are indistinguishable from missing ones: no metadata, no existence leak.

## A complete password manager underneath

Paste a connection string or an account snippet, get an organized item — ops-native templates for redis / s3 / database / kafka / aksk, plus everyday accounts — with local-first encryption. The password-manager fundamentals are all here:

- **Seamless MFA (built-in authenticator)** — paste a base32 seed or an `otpauth://` link (or scan a QR code on iPhone) and the item grows a **live 30-second verification code**; the countdown ring doubles as the copy button, in the main window and the menu bar alike. Codes are generated entirely on-device (RFC 6238); the server only ever stores the seed as ciphertext.
- **Granular per-item permission management** — read-only lock, hidden password (usable but never visible), biometric re-prompt before any secret use, and three-level AI access. Every subject — a human *or* an AI agent — is gated per item, and denied records are indistinguishable from missing ones.
- **Team sharing on the roadmap** — Bitwarden-style collections, groups, and roles (Owner / Admin / Manager / User) with per-collection grants land in phase 2, together with server-side enforcement; the per-record permission structure already reserves the subjects for it.

Everything runs on your device: a SwiftUI client (macOS menu bar + main window / iPhone), an optional FastAPI server, and a zero-dependency MCP server.

## The server: ops dashboard, agent audit & the AI gateway

The optional FastAPI server is more than a sync backend — it's the ops control plane. Once it runs (`cd server && docker compose up --build`), open **http://127.0.0.1:8000/dashboard** — a quiet, instrument-like console (left sidebar, graphite surfaces, a single cobalt accent) where the data carries the color, not the chrome:

- **Overview** — vault stats, type / template / tag distribution, and a 24-hour activity sparkline
- **Records & permissions** — the full inventory with strength badges, plus inline editing of each record's permission matrix (read-only / hide-secret / re-auth / AI access level)
- **Security review** — heuristic strength scoring (length, charset, common passwords, keyboard runs, date patterns), reuse groups computed from password fingerprints, stale-password and TOTP-coverage findings. Verdicts only: plaintext is decrypted in server memory and never leaves the process
- **Agent audit** — every server write, search, AI-gateway call, and (opt-in) MCP tool call in one filterable stream with hourly stats. Search query text is never stored — in exact-match mode the query *is* the password
- **AI gateway** — configure an OpenAI-compatible upstream once; clients then send chat requests through `POST /ai/v1/chat/completions` and the server attaches its own API key. The key never leaves the server, and the server-configured model is enforced on every forwarded call (each call is audit-logged with token usage)

<img src="docs/screenshots/dashboard.png" width="1200" alt="SecretBox server ops dashboard: sidebar navigation, overview charts, security findings, agent audit, AI gateway">

In the app this surfaces as the **Use server AI gateway** option in Settings → OpenAI-compatible provider, available as soon as the server reports AI access configured.

## Screenshots & Usage

### 1 · Sign in

Launch and sign in with any non-empty credentials (local demo login for now; real server auth is on the roadmap).

<img src="docs/screenshots/login.png" width="640" alt="SecretBox login window">

### 2 · The vault

Three panes: filters and clusters on the left, the item browser in the middle, the full detail on the right. Type a keyword (host / service / env / username / tag) and hit **Search** — or paste the password itself for an exact keyed-hash match.

<img src="docs/screenshots/vault-main.png" width="1200" alt="Main vault window: cluster browser, item list, and detail with a live verification code">

The detail pane shows the structured record — cluster schema, detected context, identity, fields, the secret — and, for items with two-step verification, the **live verification code** rotating every 30 seconds. Click the countdown ring to copy the code; **Copy password** sits right next to it.

### 3 · Menu bar panel (macOS)

One compact popover, two modes — **Capture** and **Retrieve** — and it remembers the last one you used:

- **Capture** — paste loose text, check the Smart Preview, hit **⌘↩** (or ⌘S) to save. **Save** stays disabled until a real secret or `otpauth://` URI is detected, so junk never lands in the vault.
- **Retrieve** — type a keyword, move with **↑↓**, press **↩** to copy the password (or the current TOTP code for authenticator-only items), **⌘↩** to reveal the record in the main window. An empty query lists your most recently used items; every copy confirms with a transient capsule.

<p>
  <img src="docs/screenshots/menubar-capture.png" width="320" alt="macOS menu bar panel: capture mode">
  <img src="docs/screenshots/menubar-retrieve.png" width="320" alt="macOS menu bar panel: retrieve mode">
</p>

Every quick copy respects the item's permissions — biometric re-prompt items ask first, and items denied to AI never expose the AI-reference action.

### 4 · Quick capture

Click **Quick capture** (the + button) and paste anything loose — a redis URI, an S3 key pair, an account snippet, or text with an embedded `otpauth://` link. The Smart Preview shows what SecretBox detected (type, tags, fields) and lets you correct individual fields before saving.

<img src="docs/screenshots/quick-capture.png" width="1200" alt="Quick capture sheet with the detected-fields preview">

Pasting an `otpauth://` Key URI alongside the credentials automatically attaches the TOTP seed to the record (a "Two-step verification detected" badge); a URI-only paste creates a bare authenticator entry.

### 5 · Two-step verification & permissions

Open **Edit** on any item and scroll down:

- **Two-step verification (TOTP)** — paste a base32 seed or a full `otpauth://` link (or scan a QR code on iPhone). The parsed issuer / digits / period preview validates as you type; the seed is never displayed again after saving.
- **Permissions** — the per-item matrix: read-only lock (blocks editing and deletion), hidden password (usable but never visible), biometric re-prompt before copying, and the three-level AI access selector (deny / metadata / metadata + tools).

<img src="docs/screenshots/edit-totp-permissions.png" width="1200" alt="Item editor with the TOTP section and permission matrix">

Verification codes are generated entirely on-device (RFC 6238); the server only ever stores the seed as ciphertext.

### 6 · Settings

Server mode (off by default — the vault lives in the encrypted Keychain locally), the OpenAI-compatible provider — or just tick **Use server AI gateway** once the server has AI access configured — and the smart-organization cadence. The **Open server dashboard** button jumps straight to the ops dashboard.

<img src="docs/screenshots/settings.png" width="1200" alt="Settings sheet with server and provider sections">

## Feature summary

- **Capture & organize** — freeform parsing with template detection and signal clustering (redis / s3 / database / kafka / account / aksk / custom); threshold, periodic, and manual re-clustering
- **macOS menu bar panel** — quick capture with a live Smart Preview, plus quick access: keyword search with an ↑↓ / ↩ keyboard flow, one-keystroke copy of passwords and TOTP codes, ⌘↩ to reveal in the main window, and a recent list one glance away
- **Search** — semantic match over descriptions/tags/fields, plus exact keyed-hash match when the query *is* the password
- **Seamless MFA** (Bitwarden Integrated Authenticator equivalent) — per-item TOTP seeds, live 30-second codes with a countdown ring, `otpauth://` auto-capture, QR scanning on iOS
- **Per-item permission matrix** (Bitwarden-style granular access) — read-only, hide-password, biometric re-prompt, three-level AI access; the reserved per-record subjects grow into team collections/groups/roles in phase 2
- **AI integration** — LLM enrichment/reranking on redacted metadata only; a stdio MCP server lets Claude Code / OpenCode / Codex query metadata and copy secrets via the clipboard — plaintext never enters the agent context, and unauthorized items are indistinguishable from missing ones
- **Ops dashboard** — server-side visual overview, per-record permission editing, security risk review (strength / reuse / stale findings), and the agent audit trail, all at `/dashboard`
- **AI gateway** — the server brokers AI calls with its own upstream key; clients opt in via "Use server AI" without ever holding a provider key, and every call is audit-logged
- **Local-first** — encrypted Keychain storage by default, optional server sync (TOTP seeds stored as Fernet ciphertext)

## Getting started

### Client (macOS / iPhone)

**Download the macOS beta** — [SecretBox-v1.0-beta6-macos.dmg](https://github.com/Linpengwei/SecretBox/releases/download/v1.0-beta6/SecretBox-v1.0-beta6-macos.dmg) (Apple silicon, ad-hoc signed: on first launch use right-click → Open). Or build from source:

```bash
open SecretBox/SecretBox.xcodeproj   # Xcode: select the SecretBox scheme, Cmd+R
```

iOS needs Xcode 26+ and an iOS 26 simulator runtime. Local mode works out of the box (sign-in is a local demo for now).

### Server

```bash
cd server
docker compose up --build    # http://127.0.0.1:8000 — ops dashboard at /dashboard
python3 scripts/seed_demo.py # optional demo data
```

Or run bare: `pip install -r requirements.txt && SECRETBOX_DEV=1 python3 -m uvicorn app.main:app`. The database and migrations are created automatically on first start. `SECRETBOX_DEV=1` accepts the built-in development keys; without it the server refuses to start on them.

The server is published on `127.0.0.1` only. It has no authentication yet, so leave it there.

### MCP server

See [mcp-server/README.md](mcp-server/README.md) for setup with Claude Code / OpenCode / Codex and the security model.

## Testing

[Choose local checks by change](TESTING.md#choose-local-checks). CI runs on pull requests and pushes to `main`. For broader local regression runs, use the scripts below. The first command clears database overrides so server tests use a disposable database.

```bash
env -u DATABASE_URL -u SECRETBOX_TEST_DATABASE_URL ./scripts/test.sh  # macOS, available lint, server and MCP pytest, persona-200 floors
./scripts/test-macos.sh      # macOS only, including snapshots and UI tests
./scripts/test-ios.sh        # iOS simulator, including UI smoke tests
```

## Security model

For changes to secret handling, check the affected [server rules](server/README.md#security-model) or [MCP permissions](mcp-server/README.md#security-model-core-promise).

- **AI sees a whitelist, not a redaction.** The model only ever receives metadata fields on an explicit allowlist (shared with the MCP server) plus scrubbed name, notes and tags. Raw paste text never enters a prompt; model output is filtered the same way on the way back
- Free text kept for search is scrubbed before storage: URI credentials removed, secret-class `key: value` pairs and natural-language phrases blanked, known secrets removed in every encoded form
- Search never falls back to unrelated records, and URL-type fields never carry credentials
- Passwords are stored three ways: `encrypted_password` (Fernet ciphertext), `password_hash` (Argon2id), `password_fingerprint` (keyed HMAC for exact-match search); API views never return the hash or fingerprint
- TOTP seeds **never** reach AI context, item fields, or MCP output; seeds are stored server-side only as `totp_encrypted` ciphertext
- Verification codes are generated client-side only; `otpauth://` URIs are scrubbed from pasted text server-side and routed to the encrypted column
- In the app, passwords are masked until you reveal them, and a copied password or verification code leaves the clipboard again after 30 seconds
- ⚠️ **Development state**: the server has no authentication. It binds to loopback only and refuses the development keys unless `SECRETBOX_DEV=1` is set — do not expose it to a network (roadmap phases 3 and 4)

## Repository layout

```
SecretBox/            # SwiftUI app (Xcode project, macOS + iOS)
  SecretBox/          #   sources (views / app model / TOTP engine / platform support)
  SecretBoxTests/     #   unit tests + snapshot baselines + docs screenshot generator
  SecretBoxUITests/   #   UI smoke chains
server/               # FastAPI + SQLAlchemy + SQLite — API, ops dashboard, audit trail, AI gateway
mcp-server/           # zero-dependency stdio MCP server
MAUI/                 # experimental Windows/Android client — frozen, see its README
scripts/              # test / registration scripts
testsets/             # persona-200 scenario suite artifacts and quality floors
docs/screenshots/     # regenerated by DocsScreenshotsTests
.github/workflows/    # CI and the advisory nightly
```

## Documentation

- [ROADMAP.md](ROADMAP.md) — phase plan, acceptance criteria and progress
- [TESTING.md](TESTING.md) — test matrix and how to run everything
- [BETA_NOTES.md](BETA_NOTES.md) — beta program notes and change log
- [AGENTS.md](AGENTS.md) — contribution conventions and security invariants
- [server/README.md](server/README.md), [mcp-server/README.md](mcp-server/README.md) — per-component security models and APIs

Paired guides link to their 简体中文 versions (`.zh-CN.md`) at the top.

## License

Dual licensing — pick one:

- **Open-source: [GNU AGPL-3.0 (this version only)](LICENSE)** — free for personal and commercial use, modification, and distribution, but every derivative work (including SaaS offerings that expose the software over a network without distributing binaries) must make its complete corresponding source available under AGPL-3.0.
- **Commercial license** — if you cannot comply with AGPL's open-source obligations (proprietary modifications, internal deployment, closed-source SaaS), contact `<your-email@example.com>` (replace with your contact address).

Notes:

- Dependency compatibility: server dependencies (FastAPI / SQLAlchemy / cryptography / argon2, etc.) are MIT / Apache licensed — no conflict with AGPL.
- "AGPL-3.0 only" (not or-later) was chosen to keep the commercial line manageable.
- ⚠️ Distributing the iOS/macOS client through Apple's App Store under AGPL has a known compatibility dispute (the VLC precedent) — publishing your own app under the commercial license is the cleanest path.
