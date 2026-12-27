[English](SECURITY.md) · **简体中文**

# 安全与隐私

## 私下报告

如果 GitHub 的 [Security 页面](https://github.com/Linpengwei/SecretBox/security)里提供 **Report a vulnerability**，请使用该私密表单。若暂时不可用，只提交[申请私密报告渠道](https://github.com/Linpengwei/SecretBox/issues/new?template=private_contact.yml)的请求。该 issue **对外公开**，请保留默认标题，不要填写技术细节或联系方式。等维护者提供可核实的私密途径后再报告。

私下报告时，请提供受影响的提交、平台、安装方式、影响、预期行为，以及使用虚构数据的最小复现。不要发送密码库、恢复密钥、访问令牌、真实凭据、TOTP 设置链接、完整日志、崩溃转储或用户截图。如果凭据已暴露，请立即轮换并撤销相关授权，无需等待报告处理。

## 维护范围

安全修复面向当前开发分支的 Apple 应用、Python 服务、控制台、部署工具及本地 MCP 适配器。项目处于测试阶段，旧二进制包可能缺少当前的保护措施。项目尚未承诺旧版回移计划和响应时限，也未发布独立安全审计报告。[MAUI 实验项目](MAUI/README.md)已冻结。待完成的工作见[路线图](ROADMAP.zh-CN.md)。

## 信任边界

| 边界 | 使用前需了解 |
| --- | --- |
| Apple 设备 | 应用使用设备所有者认证解锁，本地条目共同保存在钥匙串中。Mac Release 目标启用[强化运行时](https://developer.apple.com/documentation/security/hardened-runtime)。macOS 目前未启用 App Sandbox。锁定会清除可见会话，无法撤销其他进程已获得的访问权限。本地删除不能直接撤销，请单独保留备份。 |
| 本地代理 | 默认禁止共享。元数据也可能暴露基础设施、用户名和服务关系。[MCP 适配器](mcp-server/README.zh-CN.md#安全模型核心承诺)可独立于界面读取本地钥匙串条目。仅向可信客户端开放。能执行任意命令或读取剪贴板的宿主可绕过工具响应限制。 |
| 服务端 | 一个所有者令牌能控制整个服务器库。服务端在保存和精确检索时接收明文，也能解密密钥。可搜索元数据、审计历史及标识符在 SQLite 中可读。设备权限无法隔离不同租户。请仅在私有环境使用。 |
| AI 提供商 | 条目整理与排序需要主动启用。脱敏只能尽力而为。调用通用聊天网关会转发调用方提交的消息。不要提交凭据或原始密码库内容。 |
| [本机备份](README.zh-CN.md#备份本地密码库) | 每份 `SecretBox.local.v1` 文件都采用 [CryptoKit AES-GCM](https://developer.apple.com/documentation/cryptokit/aes/gcm) 和独立生成的 256 位随机密钥。版本标识也经过认证。将 Base64 恢复密钥和 JSON 文件分开私密保管，集齐两者即可读取全部条目。恢复时清除 AI 授权，保留本机限制。 |
| 服务端恢复 | 同时持有数据库及配套恢复密钥即可恢复其中的机密，请分开保管。服务器备份不包含本地钥匙串。请进行[独立恢复演练](DEPLOYMENT.zh-CN.md#备份并演练恢复)。 |

请保护设备账号，检查剪贴板历史工具的权限。评估新版本时优先使用虚构数据。API 行为见[服务端安全模型](server/README.zh-CN.md#安全模型)，贡献者请参考[测试隔离](TESTING.zh-CN.md#安全覆盖)。
