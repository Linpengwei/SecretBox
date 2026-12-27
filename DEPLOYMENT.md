**English** · [简体中文](DEPLOYMENT.zh-CN.md)

# Deploy a private SecretBox server

The Apple app works on its own. Install the server for a separate vault, a dashboard or audit collection. The server holds decryption keys and receives search queries, including exact password searches. Anyone with the owner token can read every secret. Use a trusted single-operator host. Keep the service off the public internet. There is no multi-user isolation or end-to-end sync yet.

**Existing users** should read [migration](#migrate-an-older-server) before running `up`. The new Compose project uses named volumes. An empty list after upgrade often means the wrong project or data location.

## Fresh installation

Use Bash and a local Linux-container Docker engine with [Compose 2.20+](https://docs.docker.com/compose/how-tos/multiple-compose-files/include/). `doctor` and `up` check for Docker Engine 28 or newer because [older engines can expose loopback ports to the local network](https://docs.docker.com/engine/network/port-publishing/). Backup and shutdown remain available during an upgrade. The first build downloads a digest-pinned Python image and hash-checked wheels. The host needs no Python installation for this path.

Start from a reviewed source checkout or the [verified bundle](#verify-a-server-bundle). Run the commands from its root.

```sh
./scripts/secretbox doctor
./scripts/secretbox up
./scripts/secretbox status
```

`up` waits for the database to be ready. Open [the local dashboard](http://127.0.0.1:8000/dashboard). Retrieve the owner token in a **private terminal** with `./scripts/secretbox token` and enter it in the sign-in panel. Avoid terminal recording, agent chats, URLs and shell tracing. `./scripts/secretbox token /private/path/owner.token` instead writes a new owner-only file. The browser keeps the token in memory. Sign out when done. Idle sessions expire after 15 minutes.

1. In the Apple app, unlock with the device owner credential. In **Settings → Optional server**, enter the same origin and owner token. Use `http://127.0.0.1:8000` on the server Mac. Connecting checks access and saves the origin and token together in Keychain.
2. Confirm the server address above the item list. Try Quick Capture with synthetic data such as `service=Demo username=sample password=ExampleOnly!7`. Refresh **Records & permissions** on the dashboard. The password should be absent.
3. Disconnect in Settings to return to local items. This removes the saved connection. Switching vaults does not transfer records. MCP reads the Mac’s local vault only.

On an iPhone, localhost is the phone itself. Remote clients require a trusted HTTPS origin without a path or embedded credentials. Keep the backend on loopback, use a private network and configure TLS separately. This kit does not set up a public reverse proxy. To administer a remote host privately from a Mac, a local SSH forward such as `ssh -N -L 127.0.0.1:8800:127.0.0.1:8000 user@host` lets you use `http://127.0.0.1:8800` while the tunnel is active.

### Verify a server bundle

In [GitHub Releases](https://github.com/Linpengwei/SecretBox/releases), choose **Assets** and download `secretbox-server-<tag>.tar.gz` and its `.sha256` into a new directory. Use the exact tag, including `v`. The older `v1.0-beta6` only includes a Mac client. For local packaging run `python3 scripts/package-server.py --version dev` in a checkout and use `tag=dev` in `artifacts/`.

From the download directory, replace the example tag with the version you chose. On macOS, replace `sha256sum` with `shasum -a 256`. Stop on a mismatch. A checksum detects corruption. [Verify build provenance](https://github.com/Linpengwei/SecretBox/blob/main/RELEASING.md#verify-a-download) to check the source and workflow.

```sh
tag=v1.0-beta7
kit="secretbox-server-$tag"
sha256sum -c "$kit.tar.gz.sha256" &&
tar -xzf "$kit.tar.gz" &&
cd "$kit" &&
./scripts/secretbox doctor
```

For a new installation continue with `./scripts/secretbox up`. The kit includes the CLI, both deployment guides, Compose configuration, public server sources and locked build inputs. Docker needs network access for the first build. Keep this folder for future management. For an existing installation, [follow the upgrade procedure](#upgrade-and-roll-back).

## Operate and recover

Compose defaults to the `secretbox` project and `127.0.0.1:8000`. To isolate another installation, export **both** variables before its first command and use the same values for all later commands. Independent projects use independent credentials.

```sh
export COMPOSE_PROJECT_NAME=secretbox_lab
export SECRETBOX_PORT=8801
```

| Command after `./scripts/secretbox` | Effect |
| --- | --- |
| `up` | Build or update and wait up to 120 seconds for readiness after build |
| `status` / `logs` | Show container state or the last 100 service log lines |
| `down` | Stop and remove the containers, retaining the two volumes |
| `audit-token /private/path/mcp.token` | Write a separate append-only credential for MCP audit delivery |
| `rotate-tokens` | Replace both tokens and restart. Sign in again, reconnect apps and update audit files. Encryption keys are unchanged |
| `backup NEW_FILE` | Create a consistent online SQLite snapshot |
| `export-keys NEW_FILE` | Save the two recovery keys without either access token |

The `data` volume holds `/var/lib/secretbox/data/secretbox.db`. The `keys` volume holds `/var/lib/secretbox/keys/instance.json`. A partial or mismatched pair stops startup. Do not delete either volume, use `down -v` or prune volumes you depend on. Docker administrators can read both. The API runs as UID 10001 with a read-only root filesystem and dropped capabilities.

### Back up and test a restore

Keep snapshots and recovery keys on separate protected storage. Metadata, notes and audit history can be readable in a snapshot. Treat both files as sensitive. The example assumes a private recovery drive already mounted at `/Volumes/Recovery`. Change this path on your machine.

```sh
umask 077
mkdir -p "$HOME/SecretBox-backups"
./scripts/secretbox backup "$HOME/SecretBox-backups/before-upgrade.db"
./scripts/secretbox export-keys /Volumes/Recovery/secretbox.keys.json
```

Use a fresh filename for each backup. The helper refuses to overwrite existing outputs. Keep a verified key export for each installation. Use the online backup command even when the server is busy. Copying a live SQLite file can miss recent writes.

Restore into a **fresh project before its first `up`**. The subshell keeps the original project selected afterward. Choose another unused name and port each time.

```sh
(
  set -e
  export COMPOSE_PROJECT_NAME=secretbox_recovery
  export SECRETBOX_PORT=8802
  ./scripts/secretbox restore "$HOME/SecretBox-backups/before-upgrade.db" /Volumes/Recovery/secretbox.keys.json
  ./scripts/secretbox up
  ./scripts/secretbox token
)
```

Open `http://127.0.0.1:8802/dashboard`. Verify the inventory, a known synthetic record, hidden values, permissions and code generation in the app. Restore validates database integrity and keys and issues new access tokens. `down` with the recovery project variables stops the recovered service and retains its data. Keep any recovery copy protected. Without both recovery keys, a database snapshot alone cannot recover the vault.

**Accidental server deletion** moves an item to **Records & permissions → Trash**. Restore it there. Items stay in Trash indefinitely and are included in backups. Local app deletion is permanent and is outside server backup coverage.

## Upgrade and roll back

1. Record the release, project name and port. Back up, export recovery keys if needed, and test a restore. Keep the previous checkout or kit.
2. Stop the old project with `./scripts/secretbox down`. From the new release directory use the **same** project name and port. Run `./scripts/secretbox up`. Startup validates the existing vault and migrates supported SQLite schemas transactionally.
3. Check `/ready`, sign in and verify a known record. If an upgrade fails, preserve the volumes and logs. Use the previous release with the pre-upgrade snapshot and keys in a **new** project. Verify that copy before switching clients. Avoid running older binaries against an upgraded database. Writes after the snapshot need separate reconciliation.

## Migrate an older server

Earlier Compose files mounted `server/data/secretbox.db` and used published development keys. Stop the old stack with its original Compose file. Retain the old data, configuration and matching keys. Work on a copy. With the SQLite CLI on the old host, use a new private directory and replace the example source path.

```sh
umask 077
mkdir -m 700 "$HOME/secretbox-migration"
cd "$HOME/secretbox-migration"
sqlite3 -readonly /path/to/old/server/data/secretbox.db ".backup legacy.db"
```

From the new kit root, use an empty, distinct project. The importer accepts only the original default Compose keys and re-encrypts the staged copy with newly generated keys.

```sh
export COMPOSE_PROJECT_NAME=secretbox_migrated
export SECRETBOX_PORT=8803
./scripts/secretbox import-legacy "$HOME/secretbox-migration/legacy.db"
./scripts/secretbox up
./scripts/secretbox token
```

Check records and permissions, then back up the migrated vault and export its **new** keys. Rotate any real credentials that were ever protected by public defaults. If the old server used custom keys, use the [manual configuration](https://github.com/Linpengwei/SecretBox/blob/main/server/README.md#configuration) with a private copy and both original keys. Do not substitute fresh keys. An old client without owner-token support cannot access this server.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Docker is unavailable or `include` fails | Run `docker compose version` and `./scripts/secretbox doctor`. Start a local engine with a current Compose plugin. |
| Address already used | Set `SECRETBOX_PORT` to an unused port before `up`. Verify the printed dashboard URL. |
| Startup fails | Check `status` and `logs`. `GET /health` checks the process. `GET /ready` checks the database. Preserve both volumes when investigating. |
| Empty vault | Check `COMPOSE_PROJECT_NAME`, the selected Docker context, old bind mount and active app vault. |
| HTTP 401 | Use the current **owner** token for this exact project. The audit token can only append to `POST /api/audit`. |
| Restore refused | Check the key export, a standalone complete SQLite snapshot and an unused destination. A raw copy with `-wal` or `-journal` companions is unsuitable. |

The design follows the [Immich release-specific Compose workflow](https://docs.immich.app/install/docker-compose/) and [Vaultwarden live SQLite backup guidance](https://github.com/dani-garcia/vaultwarden/wiki/Backing-up-your-vault). The [source repository](https://github.com/Linpengwei/SecretBox) contains native setup, API documentation, testing and the public roadmap.
