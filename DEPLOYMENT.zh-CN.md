[English](DEPLOYMENT.md) · **简体中文**

# 部署私有 SecretBox 服务

Apple 客户端可以独立使用。需要独立的服务器密码库、管理面板或集中审计时，再安装服务端。**服务器持有解密密钥，也能收到搜索词，包括用于精确查找的密码。持有所有者令牌的人可以读取全部秘密。** 只在可信的单人管理环境中使用，不要直接暴露到公网。当前尚无多用户隔离和端到端加密同步。

**已有用户**请在执行 `up` 前阅读[旧版迁移](#迁移旧版服务)。新 Compose 使用命名卷，升级后看到空库时，先检查项目名和数据位置。

## 全新安装

需要 Bash、本机运行 Linux 容器的 Docker 引擎和 [Compose 2.20 以上版本](https://docs.docker.com/compose/how-tos/multiple-compose-files/include/)。`doctor` 和 `up` 会检查 Docker Engine 是否为 28 或更高版本，因为[旧版可能向局域网公开回环端口](https://docs.docker.com/engine/network/port-publishing/)。升级期间仍可备份和停机。首次构建会下载按摘要固定的 Python 镜像和经过哈希校验的依赖包。主机无需安装 Python。

从已审查的源码目录或[校验过的服务端安装包](#校验服务端安装包)根目录运行以下命令。

```sh
./scripts/secretbox doctor
./scripts/secretbox up
./scripts/secretbox status
```

`up` 会等待数据库就绪。打开[本地管理页](http://127.0.0.1:8000/dashboard)，在**私密终端**执行 `./scripts/secretbox token`，将取得的所有者令牌填入登录框。不要把令牌写入录屏、智能体会话、网址或 shell 跟踪日志。也可以用 `./scripts/secretbox token /private/path/owner.token` 写入仅当前用户可读写的新文件。页面只在内存中保存令牌。用完主动退出，空闲 15 分钟后也会自动退出。

1. 在 Apple 客户端通过设备身份验证，进入 **Settings → Optional server**，填写服务地址和所有者令牌。运行服务的 Mac 使用 `http://127.0.0.1:8000`。客户端验证访问权限后，才把地址和令牌一起存入钥匙串。
2. 核对条目列表上方的服务器地址。在 Quick Capture 里输入示例 `service=Demo username=sample password=ExampleOnly!7`。刷新管理页 **Records & permissions**，应该能看到条目但看不到密码。
3. 在设置里断开连接即可移除已保存的连接并返回本机库。切换密码库不会搬运条目。MCP 只读取 Mac 的本机库。

在 iPhone 上，localhost 指向手机自己。远程连接需要可信的 HTTPS 服务地址，不能带路径或内嵌凭据。建议将后端保持在回环地址，通过私有网络访问并单独配置 TLS。本安装包不配置公网反向代理。从 Mac 管理远程主机时，可以通过 `ssh -N -L 127.0.0.1:8800:127.0.0.1:8000 user@host` 建立本地端口转发，在隧道存续期间访问 `http://127.0.0.1:8800`。

### 校验服务端安装包

在 [GitHub Releases](https://github.com/Linpengwei/SecretBox/releases) 的 **Assets** 中下载 `secretbox-server-<标签>.tar.gz` 和对应的 `.sha256`，放进新的目录。标签包含开头的 `v`。旧版 `v1.0-beta6` 只有 Mac 客户端。自行打包时，在仓库根目录运行 `python3 scripts/package-server.py --version dev`，进入 `artifacts/`，将下方标签设为 `tag=dev`。

在下载目录中执行以下命令，把示例标签换成实际版本。macOS 请把 `sha256sum` 换成 `shasum -a 256`。校验失败时停止安装。校验和可检测文件损坏，还可以通过[构建来源证明](https://github.com/Linpengwei/SecretBox/blob/main/RELEASING.zh-CN.md#校验下载文件)核对来源和工作流。

```sh
tag=v1.0-beta7
kit="secretbox-server-$tag"
sha256sum -c "$kit.tar.gz.sha256" &&
tar -xzf "$kit.tar.gz" &&
cd "$kit" &&
./scripts/secretbox doctor
```

全新安装时，检查通过后运行 `./scripts/secretbox up`。安装包包含命令行工具、中英文部署文档、Compose 配置、公开服务端源码和锁定的构建依赖清单。Docker 首次构建需要联网。请保留解压目录，后续管理服务时会用到。已有安装请按[升级与回滚](#升级与回滚)操作。

## 运维与恢复

Compose 默认使用项目名 `secretbox` 和地址 `127.0.0.1:8000`。需要另一个独立实例时，在第一条命令前导出下面两个变量，并在之后管理这个实例时使用相同的值。不同实例拥有独立的凭据。

```sh
export COMPOSE_PROJECT_NAME=secretbox_lab
export SECRETBOX_PORT=8801
```

| `./scripts/secretbox` 后的命令 | 作用 |
| --- | --- |
| `up` | 构建或更新，构建完成后等待就绪，最长 120 秒 |
| `status` / `logs` | 查看容器状态或最近 100 行日志 |
| `down` | 停止并移除容器，保留两个数据卷 |
| `audit-token /private/path/mcp.token` | 为 MCP 写入独立的审计令牌，只允许追加审计事件 |
| `rotate-tokens` | 更新两种令牌并重启。需要重新登录、重新连接客户端、更新审计令牌文件。加密密钥不变 |
| `backup NEW_FILE` | 在线生成一致的 SQLite 快照 |
| `export-keys NEW_FILE` | 导出两项恢复密钥，不包含访问令牌 |

`data` 卷保存 `/var/lib/secretbox/data/secretbox.db`。`keys` 卷保存 `/var/lib/secretbox/keys/instance.json`。缺失一方或无法匹配时服务会拒绝启动。不要删除任一卷，也不要执行 `down -v` 或清理仍在使用的数据卷。Docker 管理员可以读取两个卷。API 以 UID 10001 运行，根文件系统只读，已移除额外 Linux 能力。

### 备份并演练恢复

将快照和恢复密钥分别存放在不同的受保护介质上。快照中的元数据、备注和审计记录可能明文可见，两份文件都需要保密。示例假定受保护的恢复盘已挂载在 `/Volumes/Recovery`，请根据本机情况替换。

```sh
umask 077
mkdir -p "$HOME/SecretBox-backups"
./scripts/secretbox backup "$HOME/SecretBox-backups/before-upgrade.db"
./scripts/secretbox export-keys /Volumes/Recovery/secretbox.keys.json
```

每次备份使用新文件名，工具拒绝覆盖已有文件。每个实例都应保留已验证的密钥导出。运行中请使用在线备份命令，直接复制 SQLite 文件可能遗漏最近的写入。

在**全新项目首次执行 `up` 之前**恢复。示例使用子 shell，退出后会回到原项目设置。每次演练请换用未占用的项目名和端口。

```sh
(
  set -e
  export COMPOSE_PROJECT_NAME=secretbox_recovery
  export SECRETBOX_PORT=8802
  ./scripts/secretbox restore "$HOME/SecretBox-backups/before-upgrade.db" /Volumes/Recovery/secretbox.keys.json
  ./scripts/secretbox up
  ./scripts/secretbox token
)
```

打开 `http://127.0.0.1:8802/dashboard`，核对列表，并通过客户端检查已知测试条目、隐藏值、权限和验证码生成。恢复时会验证数据库完整性和密钥，并签发新的访问令牌。用恢复项目的变量执行 `down` 可以停止恢复实例并保留数据。妥善保护恢复副本。没有匹配的两项密钥，单靠数据库快照无法恢复。

**误删服务器条目**时，在 **Records & permissions → Trash** 中恢复。回收站条目会一直保留，也会进入备份。客户端本地删除为永久操作，服务器备份不覆盖本机库。

## 升级与回滚

1. 记录版本、项目名和端口。创建快照，按需导出密钥，并演练恢复。保留旧版源码或安装包。
2. 在旧版目录运行 `./scripts/secretbox down`。进入新版本目录，使用**相同**的项目名和端口，执行 `./scripts/secretbox up`。启动时会验证原密码库，并在事务中迁移支持的 SQLite 结构。
3. 检查 `/ready`，登录后核对已知条目。如果升级失败，保留原卷和日志。用旧版程序、升级前快照和密钥，在**新项目**里恢复。验证副本后再切换客户端。避免让旧版程序直接打开升级后的数据库。快照之后的写入需要另行核对。

## 迁移旧版服务

过去的 Compose 将 `server/data/secretbox.db` 挂载进容器，并使用公开的开发密钥。先用旧版 Compose 文件停止原服务，保留原始数据、配置和对应密钥。仅在副本上操作。在旧主机上使用 SQLite 命令行和全新的私有目录，替换示例中的源路径。

```sh
umask 077
mkdir -m 700 "$HOME/secretbox-migration"
cd "$HOME/secretbox-migration"
sqlite3 -readonly /path/to/old/server/data/secretbox.db ".backup legacy.db"
```

进入新安装包根目录，使用独立的空项目。导入器只接受原版 Compose 默认密钥，会用新生成的密钥重新加密临时副本。

```sh
export COMPOSE_PROJECT_NAME=secretbox_migrated
export SECRETBOX_PORT=8803
./scripts/secretbox import-legacy "$HOME/secretbox-migration/legacy.db"
./scripts/secretbox up
./scripts/secretbox token
```

确认条目和权限后，备份新密码库并导出**新密钥**。曾使用公开默认密钥保护的真实凭据应尽快轮换。如果旧服务用过自定义密钥，请按照[手动配置](https://github.com/Linpengwei/SecretBox/blob/main/server/README.zh-CN.md#配置)使用数据库私有副本和两项原始密钥，不能用新密钥替代。旧客户端不支持所有者令牌，无法直接连接新服务。

## 故障排查

| 现象 | 检查方法 |
| --- | --- |
| Docker 不可用或 `include` 报错 | 执行 `docker compose version` 和 `./scripts/secretbox doctor`，启动带新版 Compose 插件的本地引擎。 |
| 端口被占用 | 在 `up` 前设置未占用的 `SECRETBOX_PORT`，核对输出的管理页地址。 |
| 启动失败 | 查看 `status` 和 `logs`。`GET /health` 检查进程，`GET /ready` 检查数据库。排障时保留两个卷。 |
| 看见空库 | 检查 `COMPOSE_PROJECT_NAME`、Docker 上下文、原来的挂载目录和客户端当前密码库。 |
| HTTP 401 | 使用当前项目最新的**所有者**令牌。审计令牌只允许调用 `POST /api/audit`。 |
| 恢复被拒绝 | 核对密钥导出、完整的独立 SQLite 快照和空目标。带 `-wal` 或 `-journal` 附属文件的原始副本不能直接导入。 |

部署方案参考 [Immich 按版本提供 Compose 安装文件](https://docs.immich.app/install/docker-compose/)和 [Vaultwarden 的在线 SQLite 备份建议](https://github.com/dani-garcia/vaultwarden/wiki/Backing-up-your-vault)。[源码仓库](https://github.com/Linpengwei/SecretBox)另有原生启动、API、测试和开源路线图说明。
