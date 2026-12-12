# 考官回放与考生评价测试材料

**当前提示词仍在调优。** 保留现有失败、首次留出结果和修正后的回归记录。

| 位置 | 内容 |
| --- | --- |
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

冻结夹具内 `expected` 只供评分和人工审阅。真实 API 仅接收 `input`。`constructed-contract-fixture` 表示构造的行为轨迹，解题工具记录来自夹具；对这些夹具的考生评价是真实模型生成。

首次留出两条工具证据存在与 actor 冲突的旧默认摘要，原输入和首次成绩保留。映射修正采用通用角色规则，复测单列记录，生产提示在首次留出后保持不变。

实际生产接口的确定性测试位于 `backend/agent/test_replay.py`、`test_assessment.py`；前端测试与组件同目录。离线导入、实验、报告与浏览器脚本集中在 `tools/agent_review`。

完整说明、成绩和启动方法见 `docs/agent-system/review`。测试仅从外部环境文件读取密钥，产物不保存鉴权头。
