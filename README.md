**English** · [简体中文](README.zh-CN.md)

# SecretBox

**A local password manager for developers and operators on Mac and iPhone.** Turn a connection string into a searchable item, generate a password or copy a rotating verification code. Share a record reference with a trusted AI assistant when it needs to identify a service.

[Downloads](https://github.com/Linpengwei/SecretBox/releases) · [Get started](#get-started) · [Self-host](DEPLOYMENT.md) · [Connect an agent](mcp-server/README.md) · [Security](SECURITY.md) · [Roadmap](ROADMAP.md) · [Contribute](CONTRIBUTING.md)

> **Beta.** Review the [upgrade notes](BETA_NOTES.md) before replacing a working installation. Older builds may use a different login or server protocol. The project has no published independent security audit. Try it with invented credentials first.

![The Mac vault with a service list and a selected object storage credential. The password is masked.](docs/screenshots/vault-main.png)

## Get started

The Apple app works offline without a server, provider key or AI client. For downloads, open [GitHub Releases](https://github.com/Linpengwei/SecretBox/releases) and choose a version with the files below under **Assets**. Use the same version of the client and server. The older `v1.0-beta6` DMG predates this packaging and server protocol.

| Install | Download with its matching `.sha256` | Next step |
| --- | --- | --- |
| Mac with Apple silicon or Intel, macOS 26+ | `SecretBox-<tag>-macos-universal.dmg` | [Verify](RELEASING.md#verify-a-download), open the DMG and drag SecretBox into Applications. Eject the image and open the app. |
| Optional private server | `secretbox-server-<tag>.tar.gz` | [Verify and unpack the kit](DEPLOYMENT.md#verify-a-server-bundle). Run `./scripts/secretbox up` from its directory. |

**Trying a build before publication?** Sign in to GitHub, open the [Release workflow](https://github.com/Linpengwei/SecretBox/actions/workflows/release.yml) and choose a successful manual run on `main`. Under **Artifacts**, download `secretbox-v…` and unzip it. The [rehearsal kit](RELEASING.md#try-a-rehearsal-build) includes both installers and their signed provenance for 14 days.

For a Mac download, look for **Developer ID Application · Apple notarized** in the release notes. The [v1.0-beta7](https://github.com/Linpengwei/SecretBox/releases/tag/v1.0-beta7) preview has an ad-hoc app signature and no Apple notarization. Gatekeeper may block it even when the checksum matches. Keep system protections on and [build from reviewed source](#build-from-source) if blocked. The generated **Source code** archives are for contributors.

### Build from source

If you need a checkout, review the source on [GitHub](https://github.com/Linpengwei/SecretBox) and clone it.

```sh
git clone https://github.com/Linpengwei/SecretBox.git
cd SecretBox
```

| Platform | Requirements | Start |
| --- | --- | --- |
| macOS | macOS 26+, Xcode 26.3+ with initial setup complete | Run `./scripts/build-macos.sh`. Open the local build at the path printed by the script. |
| iPhone | iOS 26.2+, Xcode 26.3+ on Mac | Open [SecretBox.xcodeproj](SecretBox/SecretBox.xcodeproj), select the **SecretBox** scheme, choose an iPhone simulator and press Run. A physical device needs a signing team. |

The Mac script builds for the current CPU, verifies the local ad-hoc signature and hardened runtime, and leaves installed apps untouched. It does not notarize local builds. For an archive of both architectures and a checksum, run `./scripts/build-macos.sh --universal --archive artifacts/SecretBox-macos-dev.zip`. Choose a fresh filename each time.

### Save a first item

1. Unlock with your device credential. Check that **On this device** is selected.
2. Choose **Quick capture**. Paste the synthetic example below, check the detected host and username, then choose **Save capture**. For a new password, choose **Enter manually** from an empty capture and use the dice button.
3. Search for `session-cache`. Open the item and choose **Copy password**. SecretBox marks the copy as concealed and clears its own clipboard entry after 30 seconds. Other clipboard apps may retain a copy.
4. Select **Edit** to add a TOTP setup key, hide values, require verification again or make an item read-only. Verification codes are generated on the device. **Local deletion is permanent.** Keep independent recovery methods for your accounts.

```text
redis://default:ExampleOnly%232026@cache.example.test:6379/0 env=staging service=session-cache
```

On a Mac, the key icon opens the local vault from the menu bar. In **Capture**, press ⌘↩ to save. In **Retrieve**, use ↑ and ↓ to select an item, ↩ to copy and ⌘↩ to open it in the main window. Lock from the toolbar, the menu bar or Settings. The app locks after five minutes without interaction on Mac, on Mac sleep and when the iPhone app goes into the background.

<details>
<summary>See the editor, permissions and Mac menu bar</summary>

![Quick Capture with the original hidden and parsed fields ready for review](docs/screenshots/quick-capture.png)
![Editor with a configured authenticator and permission controls](docs/screenshots/edit-totp-permissions.png)

<img src="docs/screenshots/menubar-capture.png" width="300" alt="Menu bar capture panel">
<img src="docs/screenshots/menubar-retrieve.png" width="300" alt="Menu bar retrieval with recent records">

</details>

## Back up a local vault

1. With local items unlocked, choose **Settings → Local backups → Create encrypted backup** and confirm device authentication. Each export creates a new recovery key.
2. **Record the key separately** before saving the encrypted JSON file. Leaving the page or locking removes the displayed key. If you lose it, make a new backup while the vault is still available. Anyone with both can read saved passwords, hidden values and TOTP seeds.
3. Choose **Open backup file**, enter the key and select **Verify without restoring**. Keep the original vault until you can verify the backup. The app accepts local backup files up to 16 MiB.
4. On an empty local vault, choose **Restore to this device** after opening the file. Check the items and codes. Read-only, hidden-value and reauthentication settings remain in effect. Review and enable AI access again for each trusted item.

The snapshot excludes connection tokens, server data and app preferences. There is no merge or automatic sync. For server data, follow the [server backup guide](DEPLOYMENT.md#back-up-and-test-a-restore).

## Choose what to connect

| Option | Where records live | Access |
| --- | --- | --- |
| Apple app alone | One Keychain entry on this device | Device authentication opens the app. This is the default. |
| [Local MCP adapter](mcp-server/README.md) | The Mac’s local Keychain | Each item starts private. You choose which items to expose to a trusted client. |
| [Private server](DEPLOYMENT.md) | A separate vault in SQLite | The server and its owner can decrypt every server item. An optional AI provider can process permitted metadata. |

### Connect an agent on macOS

In the local app, choose **Copy AI reference**. For a private item, confirming grants metadata access only. The reference identifies the item and may include the service, username or host. Review it before sharing. For Codex with Python 3.11+ in a checkout you intend to keep, run

```sh
./scripts/setup-mcp.sh --codex --dry-run
./scripts/setup-mcp.sh --codex
./scripts/setup-mcp.sh --codex --check
```

Restart the client and ask it to resolve the reference. Clipboard actions require **Metadata + tools** and stay unavailable if the record requires device verification. Copy tools return a result without the password or code. Set access to **Deny** to hide an item again.

The adapter reads the Mac Keychain independently of the app lock. A client with command execution or clipboard access can bypass the tool boundary. Read the [MCP trust model and instructions for Claude and OpenCode](mcp-server/README.md#security-model-core-promise) before enabling it.

### Run a private server

For a **new installation**, use Bash, a local Docker Engine 28+ and Compose 2.20+. Run these commands from the [unpacked server kit](DEPLOYMENT.md#verify-a-server-bundle) or repository root. Existing installations need the [migration guide](DEPLOYMENT.md#migrate-an-older-server) first.

```sh
./scripts/secretbox doctor
./scripts/secretbox up
```

Open the [local dashboard](http://127.0.0.1:8000/dashboard). Retrieve the owner token with `./scripts/secretbox token` in a **private terminal**. Never share this token with an agent. In **Settings → Optional server**, enter the server origin and token. **Connecting switches vaults. It does not sync or upload your local items.** Disconnect to return to local records.

The dashboard shows inventory, security findings, audit activity and server Trash. Provider access starts off. Enrichment and ranking need both device opt-in and item permission. The server receives plaintext when saving or looking up a password. There is no end-to-end sync or team isolation.

![Authenticated server dashboard with synthetic records, provider status and recent audit events](docs/screenshots/dashboard.png)

The [deployment guide](DEPLOYMENT.md) covers a small server bundle with checksum, first boot, backup, restore and rollback. See the [server guide](server/README.md) for a Python installation and the API.

## Project

- [Download verification and releases](RELEASING.md) · [Roadmap and acceptance criteria](ROADMAP.md) · [Beta history](BETA_NOTES.md) · [Security and reporting](SECURITY.md)
- [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Tests by change type](TESTING.md) · [Repository instructions](AGENTS.md)
- [Apple app](SecretBox/SecretBox) · [FastAPI service](server/) · [MCP adapter](mcp-server/) · [Synthetic fixtures](testsets/) · [Frozen MAUI experiment](MAUI/README.md)

## License

SecretBox is offered under the [GNU AGPL-3.0-only](LICENSE) and a separate commercial license. For a commercial inquiry, open a [public issue](https://github.com/Linpengwei/SecretBox/issues/new?template=licensing.yml) requesting a contact channel. Keep confidential information private. Submitting a contribution grants the project the right to publish it under both licenses.
