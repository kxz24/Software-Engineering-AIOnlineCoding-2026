# 考官回放与考生评价测试材料

**当前提示词仍在调优。** 保留现有失败、首次留出结果和修正后的回归记录。

## 直接阅读

| 模拟考生 | 原始记录 | AI 对话与执行过程 | 实际考生评价 |
| --- | --- | --- | --- |
| Arch Lab 工程题 | [12 轮轨迹](examples/arch/trajectory.json) | [272 条调用](examples/arch/对话与执行过程.md) | [三模型结果和人工核对](examples/arch/考生评价.md) |
| 会议室占用统计 | [12 轮对话和编辑](fixtures/replays/meeting/完整对话.md) | [45 条调用](examples/meeting/对话与执行过程.md) | [三模型结果](examples/meeting/考生评价.md) |

Arch 使用开放模式，DeepSeek-V4-Pro-0813 解答，GLM-5.3 监督。调用已有工程题接口，Docker 实际运行并评分。按[题包约定](../../examples/archlab/README.md)，公开轨迹保留考生原话、保存的文件名、实际答复、调用编号与状态。题包、提交源码及包含课程材料的原始载荷留在本地。概述 JSON 通过调用编号与轨迹关联。两题均为已参与调试的案例，泛化评估需另选新题。

## 材料目录

| 位置 | 内容 |
| --- | --- |
| `fixtures/replays/meeting` | 模拟考生 12 轮请求、3 次编辑、真实模型调用、工作区和三模型输出 |
| `results/prose` | 长对话各版实测和概述对照，压缩文件保留失败与重试 |
| `results/assessment/dev-v9-independent` | 总评、分点及复核的调试结果 |
| `results/assessment/holdout-v9-regression` | 旧留出集回归 |
| `results/assessment/dev-v91-qwen-thinking` | Qwen 开启推理的 7 条调试对照 |
| `results/assessment/dev-v92-actors`、`holdout-v92-regression` | Qwen 分角色输入的调试和历史留出回归 |
| `results/browser-v9` | 结算界面、证据跳转、移动端验收 |
| `fixtures/replays` | 完整调用 gzip、轻量回放索引、来源哈希、Demo 概述和评价缓存 |
| `fixtures/assessment/dev` | 7 条评价调试输入与预期标签，含 4 条真实 Arch/FTP 轨迹、3 条构造协作轨迹 |
| `fixtures/assessment/holdout` | 5 条跨领域构造留出轨迹，未用于提示调优 |
| `fixtures/assessment/manifest.json` | 冻结数据哈希 |
| `fixtures/assessment/prompt-freeze.json` | 首次留出测试前冻结的提示和管线哈希 |
| `results/assessment/dev-v1*` 至 `dev-v5*` | DeepSeek 调试全过程，失败与重试全部保留 |
| `results/assessment/dev-final-qwen-glm` | 相同提示与数据的 Qwen、GLM 调试集实测 |
| `results/assessment/holdout-final-three-models` | 三模型首次留出结果 |
| `results/assessment/mapper-regression-deepseek` | 工具/系统标签修正后的两条回归，含变换后输入；不计作盲测 |
| `results/replay/development` | 概述生成早期失败的原始请求与输出 |
| `results/browser` | 无头浏览器交互检查与核心界面截图 |
| `results/checks` | 自动检查摘要；本机详细日志由 Git 忽略 |

冻结夹具内 `expected` 只供评分和人工审阅。真实 API 仅接收从 `input` 提取的材料。`constructed-contract-fixture` 表示构造的行为轨迹，解题工具记录来自夹具；对这些夹具的考生评价是真实模型生成。

首次留出两条工具证据存在与 actor 冲突的旧默认摘要，原输入和首次成绩保留。映射修正采用通用角色规则，复测单列记录，后续版本重新冻结，重复使用的留出数据只计回归。

实际生产接口的确定性测试位于 `backend/agent/test_replay.py`、`test_assessment.py`；前端测试与组件同目录。离线导入、实验、报告与浏览器脚本集中在 `tools/agent_review`。

完整说明、成绩和启动方法见 `docs/agent-system/review`。测试仅从外部环境文件读取密钥，产物不保存鉴权头。

含课程讲义的工程题原始交互只保存在本地 `tmp/agent-review/local-*`。生成与登记方式见[运行与验收](../../docs/agent-system/review/运行与验收.md)。
