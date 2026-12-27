[English](RELEASING.md) · **简体中文**

# 下载与发布

## 校验下载文件

在 [SecretBox Releases](https://github.com/Linpengwei/SecretBox/releases) 核对标签、签名状态与升级说明。标有 **Pre-release** 的预发行版可能比 **Latest** 更新。旧版 `v1.0-beta6` 客户端发布时还未引入这些校验。下载 Mac 磁盘映像或服务端安装包，同时下载对应的 `.sha256` 文件。使用新目录，保留原始文件名。

将示例中的标签换成发布页实际显示的版本，**只执行对应平台的校验命令**。校验不通过请停止安装。

```sh
tag=v1.0-beta7
# Mac
shasum -a 256 -c "SecretBox-$tag-macos-universal.dmg.sha256"
# Linux 服务端，在 Mac 上把 sha256sum 换成 shasum -a 256
sha256sum -c "secretbox-server-$tag.tar.gz.sha256"
```

校验和可以检测文件损坏。如需核实构建来源，再下载同一版本的 `provenance.json`，使用新版 [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) 验证。将 `file` 设为实际的 DMG 或服务端压缩包文件名。这条命令会核对文件摘要、仓库、工作流和发布标签。还可追加 `--source-digest` 和独立审查过的完整提交 SHA，核对指定源码版本。

```sh
file="SecretBox-$tag-macos-universal.dmg"
gh attestation verify "$file" --bundle provenance.json \
  --repo Linpengwei/SecretBox \
  --signer-workflow Linpengwei/SecretBox/.github/workflows/release.yml \
  --source-ref "refs/tags/$tag"
```

- **Mac** 需要 macOS 26 及以上。打开已校验的 DMG，将 SecretBox 拖入“应用程序”，推出映像后再打开应用。安装包同时包含 Apple 芯片和 Intel 代码。GitHub 来源证明和 Apple 公证是两项独立校验。部分预发行版使用临时签名。如果系统阻止打开，请保留[系统保护](https://support.apple.com/zh-cn/102445)，改用[已审查的源码构建](README.zh-CN.md#从源码构建)。
- **服务端** 需要 Bash、Docker Engine 28 及以上和 Compose 2.20 及以上。按指南[解压并启动服务](DEPLOYMENT.zh-CN.md#校验服务端安装包)。首次构建时 Docker 会下载已锁定的镜像和依赖，默认仅本机可访问。
- **升级前**先[验证本地备份](README.zh-CN.md#备份本地密码库)或[演练服务端恢复](DEPLOYMENT.zh-CN.md#备份并演练恢复)。保留原应用、安装包和备份。旧版兼容范围见[升级说明](BETA_NOTES.zh-CN.md)。请勿在唯一的密码库副本上尝试降级。

## 下载演练包

正式下载页还没有所需安装包时，登录 GitHub，在 [Actions](https://github.com/Linpengwei/SecretBox/actions/workflows/release.yml) 选择 `main` 上一次成功的手动运行。14 天内下载 **Artifacts** 中名字以 `secretbox-v` 开头的合集，解压到新目录。直接使用里面的安装文件。`RELEASE.md` 中的链接用于预览未来的发布页。即使文件名带有拟用的标签，演练包的来源也是 `main`。

也可以在新目录使用已登录的 GitHub CLI 执行下面的命令。它会下载最近一次成功的演练合集到 `SecretBox-download/`，按该次提交验证签名清单，再校验两个安装文件。Linux 请把 `shasum -a 256` 换成 `sha256sum`。下载过期后可[从源码构建](README.zh-CN.md#从源码构建)。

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

## 演练发布

维护者可以在 `main` 上运行 [Release](https://github.com/Linpengwei/SecretBox/actions/workflows/release.yml)，输入拟用标签。以下版本仅为示例。演练会生成构建文件及 [GitHub 签名来源证明](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations)，不会创建 Git 标签或公开发布 GitHub Release。

```sh
gh workflow run release.yml --ref main -f version=v1.0-beta7
```

1. 找到对应提交的运行记录。[发布工作流](.github/workflows/release.yml)调用 [CI](.github/workflows/ci.yml)，验证 Python 版本矩阵、管理界面、完整 Mac 套件、MCP 和 Swift 契约。服务端包连续构建两次，逐字节比对后从归档安装，验证备份和恢复。Mac 打包完成后只读挂载映像，再次校验双架构、版本与构建号、签名、强化运行时和资源。
2. 14 天内下载名为 `secretbox-<标签>` 的合集。解压后运行 `shasum -a 256 -c SHA256SUMS` 或 `sha256sum -c SHA256SUMS`。仅在验证演练包时，将来源引用换为 `refs/heads/main`，并指定该次运行的提交。合集中的 `RELEASE.md` 预览未来发布页的下载链接。
3. 在新环境用虚构数据验证安装，审查发布说明和未解决的问题。托管环境检查两种架构的可执行文件，实际运行测试使用的是执行器的处理器。真机恢复、Intel 实机运行等未覆盖项需单独记录。自动化检查通过仍不足以证明适合生产使用。

常规 CI 也会保留双架构开发 ZIP（`secretbox-macos`）和 Compose 安装包（`secretbox-server`）14 天。即使正式 DMG 已公证，开发 ZIP 仍只使用临时签名。获取 CI 文件需登录 GitHub。

## 配置 Mac 签名

发布 Developer ID 版本前，请保护 GitHub 的 `macos-signing` 环境，只允许已审查的版本标签和演练所用的 `main`，限制创建和移动发行标签的权限。仓库变量 `MACOS_TEAM_ID` 存放十位 Apple 团队 ID。以下值通过 GitHub 界面添加为**环境密钥**，不要写入仓库文件、对话或构建日志。

| 密钥 | 内容 |
| --- | --- |
| `MACOS_CERTIFICATE_BASE64` | 带密码的 PKCS#12 导出文件的 Base64 内容，包含 Developer ID Application 证书及私钥 |
| `MACOS_CERTIFICATE_PASSWORD` | 该导出文件的密码 |
| `NOTARY_KEY_BASE64` | App Store Connect 团队 API 密钥 .p8 文件的 Base64 内容 |
| `NOTARY_KEY_ID`、`NOTARY_ISSUER_ID` | 对应的密钥 ID 和签发者 UUID |

[打包脚本](scripts/package-macos.sh)在独立 Mac 执行器的临时钥匙串导入身份，依次为应用和 DMG 签名、[送交 Apple 公证](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)并附加公证票据，随后验证两份票据和系统安全评估。完成配置后，演练也会提交给 Apple。签名或公证报错会终止流程。没有凭据时，仅允许 Beta 和 RC 预发行版使用临时签名。

## 发布新版本

只有为 `main` 中的提交推送新版本标签才会公开发布。标签格式为 `v主版本.次版本` 或 `v主版本.次版本.修订号`。带 `-beta7`、`-rc.1` 等后缀的标签会发布预发行版，保留原有 **Latest**。正式版必须完成签名与公证。打标签前先确认提交，更新[升级说明](BETA_NOTES.zh-CN.md)，核对对应 CI 结果。

```sh
# 以下操作将触发公开发布。请换成已审查的提交和未使用的版本。
tag=v1.0-beta7
commit=REVIEWED_FULL_COMMIT_SHA
git tag -a "$tag" "$commit" -m "SecretBox $tag" &&
git push origin "refs/tags/$tag"
```

标签工作流会基于该提交重新构建。仅最后一个作业有 `contents: write` 权限。它会验证签名清单，确认标签仍指向构建提交，创建草稿，将六个附件与 GitHub 返回的摘要逐一比对，再公开发布，最后重新下载校验。这六个附件包含两份安装包、两个独立校验文件、`SHA256SUMS` 和 `provenance.json`。

如果失败时还没有草稿，排除故障且源码未变时可重跑失败作业。已有草稿或同名发行版时，流程会停止发布。请在 GitHub 检查未完成的草稿。最后的下载校验可能在**公开发布后**报错，此时应立即检查公开文件并标注异常版本。修复后请使用新版本号，不要移动已发布的标签或替换原有附件。
