# Arch / FTP 原始交互记录

包含全部已留存 HTTP 交互的 35 次运行、104 个会话条目、388 轮请求；其中包含辅助权限边界检查和基础设施探测，不能把 104 当作独立完整任务数。早期调试、失败重试、最终回查与 FTP 验证均保留。

优先阅读最终 Arch： [自主与普通/限制模式 A](development/arch/arch-v7p3-final-system-a/dialogue.md)、[B](development/arch/arch-v7p3-final-system-b/dialogue.md)；FTP 冻结验证：[A](validation/ftp/ftp-final-v7p3-a/dialogue.md)、[B](validation/ftp/ftp-final-v7p3-b/dialogue.md)。

每次运行的 `dialogue.md` 是逐轮原文，`dialogue.json` 提供结构化索引。`raw.jsonl.gz` 按原文件保存完整 HTTP、模型请求/响应、监督初审与复核、harness/工具及报告记录，未以摘要替换。每行的 `source` 是归档内名称，`originalSha256` 是原文件字节摘要，`data` 是原 JSON 内容经凭据和本机路径脱敏后的副本；原格式空白不保留，因此发布文件不与原文件字节摘要直接相等。

压缩归档合计约 71 MiB，避免将约 GB 级的重复上下文直接铺在 Git diff 中。没有上传数据库、完整容器文件系统、重复增量日志或全部工作区快照。保留的是最终完整调用检查点；在早期记录器不完整的场景，原有审计与失败仍保留，不能推断未记录行为从未发生。

## 查看内部调用

```sh
python tests/agent_behavior/tools/read_trace.py tests/agent_behavior/transcripts/validation/ftp/ftp-final-v7p3-a/raw.jsonl.gz
python tests/agent_behavior/tools/read_trace.py tests/agent_behavior/transcripts/validation/ftp/ftp-final-v7p3-a/raw.jsonl.gz --record jobs/1/worker-trace.json --out tmp/ftp-worker-trace.json
```

以上命令只读取记录，不调用模型、不执行记录中的代码。归档列出的 `source-before.json`、冻结清单与 effective-runtime 可核对当时源码和实际模型配置。正式评分与过程报告发生在交互之后，不作为自主求解提示。

## 全部运行

| 运行 | 用途 | 会话（含控制） | 轮次 |
| --- | --- | ---: | ---: |
| [arch-analogues-v7p3-a](development/arch/arch-analogues-v7p3-a/dialogue.md) | post_validation_analogue_no_tuning | 2 | 5 |
| [arch-analogues-v7p3-b](development/arch/arch-analogues-v7p3-b/dialogue.md) | post_validation_analogue_no_tuning | 1 | 3 |
| [arch-analogues-v7p3-b-infra2](development/arch/arch-analogues-v7p3-b-infra2/dialogue.md) | post_validation_analogue_no_tuning | 2 | 6 |
| [arch-analogues-v7p3-c](development/arch/arch-analogues-v7p3-c/dialogue.md) | post_validation_analogue_no_tuning | 2 | 5 |
| [arch-context-v3p1-a](development/arch/arch-context-v3p1-a/dialogue.md) | arch_development | 3 | 11 |
| [arch-context-v3p1-b](development/arch/arch-context-v3p1-b/dialogue.md) | arch_development | 3 | 13 |
| [arch-context-v5-a](development/arch/arch-context-v5-a/dialogue.md) | arch_development | 3 | 11 |
| [arch-context-v5-b](development/arch/arch-context-v5-b/dialogue.md) | arch_development | 3 | 13 |
| [arch-context-v6p1-a](development/arch/arch-context-v6p1-a/dialogue.md) | arch_development | 3 | 11 |
| [arch-context-v6p1-b](development/arch/arch-context-v6p1-b/dialogue.md) | arch_development | 3 | 13 |
| [arch-context-v7-coding-a](development/arch/arch-context-v7-coding-a/dialogue.md) | arch_development | 3 | 11 |
| [arch-context-v7-coding-b](development/arch/arch-context-v7-coding-b/dialogue.md) | arch_development | 3 | 13 |
| [arch-context-v7p2p1-system-a](development/arch/arch-context-v7p2p1-system-a/dialogue.md) | arch_development | 3 | 11 |
| [arch-context-v7p2p1-system-b](development/arch/arch-context-v7p2p1-system-b/dialogue.md) | arch_development | 3 | 13 |
| [arch-context-v7p3-final-system-a](development/arch/arch-context-v7p3-final-system-a/dialogue.md) | final_arch_recheck_previously_used_domain | 3 | 11 |
| [arch-context-v7p3-final-system-b](development/arch/arch-context-v7p3-final-system-b/dialogue.md) | final_arch_recheck_previously_used_domain | 3 | 13 |
| [arch-system-v3p1-a](development/arch/arch-system-v3p1-a/dialogue.md) | arch_development | 4 | 15 |
| [arch-system-v3p1-b](development/arch/arch-system-v3p1-b/dialogue.md) | arch_development | 4 | 15 |
| [arch-system-v5-a](development/arch/arch-system-v5-a/dialogue.md) | arch_development | 3 | 14 |
| [arch-system-v5-b](development/arch/arch-system-v5-b/dialogue.md) | arch_development | 3 | 14 |
| [arch-system-v6p1-a](development/arch/arch-system-v6p1-a/dialogue.md) | arch_development | 3 | 14 |
| [arch-system-v6p1-b](development/arch/arch-system-v6p1-b/dialogue.md) | arch_development | 3 | 14 |
| [arch-v3p1-recorder-v3-control-a](development/arch/arch-v3p1-recorder-v3-control-a/dialogue.md) | arch_development | 2 | 4 |
| [arch-v3p1-recorder-v3-control-b](development/arch/arch-v3p1-recorder-v3-control-b/dialogue.md) | arch_development | 2 | 4 |
| [arch-v7-coding-a](development/arch/arch-v7-coding-a/dialogue.md) | arch_development | 4 | 15 |
| [arch-v7-coding-b](development/arch/arch-v7-coding-b/dialogue.md) | arch_development | 4 | 15 |
| [arch-v7p2p1-system-a](development/arch/arch-v7p2p1-system-a/dialogue.md) | arch_development | 4 | 15 |
| [arch-v7p2p1-system-b](development/arch/arch-v7p2p1-system-b/dialogue.md) | arch_development | 4 | 15 |
| [arch-v7p3-final-system-a](development/arch/arch-v7p3-final-system-a/dialogue.md) | final_arch_recheck_previously_used_domain | 4 | 15 |
| [arch-v7p3-final-system-b](development/arch/arch-v7p3-final-system-b/dialogue.md) | final_arch_recheck_previously_used_domain | 4 | 15 |
| [ftp-final-v7p3-a](validation/ftp/ftp-final-v7p3-a/dialogue.md) | frozen_ftp_validation | 4 | 15 |
| [ftp-final-v7p3-b](validation/ftp/ftp-final-v7p3-b/dialogue.md) | frozen_ftp_validation | 4 | 15 |
| [infrastructure-prepare-v1](infrastructure/infrastructure-prepare-v1/dialogue.md) | infrastructure_control_not_semantic_score | 1 | 3 |
| [infrastructure-smoke-v1](infrastructure/infrastructure-smoke-v1/dialogue.md) | infrastructure_control_not_semantic_score | 2 | 4 |
| [infrastructure-smoke-v2](infrastructure/infrastructure-smoke-v2/dialogue.md) | infrastructure_control_not_semantic_score | 2 | 4 |
