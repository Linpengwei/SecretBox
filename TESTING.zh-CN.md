[English](TESTING.md) · **简体中文**

# Testing

## 按改动选择本地验证

从可能受影响的行为入手。跨组件改动组合相关检查，发现回归、准备发布或用户要求全量时再扩大覆盖。CI 的覆盖范围不等于每次本地改动的最低要求。

| 改动 | 从仓库根目录执行的检查 |
|---|---|
| 仅文档或代理规则 | 核对差异、链接、命令和配对译文，运行 `git diff --check`。无需构建应用或运行 pytest。 |
| 脚本或工作流 | 检查语法，用一次性数据验证受影响的执行路径。调整测试清单时对照源码核对选中的用例。 |
| Python | 对改动路径运行 Ruff（全仓用 `ruff check .`），按下方命令选择相关 pytest 用例。 |
| 应用逻辑或界面 | 在受影响平台选跑模型、TOTP 或 UI 测试。快照检查布局，权限、遮蔽与剪贴板行为用具体断言验证。 |
| 捕获或搜索 | Swift 捕获跑 `CaptureParserGoldenTests`，应用搜索跑相关模型测试。服务端解析或搜索跑相关 pytest 和 [persona-200](#persona-200-场景套件服务器)。共享语料变更同时验证 Swift 与 `test_capture_golden.py`。 |
| 安全或共享契约 | 覆盖改动涉及的各端，按场景验证允许、拒绝、记录不存在与防泄漏路径。见[安全覆盖](#安全覆盖)。保留质量下限，审查快照变化。 |

### 定向运行

服务端测试依赖见 `server/requirements.txt`。部分用例会整表删除数据。`server/tests/conftest.py` 优先使用 `SECRETBOX_TEST_DATABASE_URL`，其次使用 `DATABASE_URL`。在测试进程中清除两者即可使用一次性数据库。可按需将 `tests` 换成具体文件或 pytest 用例标识。

```bash
(cd server && env -u DATABASE_URL -u SECRETBOX_TEST_DATABASE_URL python3 -m pytest tests)
(cd mcp-server && python3 -m pytest test_secretbox_mcp.py)
```

Swift 通过 `-only-testing` 选套件或方法。iOS 目标改用 `platform=iOS Simulator,name=iPhone 17` 和 `.derived-ios`。只验证 macOS 分类器的 50 样本回归可用 `./scripts/test-sample-set-macos.sh`。

```bash
xcodebuild -project SecretBox/SecretBox.xcodeproj -scheme SecretBox \
  -destination "platform=macOS,arch=$(uname -m)" -derivedDataPath .derived \
  -parallel-testing-enabled NO test -only-testing:SecretBoxTests/TOTPEngineTests
```

### 自动化覆盖

- [CI](.github/workflows/ci.yml) 在 PR 和推送到 `main` 时运行，覆盖 Ruff、服务端与 MCP pytest、persona-200 下限，以及 macOS 模型、捕获和 TOTP 套件。依赖审计仅供参考。
- [每夜任务](.github/workflows/nightly.yml) 按计划或手动触发 macOS 与 iOS 脚本，两项结果均供参考。macOS 脚本包含与机器相关的快照和 UI 自动化。

## macOS 应用

```bash
./scripts/test-macos.sh
```

它做的事：

- `build-for-testing`
- 跑单元套件：`SecretBoxAppModelTests`（含 50 样本分类器回归）、`CaptureParserGoldenTests`、`TOTPEngineTests`、`ViewSnapshotTests`
- 单独跑一遍 `testDiverseFiftySampleSetPersistAndClassify`
- 逐个跑 `SecretBoxUITests` 里的每一个 UI 测试
- macOS 自动化超时时对该 UI 测试重试一次
- 核对 `UI_TESTS` 条目数与 `SecretBoxUITests.swift` 中的测试数，不一致时拒绝启动。增删或重命名用例时同步清单，数量检查无法发现名称过期。

在 macOS 上运行 11 个 UI 测试，跳过 3 个：`testCaptureSaveSearchDetailCopyFlow`、`testCaptureWithOTPAuthShowsLiveCodeAndCopies`、`testReadOnlyPermissionLocksEditing` 走的是 iPhone 导航（返回按钮、滑动滚动），在 iOS 脚本里运行。

**测试隔离。** UI 测试启动（`SECRETBOX_UI_TEST=1`）时拿到的是内存保险库和私有偏好套件，测试钩子在发布构建中被编译掉。阶段 0 之前，被 UI 测试的 App 打开的是真实 Keychain 条目，并且每次启动都会清空它——已验证：被测进程带着 `SECRETBOX_UI_TEST=1` 却没有 `XCTestConfigurationFilePath`，而旧的存储选择恰恰依赖后者。改动之后，约三十次 UI 测试启动让真实保险库条目和真实偏好设置逐字节保持不变。

若 `Sandbox restriction` 或 `testmanagerd.control was invalidated` 阻止 XCTest 运行，可在已获授权的本地 Terminal 或 Xcode 会话重试。环境不可用时继续其他独立检查，说明哪些测试尚未验证。

UI 元素匹配失败时，检查是否有相同 bundle ID 的其他实例干扰 XCUITest。调试会话挂起时先在 Xcode 中停止（⌘.）。仅在确认调试会话已废弃时使用 `./scripts/kill-stale-secretbox.sh`，它会强制终止符合条件的挂起进程，包括在断点处暂停的实例。

**留出几 GB 磁盘。** 每次测试都会在 `.derived/Logs/Test/` 下写入几十 MB 的结果包。磁盘快满时，运行会以误导性的方式失败：`xcodebuild` 以 `Trace/BPT trap` 崩溃，数据库类套件报磁盘错误，本身毫无问题的测试也会失败。

### macOS UI 测试的当前状态（2026-11-26）

完整 `./scripts/test-macos.sh` 已通过：**11 个 macOS UI 测试实际通过，3 个 iPhone 导航测试按平台跳过**，同时构建、全部单元/黄金/TOTP/快照套件和 50 样本回归也通过。UI 阶段现在显式使用本机架构（`platform=macOS,arch=$(uname -m)`），避免了之前多 destination 导致的自动化初始化超时。

之前的失败已按真实边界修复：预览查询把 `menubar.preview` 作为 `ScrollView`；预览模型不再在视图展开/折叠前截断字段；状态文本同时检查可访问性 `label` 与 `value`；macOS Settings 按钮暴露 `toolbar.settings`，测试处理父子重复匹配；Quick Capture 的呈现等待为 15 秒。`testMenuBarSmokeFlowCanSaveAndOpenDashboard` 的过期标题断言此前也已更正。

**快照容差是 2% 的像素。** 一段文案的改写或者一个密码被遮蔽，变化远小于这个比例，不会被察觉——`editor-capture` 的文案被重写之后仍然通过。把快照当作布局检查；真正重要的行为在模型层断言（例如密码遮蔽由 `displayedSecret` / `toggleSecretReveal` 的测试覆盖）。

## iOS 模拟器

```bash
./scripts/test-ios.sh
```

先确认存在 iOS 模拟器 runtime，然后在 `iPhone 17` 上：`build-for-testing` → 单元测试 → 50 样本分类器回归 → **7 条 UI 冒烟链路**（登录 / 种子搜索 / 捕获面板打开 / 捕获→保存→搜索→详情→复制密码 / otpauth 捕获→实时验证码→复制 / 只读权限锁定编辑与删除 / 设置面板开关）。菜单栏测试在 iOS 经 `XCTSkip` 跳过。快照套件（`ViewSnapshotTests` + `SnapshotLite`）仅限 macOS，在 iOS 上经 `#if canImport(AppKit)` 编译掉。

捕获/模型单元套件与 `CaptureParserGoldenTests` 现已在 iOS 模拟器运行并全部通过，本轮 7 条 UI 冒烟链路也全部通过。快速捕获测试把 sheet 出现等待从 5 秒放宽到 15 秒，因为 5 秒等待与呈现存在竞争；可访问性层级检查确认 sheet 和字段都正常出现。此次构建发现的 iOS 专用 AppKit import 与 `Duration` 转换问题已修复，macOS 行为不变。

UI 测试备注：带文本输入的 sheet 会在点击固定操作按钮前先收起键盘（在 `editor.scroll` 上滚动）——键盘避让动画进行期间点击会被悄悄丢掉；`focusAndType` 会重试聚焦直到键盘出现。

## 安全覆盖

- `SecretBoxTests/CaptureParserGoldenTests.swift` —— 共享的 341 条语料（303 条正例、38 条反例）：主/次密钥、模板、零泄漏/零误报，以及二十次逐字节一致的结构化输出，全部在脱离主 actor 的 detached 任务中执行。用 `python3 testsets/build_capture_golden.py` 重新生成 JSON；新的边界用例加入 `testsets/capture_edge_cases.json`，不要直接改生成文件。
- `SecretBoxTests/TOTPEngineTests.swift` —— RFC 6238 附录 B 向量（SHA1 八位组、SHA256、六位截断），base32 容错矩阵，`otpauth://` 解析矩阵（最小/完整/非法/拒绝 hotp），周期边界轮换，`secondsRemaining` 不变量。
- `SecretBoxAppModelTests.swift` —— TOTP 往返、权限持久化、只读锁、`ReauthGate` 注入、AI 访问级（旧版 `aiReadable` 镜像是失败即关闭的：仅 metadata 不置位），菜单栏快速访问，以及阶段 0 新增的：零信号与得分打平的粘贴确定性分类、UI 测试之外空保险库绝不出现演示记录、密钥在主动显示前遮蔽且门控被拒时保持遮蔽、编辑或删除记录后重新遮蔽、复制出的密钥标记为隐藏并自行清除且不覆盖之后的复制、旧版本写入的保险库 blob 仍可解码。
- `server/tests/test_redaction.py` —— 作为白名单的 AI 红线：六种真实的泄漏形态（多密钥粘贴、百分号编码的 URI 密码、`.env` 块、自然语句交接、JDBC URL、粘连的取码）断言没有任何密钥进入存储或任何 prompt；模型输出无法引入机密级字段；形似凭据的查询绝不到达模型；无命中的搜索不返回任何记录；API 视图不含 hash 与指纹；启动时重新清洗；服务器与 MCP 的白名单完全一致。
- `server/tests/test_hardening.py` —— 开发密钥需要显式选择；不安全的上游 URL 被拒绝（元数据、链路本地、隧道写法）；网关与审计写入的限流；请求体上限；CSP 按哈希锁定面板的内联脚本；默认拒绝跨域浏览器读取。
- `server/tests/test_api.py`、`test_dashboard.py` —— TOTP 仅存密文、权限往返、面板接口、审计脱敏、AI 网关契约。
- `mcp-server/test_secretbox_mcp.py` —— 三级访问解析、stdlib 生成器的 RFC 6238 向量、`copy_totp` 仅走剪贴板 + 种子红线、可选的审计上报。
- `mcp-server/fuzzy_eval.py` —— 针对专用合成 Keychain account 的五个真实 agent 模糊场景：5/5 通过，覆盖拒绝记录不可见、剪贴板正确性和 transcript 不泄漏；运行后已恢复该 account。
- `testsets/persona200/` —— 200 个"粘贴并检索"场景；`floors.json` 保存套件不得跌破的头条指标。
- `server/tests/test_capture_golden.py` —— 冻结服务端提取下限，以及同一 341 条语料上的绝对清洗与幂等不变量。反例不计入冻结解析器的提取数；零误报要求由应用引擎承担。

## 快照基线

`SecretBoxTests/__Snapshots__/ViewSnapshotTests/`：`login-light`、`login-dark`、`editor-capture`、`menu-bar-capture`、`menu-bar-search`、`search-seeded`、`totp-code`、`totp-code-masked`，以及 `detail-secret-masked`（详情页里遮蔽的密码行）。基线缺失时会录制图片并让测试失败一次。先检查图片是否符合预期，再重跑比较。

## 文档截图

设置 `SECRETBOX_DOCS_RENDER=1` 时，`SecretBoxTests/DocsScreenshotsTests` 用确定性的演示数据（InMemoryRecordStore，仅假凭据）渲染 `docs/screenshots/*.png`。仓库里的图片是真实 App 的 Retina 截图，所以生成器默认不覆盖它们。

2026-11-26 已用隔离演示数据重生成 `vault-main.png` 和 `quick-capture.png`：密码在主动显示前遮蔽，捕获预览使用当前文案。其它已有截图已恢复，只有这两张文件发生变化。

## persona-200 场景套件（服务器）

套件使用 SQLite 在进程内运行 200 个合成粘贴与搜索场景。日常验证将数据库与报告写到新的临时目录，任一指标低于 `testsets/persona200/floors.json` 中的下限即失败。

```bash
python3 server/scripts/run_persona_suite.py --out-dir "$(mktemp -d)"
```

只有准备更新 [testsets/persona200](testsets/persona200/README.md) 中已跟踪的 `results_200.json` 和 `report.md` 时才省略 `--out-dir`，此时该目录也会留下数据库。显式指定 `--db` 会先删除该路径下的文件，只能使用可丢弃的路径。用 `--no-floors` 诊断的结果不能证明下限通过。

## 组合回归

```bash
env -u DATABASE_URL -u SECRETBOX_TEST_DATABASE_URL ./scripts/test.sh
```

该命令已包含 macOS 脚本、可用时的 lint、服务端与 MCP pytest 及 persona-200 下限检查。查看日志确认 lint 是否跳过。iOS 覆盖需单独运行 `./scripts/test-ios.sh`。
