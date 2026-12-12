# Agent 系统文档

## 设计与部署

| 文档 | 内容 |
| --- | --- |
| [agent系统部分说明.md](agent系统部分说明.md) | 权限模式、执行与监督流程、单元测试和集成测试 |
| [考官结算与三级回放](review/README.md) | 考生评价、调用回放、过程指标与实测材料；提示词待调优 |
| [实现与配置](../../agent/README.md) | 后端模块、接口、模型配置与工程题 harness |
| [部署与 Agent 启用](deployment/DEPLOYMENT.md) | 项目依赖服务、Compose 启动和工程题 AI 开关 |

## 测试材料

| 入口 | 内容 |
| --- | --- |
| [代码测试](../../backend/agent/) | `tests.py` 与 `test_*.py`：权限、监督、执行、写回和回答交付 |
| [行为评测](../../tests/agent_behavior/README.md) | 误拒／漏放用例、调试集与验证集、重放工具 |
| [结果简报](../../tests/agent_behavior/RESULTS.md) | 监督模型对照与 Arch / FTP 联测结果 |
| [原始交互记录](../../tests/agent_behavior/transcripts/README.md) | 用户对话、编码模型、监督模型及工具调用 |
| [前端交互记录](../../tests/agent_behavior/frontend/RESULTS.md) | 页面流程、截图与已发现的问题 |

## 历史记录

以下按实验发生日期归档，保留当时的对话、模型配置和结果。

| 日期 | 记录 |
| --- | --- |
| 2026-11-26 | [按需辅导真实对话与回归节选](history/2026-11-26-按需辅导对话.md) |
| 2026-11-26 至 27 | [Arch 开放／受限双模式对话](history/2026-11-26至27-Arch双模式对话.txt) |
| 2026-11-27 至 12-02 | [工程题 harness 集成实验与问题复查](history/2026-11-27至12-02-harness实验.md) |
