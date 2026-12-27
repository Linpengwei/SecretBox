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

- **Mac** 需要 macOS 26 及以上。打开已校验的 DMG，将 SecretBox 拖入“应用程序”，推出映像后再打开应用。安装包同时包含 Apple 芯片和 Intel 代码。GitHub 来源证明和 Apple 公证是两项独立校验。`v1.0-beta7` 使用临时签名，未经 Apple 公证。下载新版本时请查找 **Developer ID Application · Apple notarized** 标记。如果系统阻止打开，请保留[系统保护](https://support.apple.com/zh-cn/102445)，改用[已审查的源码构建](README.zh-CN.md#从源码构建)。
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

维护者可以在 [Release](https://github.com/Linpengwei/SecretBox/actions/workflows/release.yml) 选择 `main` 和拟用版本。普通演练仅支持 Beta 和 RC，使用临时签名，即使已配置凭据也不会访问签名环境或向 Apple 提交。以下命令仅生成构建文件和 [GitHub 签名来源证明](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations)，不会创建标签或发布。

```sh
gh workflow run release.yml --ref main -f version=v1.0-beta8
```

1. 核对提交和[发布工作流](.github/workflows/release.yml)的结果。[CI](.github/workflows/ci.yml) 验证 Python 版本矩阵、管理界面、完整 Mac 套件、MCP 和 Swift 契约。服务端连续打包两次，逐字节比较后安装并验证备份与恢复。Intel 执行器从只读 DMG 复制应用，推出映像后检查双架构、版本、签名、强化运行时和资源。
2. 14 天内下载 `secretbox-<标签>` 合集，在解压目录执行 `shasum -a 256 -c SHA256SUMS`。验证演练包的来源时指定 `refs/heads/main` 和该次运行的提交。`RELEASE.md` 中的下载链接预览未来发布页。开发 ZIP 始终只用临时签名。
3. 用虚构数据验证安装和恢复，记录硬件、系统版本和未覆盖的场景。自动化安装检查不会启动应用。

## 配置 Mac 签名

**先保护环境，再放入密钥。** 仓库管理员在 **Settings → Environments** 中[配置](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) `macos-signing`。选择 **Selected branches and tags**，分别允许分支 `main` 和标签 `v*`。限制主分支写入以及版本标签的创建和移动。多人维护时可设置签名审核人，批准前核对提交和工作流。密钥只存入该环境，不要发到对话、工单或日志，也不要放入代码目录。

| 位置 | 名称 | 准备方式 |
| --- | --- | --- |
| 仓库级 Actions 变量 | `MACOS_TEAM_ID` | Apple Developer 团队的十位 Team ID。计划作业在进入签名环境前读取该变量。 |
| 环境密钥 | `MACOS_CERTIFICATE_BASE64` | 由 Apple Developer Program 账户持有人申请 [Developer ID Application](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/)。在创建私钥的 Mac 上，用“钥匙串访问”把证书和配对私钥导出为加密的 `.p12`，上传 Base64 内容。单独的 `.cer`、Apple Development 或 Developer ID Installer 都不能签署这个应用。 |
| 环境密钥 | `MACOS_CERTIFICATE_PASSWORD` | 上述 `.p12` 的导出密码。无需 Apple 账户密码。 |
| 环境密钥 | `NOTARY_KEY_BASE64` | 同一团队的 App Store Connect 管理员在 **用户和访问 → 集成 → App Store Connect API** 创建[团队密钥](https://developer.apple.com/documentation/appstoreconnectapi/creating-api-keys-for-app-store-connect-api)，按最小权限授权。上传仅能下载一次的 `.p8` 文件的 Base64 内容。 |
| 环境密钥 | `NOTARY_KEY_ID`、`NOTARY_ISSUER_ID` | 该团队密钥的 Key ID 和签发者 Issuer ID（UUID）。 |

在 GitHub **Settings → Secrets and variables → Actions → Variables** 设置仓库变量。其余五项可通过环境界面配置，也可用 [GitHub CLI](https://cli.github.com/manual/gh_secret_set) 直接传入文件并按提示输入其余值。以下命令会更新同名环境密钥。

```sh
# 在可信 Mac 的交互式终端执行。请替换文件路径，并先确认目标仓库。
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

### 验证签名与公证

1. 从 `main` 执行 `gh workflow run macos-signing.yml --ref main`，查看[凭据检查](https://github.com/Linpengwei/SecretBox/actions/workflows/macos-signing.yml)。它使用临时钥匙串核对团队和有效身份，对临时程序做带时间戳的签名，再向 Apple 认证。不提交应用，不展示公证历史。
2. 上一步成功后执行 `gh workflow run release.yml --ref main -f version=v1.0-beta8 -f notarize=true`。这会真实[提交 Apple 公证](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)，不公开发布。[打包脚本](scripts/package-macos.sh)先签署应用、送审并附加票据，再制作、签署和公证 DMG。签名执行器和独立的 Intel 执行器都会[验证](scripts/verify-macos-dmg.sh)两份票据、签名团队、安全时间戳和安装副本的 Gatekeeper 评估。
3. 身份无效时检查证书类型、有效期、配对私钥和团队。认证失败时检查团队密钥、权限、Key ID 和 Issuer ID。拒签时根据作业输出的提交 UUID，在已认证的环境用 `xcrun notarytool log` 查阅 Apple 诊断。等待超时后 Apple 仍可能在处理，先用 `xcrun notarytool info` 核对该提交。不要公开原始日志。票据或系统评估失败时停止发布。

## 发布新版本

只有为 `main` 中的提交推送新版本标签才会公开发布。标签格式为 `v主版本.次版本` 或 `v主版本.次版本.修订号`。带 `-beta7`、`-rc.1` 等后缀的标签会发布预发行版，保留原有 **Latest**。所有新公开版本（包括预发行版）都必须完成 Developer ID 签名和公证。已经发布的 `v1.0-beta7` 保持原样。打标签前先确认提交，更新[升级说明](BETA_NOTES.zh-CN.md)，核对对应 CI 结果。

```sh
# 以下操作将触发公开发布。请换成已审查的提交和未使用的版本。
tag=v1.0-beta8
commit=REVIEWED_FULL_COMMIT_SHA
git tag -a "$tag" "$commit" -m "SecretBox $tag" &&
git push origin "refs/tags/$tag"
```

标签工作流会基于该提交重新构建。只有发布作业有 `contents: write` 权限。它会验证签名清单，确认标签仍指向构建提交，创建草稿，将六个附件与 GitHub 返回的摘要逐一比对，再公开发布，最后重新下载校验。这六个附件包含两份安装包、两个独立校验文件、`SHA256SUMS` 和 `provenance.json`。

发布后，全新 Apple 芯片和 Intel 执行器分别匿名下载公开 DMG 和校验文件，与发布前的 SHA-256 比较，再运行安装与 Gatekeeper 检查。首次启动仍要在干净的 Mac 上从浏览器下载测试，保留系统保护，使用虚构密码库。

如果失败时还没有草稿，排除故障且源码未变时可重跑失败作业。已有草稿或同名发行版时，流程会停止发布。请在 GitHub 检查未完成的草稿。最后的下载校验可能在**公开发布后**报错，此时应立即检查公开文件并标注异常版本。修复后请使用新版本号，不要移动已发布的标签或替换原有附件。
