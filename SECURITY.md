**English** · [简体中文](SECURITY.zh-CN.md)

# Security and privacy

## Report privately

If GitHub offers **Report a vulnerability** under [Security](https://github.com/Linpengwei/SecretBox/security), use that private form. If unavailable, open only a [request for a private channel](https://github.com/Linpengwei/SecretBox/issues/new?template=private_contact.yml). The issue is **public**. Keep the default title and share no technical details or contact information there. Wait for a maintainer to provide a verified private route.

In private, include the affected commit, platform, installation method, impact, expected behavior and the smallest reproduction using invented data. Never send a vault, recovery keys, access token, real credential, TOTP setup link, full log, crash dump or user screenshot. Rotate anything exposed and revoke affected access independently of the report.

## Supported scope

Fixes target the current development branch of the Apple app, Python server, dashboard, deployment tools and local MCP adapter. The project is in beta. Older binaries can lack current safeguards. There is no maintained backport schedule, formal response SLA or published independent security audit. The [MAUI experiment](MAUI/README.md) is frozen. Consult the [roadmap](ROADMAP.md) for work still open.

## Trust boundaries

| Boundary | What to expect |
| --- | --- |
| Apple device | The app unlocks using device-owner authentication and stores local records together in Keychain. The Mac Release target uses the [hardened runtime](https://developer.apple.com/documentation/security/hardened-runtime). App Sandbox is currently off on macOS. App locking clears the visible session. It cannot revoke access already granted to another process. Local deletion has no undo. Keep a separate backup. |
| Local agent | Access defaults to off. Shared metadata can expose infrastructure, usernames and service relationships. The [MCP adapter](mcp-server/README.md#security-model-core-promise) reads the local Keychain entry independently of the UI. Only use trusted clients. A host that can run arbitrary commands or read the clipboard can bypass tool responses. |
| Server | Each owner token controls a whole server vault. The server receives plaintext when saving or performing exact lookup and can decrypt secrets. Searchable metadata, audit history and identifiers remain readable in SQLite. Device permissions are not a tenant boundary. Keep the service private. |
| AI provider | Record enrichment and ranking require opt-in. Redaction is best effort. A general chat request to the gateway explicitly forwards your supplied messages. Never submit credentials or raw vault content. |
| [Local backups](README.md#back-up-a-local-vault) | Each `SecretBox.local.v1` file uses [CryptoKit AES-GCM](https://developer.apple.com/documentation/cryptokit/aes/gcm) and a new random 256-bit key. The version identifier is authenticated. Keep the Base64 recovery key private and separate from the JSON file. Both together grant full access. Restoring clears AI grants and leaves local restrictions in place. |
| Server recovery | Anyone with a database and matching recovery keys can recover its secrets. Store them separately. A server backup does not include the local Keychain. Practice a [separate restore](DEPLOYMENT.md#back-up-and-test-a-restore). |

Use a protected device account, review clipboard history tools and prefer disposable examples when evaluating a build. See the [server model](server/README.md#security-model) for API behavior and [test isolation](TESTING.md#security-coverage) for contributor safeguards.
