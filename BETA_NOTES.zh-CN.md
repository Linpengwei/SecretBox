[English](BETA_NOTES.md) · **简体中文**

# SecretBox 升级说明

## 从 v1.0-beta6 或更早版本升级

早期 GitHub 发行版只有客户端 DMG。使用新版时，请选择同一版本的 Mac 与服务端包并[校验来源](RELEASING.zh-CN.md#校验下载文件)。升级前保留旧应用与数据。如果旧版无法导出经验证的备份，请保留原安装，在单独的系统账户用虚构数据测试新版。跨版本钥匙串访问和真机恢复仍需验证。遇到意外空列表或访问提示时，不要清空密码库。

服务端回滚请使用[独立项目恢复](DEPLOYMENT.zh-CN.md#升级与回滚)。旧版导入器仅支持原默认 Compose 密钥生成的副本。自定义密钥部署请保留原服务和密钥，先单独验证迁移方案。

- **Mac 与 iPhone** 改为通过设备身份验证解锁。现在可以[备份本机库](README.zh-CN.md#备份本地密码库)，在更换设备前验证文件和密钥。本地库保留在原设备上，切换到服务端不会迁移或同步条目。
- **私有部署** 需要所有者令牌。请配套升级客户端和服务端。启动前创建一致性快照并保留原始密钥。旧 Compose 数据需要[显式迁移](DEPLOYMENT.zh-CN.md#迁移旧版服务)。新库为空可能是项目名或数据卷发生了变化。
- **服务端接口** 将已删除条目移入回收站。搜索浏览时建议指定 `include_secrets: false`。[结构化更新](server/README.zh-CN.md#api)中只需提交 `primary_secret` 即可轮换密码。指定 `fields` 则会替换完整字段列表。请复查已有 AI 授权。模型辅助操作需请求和条目同时允许。控制台移除提供商后将停止发起新请求，旧密钥仍需在提供商处撤销。
- **MCP 客户端** 需要刷新工具定义。工具已移除密码形态信息。请复查已有剪贴板授权，独立适配器无法执行设备再次验证。启用[审计上报](mcp-server/README.zh-CN.md)时应使用独立的仅追加令牌。

安装见[使用指南](README.zh-CN.md)，当前限制见[安全说明](SECURITY.zh-CN.md)。请保持 macOS 安全保护开启。

---

## macOS 历史版归档

以下操作与测试结果仅对应当时的版本。新安装请以上方指南为准。

## 捕获引擎更新（2026-11-26，仅源码，未生成新的内测包）

- macOS 与 iOS 的 Smart Preview、本地保存、编辑器重分类和组织 pass 现在共用同一个确定性捕获引擎。预览修正会重新进入结构化记录；次密钥始终以隐藏字段保存。
- server 模式上传结构化字段与主密钥，不再上传原始 `pasted_text`；TOTP 仍走独立加密通道。编辑器保留 hidden 字段并用安全输入框遮盖。
- 共享回归语料 341 条（303 条正例、38 条反例）。macOS 与 iOS 黄金测试达到 303/303 主密钥、302/303 模板、8/8 次密钥场景，零泄漏/零误报，脱离主 actor 的二十次输出逐字节一致。服务端 144 项、MCP 34 项测试及 persona-200 下限通过。
- 11 个 macOS UI 测试全部通过（3 个 iPhone 导航测试按平台跳过），7 条 iOS UI 冒烟链路全部通过。两张文档截图已用隔离演示数据重生成。Ruff 通过，专用模糊评测 5/5 通过。

## Beta 5（2026-08-29）

- 构建日期：2026-08-29
- 产物：`beta/SecretBox-v1.0-beta5-macos.zip`（Release 配置，本机 ad-hoc 签名）
- 对应源码：main 分支工作区（含未提交的修复与新功能，见「本次变更」）

## 内测验收清单（请按此逐项试用）

1. **启动与登录**：应用启动进入登录页；输入任意非空用户名/密码即可进入（当前为本地演示登录，无服务端鉴权）。
2. **菜单栏快速捕获**：菜单栏钥匙图标 → 粘贴一段凭据文本（示例见 `server/docs/FREEFORM_SAMPLE_LIBRARY.md`）→ 观察 Smart Preview 字段/标签 → 保存。
3. **主窗口搜索**：Dashboard 搜索框输入 host/service/env 等关键字 → 结果列表 → 点击查看详情（Cluster Schema / Detected Context / Secret 各分区）。
4. **复制密码**：详情页 Copy Password → 粘贴验证内容一致。
5. **编辑与重聚类**：编辑记录字段（如改成 bucket + access_key 的 S3 形态）→ 保存 → 确认聚类标签变化。
6. **删除记录**：详情页底部 "Delete Record"（或编辑器内 Delete Record）→ 确认弹窗 → 记录消失且重启应用后不复现。
7. **数据安全**：`~/Library/Containers/Hendrix.SecretBox/` 下不应再有明文密码（记录已迁移至 Keychain）。
8. **AI Organize**：工具栏 wand 图标手动触发智能整理。
9. **设置**：Server 开关（默认关闭=本地模式）、Smart Organization 周期。

## 已知限制（内测阶段预期内）

- 登录为本地演示性质，无真实鉴权；服务端也未加认证。
- 删除仅作用于本机（服务器端无 DELETE 接口，已保存到服务器的副本不受影响）。
- `ENCRYPTION_KEY`/`FINGERPRINT_KEY` 为开发态默认值（仅服务器模式相关）。
- 内测请保持 Server 开关关闭（本地模式），服务器端尚未加固。

## 测试状态（2026-08-29）

| 项目 | 结果 |
|---|---|
| 单元测试（SecretBoxAppModelTests） | 41/41 通过（macOS） |
| 视图快照测试（ViewSnapshotTests，4 用例 5 基线） | 通过 |
| 50 样本分类器回归 | 通过（macOS 与 iOS 模拟器双端） |
| Release 构建 + 启动/退出 | 通过 |
| UI 自动化测试（3 条冒烟） | 本沙箱环境被拦（testmanagerd 超时），请本机验证 |

本机验证命令：

```bash
./scripts/test.sh          # macOS 应用 + 服务器 pytest
./scripts/test-macos.sh    # macOS 全量（含 UI 冒烟测试）
```

快照基线位于 `SecretBox/SecretBoxTests/__Snapshots__/`，改动界面后如差异符合预期，删除对应 PNG 重跑测试即可重新记录。

## 本次变更（Beta 1 → Beta 5）

- **AI 读取权限控制（Beta 5）**：每条记录新增"开放给 AI 读取"开关（详情页 AI Access 区块 / 捕获与编辑面板），默认关闭。MCP 服务端只服务已开放的记录：未开放记录对 agent 完全不可见（查询/列表/复制均视为不存在，不泄露存在性）。已有记录（如 REDIS order-cache）默认不开放，需在应用内手动开启。配套 21 项 MCP 测试 + 3 项模型单测 + 真实钥匙串双向矩阵验证（OpenCode agent 实测：开放记录可查可复制、未开放记录 0 结果）。
- **MCP 接入**：新增 `mcp-server/`（零依赖 stdio MCP 服务），已注册进 Claude Code 与 OpenCode（Codex CLI 本机未装，配置写法见 `mcp-server/README.md`）。agent 可查询凭据元数据，明文密码绝不进入 agent 上下文——取密码走剪贴板（`copy_password`）。配套 16 项安全单测 + 真实钥匙串端到端验证。
- **应用非沙箱化（Release）**：vault 从容器钥匙串迁到登录钥匙串，MCP/CLI 可读。此变更会使旧容器内数据（均为合成测试数据）不可见，需重新捕获。
- **移除主窗口顶栏的状态胶囊**：它形似搜索框但只是状态文字（如 "Enter a query"），无法交互，已按反馈移除；搜索功能本身不受影响。
- **Keychain 加密存储**：本地记录从 UserDefaults 明文 JSON 迁移到 Keychain（旧数据首次启动自动迁移，迁移后明文残留被清除）。
- **删除记录**：详情页与编辑器新增删除入口（带确认弹窗），本地删除即时落盘。
- **界面快照回归**：仓内 SnapshotLite 模块（GitHub 不可达无法解析 pointfree 包，网络可用后可替换），覆盖登录页亮/暗、菜单栏捕获卡、搜索三栏、Quick Capture 四个界面。
- **Debug 构建关闭 App Sandbox**（便于测试写基线）；Release 保持沙箱。
- 此前 Beta 1 变更（nonisolated deinit 崩溃修复、分类器修复、应用图标等）全部包含。

## 阶段 MP 变更（2026-09-08，MFA + 权限管理，尚未打包 beta）

- **条目级 TOTP 无缝两步验证（模仿 Bitwarden Integrated Authenticator）**：
  - 编辑器「两步验证」区：粘贴 base32 种子或完整 `otpauth://` 链接（实时解析预览；非法输入阻断保存）；iOS 可扫码（相机权限文案已配，macOS 保持手动录入）；种子保存后永不回显。
  - 详情页新增实时验证码区：30 秒轮换 6 位码 + 倒计时环（环即复制按钮，<5 秒变红），紧贴 Copy Password 实现无缝衔接。
  - 快速捕获自动识别：粘贴文本里的 `otpauth://` 自动提取为记录的验证码来源（Smart Preview 标注「已检测到两步验证」）；只有 URI 的粘贴会生成 account 型验证器条目。
  - 验证码全部在客户端本地生成（RFC 6238，CryptoKit）；服务器只存取种子。
- **服务器 TOTP 同步**：新列 `totp_encrypted`（Fernet 密文，与密码同密钥体系）；search/create/update 响应携带解密种子；`pasted_text` 中的 Key URI 在服务端强制清洗并路由到加密列（红线：种子绝不进入 AI 上下文，测试以 mock LLM 捕获请求体验证）。旧库启动时自动 `ALTER TABLE` 补列，数据无损。
- **权限管理（模仿 Bitwarden 细粒度访问控制）**：每条记录权限矩阵——只读锁定（锁编辑/删除，编辑器内解锁是唯一路径）、隐藏密码（可复制、明文永不显示，对应 Hide Passwords）、生物识别二次确认（Touch ID/Face ID/设备密码，对应主密码 re-prompt）、AI 访问三级（禁止/仅元数据/元数据+工具）。
  - 旧 `aiReadable` 布尔自动映射为三级（true → 元数据+工具）；保存时回写布尔镜像保持旧 MCP 兼容。
  - MCP 五工具：三级权限生效 + 新增 `copy_totp`（验证码进剪贴板，种子绝不进 agent 上下文）；metadata 级可见但复制工具拒绝。
  - `permissions_json` 服务器同步（非机密元数据）；服务端强制执行待阶段 2 真实认证。
- **iOS 编译修复**：`SnapshotLite.swift`/`ViewSnapshotTests.swift` 加 `#if canImport(AppKit)` 门控，SecretBoxTests target 现可在 iOS 模拟器构建运行。
- **测试基线**：服务器 38 项 pytest、MCP 29 项 pytest、macOS 单元测试（AppModel + 新增 TOTPEngineTests RFC 6238 向量）、快照 6 用例 8 基线（新增 totp-code / totp-code-masked，重录 editor-capture）、iOS 模拟器单元测试 + 50 样本回归全绿。

## 阶段 1 变更（2026-09-08，iOS 可用性，尚未打包 beta）

- **编辑器紧凑布局重构**：Quick Capture 与 Edit 表单改为「滚动表单 + 底部固定操作栏（毛玻璃背景、键盘避让）」；标题/用户名/密码在 iPhone 竖屏堆叠显示；滚动即收起键盘；macOS 维持原有 760×560 横排形态（快照基线不变）。
- **Settings 自适应**：iPhone 上不再固定 520pt 宽（此前横向溢出），并可滚动。
- **iOS 详情页**：推入页显示条目名作导航标题；状态文案（复制/保存确认）改为底部浮动胶囊——此前 `.status` 工具项在 iPhone 上根本不渲染。
- **存量缺陷修复**：键盘附着时保存关闭 sheet 的竞态（先 `resignFirstResponder`）；UI 测试焦点帮助函数在 macOS 分支的自递归缺陷（历史版本从未在 macOS 执行过所以未暴露）。
- **iOS UI 冒烟套件**：`test-ios.sh` 新增第 4 步共 7 条链路测试（登录、种子搜索、捕获面板、捕获→保存→搜索→详情→复制密码全链路、otpauth 捕获→实时验证码→复制、只读权限锁定编辑/删除、设置面板）；4 条菜单栏测试在 iOS 自动跳过。macOS 端全部 11 条 UI 测试同步通过。

## 阶段 MB 变更（2026-09-12，macOS 菜单栏快捷访问）

- **菜单栏面板 2.0**（`RecordVaultView`）：紧凑 header（记录数 + 查询界面快捷入口）替代原整宽大按钮；「捕获/检索」切换改为纯 SwiftUI 自绘（原生 `.segmented` picker 在离屏渲染中退化为单值胶囊——自绘在快照/文档渲染与真实窗口表现一致）；面板加宽 290 → 320pt、高度自适应。
- **检索模式（新增）**：菜单栏内直接检索密码库（复用本地打分器，上限 8 条）；↑/↓ 选择、↩ 复制密码（纯验证器条目复制 TOTP）、⌘↩ 主窗口定位；行内操作复制密码/验证码/AI 引用（仅 agent 可见条目）/打开详情；最近使用（最近 5 次，仅存 id）；复制/保存瞬时反馈胶囊。
- **捕获模式**：未检测到密钥或 `otpauth://` 前「保存」保持禁用；⌘↩ / ⌘S 保存；「Saved · …」反馈；Smart Preview 限高 250pt 自滚动。
- **安全红线不变**：快捷复制先过 `requestSecretUse`（requireReauth → LAContext）；`aiAccess=none` 条目不出现 AI 引用入口；最近使用仅持久化 id。
- **测试**：新增 8 条模型单元测试；快照基线 `menu-bar-capture` / `menu-bar-search`；3 条 macOS UI 链路（检索→↩ 复制并断言剪贴板、检索→⌘↩ 定位、捕获→⌘↩ 保存）；宣传截图 `menubar-panels.png`（双模式并排）由重构后的 `DocsScreenshotsTests` 生成（改为构造后灌数据——UI 测试模式 init 会清空 store）。

## 阶段 0 变更（2026-11-25，安全加固，尚未打包 beta）

重新规划后的 `ROADMAP.md` 的第一轮。没有新功能，只堵泄漏、拆陷阱。

- **服务器绑定回环地址**（`docker-compose.yml` 只发布在 `127.0.0.1:8000`），以非特权用户运行。没有 `SECRETBOX_DEV=1` 就拒绝使用开发密钥，默认拒绝跨域浏览器读取，校验上游 URL，对 AI 网关与审计写入限流，并带 CSP 提供面板。
- **AI 出口是白名单。** 模型只会收到与 MCP 服务器共用的允许清单上的元数据字段。在此之前，多密钥粘贴、百分号编码的 URI 密码或一整块 `.env` 都可能到达模型并以明文入库。
- **搜索不再兜底返回无关记录**——此前无命中的查询会返回前几条记录及其明文密码。
- **API 条目视图不再携带 `password_hash` / `password_fingerprint`。**
- **应用：UI 测试不再碰你的数据。** 此前 UI 测试启动会打开并清空真实的 Keychain 保险库；现在它拿到的是内存保险库和私有偏好，钩子在发布构建中不存在。
- **应用：密码在主动显示前遮蔽**，显示会遵循二次确认权限。复制出的密码或验证码被标记为隐藏，并在 30 秒后离开剪贴板。
- **应用：确定性的分类。** 粘贴过去按字典顺序被归入集群；现在得分打平时取更具体的集群，没有可识别信号的粘贴保持未分类。
- **应用：AI 共享的最小权限。** "Copy AI reference" 与 "Open to AI reading" 只授予 metadata；工具访问是单独的选择。
- **应用：UI 测试之外没有演示记录。** 空保险库不会再在搜索或菜单栏里给出一个假的"Prod S3 Bucket"。

### 兼容性

- 此前构建的客户端无法与之后构建的服务器通信：条目视图不再包含 `password_hash` / `password_fingerprint`，而旧客户端解码时需要它们。新客户端配旧服务器没有问题。使用 server 模式的话请两边一起更新。
- 裸跑服务器现在需要 `SECRETBOX_DEV=1`（或真实密钥）。
- 已有的 `data/` 目录可以继续使用；首次启动时服务器会把当前的字段清洗规则重新应用到已存储的记录上。
- 本地保险库可以继续使用：旧版本写入的 blob 原样可解码。
- `scripts/test-macos.sh` 现在会跑每一个 UI 测试，其中有若干个失败——见下文与 `TESTING.zh-CN.md`。

### 测试状态（2026-11-25）

| 套件 | 结果 |
|---|---|
| 服务器 pytest | 124/124 |
| MCP pytest | 34/34 |
| persona-200 及下限 | 通过（语义 166/200，与上一次运行相同） |
| macOS 单元测试（模型 + TOTP） | 86/86 |
| 视图快照 | 8/8 |
| macOS UI 测试 | 11 个里 4 个通过；其余 7 个在这一轮之前的提交上同样失败——需要在普通 Terminal 里跑一次；3 条 iPhone 流程跳过 |
| iOS 模拟器 | 本轮未跑 |

## 回滚

要验证旧版本，可使用保留的归档，或在独立工作树中构建目标版本。Git 忽略 `beta/`，无法恢复其中的归档。清理时分别查看 `git status --short` 与 `beta/` 的内容，只移除本次构建产生且可丢弃的文件，保留其他工作。
