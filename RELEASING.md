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

- **Mac** requires macOS 26+. Open the verified DMG, drag SecretBox into Applications, eject the image and open the installed app. Both Apple silicon and Intel code are included. GitHub provenance and Apple notarization are separate checks. Some previews use an ad-hoc signature. If macOS blocks a build, keep [system protections](https://support.apple.com/en-us/102445) enabled and [build from reviewed source](README.md#build-from-source).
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

Maintainers can run [Release](https://github.com/Linpengwei/SecretBox/actions/workflows/release.yml) on `main` with a proposed tag. The example version is illustrative. A rehearsal creates build artifacts and [signed GitHub provenance](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) without creating a Git tag or a GitHub Release.

```sh
gh workflow run release.yml --ref main -f version=v1.0-beta7
```

1. Find the run for the expected commit. The [release workflow](.github/workflows/release.yml) calls [CI](.github/workflows/ci.yml) for the Python matrix, dashboard, full Mac suite, MCP and Swift contract. CI builds the server kit twice, checks byte equality, installs from the archive and exercises backup and restore. Mac packaging verifies both executable slices, the version and build number, signatures, runtime and resources again on a read-only mount.
2. Download the combined `secretbox-<tag>` artifact within 14 days. In its extracted directory run `shasum -a 256 -c SHA256SUMS` or `sha256sum -c SHA256SUMS`. For this rehearsal only, use `refs/heads/main` as the provenance source ref and pin the run's commit. The links in `RELEASE.md` preview the future release.
3. Exercise a fresh installation with invented data. Review the release notes and open issues. A hosted build checks both architectures but runs the Mac tests on the runner's CPU. Record physical-device recovery, Intel execution and other untested cases separately. An automated pass cannot establish that a vault is safe for production.

Regular CI also retains a universal development ZIP (`secretbox-macos`) and a Compose archive (`secretbox-server`) for 14 days. The ZIP is ad-hoc signed even when the release DMG is notarized. CI artifacts require GitHub access.

## Configure Mac signing

For Developer ID releases, protect the `macos-signing` GitHub environment, restrict eligible refs to reviewed version tags and `main` for rehearsals, and limit who can create or move release tags. Use the repository variable `MACOS_TEAM_ID` for the ten-character Apple team ID. Set the following **environment secrets** through the GitHub UI. Keep credentials out of repository files, chat and build logs.

| Secret | Value |
| --- | --- |
| `MACOS_CERTIFICATE_BASE64` | Base64 of a password-protected Developer ID Application certificate and private key exported as PKCS#12 |
| `MACOS_CERTIFICATE_PASSWORD` | Password for that export |
| `NOTARY_KEY_BASE64` | Base64 of an App Store Connect team API key in .p8 format |
| `NOTARY_KEY_ID`, `NOTARY_ISSUER_ID` | Key ID and issuer UUID for that key |

The [packager](scripts/package-macos.sh) imports the identity into a temporary keychain on a fresh Mac runner. It signs, [notarizes](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) and staples the app and DMG, then checks both tickets and Gatekeeper. Configured rehearsals submit to Apple too. A signing or notarization error fails the run. Without credentials only beta and release candidate builds may use the ad-hoc path.

## Publish a version

Only pushing a new version tag on a commit from `main` publishes a release. Use `vMAJOR.MINOR` or `vMAJOR.MINOR.PATCH`. Beta and RC suffixes such as `-beta7` and `-rc.1` produce prereleases that preserve **Latest**. Stable tags require signing. Before tagging, verify the exact commit, update the [upgrade notes](BETA_NOTES.md) and check the corresponding CI results.

```sh
# This publishes. Replace both values with the reviewed revision and unused version.
tag=v1.0-beta7
commit=REVIEWED_FULL_COMMIT_SHA
git tag -a "$tag" "$commit" -m "SecretBox $tag" &&
git push origin "refs/tags/$tag"
```

The tag run builds again for that revision. Only the final job receives `contents: write`. It verifies the signed manifest, checks that the tag still resolves to the build and creates a draft. It compares all six uploaded assets against GitHub's digests before publishing, then downloads them to verify the public files. The archives, two individual checksums, `SHA256SUMS` and `provenance.json` form one set.

If a job fails before a draft exists, correct the cause and rerun the failed job when the source is unchanged. An existing draft or release stops publication. Inspect any incomplete draft in GitHub. A failure during the final download check can occur **after** publication. Verify the public files immediately and flag a bad release. Ship corrections with a new version. Never move a published tag or replace an existing asset.
