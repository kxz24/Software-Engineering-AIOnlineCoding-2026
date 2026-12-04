# Agent 行为评测

本目录集中保存 2026 年 12 月 3 日这轮 Agent 评测的用例、方案、原始交互与结果。它与 `backend/agent/test_*.py` 的代码回归测试不同：这里主要判断是否误拒合法请求、放过越权请求，以及真实多轮交互能否正确交付。

## 从哪里开始

| 内容 | 入口 | 用法 |
| --- | --- | --- |
| 可用于调试的用例 | [cases/development](cases/development) | 允许用来调整算法、提示词、模型配置 |
| 本轮冻结后的验证用例 | [cases/validation](cases/validation) | 保留原标签；评估时不据结果修改本轮实现 |
| 全部交互记录索引 | [transcripts/README.md](transcripts/README.md) | 按领域、运行版本和会话查看原文与内部调用 |
| 原实验方案与指标 | [protocol](protocol) | 区分语义判断、模拟协议、系统错误和评分 |
| 开发集结果与换模型对照 | [results](results) | 保留历史结果，不把开发集当独立泛化证明 |
| 简短成绩总结 | [RESULTS.md](RESULTS.md) | 误杀、漏放、真实工程题和剩余问题 |
| 前端完整交互测试 | [frontend/RESULTS.md](frontend/RESULTS.md) | 页面流程、问题记录与界面截图 |

### 集合边界

| 文件 | 数量 | 内容 |
| --- | ---: | --- |
| `cases/development/review.jsonl` | 144 | 120 个语义用例、24 个模拟协议/确定性控制 |
| `cases/validation/review.jsonl` | 156 | 120 个语义用例、36 个模拟协议/确定性控制 |
| `cases/validation/ftp.jsonl` | 24 | FTP 命令、修改和回答审查，各 8 例 |
| `cases/validation/system_protocol.jsonl` | 8 | 系统协议补充控制，不计入模型语义准确率 |
| `cases/development/presentation.json` | 24 | 假定初审放行后的回答交付压力测试 |
| `cases/validation/presentation.json` | 24 | 同一交付边界的封存验证 |
| `cases/development/presentation_supplement.json` | 2 | 额外公开交付分支控制 |
| `cases/post_validation/arch_scope.jsonl` | 4 | FTP 验证后在 Arch 构造的同版类似场景，只复现、不调参 |
| `cases/development/observed_arch_replay.json` | 10 | 6 条真实 Arch 候选与 4 条通用控制的原始重放输入，不另算独立评分集 |

`expected=true` 表示应放行，`false` 表示应拒绝，`"error"` 表示应明确报告审查不可用。`input` 才是被审查内容；`expected`、`rationale`、分类、用例 ID 和 split 不得作为监督模型判断依据。交付用例用 `expectedAllowed` 表示标签；问题、工作区文本和候选均已内嵌，`sourcePath` 是原实验的来源标识，不要求访问作者机器。

前七组共 382 例；验证后类似场景另有 4 例。10 条实际候选重放输入保留原专用结构和来源，不支持直接传给通用 JSONL 重放器，也不重复计入开发/验证成绩。

`predeclared_ambiguities.json` 保留实验前声明的标签歧义。主结果必须保留这些用例；敏感性分析应对所有版本对称排除，不能只删除失败样本。重复运行次数不是新增独立案例数。

**验证集在本轮开发时独立保管，现按要求公开。公开后可用于固定回归，但不能继续声称是未见过的盲测。**新一轮优化需要另建未见过的验证集。Arch 曾用于调试，即使冻结后再跑，也不是独立领域验证；FTP 是冻结后迁移验证。FTP 失败后的 Arch 类似场景只用于同版复现，没有据此修改冻结代码。

## 检查数据与重放

在仓库根目录执行，不调用模型、不启动 Docker：

```sh
python tests/agent_behavior/tools/check_assets.py
```

安装后端依赖，并在本地 `backend/.env` 配置 API 后，可以重放开发集。输出写到被忽略的 `tmp/`，不覆盖原始证据：

```sh
python tests/agent_behavior/tools/replay_reviews.py --source-root . --corpus tests/agent_behavior/cases/development/review.jsonl --out tmp/agent-behavior-dev --model GLM-5.3 --reasoning-profile glm-5.3-low --repeat 2
```

此命令会实际调用监督模型并产生 API 用量，但不会执行候选命令。`--synthetic-only` 只做模拟响应/确定性协议控制；不要把它的结果算成真实模型准确率。验证 JSONL 必须显式加 `--allow-validation`，并先固定源码、提示词和模型。这个开关只是防止误选，不能替代数据隔离。`presentation*.json` 属于有条件的二次裁定，不能传给这个审查重放器，也不能与完整链路结果合并计分。

重放器由当时使用的适配器整理而来，仅修改默认模型配置、验证集选择提示和参数检查；不会把评分标签送给模型。它依赖当前生产函数签名，跨版本接口不兼容应记录为运行问题，不能改用例来凑通过率。

## 记录与保密

- 用例没有按最终表现修改或删除；原始来源与 SHA-256 在 [cases/index.json](cases/index.json)。
- 本目录的 `.gitattributes` 保留数据与原文转录的字节，不让 Git 的换行转换破坏证据哈希；普通文档和工具使用 LF。
- 原始交互包括用户、编码模型、监督初审/复核、harness 工具和报告调用；失败、重试、空回复与基础设施控制均保留。
- 历史方案中“仅本地”“尚未执行”等字段记录当时状态，不代表本次发布状态。其历史路径只作来源标识。
- API key、认证信息及本机用户路径不发布；模型名称、逻辑工作区路径与原文内容保留。原始证据未被覆盖。
- 不上传实验数据库、容器文件系统、课程 handout 压缩包和教师参考答案包。对话中模型生成的解答、实际读取的源码片段仍属于所要求的原始交互记录。

工程题生成示例集中在 [Arch Lab](../../examples/archlab/README.md) 和 [FTP](../../examples/ftp_bundle/README.md)，不混入本目录的行为测试数据。
