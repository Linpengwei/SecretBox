[English](README.md) · **简体中文**

# SecretBox 服务端

可选的单人 FastAPI 服务提供**独立的** SQLite 密码库、需要认证的控制台、审计收集与按需启用的 AI。服务器可以解密条目。首次私有部署推荐 [Docker Compose](../DEPLOYMENT.zh-CN.md)。已有安装请先看[升级与回滚](../DEPLOYMENT.zh-CN.md#升级与回滚)。应用可以独立使用本地库。

## 本地运行

从仓库根目录开始，使用 Python 3.10+ 及锁文件提供二进制包的平台。以下命令与容器使用相同的托管存储方式。

```sh
cd server
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements.lock
python -m pip check
python -m app.manage serve
```

首次启动会创建 `~/.local/share/secretbox/{data,keys}`。如需自定义路径，请在启动前设置 `SECRETBOX_HOME`，所有管理命令都使用同一个值。另开私密终端，在 `server/` 中运行 `.venv/bin/python -m app.manage token`。将令牌填入[控制台](http://127.0.0.1:8000/dashboard)或应用的 **Settings → Optional server**。不要把令牌写入 URL、命令行参数、issue 或聊天。可用 `serve --port 8800` 指定其他回环端口。

### 原生部署备份与恢复

使用前面的 Python 环境。在两个已存在的私密目录中选择**新文件名**，将数据库快照与恢复密钥分开保管。下方子 Shell 限制文件权限并拒绝覆盖已有文件。

```sh
(
  set -euC
  umask 077
  python -m app.manage backup > "$HOME/private-backup/vault.db"
  python -m app.manage export-keys > "$HOME/private-recovery/vault.keys.json"
)
```

演练恢复时使用全新目录，确认还原成功后再切换。恢复会生成新访问令牌。请在私密终端用 `SECRETBOX_HOME="$HOME/secretbox-rehearsal" python -m app.manage token` 取回新令牌。

```sh
(
  set -e
  export SECRETBOX_HOME="$HOME/secretbox-rehearsal"
  cat "$HOME/private-recovery/vault.keys.json" "$HOME/private-backup/vault.db" | python -m app.manage restore
  python -m app.manage serve --port 8800
)
```

执行 `python -m app.manage rotate-tokens` 后重启服务即可撤销两个旧令牌。重新连接客户端并更新 MCP 审计令牌文件。轮换访问令牌不会更改两把存储密钥。

## 配置

托管模式会创建并验证配对的数据库和密钥，拒绝混用手动数据库、密钥、令牌和开发设置。不要编辑 `keys/instance.json`，也不要将它放进仓库。

**迁移已有手动配置的密码库**时，先停旧服务并创建一致性备份。将 `DATABASE_URL` 指向受保护的副本。保留两把原始存储密钥，另行提供独立的所有者令牌。从 `server/` 运行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers`。启动时会自动迁移。验证副本无误后再切换。回滚需同时使用原始数据库、原密钥和旧版本。只有 SQLite 提供内置迁移与恢复流程。

| 手动设置 | 用途 |
| --- | --- |
| `DATABASE_URL` | 指定 SQLite 地址，例如 `sqlite:////absolute/path/vault.db`。手动模式缺省使用进程工作目录下的 `./secretbox.db`。 |
| `ENCRYPTION_KEY`、`FINGERPRINT_KEY` | Fernet 密钥与独立随机 HMAC 密钥。丢失任意一把都可能导致无法启动或恢复。非开发环境拒绝公开默认值。 |
| `SECRETBOX_API_TOKEN` | 所有者凭据。建议用 `secrets.token_urlsafe(32)` 生成。 |
| `SECRETBOX_AUDIT_TOKEN` | 可选、独立且仅允许追加的凭据。两种令牌都至少要有 32 个不含空格的可打印 ASCII 字符。 |
| `SECRETBOX_CORS_ORIGINS` | 可选，逗号分隔的完整源地址。默认同源，拒绝通配符。 |
| `AI_TIMEOUT_SECONDS` | 请求提供商的超时秒数，处理条目时默认 20 秒。 |

每个令牌或存储密钥都可通过环境变量直接提供，或用对应的 `_FILE` 变量指定私密文件。两种方式只能选一种，优先使用文件。`SECRETBOX_DEV=1` 会启用公开开发密钥，并可能关闭认证。仅限回环地址和全新的一次性测试数据库。Apple 应用会检查已认证的所有者会话。测试以外请保留请求限流。

## API

访问数据接口时仅发送一个 `Authorization: Bearer <所有者令牌>` 请求头。请求格式见受保护的 `/openapi.json`。公开路由仅包含空白控制台外壳、根地址跳转和 `/health`、`/ready` 探针。访问受保护接口缺少授权时返回 `401`。请求体最大 1 MiB。

| 路由 | 行为 |
| --- | --- |
| `GET /api/session` | 验证权限，不加载密码库内容 |
| `GET /api/records?include_strength=false` | 返回有效条目元数据，不含密码、隐藏值与种子。默认强度分析会在服务端解密密码。 |
| `POST /api/records`、`GET /api/records/{id}`、`PUT /api/records/{id}` | 创建、打开或更新条目，响应可能包含已解密的值。更新时省略 `totp` 可保留原种子，设置 `remove_totp` 可清除。 |
| `PUT /api/records/{id}/permissions` | 所有者替换整套权限，包括只读状态，响应为元数据。 |
| `DELETE /api/records/{id}` | 移入回收站。写入或删除只读条目返回 `409`。 |
| `GET /api/trash`、`POST /api/trash/{id}/restore` | 列出已删除条目的标识、名称和时间，或恢复条目。备份包含回收站。 |
| `POST /api/search` | 发送 `query`，建议指定 `include_secrets: false`。为兼容原有所有者 API，默认会返回完整结果。上限可选 1–20。 |
| `GET /api/dashboard/{overview,security,organization}` | 有效条目概览、风险和整理报告 |
| `GET /api/audit`、`GET /api/audit/stats`、`POST /api/audit` | 读取、统计和追加。独立审计令牌只允许 POST，接收成功返回 `202`。 |
| `GET/PUT/DELETE /api/provider`、`GET /api/ai/status` | 配置、检查或移除整台服务器的提供商，响应不含 API 密钥。 |
| `POST /ai/v1/chat/completions` | 仅所有者可调用的非流式聊天转发，使用配置的模型转发提交的消息。 |

存储时优先使用结构化的 `primary_secret`、`fields` 和 `totp`。兼容接口 `pasted_text` 面向单个主秘密。多项凭据请参照 Apple 客户端，显式将其他秘密放入标记 `hidden: true` 的字段。保留原件直到核对保存结果。

结构化更新保留省略的元数据和凭据。提交 `fields` 时会替换完整列表。新的 `pasted_text` 会触发重新解析，可能替换原有元数据和字段。只想轮换密码时，仅提交 `primary_secret`。若已保留 TOTP，可在更新时显式指定 `remove_primary_secret: true` 清除密码，此时请省略 `primary_secret` 和 `pasted_text`。

检索先按原始 UTF-8 字节匹配密码指纹，包括首尾空格。未命中且查询不超过 4,096 个字符时，再匹配可见元数据。本地排序优先考虑完整标题。若多条服务的相关性相同，`本地` 和 `localhost` 等环境词可以帮助区分。仅凭这些别名不会返回无关条目。

## 安全模型

在 **AI gateway → Remove provider** 可停止向提供商发起新请求。同时请到提供商处撤销密钥。移除配置无法撤回已发出的请求或让备份中的密钥失效。

- 服务端是受信任端点，会接收明文密钥，包括精确查询的密码。密码、隐藏字段值、提供商密钥及 TOTP 种子加密存储。校验哈希和带密钥的指纹只留在服务端。服务端不生成 TOTP 验证码。标题、备注、非隐藏字段、权限与审计详情在 SQLite 中可读。请保护备份。
- 精确匹配使用 HMAC 指纹。元数据也无匹配时返回空列表。疑似凭据的查询仅在服务器本地排序。审计不记录查询原文。
- 默认关闭条目整理和重排。必须已配置提供商、请求设置 `allow_ai: true`，且该条目或所有候选条目都授权共享元数据。脱敏后的名称、备注、标签及允许的字段可能发送至提供商。排序可能发送查询。排除粘贴原文、来源摘录和隐藏字段。脱敏只能尽力而为。**直接聊天**是独立的转发接口，不清洗调用方消息。
- 公网提供商使用 HTTPS。可信内网或回环地址的模型端点可使用 HTTP。上游验证拒绝内嵌凭据、云元数据地址与跳转。主机还应限制网络出站范围。
- 隐藏密钥与设备再次认证由客户端执行。持有所有者令牌即可读取条目并修改权限。当前不提供用户账号或租户隔离。审计标签由客户端自报，不能证明实际操作者。请保持私有部署。详见[安全与隐私](../SECURITY.zh-CN.md)。

## 开发

一次性数据库与浏览器验证见[测试指南](../TESTING.zh-CN.md)。直接运行时依赖固定在 `requirements-runtime.txt`。在此目录按 `requirements.lock` 文件头的命令重新生成并审查锁文件。验证 CI 覆盖的两个 Python 版本以及[解压后的安装包](../TESTING.zh-CN.md#部署验证)。`requirements.txt` 额外安装的 pytest 仅供开发使用。
