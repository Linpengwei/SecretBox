**English** · [简体中文](README.zh-CN.md)

# SecretBox server

An optional single-operator FastAPI service for a **separate** SQLite vault, an authenticated dashboard, audit collection and an opt-in AI provider. It has access to decrypted records. For a new private installation use [Docker Compose](../DEPLOYMENT.md). If upgrading, first read [migration and rollback](../DEPLOYMENT.md#upgrade-and-roll-back). The app also works locally without this service.

## Run locally

From the repository root, with Python 3.10+ and a platform covered by the locked wheels, use the same managed storage commands as the container.

```sh
cd server
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements.lock
python -m pip check
python -m app.manage serve
```

The first run creates `~/.local/share/secretbox/{data,keys}`. Override `SECRETBOX_HOME` before starting to select a different private directory. Use the same value for every management command. In another terminal, from `server/`, run `.venv/bin/python -m app.manage token` privately. Enter it in [the dashboard](http://127.0.0.1:8000/dashboard) or the app’s **Settings → Optional server**. Never paste a token in a URL, shell argument, issue or chat. `serve --port 8800` selects another loopback port.

### Native backup and restore

Use the same interpreter as above. Choose **new** paths in two existing private locations. Keep snapshots and key exports on separately protected storage. The subshell uses restrictive permissions and refuses to truncate existing files.

```sh
(
  set -euC
  umask 077
  python -m app.manage backup > "$HOME/private-backup/vault.db"
  python -m app.manage export-keys > "$HOME/private-recovery/vault.keys.json"
)
```

To rehearse recovery, choose a fresh home and verify the restored vault before replacing anything. Recovery creates new access tokens. Obtain the restored token privately with `SECRETBOX_HOME="$HOME/secretbox-rehearsal" python -m app.manage token`.

```sh
(
  set -e
  export SECRETBOX_HOME="$HOME/secretbox-rehearsal"
  cat "$HOME/private-recovery/vault.keys.json" "$HOME/private-backup/vault.db" | python -m app.manage restore
  python -m app.manage serve --port 8800
)
```

Use `python -m app.manage rotate-tokens` and restart the process to revoke both tokens. Reconnect clients and refresh the MCP audit file. Token rotation leaves the two storage keys unchanged.

## Configuration

Managed mode creates and verifies paired storage. It rejects manual database, key, token and development settings. Never edit `keys/instance.json` or put it in a repository.

For an **existing manually configured vault**, stop its previous service and make a consistent backup. Point `DATABASE_URL` to a private copy. Preserve the two original storage keys and provide a new independent owner token. Run `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers` from `server/`. Migrations run at startup. Verify the copy before switching. To roll back, use the original database, keys and version. Only SQLite has a built-in migration and restore procedure.

| Manual setting | Purpose |
| --- | --- |
| `DATABASE_URL` | An explicit SQLite URL such as `sqlite:////absolute/path/vault.db`. Without it, manual mode uses `./secretbox.db` relative to the process. |
| `ENCRYPTION_KEY`, `FINGERPRINT_KEY` | A Fernet key and an independent random HMAC key. Losing either can block startup or recovery. Published defaults are refused outside development. |
| `SECRETBOX_API_TOKEN` | Owner credential. Use random output from `secrets.token_urlsafe(32)`. |
| `SECRETBOX_AUDIT_TOKEN` | Optional, distinct append-only credential. Both tokens require at least 32 printable ASCII characters without spaces. |
| `SECRETBOX_CORS_ORIGINS` | Optional comma-separated exact origins. Defaults to same-origin. Wildcards are rejected. |
| `AI_TIMEOUT_SECONDS` | Provider timeout in seconds, default 20 for record processing. |

For each token or storage key use either its environment value or a private file named by the corresponding `_FILE` variable. Never set both. Prefer files. `SECRETBOX_DEV=1` enables published development keys and can disable authentication. Reserve it for throwaway tests on loopback with a new database. The Apple app checks for an authenticated owner session. Do not disable request limits outside tests.

## API

Send exactly one `Authorization: Bearer <owner token>` header for data routes. Read the authenticated `/openapi.json` for request schemas. The public routes serve only the empty dashboard shell, root redirect and `/health` and `/ready` probes. Unauthenticated requests to protected routes receive `401`. Request bodies are limited to 1 MiB.

| Route | Behavior |
| --- | --- |
| `GET /api/session` | Check access without loading records |
| `GET /api/records?include_strength=false` | Active metadata, no password, hidden values or seed. Default strength analysis decrypts passwords on the server. |
| `POST /api/records`, `GET /api/records/{id}`, `PUT /api/records/{id}` | Create, open or update an owner record. Responses may contain decrypted values. Omit `totp` on update to preserve it, or set `remove_totp`. |
| `PUT /api/records/{id}/permissions` | Owner replaces the permission set, including read-only status. Returns metadata. |
| `DELETE /api/records/{id}` | Move to Trash. Read-only writes and removals return `409`. |
| `GET /api/trash`, `POST /api/trash/{id}/restore` | List removed identifiers, names and times, or restore an item. Trashed records remain in backups. |
| `POST /api/search` | Send `query` and preferably `include_secrets: false`. The original owner API defaults to full matches for compatibility. Limit 1–20. |
| `GET /api/dashboard/{overview,security,organization}` | Active inventory, risk and organization reports |
| `GET /api/audit`, `GET /api/audit/stats`, `POST /api/audit` | Read, aggregate or append. The separate audit token permits only the POST and receives `202` on acceptance. |
| `GET/PUT/DELETE /api/provider`, `GET /api/ai/status` | Configure a trusted provider, check availability or remove it for the whole server. Responses omit the API key. |
| `POST /ai/v1/chat/completions` | Owner-only non-streaming chat relay. Forwards supplied messages to the configured model. |

Prefer structured `primary_secret`, `fields` and `totp` when saving. The compatibility `pasted_text` parser targets a single primary secret. Send additional credentials explicitly as `hidden: true` fields, as the Apple app does. Verify saved values before discarding an original.

A structured update keeps omitted metadata and credentials. Supplying `fields` replaces the full list. A new `pasted_text` reparses the record and can replace existing metadata and fields. For a password rotation, send only `primary_secret`. With TOTP enabled, `remove_primary_secret: true` explicitly removes the password on update. Omit `primary_secret` and `pasted_text` in that case.

Search checks the original UTF-8 bytes against the password fingerprint first, including any surrounding spaces. It then searches visible metadata for queries up to 4,096 characters. Local ranking prioritizes exact titles. For equally relevant services, environment terms like `本地` and `localhost` break ties. These hints alone cannot return unrelated records.

## Security model

- The server is a trusted endpoint. It receives plaintext secrets, including exact search queries. It stores passwords, concealed field values, provider keys and TOTP seeds encrypted. Verifiers and keyed fingerprints stay server-side. The server never generates TOTP codes. Titles, notes, unhidden fields, permissions and audit details can be readable in SQLite. Protect backups accordingly.
- Exact lookup uses an HMAC fingerprint. A miss with no matching metadata returns no items. Password-like queries are ranked locally on the server. Search queries are omitted from the audit trail.
- Record enrichment and reranking default to off. They require a configured provider, `allow_ai: true` and metadata permission for the item or every search candidate. Scrubbed names, notes, tags and allowed fields may leave the server. Ranking can include the query. Raw pastes, source excerpts and hidden fields are excluded. Scrubbing is best effort. **Direct chat** is a separate relay and does not scrub caller messages.
- To stop new requests, use **AI gateway → Remove provider**. Revoke the key upstream as well. Removal cannot recall previous requests or invalidate copies in backups.
- Use HTTPS for public providers. HTTP is supported for trusted private or loopback model endpoints. Upstream validation rejects embedded credentials, cloud metadata targets and redirects. Limit network egress at the host too.
- Hide-secret and device reauthentication are client controls. The owner token can read records and change permissions. There are no user accounts or tenant isolation. Audit labels are self-reported and cannot prove who performed an action. Keep the deployment private. See [SECURITY.md](../SECURITY.md).

## Development

Use the [test guide](../TESTING.md) for disposable databases and browser checks. Change direct runtime pins in `requirements-runtime.txt`. Regenerate and review `requirements.lock` with the command in its header from this directory. Test both supported CI Python versions and the [extracted bundle](../TESTING.md#deployment). `requirements.txt` adds pytest for development only.
