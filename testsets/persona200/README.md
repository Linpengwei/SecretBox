# 200 个合成凭据使用场景

这套场景验证 FastAPI 的粘贴兼容接口、存储和检索。测试通过 TestClient 将所有条目写入同一个一次性 SQLite 数据库，再在完整库中逐项检索。测试不需要登录 AI 客户端，也不调用外部模型。

## 复现

按照[测试指南](../../TESTING.zh-CN.md)安装 Python 依赖，从仓库根目录运行。

```sh
python3 server/scripts/run_persona_suite.py
```

执行器会打印临时报告目录。可以通过 `--out-dir DIR` 指定输出位置。默认自动清理数据库。仅在需要保留合成库时指定 `--db NEW_PATH`，已有文件和符号链接会被拒绝。`./scripts/test.sh --python` 和 CI 使用同一套[质量下限](floors.json)。

## 如何读报告

[汇总和失败明细](report.md)与[逐条结果](results_200.json)基于仓库内的[固定场景](scenarios_200.json)。重复实验使用同一批数据，结果不能代表任意用户输入。性能测量请看本机报告。

| 指标 | 含义 |
| --- | --- |
| `paste_parse` | 移除预填答案后，首次粘贴即成功入库且主秘密与预期逐字一致 |
| `create` | 首次提交成功，或接口返回 400 后手动补填成功 |
| `secret_roundtrip` | 创建响应中的主秘密与预期一致 |
| `exact_search` | 用预期原值查询，按指纹精确匹配到目标 ID。语义匹配不能代替精确命中 |
| `template_type` | 匹配原始场景标签，服务端无具体分类时按 `custom` 计算 |
| `semantic_search` | 使用场景作者提供的自然语言问题，在指定排名内找到目标 |

跨语言别名、同名服务和只有泛称的查询仍可能失败。[共享录入语料](../capture_golden.json)对部分模板标签有人工复核，并额外覆盖误报、脱敏与多秘密粘贴。两套指标分母和标签不同。

确认行为变更后，用以下命令更新仓库快照。`--snapshot` 排除本机路径、耗时、随机 ID 和时间戳。审查具体退化案例以及分组变化。确认稳定改进后上调下限，保留已有下限作为回归要求。

```sh
python3 server/scripts/run_persona_suite.py --snapshot --out-dir testsets/persona200
```

## 样本来源

| 人群 | 条数 | 生成器 | 特征 |
| --- | ---: | --- | --- |
| 专业 SRE | 40 | Claude | Redis、数据库、Kafka、S3 与访问密钥 |
| 开发工程师 | 30 | Claude | 环境变量、连接串、不同部署环境 |
| 产品经理 | 30 | Codex | 后台账号、BI 只读库和完整句检索 |
| 设计师 | 35 | Codex | 设计工具、字体授权码和素材桶 |
| 电脑新手 | 40 | OpenCode | 口语、中文、符号和记忆片段 |
| 行政与财务 | 25 | OpenCode | 报销、考勤和办公设备 |

仅在维护数据集时需要查看 `prompts/`、`raw/` 和 `validate_merge.py`。`generate.sh` 会调用外部 CLI，可能产生费用。只允许使用虚构数据。维护既有基线时不要用重新生成的整批数据替换已有样本。新增解析边界优先写入 [capture_edge_cases.json](../capture_edge_cases.json)，再按[录入与检索](../../TESTING.zh-CN.md#录入与检索)重新生成共享语料。
