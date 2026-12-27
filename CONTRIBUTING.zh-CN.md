[English](CONTRIBUTING.md) · **简体中文**

# 参与 SecretBox

从你要改进的行为入手。欢迎修复缺陷、改进无障碍体验、完善翻译或补充虚构的捕获样例。涉及存储、平台支持或信任模型调整时，请在[功能提案](https://github.com/Linpengwei/SecretBox/issues/new?template=feature_request.yml)中描述使用场景和迁移路径。当前优先级见[路线图](ROADMAP.zh-CN.md)。敏感问题按[安全指引](SECURITY.zh-CN.md)报告。

讨论和评审时请遵守[社区行为准则](CODE_OF_CONDUCT.zh-CN.md)。

## 第一次贡献

1. Fork 项目，从 `main` 创建分支。使用虚构数据复现问题，记录预期表现。
2. 从下表找到相关模块。修复缺陷或权限问题时，补充能复现问题的回归用例。测试只用一次性密码库。
3. 让改动集中且完整。配对指南含义有变化时同步更新中英文，错别字只改所在版本。
4. 按[受影响的行为选择验证](TESTING.zh-CN.md#选择本地检查)。检查 `git diff --check` 和暂存差异，排除临时产物和用户数据。
5. 提交 Pull Request，说明用户影响、已运行的检查、结果和遗漏项。涉及存储或协议变更时说明兼容性、备份与恢复方式。

| 方向 | 从哪里入手 |
| --- | --- |
| macOS 与 iOS | 在 Xcode 中打开 `SecretBox/SecretBox.xcodeproj`。将 Swift 文件放入对应的源码或测试目录。变更资源时请[核对应用打包内容](TESTING.zh-CN.md#apple-平台)。 |
| 粘贴解析 | 从 `CaptureParser.swift` 和 `server/app/ai.py` 开始。虚构样例写入[共享语料的源数据](TESTING.zh-CN.md#安全覆盖)。 |
| 服务端或控制台 | 参考[本地运行](server/README.zh-CN.md#本地运行)、`server/app/` 和 `server/tests/`。控制台在 `app/static/dashboard.html`。 |
| 安装部署 | 查看[部署指南](DEPLOYMENT.zh-CN.md)、`scripts/secretbox`、`server/app/manage.py` 与 `scripts/test-deployment.py`，使用解压后的安装包验证。 |
| 代理集成 | 查看 [MCP 工具](mcp-server/README.zh-CN.md) 和 `mcp-server/` 下的测试。使用模拟条目及私有剪贴板。 |

不要提交或公开真实密码库数据，包括失败测试、截图和 issue 附件。改动访问权限时，测试应同时证明允许的操作能完成、未授权的内容保持不可见。按需覆盖令牌无效、缺少授权或持久化失败等拒绝路径。外部工具暂时不可用时，记录限制，继续完成能独立运行的检查。

## 许可

提交贡献即授予项目在 [AGPL-3.0-only 与商业许可](README.zh-CN.md#许可)下发布该贡献的权利。请确保你有权按这些条款贡献相关内容。
