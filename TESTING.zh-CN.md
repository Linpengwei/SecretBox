[English](TESTING.md) · **简体中文**

# 测试 SecretBox

## 选择本地检查

从改动直接影响的行为开始。多个客户端共享数据格式或安全边界时扩大覆盖。跨项目变更可运行组合回归。修正文档错字无需启动 Xcode 或 Docker。

| 改动 | 建议检查，在仓库根目录执行 |
| --- | --- |
| 规则、指南、链接 | `git diff --check` 和 `python3 scripts/check-docs.py`。对照代码、双语版本和变动的命令检查说明。 |
| Apple 会话、存储或权限 | `./scripts/test-macos.sh unit`。共享行为加跑 iOS 单元测试，交互变化验证相应 UI 用例。 |
| 布局或导航 | `./scripts/test-macos.sh ui` 或 `./scripts/test-ios.sh ui`。Mac 相关页面对比快照。 |
| 服务端逻辑 | 激活 [Python 环境](#python-环境)，先运行对应测试，例如 `(cd server && python -m pytest tests/test_vault_lifecycle.py -q)`。 |
| 控制台 | 用 pytest 运行 `server/tests/test_dashboard.py`，并执行 [Chrome 流程](#浏览器与客户端契约)。 |
| MCP 权限或安装 | `(cd mcp-server && python -m pytest -q)`。搜索或工具变化加跑离线评估。 |
| 录入或检索 | 验证相关解析器、[合成场景及质量下限](#安全覆盖)，覆盖正负例。 |
| 打包或发布自动化 | 执行 `python3 -m pytest -q scripts/test_release.py scripts/test_macos_signing.py`，构建受影响的包，修改发布逻辑时[演练发布](RELEASING.zh-CN.md#演练发布)。 |
| 共享 API 或存储 | 运行两端测试及 [Swift 契约验证](#浏览器与客户端契约)。服务端安装、迁移或恢复改动还需[部署验证](#部署验证)。 |

任务完成时，请求的行为应已实现，相关检查通过或已说明剩余限制，最终差异只包含预期改动。定位失败并处理回归，单独列出受阻检查。测试及报告中只用虚构数据。

## Python 环境

CI 覆盖 Python 3.10 和 3.12。开发时在仓库根目录创建独立虚拟环境。原生服务可使用自己的[运行环境](server/README.zh-CN.md#本地运行)。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r server/requirements.lock
python -m pip install -r server/requirements.txt ruff==0.17.6
python -m pip check
./scripts/test.sh --python
```

最后一条命令检查文档，运行 Ruff、发布、服务端和 MCP 的 pytest、五个离线 MCP 场景以及临时目录中的人格场景套件。macOS 剪贴板集成测试在 Mac 上执行。其他平台的 `./scripts/test.sh` 默认执行以上组合。macOS 默认运行 `--all`，还包含两套 Apple 完整测试和 Swift 契约验证。浏览器和 Docker 单独运行。

更新运行依赖时，修改[直接依赖版本](server/requirements-runtime.txt)，在 `server/` 中按[锁文件](server/requirements.lock)头部的命令重新生成锁文件，验证两个 Python 版本。复现提示性的依赖审计可安装 `pip-audit==2.10.1`，执行 `pip-audit --progress-spinner off --require-hashes --disable-pip -r server/requirements.lock`。该操作会查询外部公告服务。

## Apple 平台

使用 macOS 和 Xcode 26.3 及以上。iPhone 测试需要 iOS 26.2 及以上模拟器运行时。脚本默认使用 `/Applications/Xcode.app/Contents/Developer`，可用 `DEVELOPER_DIR` 指定其他路径。本机模拟器名称若与 `iPhone 17` 不同，请设置 `SECRETBOX_SIMULATOR`。可用 `SECRETBOX_DERIVED_DATA` 自定义构建目录。

同步目录仅构建 `*.swift` 和应用的 `Assets.xcassets`，快照测试直接从源码目录读取基线。仅靠 Git 忽略规则无法阻止本地文件进入构建。新增应用资源时，检查 Debug 和 Release 两套配置，运行 `./scripts/build-macos.sh`。脚本在 `Contents/Resources` 中仅接受编译后的资源文件 `Assets.car` 和图标 `AppIcon.icns`，使用 `--archive` 时还会解压复核。确认需要新增资源后再同步调整[校验脚本](scripts/verify-macos.sh)。Mac 打包脚本还会拒绝包含 UI 测试开关、覆盖率插桩或本地源码路径的 Release 可执行文件。

| `./scripts/test-macos.sh` 或 `./scripts/test-ios.sh` 后的参数 | 覆盖范围 |
| --- | --- |
| `unit` | 应用模型、存储、权限、TOTP 与共享录入语料 |
| `ui` | 各平台的 XCUITest 交互 |
| `functional` | 单元及界面测试 |
| `full`（默认） | 功能测试，Mac 另含快照对比 |
| `sample` | 50 个样本的持久化与分类测试 |
| `standalone`（仅 Mac） | IDE 测试会话无法启动时，直接用 XCTest 运行单元及快照测试。界面自动化和文档渲染需单独验证。 |
| `snapshots` / `docs`（仅 Mac） | 分别用于对比已审查基线或显式重新生成文档截图 |

XCTest 自动发现用例。迭代时可在 Xcode 的测试导航栏单独运行。Mac 启用自动化超时说明宿主未能启动 UI 测试，脚本仅对此类启动失败重试一次。断言失败或执行用例数为零都会导致运行失败。模拟器通过不能证明真机身份验证、钥匙串访问控制或相机录入可用。

Mac 调试结束后如有暂停的应用，优先在 Xcode 中停止调试。`./scripts/kill-stale-secretbox.sh` 仅列出当前用户暂停的实例。确认调试会话已废弃时，可用 `./scripts/kill-stale-secretbox.sh --kill PID` 强制结束指定进程，未保存的内容会丢失。进程存活时间无法区分废弃会话和手动断点。

验证[本机恢复](README.zh-CN.md#备份本地密码库)时，用合成条目与隔离存储覆盖错误密钥、文件截断、拒绝身份验证、非空目标库、写入失败、无法校验写入和清除 AI 授权。发布前在另一台真机上验证备份，私下核对秘密与 TOTP 设置，保留原始库。

### 快照与文档截图

Mac 快照使用 2 倍位图、`en_US` 区域与指定外观。AppKit 在 1 倍显示器上绘制的文字可能略有差异。对受影响的界面，1 倍窗口使用已审查的 `-1x.png` 基线，其他界面共用一份基线。测试在比较像素前选定唯一一张参考图。[SnapshotLite](SecretBox/SecretBoxTests/SnapshotLite.swift) 要求 98% 像素一致，失败时将 `*-failed.png` 写在[已审查图片](SecretBox/SecretBoxTests/__Snapshots__/ViewSnapshotTests/)旁边。逐一核对变化。确认符合预期后只替换相应基线并重新比较。遮罩及访问控制仍需行为测试覆盖。请勿降低容差要求来接受回归。

`./scripts/test-macos.sh docs` 使用虚构条目录制真实 SwiftUI 视图，写入 [docs/screenshots](docs/screenshots/)。常规测试排除该写入操作。更新控制台截图时，给下方浏览器脚本传入 `--screenshots "$(mktemp -d)"`，检查 `overview.png`，将审查后的图片复制为 `docs/screenshots/dashboard.png`。切勿使用个人密码库截图。

## 浏览器与客户端契约

激活 Python 环境后，用已安装的 Google Chrome 运行浏览器验证。Swift 契约验证需要 Mac 和 Xcode。

```sh
python -m pip install playwright==1.66.1
python scripts/test-dashboard.py
python scripts/test-apple-server.py
```

两个脚本各自在临时端口启动独立的回环服务。Chrome 覆盖所有者和审计访问、权限、回收站、提供商移除、类似脚本的标题、脱敏、移动布局、退出及闲置过期。契约测试编译不含 Debug 钩子的正式 Swift 模型，注入内存存储，用真实 HTTP 检查密码库切换、模型配置、检索、详情、编辑和删除。两者均使用合成数据，无需外部模型。

## 安全覆盖

- 服务端 pytest 忽略 `DATABASE_URL`，默认使用临时 SQLite 数据库。直接运行 pytest 时会采用显式设置的 `SECRETBOX_TEST_DATABASE_URL`。除非它指向一次性存储，否则请**保持未设置**。测试会清空样本表。组合脚本会取消该变量。
- 调试版 UI 测试使用内存密码库、私有偏好与独立剪贴板。仅在隔离的 Debug 启动中使用 `SECRETBOX_UI_TEST*`。修改访问或持久化时覆盖拒绝、取消、设备锁定、无效存储和写入失败。
- 离线 stdio 评估执行 `SECRETBOX_KEYCHAIN_ACCOUNT=secretbox-fuzzy-eval python3 mcp-server/fuzzy_eval.py`。评估器与子进程共享专用测试账号和合成条目，复制操作由模拟实现。可选的[真实智能体评估](mcp-server/README.zh-CN.md)会发送外部请求，可能产生费用。
- 修改提供商、共享或存储时，用唯一的合成标记表示密码、隐藏字段及设置密钥。同时验证所有者应有的结果，以及不可信响应、模型请求、日志和错误中不包含这些值。覆盖拒绝与不存在的条目、类似凭据的查询以及检索无命中。

### 录入与检索

[Swift](SecretBox/SecretBoxTests/CaptureParserGoldenTests.swift) 和[服务端测试](server/tests/test_capture_golden.py)读取[同一份语料](testsets/capture_golden.json)。按需修改[边缘案例](testsets/capture_edge_cases.json)、[五十个样本](server/docs/diverse_fifty_samples.json)、[人格场景](testsets/persona200/scenarios_200.json)或[生成脚本](testsets/build_capture_golden.py)中的手写案例，重新生成后审查差异。生成器保留手工维护的质量下限。

```sh
python3 testsets/build_capture_golden.py
(cd server && python -m pytest tests/test_capture_golden.py tests/test_redaction.py -q)
python3 server/scripts/run_persona_suite.py --out-dir "$(mktemp -d)"
```

共享样本变化时运行 Apple 单元测试。语料检查主秘密、模板、次要秘密、误报、编码形式泄漏、脱敏幂等性和 Swift 输出确定性。[人格场景套件](testsets/persona200/README.md)区分一次粘贴成功和必要补填后的存储检索结果。低于[仓库中的下限](testsets/persona200/floors.json)会失败。确认改进稳定后上调下限，增加案例时保留原有样本。

## 部署验证

执行 `(cd server && python -m pytest tests/test_installer.py -q)` 可离线验证安装器的版本检查与文件导出保护。完整部署验证使用本机 Docker Engine 28 及以上、Compose 2.20 及以上和 Python 3.10 及以上。[冒烟测试](scripts/test-deployment.py)使用随机项目名、临时回环端口及合成凭据，仅清理自身的容器、卷和本地测试镜像。不要指向自定义 Compose 配置或生产存储。

```sh
out=$(mktemp -d)
python3 scripts/package-server.py --version test --output "$out"
(cd "$out" && shasum -a 256 -c secretbox-server-test.tar.gz.sha256)
tar -xzf "$out/secretbox-server-test.tar.gz" -C "$out"
python3 scripts/test-deployment.py --root "$out/secretbox-server-test"
```

覆盖就绪、非 root 运行、匿名拒绝、审计隔离、容器替换、令牌轮换、备份、拒绝覆盖、独立恢复与日志卫生。迁移变化还需运行 `(cd server && python -m pytest tests/test_manage.py tests/test_storage.py -q)`。独立回滚步骤见[运维指南](DEPLOYMENT.zh-CN.md)。

## 持续集成

[文档工作流](.github/workflows/docs.yml)在拉取请求和推送到 `main` 时检查本地链接与导航。[CI](.github/workflows/ci.yml)跳过纯文档变更，验证 Python 版本矩阵、Chrome、Mac 单元及 ZIP 打包测试、MCP 剪贴板、Swift 契约，以及从可复现的服务端安装包部署。依赖审计提供提示。[Apple 夜间工作流](.github/workflows/nightly.yml)分别运行 Mac 功能测试、快照及 iOS 模拟器测试，快照比较失败时保留候选图。

[发布工作流](.github/workflows/release.yml)复用相同的 CI 作业，使用带版本的文件名，加跑 Mac 界面与快照测试。在有 Xcode 的 Mac 上，可用新目录验证临时签名打包，保持签名凭据未设置。示例构建号 7 仅供本次本地测试使用。

```sh
out=$(mktemp -d)
zip="$out/SecretBox-v1.0-beta7-macos-universal.zip"
./scripts/build-macos.sh --universal --version 1.0 7 --archive "$zip" &&
./scripts/package-macos.sh "$zip" 1.0 7 "$out" &&
(cd "$out" && shasum -a 256 -c ./*.sha256)
```

离线测试模拟 GitHub 和 Apple 工具，覆盖重名草稿、标签移动、来源证明无效、下载被改动，以及团队不匹配、Apple 拒签、超时、附加票据失败和 Gatekeeper 拦截。普通[演练](RELEASING.zh-CN.md#演练发布)不接触签名凭据。涉及签名链路的变更，在[配置签名](RELEASING.zh-CN.md#配置-mac-签名)后另跑真实公证演练。推送标签后才会公开发布，并在全新 Apple 芯片和 Intel 执行器上校验公开下载。

检查公证版 DMG 时，将同名 `.sha256` 放在旁边，在对应提交的仓库里运行 `./scripts/verify-macos-dmg.sh "$image" "$version" "$build" "$team"`。版本为纯数字版本（例如 `1.0`），构建号和十位团队 ID 见发布说明。脚本不会打开安装的应用。首次启动请另用干净的 Mac 从浏览器下载，保留系统保护，安装后用虚构数据验证解锁与恢复。
