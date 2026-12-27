[English](README.md) · **简体中文**

# SecretBox

**面向开发者和运维人员的 Mac 与 iPhone 本地密码管理器。** 粘贴连接串即可整理成可搜索的条目，也可以生成密码、复制动态验证码。当可信的 AI 助手需要识别服务时，可以分享条目引用。

[下载](https://github.com/Linpengwei/SecretBox/releases) · [快速开始](#快速开始) · [私有部署](DEPLOYMENT.zh-CN.md) · [接入智能体](mcp-server/README.zh-CN.md) · [安全说明](SECURITY.zh-CN.md) · [路线图](ROADMAP.zh-CN.md) · [参与贡献](CONTRIBUTING.zh-CN.md)

> **测试版。** 替换已有安装前请先阅读[升级说明](BETA_NOTES.zh-CN.md)。旧版的登录方式和服务端协议可能不同。项目尚未发布独立安全审计报告。首次体验请用虚构凭据。

![Mac 密码库展示服务列表及选中的对象存储凭据，密码默认隐藏](docs/screenshots/vault-main.png)

## 快速开始

Apple 客户端可独立离线使用，无需服务端、模型密钥或 AI 客户端。打开 [GitHub Releases](https://github.com/Linpengwei/SecretBox/releases)，选择 **Assets** 中包含下列文件的版本。建议客户端与服务端使用同一版本。旧版 `v1.0-beta6` 磁盘映像使用早期服务端协议，缺少新版安装包。

| 安装目标 | 下载文件及其同名 `.sha256` | 安装方式 |
| --- | --- | --- |
| Mac，Apple 芯片或 Intel，macOS 26 及以上 | `SecretBox-<标签>-macos-universal.dmg` | [校验文件](RELEASING.zh-CN.md#校验下载文件)，打开 DMG，将 SecretBox 拖进“应用程序”。推出磁盘映像，再打开应用。 |
| 私有服务端，按需安装 | `secretbox-server-<标签>.tar.gz` | [校验并解压安装包](DEPLOYMENT.zh-CN.md#校验服务端安装包)，在解压目录运行 `./scripts/secretbox up`。 |

**发布页还没有所需版本时**，登录 GitHub，打开 [Release 工作流](https://github.com/Linpengwei/SecretBox/actions/workflows/release.yml)，选择 `main` 上一次成功的手动运行。在 **Artifacts** 下载 `secretbox-v…` 并解压。[演练合集](RELEASING.zh-CN.md#下载演练包)包含两端安装包和签名来源证明，可下载 14 天。

下载 Mac 版时，请在发布说明中查找 **Developer ID Application · Apple notarized**。[v1.0-beta7](https://github.com/Linpengwei/SecretBox/releases/tag/v1.0-beta7) 预发行版的应用仅有临时签名，未经 Apple 公证。即使校验和一致，Gatekeeper 也可能阻止打开。遇到拦截时请保留系统保护，改用[已审查的源码构建](#从源码构建)。GitHub 自动生成的 **Source code** 压缩包供开发者使用。

### 从源码构建

尚未获取源码时，先在 [GitHub](https://github.com/Linpengwei/SecretBox) 核对项目，再克隆到本机。

```sh
git clone https://github.com/Linpengwei/SecretBox.git
cd SecretBox
```

| 平台 | 环境 | 启动方式 |
| --- | --- | --- |
| macOS | macOS 26 及以上，完成初始化的 Xcode 26.3 及以上 | 执行 `./scripts/build-macos.sh`，打开脚本输出路径中的应用。 |
| iPhone | iOS 26.2 及以上，Mac 上安装 Xcode 26.3 及以上 | 打开 [SecretBox.xcodeproj](SecretBox/SecretBox.xcodeproj)，选择 **SecretBox** 方案和 iPhone 模拟器，点击运行。真机需要配置签名团队。 |

Mac 脚本默认编译本机架构，校验临时签名和强化运行时，保留已安装的应用。本地构建不进行公证。需要双架构 ZIP 和校验文件时，运行 `./scripts/build-macos.sh --universal --archive artifacts/SecretBox-macos-dev.zip`。每次打包请使用新文件名。

### 保存第一条记录

1. 通过设备身份验证解锁，确认当前密码库为 **On this device**。
2. 选择 **Quick capture**，粘贴下方虚构示例，检查主机和用户名后点击 **Save capture**。需要新密码时，在空白录入页选择 **Enter manually**，点击骰子按钮生成。
3. 搜索 `session-cache`，打开条目，点击 **Copy password**。SecretBox 会标记剪贴板内容为机密，30 秒后清除自己的这次复制。第三方剪贴板工具仍可能保留副本。
4. 选择 **Edit** 添加 TOTP 设置密钥、隐藏字段、要求再次验证或将条目设为只读。动态验证码在设备上生成。**本地删除无法撤销。** 请为各账号保留独立的恢复方式。

```text
redis://default:ExampleOnly%232026@cache.example.test:6379/0 env=staging service=session-cache
```

Mac 菜单栏的钥匙图标可打开本地密码库。**Capture** 中按 ⌘↩ 保存。**Retrieve** 中按 ↑ 和 ↓ 选择，按 ↩ 复制，按 ⌘↩ 在主窗口打开。可通过工具栏、菜单栏或设置锁定。在 Mac 上五分钟未操作 SecretBox、Mac 休眠或 iPhone 应用进入后台时，应用会自动锁定。

<details>
<summary>查看录入、权限与 Mac 菜单栏界面</summary>

![快速录入隐藏原始文本并展示可修改的解析结果](docs/screenshots/quick-capture.png)
![编辑页中的动态口令与权限开关](docs/screenshots/edit-totp-permissions.png)

<img src="docs/screenshots/menubar-capture.png" width="300" alt="菜单栏快速录入">
<img src="docs/screenshots/menubar-retrieve.png" width="300" alt="菜单栏检索与最近条目">

</details>

## 备份本地密码库

1. 解锁已有条目的本机库，进入 **Settings → Local backups → Create encrypted backup**，再次通过设备验证。每次导出都会生成一把新的恢复密钥。
2. 先**单独保管恢复密钥**，再保存加密的 JSON 文件。离开页面或锁定后将无法再次查看这把密钥。若丢失密钥，请趁原密码库还能打开时重新备份。任何人同时拿到两者就能读取密码、隐藏值和 TOTP 种子。
3. 选择 **Open backup file**，输入密钥并点击 **Verify without restoring**。验证成功前请保留原库。应用支持最大 16 MiB 的本地备份文件。
4. 在空的本机库打开备份，选择 **Restore to this device**。恢复后核对条目和验证码。只读、隐藏和再次验证设置会保留。AI 访问默认关闭，请逐条审核后再启用。

备份只包含本机条目，不含连接令牌、服务端数据及应用偏好。当前不支持合并和自动同步。服务器数据请按[服务端备份指南](DEPLOYMENT.zh-CN.md#备份并演练恢复)处理。

## 选择连接方式

| 选项 | 存储位置 | 访问范围 |
| --- | --- | --- |
| 只用 Apple 应用 | 当前设备钥匙串中的单个条目 | 默认方式，通过设备身份验证打开应用。 |
| [本地 MCP 适配器](mcp-server/README.zh-CN.md) | Mac 的本地钥匙串 | 新建条目默认私有，由用户逐条决定向可信客户端开放的范围。 |
| [私有服务端](DEPLOYMENT.zh-CN.md) | 独立的 SQLite 密码库 | 服务端与所有者都能解密服务器中的全部条目。可选模型提供商可以处理获准的元数据。 |

### 在 macOS 接入智能体

在本地密码库选择 **Copy AI reference**。对于私有条目，确认后只会开放元数据。引用包含条目标识，也可能包含服务名、用户名或主机，分享前请检查。若使用 Codex 和 Python 3.11 及以上版本，在准备长期保留的源码目录中执行以下命令。

```sh
./scripts/setup-mcp.sh --codex --dry-run
./scripts/setup-mcp.sh --codex
./scripts/setup-mcp.sh --codex --check
```

重启客户端并让它解析引用。剪贴板操作需要单独选择 **Metadata + tools**，要求再次验证的条目会禁用这些操作。复制工具只返回操作结果，不返回密码或验证码。将权限改回 **Deny** 即可重新隐藏条目。

适配器独立于应用锁读取 Mac 钥匙串。能执行命令或读取剪贴板的客户端可能绕过工具边界。启用前请阅读 [MCP 信任模型及 Claude、OpenCode 接入说明](mcp-server/README.zh-CN.md)。

### 启动私有服务端

**全新安装**需要 Bash、本机 Docker Engine 28 及以上和 Compose 2.20 及以上。在[解压后的服务端安装目录](DEPLOYMENT.zh-CN.md#校验服务端安装包)或仓库根目录运行以下命令。已有部署请先查看[旧版迁移说明](DEPLOYMENT.zh-CN.md#迁移旧版服务)。

```sh
./scripts/secretbox doctor
./scripts/secretbox up
```

打开[本机控制台](http://127.0.0.1:8000/dashboard)，在**私密终端**中用 `./scripts/secretbox token` 取得所有者令牌。切勿把该令牌交给智能体。在 **Settings → Optional server** 输入服务地址和令牌。**连接会切换密码库，不会同步或上传已有本地条目。** 断开后即可返回本地密码库。

控制台可查看条目清单、安全风险、审计事件及服务端回收站。默认关闭模型访问。模型补全和重排同时要求设备开启和条目授权。保存或按密码精确查询时，服务端会接触明文。当前尚无端到端加密同步或团队隔离。

![已登录的服务端控制台，展示虚构条目、模型配置状态和近期审计事件](docs/screenshots/dashboard.png)

[部署指南](DEPLOYMENT.zh-CN.md)介绍带校验文件的精简服务端包、首次启动、备份、恢复及回滚。原生 Python 安装和 API 见[服务端指南](server/README.zh-CN.md)。

## 项目资料

- [下载校验与发布](RELEASING.zh-CN.md) · [路线图与验收标准](ROADMAP.zh-CN.md) · [测试版历史](BETA_NOTES.zh-CN.md) · [安全与报告渠道](SECURITY.zh-CN.md)
- [参与贡献](CONTRIBUTING.zh-CN.md) · [社区行为准则](CODE_OF_CONDUCT.zh-CN.md) · [按改动选择测试](TESTING.zh-CN.md) · [仓库协作规则](AGENTS.zh-CN.md)
- [Apple 客户端](SecretBox/SecretBox) · [FastAPI 服务](server/) · [MCP 适配器](mcp-server/) · [合成样本](testsets/) · [已冻结的 MAUI 实验](MAUI/README.md)

## 许可

SecretBox 同时提供 [GNU AGPL-3.0-only](LICENSE) 和独立商业许可。商业咨询可通过[公开议题](https://github.com/Linpengwei/SecretBox/issues/new?template=licensing.yml)请求联系渠道，请勿披露保密信息。提交贡献即授权项目在两种许可下发布该贡献。
