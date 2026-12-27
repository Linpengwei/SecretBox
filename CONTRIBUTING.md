**English** · [简体中文](CONTRIBUTING.zh-CN.md)

# Contributing to SecretBox

Start with the behavior you want to change. Bug fixes, accessibility improvements, translations and synthetic capture examples are welcome. For a change to storage, platform support or the trust model, describe the use case and migration path in a [proposal](https://github.com/Linpengwei/SecretBox/issues/new?template=feature_request.yml). See the [roadmap](ROADMAP.md) for current priorities. Report sensitive issues through [SECURITY.md](SECURITY.md).

Please follow our [code of conduct](CODE_OF_CONDUCT.md) in discussions and reviews.

## A first contribution

1. Fork the project and create a branch from `main`. Reproduce the issue with invented data and write down the expected behavior.
2. Find the affected module below. Add a focused regression for a bug or a failing permission check. Test with a disposable vault.
3. Make the smallest complete fix. Update both languages of any paired guide whose meaning changes. Correct a typo just where it occurs.
4. Run the [checks for the affected behavior](TESTING.md#choose-local-checks). Inspect `git diff --check` and the staged patch. Exclude temporary output and user data.
5. Open a pull request with the user impact, relevant checks and results. Mention any gaps. For storage or protocol changes, include compatibility, backup and recovery notes.

| Area | Start here |
| --- | --- |
| macOS and iOS | Open `SecretBox/SecretBox.xcodeproj` in Xcode. Place Swift files in the corresponding source or test directory. For resources, check [what enters the app bundle](TESTING.md#apple-platforms). |
| Paste parsing | Start with `CaptureParser.swift` and `server/app/ai.py`. Add invented examples to the [shared corpus sources](TESTING.md#security-coverage). |
| Server or dashboard | [Local setup](server/README.md#run-locally), `server/app/` and `server/tests/`. The UI is served from `app/static/dashboard.html`. |
| Installation | [Deployment guide](DEPLOYMENT.md), `scripts/secretbox`, `server/app/manage.py` and `scripts/test-deployment.py`. Test the extracted bundle. |
| Agent integration | [MCP tools](mcp-server/README.md) and tests in `mcp-server/`. Use mocked records and a private pasteboard. |

Never commit or post real vault data, even in failing tests, screenshots or issue attachments. A useful test for an access change shows both what is allowed and what stays invisible. Include rejection paths for invalid credentials, missing consent or failed persistence when relevant. If an external tool is unavailable, record the limitation and finish checks that can run independently.

## Licensing

Submitting a contribution grants the project the right to publish it under both the [AGPL-3.0-only and commercial licenses](README.md#license). Submit only material you have the right to contribute under those terms.
