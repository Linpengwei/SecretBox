**English** · [简体中文](RELEASING.zh-CN.md)

# Downloads and releases

## Verify a download

Open [SecretBox Releases](https://github.com/Linpengwei/SecretBox/releases) and check the tag, signing status and upgrade notes. Preview builds appear under **Pre-release** and can be newer than **Latest**. The old `v1.0-beta6` client predates these checks. Choose the Mac DMG or the server kit together with its matching `.sha256` file. Use a new download directory and keep the original filenames.

Use the tag shown on the release in place of the example below. Run **only the command for your download**. Stop on a mismatch.

```sh
tag=v1.0-beta7
# Mac
shasum -a 256 -c "SecretBox-$tag-macos-universal.dmg.sha256"
# Linux server (on a Mac replace sha256sum with shasum -a 256)
sha256sum -c "secretbox-server-$tag.tar.gz.sha256"
```

A checksum detects corruption. To verify who built the file, also download `provenance.json` from that release and use a current [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify). Set `file` to the actual DMG or tarball. The check binds its digest to this repository, the workflow and the release tag. To pin an independently reviewed revision, append `--source-digest` and its full commit SHA.

```sh
file="SecretBox-$tag-macos-universal.dmg"
gh attestation verify "$file" --bundle provenance.json \
  --repo Linpengwei/SecretBox \
  --signer-workflow Linpengwei/SecretBox/.github/workflows/release.yml \
  --source-ref "refs/tags/$tag"
```

- **Mac** requires macOS 26+. Open the verified DMG, drag SecretBox into Applications, eject the image and open the installed app. Both Apple silicon and Intel code are included. GitHub provenance and Apple notarization are separate checks. `v1.0-beta7` has an ad-hoc signature and no Apple notarization. Look for **Developer ID Application · Apple notarized** on newer downloads. If macOS blocks a build, keep [system protections](https://support.apple.com/en-us/102445) enabled and [build from reviewed source](README.md#build-from-source).
- **Server** requires Bash, Docker Engine 28+ and Compose 2.20+. [Unpack and start the kit](DEPLOYMENT.md#verify-a-server-bundle). Docker downloads the pinned image and dependencies on first use. The default address is local to this machine.
- **Upgrading** starts with a [verified local backup](README.md#back-up-a-local-vault) or [server restore drill](DEPLOYMENT.md#back-up-and-test-a-restore). Keep the previous app, installer and backups. [Upgrade notes](BETA_NOTES.md) cover older builds. Never try a downgrade against the only copy of a vault.

## Try a rehearsal build

If the installers are not yet on the Releases page, sign in to GitHub and open a successful manual run on `main` in [Actions](https://github.com/Linpengwei/SecretBox/actions/workflows/release.yml). Download the **Artifacts** entry starting with `secretbox-v` within 14 days. Extract it into a new folder. Use the included files directly. Links in `RELEASE.md` preview the future release. This build comes from `main`, even if the filename includes a proposed version tag.

Alternatively, run this in a fresh directory with an authenticated GitHub CLI. It downloads the latest successful rehearsal under `SecretBox-download/`, verifies the signed manifest against that run's commit and checks both installers. On Linux replace `shasum -a 256` with `sha256sum`. If the download expired, [build from source](README.md#build-from-source).

```sh
(
  set -eu
  repo=Linpengwei/SecretBox
  run=$(gh run list -R "$repo" --workflow release.yml --branch main --event workflow_dispatch \
    --status success --limit 1 --json databaseId --jq '.[0].databaseId')
  test -n "$run"
  test "$run" != null
  revision=$(gh run view "$run" -R "$repo" --json headSha --jq .headSha)
  mkdir SecretBox-download
  gh run download "$run" -R "$repo" -p 'secretbox-v*' -D SecretBox-download
  cd SecretBox-download/secretbox-v*
  gh attestation verify SHA256SUMS --repo "$repo" --bundle provenance.json \
    --signer-workflow "$repo/.github/workflows/release.yml" \
    --source-digest "$revision" --source-ref refs/heads/main
  shasum -a 256 -c SHA256SUMS
)
```

## Rehearse a release

On [Release](https://github.com/Linpengwei/SecretBox/actions/workflows/release.yml), select `main` and a proposed version. Ordinary rehearsals accept Beta and RC versions and keep the ad-hoc signature. They never enter the signing environment or contact the notary service, even when credentials are configured. This command creates artifacts and [signed GitHub provenance](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) without creating a tag or publishing.

```sh
gh workflow run release.yml --ref main -f version=v1.0-beta8
```

1. Check the commit and [release workflow](.github/workflows/release.yml) results. [CI](.github/workflows/ci.yml) runs the Python matrix, dashboard tests, full Mac suite, MCP tests and Swift contract. It builds the server kit twice, compares bytes and tests installation, backup and restore. An Intel runner copies the app from a read-only DMG, ejects it and checks both architectures, versions, signatures, hardened runtime and resources.
2. Download `secretbox-<tag>` within 14 days. Run `shasum -a 256 -c SHA256SUMS` in the extracted folder. Verify rehearsal provenance against `refs/heads/main` and the run's commit. Links in `RELEASE.md` preview the eventual release. The development ZIP always uses an ad-hoc signature.
3. Exercise installation and recovery using synthetic data. Record hardware, OS and untested cases. Automated installation checks leave the app unopened.

## Configure Mac signing

**Protect the environment before adding credentials.** A repository administrator should [configure](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) `macos-signing` under **Settings → Environments**. Under **Selected branches and tags**, allow the branch `main` and the tag pattern `v*` separately. Restrict writes to main and creation or movement of version tags. Teams can add required reviewers to check the revision and workflow before signing. Keep secrets in that environment only, outside chat, issues, logs and the checkout.

| Location | Name | What to prepare |
| --- | --- | --- |
| Repository Actions variable | `MACOS_TEAM_ID` | Ten-character Apple Developer Team ID. The plan job reads this before entering the signing environment. |
| Environment secret | `MACOS_CERTIFICATE_BASE64` | The Apple Developer Program Account Holder requests a [Developer ID Application](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/) certificate. On the Mac that created the private key, export the certificate and matching key together as an encrypted `.p12` from Keychain Access. Upload its Base64 contents. A lone `.cer`, Apple Development or Developer ID Installer cannot sign this app for distribution. |
| Environment secret | `MACOS_CERTIFICATE_PASSWORD` | The `.p12` export password. No Apple Account password is needed. |
| Environment secret | `NOTARY_KEY_BASE64` | An admin for the same team creates an [App Store Connect team key](https://developer.apple.com/documentation/appstoreconnectapi/creating-api-keys-for-app-store-connect-api) in **Users and Access → Integrations → App Store Connect API**. Grant the least access needed. Upload the Base64 contents of the `.p8` file, which can be downloaded only once. |
| Environment secrets | `NOTARY_KEY_ID`, `NOTARY_ISSUER_ID` | Key ID and issuer UUID associated with that team key. |

Set the repository variable under **Settings → Secrets and variables → Actions → Variables**. Use the environment UI for the other five values, or stream the files to [GitHub CLI](https://cli.github.com/manual/gh_secret_set) and enter the remaining values at the prompts. This updates any existing environment secrets with the same names.

```sh
# Use an interactive terminal on a trusted Mac. Replace the paths and confirm the target repository.
repo=Linpengwei/SecretBox
p12="$HOME/secure/developer-id.p12"
p8="$HOME/secure/AuthKey.p8"
(
  set -euo pipefail
  test -s "$p12" && test -s "$p8" || exit 1
  base64 -i "$p12" | gh secret set MACOS_CERTIFICATE_BASE64 -R "$repo" --env macos-signing
  base64 -i "$p8" | gh secret set NOTARY_KEY_BASE64 -R "$repo" --env macos-signing
  for key in MACOS_CERTIFICATE_PASSWORD NOTARY_KEY_ID NOTARY_ISSUER_ID; do
    gh secret set "$key" -R "$repo" --env macos-signing
  done
)
```

### Check signing and notarization

1. Run `gh workflow run macos-signing.yml --ref main` and check the [credential test](https://github.com/Linpengwei/SecretBox/actions/workflows/macos-signing.yml). It imports a valid identity for the expected team in a temporary keychain, signs a disposable program with a secure timestamp and authenticates to Apple. It submits no app and prints no submission history.
2. Once that passes, run `gh workflow run release.yml --ref main -f version=v1.0-beta8 -f notarize=true`. This makes real [Apple notarization submissions](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) without publishing. The [packager](scripts/package-macos.sh) signs the app, submits it and staples its ticket before creating, signing and notarizing the DMG. The signing runner and a separate Intel runner [verify](scripts/verify-macos-dmg.sh) both tickets, team, secure timestamps and Gatekeeper assessments on the installed copy.
3. For identity errors check certificate type, expiry, matching private key and team. For authentication failures check the team key, permissions, Key ID and Issuer ID. On rejection, use the submission UUID in the job output with `xcrun notarytool log` in an authenticated environment. Apple may keep processing after a timeout. Check `xcrun notarytool info` for that submission before retrying. Keep raw logs private. Stop distribution if ticket validation or system policy checks fail.

## Publish a version

Only pushing a new version tag on a commit from `main` publishes a release. Use `vMAJOR.MINOR` or `vMAJOR.MINOR.PATCH`. Beta and RC suffixes such as `-beta7` and `-rc.1` produce prereleases that preserve **Latest**. Every new public build, including prereleases, requires Developer ID signing and notarization. Leave the published `v1.0-beta7` intact. Before tagging, verify the exact commit, update the [upgrade notes](BETA_NOTES.md) and check the corresponding CI results.

```sh
# This publishes. Replace both values with the reviewed revision and unused version.
tag=v1.0-beta8
commit=REVIEWED_FULL_COMMIT_SHA
git tag -a "$tag" "$commit" -m "SecretBox $tag" &&
git push origin "refs/tags/$tag"
```

The tag run builds again for that revision. Only the publication job receives `contents: write`. It verifies the signed manifest, checks that the tag still resolves to the build and creates a draft. It compares all six uploaded assets against GitHub's digests before publishing, then downloads them to verify the public files. The archives, two individual checksums, `SHA256SUMS` and `provenance.json` form one set.

After publication, fresh Apple silicon and Intel runners independently download the public DMG and checksum without authentication, compare them with the pre-publication SHA-256 and repeat installation and Gatekeeper checks. Test first launch separately on a clean Mac with a browser download, system protections enabled and a synthetic vault.

If a job fails before a draft exists, correct the cause and rerun the failed job when the source is unchanged. An existing draft or release stops publication. Inspect any incomplete draft in GitHub. A failure during the final download check can occur **after** publication. Verify the public files immediately and flag a bad release. Ship corrections with a new version. Never move a published tag or replace an existing asset.
