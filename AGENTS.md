**English** · [简体中文](AGENTS.zh-CN.md)

# SecretBox

SecretBox is a password manager for people and AI agents. Plaintext secrets must stay out of agent context.

## Start with the affected behavior

Start with the relevant implementation and tests. Read only the sections needed for the change. Use the [roadmap](ROADMAP.md) for planning and phase acceptance. A SwiftUI Skill applies to SwiftUI development and review, with no project-wide reading prerequisite.

- **macOS and iOS** share `SecretBox/SecretBox.xcodeproj`. Add Swift files to the synchronized target folders. For new app resources, check [target membership and packaging](TESTING.md#apple-platforms). The theme is in `SecretBox/SecretBox/Docs/AppTheme.swift`.
- **Capture** uses `CaptureParser` in the app. Swift and server tests share `testsets/capture_golden.json`. Change the source fixtures and [regenerate the corpus](TESTING.md#security-coverage) when adding cases.
- **Server** uses Python 3.10+, FastAPI and SQLAlchemy in `server/app/` with `get_db` injection. For changes to storage, search, AI egress or request handling, check the affected [security model](server/README.md#security-model) rule and its tests. For local startup see [Run locally](server/README.md#run-locally). Keep [managed deployments](DEPLOYMENT.md) on loopback. Require the owner token for vault access and restrict the audit token to appending events. Tokenless development needs explicit opt-in and a disposable database.
- **MCP** is a stdlib-only stdio server in `mcp-server/`. Check its [access levels](mcp-server/README.md#security-model-core-promise) when changing sharing or tools.
- **MAUI** is [frozen](MAUI/README.md). Only align security defaults with SwiftUI.
- **Documentation** changes that affect meaning belong in both versions of an existing English and `.zh-CN.md` pair. Fix typos where they occur. Single-language files and generated reports need no new translation.

## Security invariants

- Require both request opt-in and record permission for provider enrichment and ranking. Send the model only fields allowed by `AI_METADATA_FIELD_KEYS` (identical to MCP's `METADATA_FIELD_KEYS`) plus scrubbed names, notes and tags. Exclude raw `pasted_text`, `source_excerpt` and unlisted fields. Drop secret-class fields proposed by the model and scrub returned values.
- Scrub paste-derived text before storage, including URI credentials, secret assignments and phrases, and encoded variants of known secrets. Scrubbing is best-effort. Keep credentials out of URL fields and mark secret-class fields `hidden`.
- Preserve semantic search and exact password lookup by HMAC fingerprint. Keep passwords, hidden values and provider keys encrypted. Exclude trashed records from lookup and active counts. Rank credential-like queries locally. Return no records on a miss. API views must omit `password_hash` and `password_fingerprint`.
- Extract `otpauth://` before parsing. Store seeds on the server only as `totp_encrypted`, never in fields, notes, hashes, fingerprints, AI context or MCP output. Generate codes on the client side only (app or local MCP). The API server never generates or verifies them.
- Enforce `permissions_json` in clients and MCP. Keep read-only, hide-secret and `requireReauth` checks. Mask passwords and hidden fields by default. Treat reveal as secret use. Mark app clipboard secrets concealed and clear them after 30 seconds without erasing a later copy.
- In MCP, `aiAccess=none` must be indistinguishable from missing. “Copy AI reference” can grant only `metadata`. Clipboard tools require explicit `metadata_and_tools` and return no password or code.
- Keep `SECRETBOX_UI_TEST*` Debug-only with an in-memory vault and private preferences. Test local backup and recovery with synthetic stores only. Use disposable databases for pytest and synthetic vaults for evaluations. Keep the evaluator and its MCP process on the same dedicated test account with synthetic records and simulated copies. Never use the real vault.

## Verification and completion

- Choose [checks by risk](TESTING.md#choose-local-checks). Exercise [server deployment changes](TESTING.md#deployment) in fresh projects. Documentation needs a diff, link and accuracy review. For behavior changes run focused tests, expanding to affected clients and platforms for shared contracts. Cover denial and no-leak paths when changing security boundaries. Keep capture and search quality floors intact.
- Deliver the requested behavior, fix regressions it caused and verify the result. If blocked, diagnose the failure, try a relevant alternative and finish independent work. Ask only for a missing decision or permission that prevents progress. Report results and any remaining gaps or blockers. A skipped check is not a pass.
- Review the final diff for scope. Preserve pre-existing edits and remove only your own temporary artifacts. Commit only when requested, reviewing the staged diff for task changes only. Push only when authorized. No clean-tree prerequisite or repeat approval for the same scope.

Submitting a contribution grants the project the right to publish it under both the [AGPL-3.0 and commercial licenses](README.md#license).
