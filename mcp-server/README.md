**English** · [简体中文](README.zh-CN.md)

# SecretBox MCP for macOS

Use a record reference to let an agent identify the right login. The stdio adapter uses Python 3.10+ and the standard library. It works with the **local macOS vault**. Connecting the app to an optional server does not move records to the adapter.

## Setup

Save a synthetic record in the app first. From a checkout you intend to keep, use Python 3.11+ for setup or install `tomli` on 3.10 when editing an existing Codex TOML file. The installer records absolute paths to this interpreter and the adapter. Keep both available.

```sh
./scripts/setup-mcp.sh --all --dry-run
./scripts/setup-mcp.sh --codex
./scripts/setup-mcp.sh --codex --check
```

Choose one or more clients. `--all` selects detected clients only. `--dry-run` previews changes, `--check` exits nonzero for a different registration, and `--remove` removes the selected SecretBox registration. Re-run setup after moving the checkout or interpreter. Restart the client after changes. A successful check verifies configuration. macOS can still ask you to approve Keychain access.

| Flag | Default user configuration |
| --- | --- |
| `--codex` | `~/.codex/config.toml` or `$CODEX_HOME/config.toml` |
| `--claude-code` | `~/.claude.json` |
| `--claude-desktop` | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| `--opencode` | `~/.config/opencode/opencode.json`, honors `XDG_CONFIG_HOME` |

Edits preserve unrelated entries and create an owner-only backup beside each changed existing file. Backups may contain provider keys. Protect them like the originals. The installer leaves commented OpenCode JSONC files alone and prints the entry for manual insertion. Existing server maps retain their format. Fresh configs default to [OpenCode v2](https://opencode.ai/docs/mcp-servers/) under `mcp.servers`. For a new v1 configuration use `--opencode --opencode-version 1`. A client you disabled stays disabled.

For another stdio client, set the command to the absolute path of Python and the sole argument to the absolute path of `mcp-server/secretbox_mcp.py`. The server reads newline-separated JSON-RPC from stdin. Keep tokens out of arguments.

## Security model (core promise)

| Item permission | Agent behavior |
| --- | --- |
| `none` (default) | No listing, matching, detail or copy. By ID the response looks like a missing record. |
| `metadata` | Search, list and inspect scrubbed metadata. Clipboard calls are denied. |
| `metadata_and_tools` | Also request clipboard copies. `requireReauth` reduces this to metadata because the adapter cannot prompt for device authentication. |

**Copy AI reference** in the local app creates a reference with an ID and limited metadata. For an unshared item, the confirmation grants only `metadata`. Paste the reference into a trusted agent and ask it to resolve the ID. To enable copies, change the item's AI access explicitly in the app. To revoke access, set it back to `none`. Legacy items bearing only `aiReadable=true` retain their earlier tool access. Review these when upgrading.

| Tool | Result |
| --- | --- |
| `search_credentials(query, limit)` | Matches over visible metadata, up to 25 |
| `list_credentials(limit)` | Visible records, up to 100 |
| `get_credential(record_id)` | Metadata and effective access. The current source omits the older `password_shape` attribute. |
| `copy_password(record_id)` | Places the password on the Mac clipboard and reports success without returning its value |
| `copy_totp(record_id)` | Generates the current verification code locally, copies it and returns no code or seed |

The adapter loads the whole local Keychain entry via `/usr/bin/security` on each call, independently of the app lock. It projects allowed fields and scrubs known secrets and URI credentials. Metadata may still identify infrastructure or contain sensitive text under unexpected labels. Clipboard tools use a concealed pasteboard item, with a worker that clears its own write after 30 seconds. Clipboard history, shell access and other local processes are outside this protection. Only register trusted clients. See [security and privacy](../SECURITY.md) and the [broker plan](../ROADMAP.md#phase-5).

## Optional audit log

There is no network reporting by default. To append tool activity to a [private server](../DEPLOYMENT.md), generate a separate audit credential with `./scripts/secretbox audit-token /private/path/mcp.token`. In the client's environment for this server set `SECRETBOX_SERVER_URL` to a trusted HTTPS origin or HTTP loopback, `SECRETBOX_AUDIT_TOKEN_FILE` to the absolute private file (mode `0600`) and optionally `SECRETBOX_AGENT_NAME` to a short label. Keep the owner token out of the MCP client. Replace the audit file after rotation.

Delivery runs in the background and can fail. Events include the action, result, agent label and relevant record IDs or counts. Agent identity is self-reported. No raw search query is sent. The audit connection grants no server-vault reads.

## Test without personal data

```sh
(cd mcp-server && python3 -m pytest -q)
SECRETBOX_KEYCHAIN_ACCOUNT=secretbox-fuzzy-eval python3 mcp-server/fuzzy_eval.py
python3 mcp-server/bench_tools.py --sizes 50 200 --iterations 10
```

The offline evaluation exercises five fixed searches over stdio. The evaluator and benchmark use synthetic fixtures and simulated clipboard writes. They never replace a Keychain entry. The old `--real` benchmark option was removed. A separate macOS test uses a private pasteboard. For a live evaluation, `fuzzy_eval.py --opencode` sends invented prompts to a configured model through the OpenCode CLI and can incur charges. It runs with a temporary home and passes through only the supported provider keys and test environment. Offline results do not measure a model's reasoning.
