[English](AGENTS.md) · **简体中文**

# SecretBox（代理工作约定）

SecretBox 是面向人与 AI 代理的密码管理器。明文密钥不得进入代理上下文。

## 从受影响的行为入手

先看相关实现和测试，按需查阅影响当前改动的章节。规划或核对阶段验收条件时查[路线图](ROADMAP.zh-CN.md)。SwiftUI Skill 的阅读要求仅适用于相应的 SwiftUI 开发与审查任务。

- **macOS 与 iOS** 共用 `SecretBox/SecretBox.xcodeproj`。Swift 文件放在对应的同步目录。新增应用资源时核对[目标成员与打包内容](TESTING.zh-CN.md#apple-平台)。主题在 `SecretBox/SecretBox/Docs/AppTheme.swift`。
- **捕获**在应用内使用 `CaptureParser`。Swift 和服务端测试共用 `testsets/capture_golden.json`。新增用例时修改源数据并[重新生成语料](TESTING.zh-CN.md#安全覆盖)。
- **服务端** 位于 `server/app/`，使用 Python 3.10+、FastAPI、SQLAlchemy 和 `get_db` 依赖注入。改变存储、搜索、AI 出口或请求处理行为时，核对[安全模型](server/README.zh-CN.md#安全模型)中相关条款和对应测试。本地启动见[运行说明](server/README.zh-CN.md#本地运行)。[托管部署](DEPLOYMENT.zh-CN.md)默认仅发布到回环地址。访问密码库需要所有者令牌，审计令牌仅可追加事件。免令牌开发须显式启用并本机备份恢复只用合成密码库。pytest 使用一次性。
- **MCP** 位于 `mcp-server/`，通过 stdio 通信，仅依赖 Python 标准库。改动共享或工具权限时核对[访问级别](mcp-server/README.zh-CN.md#安全模型核心承诺)。
- **MAUI** [已冻结](MAUI/README.md)，只对齐 SwiftUI 客户端的安全默认值。
- **文档**已有英文与 `.zh-CN.md` 配对时，内容变更同步两版。错别字只改有误的一版，单语文件和生成报告无需补译。

## 安全不变量

- 调用提供商整理和排序须同时获得请求与条目授权。只向模型提供 `AI_METADATA_FIELD_KEYS` 允许的字段（与 MCP 的 `METADATA_FIELD_KEYS` 一致）及清洗过的名称、备注、标签。禁止发送原始 `pasted_text`、`source_excerpt` 或清单外字段。丢弃模型提出的机密类字段，清洗返回值。
- 粘贴派生的文本入库前清除 URI 凭据、键值对及自然语言中的密钥、已知密钥的各种编码形式。清洗只能尽力而为。URL 字段不得携带凭据，机密类字段标记为 `hidden`。
- 保留语义搜索和基于 HMAC 指纹的密码精确匹配。密码、隐藏字段值和提供商密钥加密存储。检索与控制台统计排除回收站条目。疑似凭据的查询仅在本地排序，无匹配返回空结果。API 视图不得返回 `password_hash` 或 `password_fingerprint`。
- 解析前分离 `otpauth://`。服务端仅以 `totp_encrypted` 存储种子，不写入字段、备注、哈希、指纹、AI 上下文或 MCP 输出。验证码仅在客户端（应用或本地 MCP）生成，API 服务端不生成、不校验。
- 客户端与 MCP 执行 `permissions_json` 权限。保留只读、隐藏密钥和 `requireReauth` 检查。密码和隐藏字段默认遮蔽，显示也属于密钥使用。应用写入剪贴板的密钥标为隐藏，30 秒后清除，不覆盖之后的复制。
- 在 MCP 中，`aiAccess=none` 与记录不存在必须不可区分。「复制 AI 引用」最多授予 `metadata`。剪贴板工具需要显式授予 `metadata_and_tools`，响应不得包含密码或验证码。
- `SECRETBOX_UI_TEST*` 仅限 Debug 构建，使用内存保险库和私有偏好设置。本机备份恢复只用合成密码库。pytest 只用一次性数据库，评测使用合成数据。评测脚本与 MCP 进程使用同一个专用测试账户，加载虚构条目并模拟复制。禁止使用真实保险库。

## 验证与完成标准

- [按风险选择验证](TESTING.zh-CN.md#选择本地检查)。服务端部署变更在独立项目中执行[部署验证](TESTING.zh-CN.md#部署验证)。纯文档核对差异、链接和内容准确性。行为变化跑针对性测试，共享契约变更覆盖受影响的客户端和平台。安全边界变化要覆盖拒绝与防泄漏路径，保留捕获和搜索质量下限。
- 落实需求，修复本次引入的回归并复验。验证受阻时先排查原因，尝试有针对性的替代验证，继续完成其他可独立推进的工作。仅在缺少关键决定或授权导致无法推进时询问。交付时说明通过、失败或未覆盖的检查及具体阻塞原因。跳过的检查不算通过。
- 收尾核对差异范围，保留已有改动，只清理本次产生的临时文件。仅在要求提交时核对暂存差异并提交本任务改动。推送须有相应授权。无需先清空工作区或对已授权范围重复确认。

提交贡献即授权项目以 [AGPL-3.0 与商业许可](README.zh-CN.md#许可)双重发布。
