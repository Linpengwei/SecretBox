[English](README.md) · **简体中文**

# macOS 版 SecretBox MCP

通过条目引用，代理可以找到需要的登录信息。适配器使用 stdio 通信，仅依赖 Python 3.10+ 标准库，读取 **macOS 本地库**。应用连接可选服务器后，服务器条目不会自动进入适配器。

## 安装

先在应用中保存一个虚构条目。在准备长期保留的源码目录中运行安装脚本。建议使用 Python 3.11+，使用 3.10 修改已有 Codex TOML 时请先安装 `tomli`。安装器会记录当前解释器和适配器的绝对路径，请保留这两个路径。

```sh
./scripts/setup-mcp.sh --all --dry-run
./scripts/setup-mcp.sh --codex
./scripts/setup-mcp.sh --codex --check
```

可同时选择多个客户端。`--all` 仅处理检测到的客户端。`--dry-run` 预览改动，`--check` 在注册信息不一致时返回非零状态，`--remove` 移除所选客户端的 SecretBox 注册项。移动源码或解释器后重新安装。修改后重启客户端。检查通过表示配置匹配，macOS 仍可能提示授权访问钥匙串。

| 参数 | 默认用户配置 |
| --- | --- |
| `--codex` | `~/.codex/config.toml` 或 `$CODEX_HOME/config.toml` |
| `--claude-code` | `~/.claude.json` |
| `--claude-desktop` | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| `--opencode` | `~/.config/opencode/opencode.json`，支持 `XDG_CONFIG_HOME` |

安装器保留无关配置，改动已有文件前会在同目录创建仅当前用户可读写的备份。备份可能含提供商密钥，请按原件标准保管。发现 OpenCode JSONC 时，脚本保留文件并给出供手动插入的配置。已有服务映射沿用当前格式。全新配置默认使用 [OpenCode v2](https://opencode.ai/docs/mcp-servers/) 的 `mcp.servers`。全新 v1 配置请用 `--opencode --opencode-version 1`。已手动禁用的服务保持禁用。

其他支持 stdio 的客户端可将命令设为 Python 绝对路径，唯一参数为 `mcp-server/secretbox_mcp.py` 的绝对路径。服务从标准输入读取逐行 JSON-RPC。不要把令牌放进启动参数。

## 安全模型（核心承诺）

| 条目权限 | 代理行为 |
| --- | --- |
| `none`（默认） | 不可列举、匹配、查看或复制。按 ID 查询时与条目不存在的响应相同。 |
| `metadata` | 可以检索、列举、查看脱敏元数据。禁止调用剪贴板工具。 |
| `metadata_and_tools` | 额外允许请求复制。适配器无法完成设备认证，设置 `requireReauth` 后实际权限降为仅元数据。 |

本地应用中的 **Copy AI reference** 生成带有 ID 和有限元数据的引用。未共享的条目经确认后只授予 `metadata`。把引用粘贴到可信代理，要求它按 ID 解析。若需复制，请单独修改条目的 AI 权限。改回 `none` 即可撤销访问。仅含旧标记 `aiReadable=true` 的历史条目仍保留原有工具权限，升级时请复核。

| 工具 | 结果 |
| --- | --- |
| `search_credentials(query, limit)` | 只按可见元数据匹配，最多 25 条 |
| `list_credentials(limit)` | 列出可见条目，最多 100 条 |
| `get_credential(record_id)` | 返回元数据和实际访问级别。当前源码已移除旧版 `password_shape` 字段。 |
| `copy_password(record_id)` | 将密码放入 Mac 剪贴板，仅报告结果，不返回密码 |
| `copy_totp(record_id)` | 本地生成当前验证码并复制，不返回验证码或种子 |

适配器每次调用都会通过 `/usr/bin/security` 读取整个本地钥匙串条目，与应用锁独立。输出只保留允许的字段并清洗已知密钥和 URI 凭据。基础设施信息和标签异常的敏感文本仍可能出现在元数据中。剪贴板工具写入带隐藏标记的内容，由独立进程在 30 秒后清除本次写入。剪贴板历史、命令执行能力和其他本地进程超出这一保护范围。仅向可信客户端注册。详见[安全与隐私](../SECURITY.zh-CN.md)和[本地代理授权规划](../ROADMAP.zh-CN.md#阶段-5)。

## 可选审计日志

默认不联网报告。若需向[私有服务器](../DEPLOYMENT.zh-CN.md)追加工具操作日志，先用 `./scripts/secretbox audit-token /private/path/mcp.token` 生成独立审计凭据。在客户端为该服务设置环境变量。`SECRETBOX_SERVER_URL` 填可信 HTTPS 源地址或 HTTP 回环地址，`SECRETBOX_AUDIT_TOKEN_FILE` 填仅本人可读写的文件绝对路径（权限 `0600`），可选 `SECRETBOX_AGENT_NAME` 作为简短标签。切勿给 MCP 客户端配置所有者令牌。轮换后请替换审计文件。

审计异步发送，可能丢失。事件包含动作、结果、代理标签及相关条目 ID 或数量。代理身份由客户端自报。搜索原文不会发送。审计连接无权读取服务器库。

## 使用虚构数据测试

```sh
(cd mcp-server && python3 -m pytest -q)
SECRETBOX_KEYCHAIN_ACCOUNT=secretbox-fuzzy-eval python3 mcp-server/fuzzy_eval.py
python3 mcp-server/bench_tools.py --sizes 50 200 --iterations 10
```

离线评测通过 stdio 执行五个固定检索场景。评测和基准测试使用合成条目并模拟复制，均不会替换钥匙串条目。旧版基准参数 `--real` 已移除。另有 macOS 专项测试使用私有剪贴板。需要真实代理评测时，`fuzzy_eval.py --opencode` 通过 OpenCode CLI 向模型发送虚构提示，可能产生费用。它使用临时主目录，仅传入支持的提供商密钥和测试环境。离线结果不代表模型推理能力。
