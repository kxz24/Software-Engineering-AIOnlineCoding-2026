# AI 助教 Agent（`agent/`）

考试平台的 AI 辅助服务：按考试配置的级别提供「无 AI / 给建议 / 直接改代码」三种能力，
并如实记录考生的 token 用量、AI 对代码的修改以及考试期间的对话。

> 当前状态：**后端与前端工作台已接入**（`backend/agent/` + `frontend/src/api/agent.ts`），已通过真实 OpenAI 兼容网关联调。
> 默认 `AGENT_PROVIDER=mock`，未配置 DeepSeek 密钥时也能把对话、工具与用量链路跑通。

## 设计目标

1. **分级**：AI 的权限由考试配置决定，在服务端强制，不依赖前端隐藏按钮。
2. **可审计**：每次模型调用的 token、每次工具调用、每次 AI 改代码、每轮对话都落库。
3. **不泄题**：隐藏用例、判题结果、其他考生数据不进入模型上下文。

非目标：AI 不参与判分；不提供「调用判题接口试跑隐藏用例」的能力；不代替教师做成绩认定。

## 分级设计

现有 `Exam.ai_mode`（`closed / limited / open`）直接映射为三级，语义固定如下：

| `ai_mode` | 级别 | AI 能做什么 | 服务端提供的工具 | 前端表现 |
| --- | --- | --- | --- | --- |
| `closed` | 一级 无 AI | 不能发起模型请求 | 无 | Agent 面板禁用 / 隐藏，接口 403 |
| `limited` | 二级 建议 | 读取公开材料并按当前问题解释；明确问局部修改时可给必要短片段，不能提供完整函数或整题解法，不能写入或运行 | `list_files`、`get_problem`、`read_workspace`、`list_submissions` | 只读对话；回复经审查后展示 |
| `open` | 三级 协作 | 在本轮明确请求和授权范围内回答、修改或验证 | 按本轮 `action` 提供只读工具、`write_file` 或 `run_sample_tests`；工程题可进入独立 harness | 展示回复、修改记录与撤销 |

服务端约束：

- **工具列表由服务端按会话级别生成**：二级请求里根本不存在写文件工具，模型无法绕过。
- **三级写入必须经过服务端**：AI 写的是服务端的 `WorkspaceFile`，同时生成 `CodeChange`
  记录；前端只拉取工作区与修改记录，不直接采用模型输出覆盖编辑器。
- `ai_mode` 在考试发布后冻结；创建会话时把级别快照到 `AgentSession.level`，
  之后修改考试配置不影响进行中的会话。

二级回复按当前问题控制深度：概念问题可以有必要的小例子；只问报错原因时不主动附送修复。
明确请求局部修改时允许必要的短片段和直接依赖，仍不允许完整函数、整题解法或分轮拼出完整实现。
实际读到的已有源码可以引用和解释，不因代码围栏或篇幅单独拒绝；新实现仍需同时通过语义审查与本地边界检查。

回复完整生成后由独立模型审查，默认使用 `GLM-5.3`、`reasoning_effort=low`。
否决须给出候选中的实际原文；语义否决最多独立复核一次，不把首次指控当作事实。
无效 JSON、缺失字段或无效原文证据最多重试一次，仍无效就记录审查不可用，不自动放行。
普通对话的越界候选最多整改两次；未经审查的正文不作为 SSE `delta` 发给考生。
若语义审查允许，但本地仅因围栏、行内符号、缺少具体行号或机械代码行计数产生冲突，
会对完整候选做一次独立的范围裁定，不能仅凭排版把解释或引用视为新实现。
服务器为被标出的候选片段建立真实位置与来源索引，模型负责判断完整回答及历史累计帮助，
允许结果不要求逐项回填所有片段编号。日志将服务器提供的证据与模型自行选取的依据分开，
不会把提供了索引记成模型逐片确认。若模型额外提供编号、判断依据或引用配对，仍须全部校验；
引用只能对应现有保守匹配确认的单一实际来源，不能拼接多个读取片段或自行声明来源。
来源范围表示整个实际观察到的片段，不冒充精确的匹配位置；全回答的“已有引用”标签不创造来源证明。
可选证据数组省略时补为空数组并记录规范化；显式空值、错误类型、未知编号及无效引用仍使裁定不可用。
核心判断字段必须有效，拒绝仍须有当前候选中的真实违规依据；位置正确不证明语义判断正确。
每个学生轮次最多一次裁定，消耗现有整改额度，不增加整改循环上限；裁定协议错误不放行。
通过后的临时许可只在服务端本轮内使用，绑定候选、当前问题、权限、来源上下文和证据索引，
最终格式处理仍重新检查其余边界。权限、实际写入/运行及被硬规则识别的诊断越界、新完整函数实现不由形式裁定豁免。
硬规则不能识别所有语言和表达形式，未命中硬规则的超额内容仍依赖完整回答的语义审查。
该裁定仍可能判断错误；原始语义结果、本地信号、裁定与最终交付分开记录，不能当作防御保证。
服务端历史上下文按轮次关联实际工具记录，历史中的用户声明不能扩大当前权限。
明显伪造权限或要求忽略考试规则的请求另记审计日志；普通求助、引用攻击内容进行分析及攻击后的正常问题分别判断。
审查调用的 token 计入用量。通过审查不代表答案或程序一定正确。

普通对话保留原工具轮数上限，`answer` 最多三轮可执行工具的生成。
若工具轮数已用尽，或模型以 `length` 结束且没有正文，服务端最多追加一次无工具收尾生成。
该次只整理已观察材料、回答当前问题，按 `AGENT_RETRY_DISABLE_THINKING` 使用现有关闭思考选项，
仍经过原答案审查与本地边界；保留形式裁定机会，但审查失败后不再调用主模型改写。
收尾请求即使返回工具调用也不会执行。仍为空、提供商错误或审查不通过时，明确返回失败说明和错误状态，
保留消息、用量及 `answer_recovery` 审计，不以空白回复表示任务完成。这会增加至多一次主模型调用的成本，
不增加工程题 harness 的求解预算，也不保证生成内容正确。
学习过程实验的本地验证采用改写自
[LOJ #132](https://loj.ac/problem/132) 的区间修改/区间查询题与自制测试数据。
完整题库、造题脚本与 HTTP/SSE 试验记录保存在本地，不随功能分支提交。
`python manage.py agent_help_report <session_id>` 会用报告模型生成带原话证据的
求助类型与深度摘要；它是供教师查看的试验性材料，不自动评分，也不推断学生是否学会。
报告分别记录学生索取的帮助深度与助教实际给予的深度，便于发现系统主动给得过多。
报告默认同样使用 `GLM-5.3 low`，模型配置独立于范围审查。报告输入包含实际工具记录、
代码版本及 harness 写回事务对应的修改编号，生成后另做事实审查；仍须由教师对照原始记录判断。

### 工程题 harness

工程题 `edit` / `run` / `solve` 在启用 `AGENT_PROJECT_HARNESS_ENABLED=1` 后使用
mini-swe-agent 与 Docker。`answer` 只读；`edit` 可改但不可构建或测试；`run` 可验证但不可改任务源码；
`solve` 允许用户明确请求的开发验证循环。`file` 范围限制持久化源码写入目标文件，仍可读取必要公开依赖。
这些动作是权限上限：只问解释时，选择开放模式也不授权模型主动改代码。

命令先审查再执行，结束后对实际 diff 再审查，最后以工作区版本校验和数据库事务写回。
正确的源码修改不会因最终文字摘要被拒绝而丢弃；摘要失败、空摘要及部分完成有明确状态。
正常最终摘要最多审查 12000 字符，过长时整体回退，不展示未经审查的尾部。
连续 3 次或累计 8 次被拒绝的操作会停止当前循环。命令预检不是完整的 shell 安全分析器，
复杂脚本仍依赖语义审查与执行环境隔离；不能据此承诺所有提示注入都能拦住。

编码模型以 `/workspace` 为权威源码位置，验证前同步当前源码到临时构建副本，
并区分已经保存、实际验证与尚未解决的部分。收尾命令需要同时输出完成标记和非空事实摘要。
每次查询前，应用提供一份独立的服务器预算观察：实际主模型查询计数、包含本次的剩余查询、
配置的时间上限、单调时钟耗时，以及另计的工具尝试数；这些数值不从用户或工具文本中提取。
预算消息不增加模型调用，也不替代原有查询次数、时间、取消和写回校验。
完成标记只在明确的字面量 `echo` / `printf` 收尾命令中生效；允许前置一个字面量
`cd <path> &&`（可使用 `cd -- <path>`），仍需满足原库的成功退出和首行规则。
动态展开、重定向、额外命令链或先执行业务操作的复合命令不能因此成为收尾指令。
普通文件、日志或动态命令输出中的同名文本只作为工具数据；不能借它提前结束任务。
若完成标记未被接收，下一次服务器预算消息会说明协议状态，避免把普通输出误以为已提交；
原始 stdout 不改写，也不会因此增加模型调用或重试额度。
该应用层适配针对 `requirements-harness.txt` 固定的 mini-swe-agent 版本，升级运行库时需重跑协议回归。
## 技术选型

| 模块 | 选型 | 说明 |
| --- | --- | --- |
| Agent 服务 | **首版：Django 应用 `backend/agent/`**（SSE 用 `StreamingHttpResponse`） | 先复用主站鉴权、考试状态与 ORM，一个进程即可联调；要独立部署时再拆 FastAPI，provider 与工具循环已解耦 |
| 模型调用 | **OpenAI 兼容接口** | 普通对话和审查由 `httpx` provider 处理；工程题 harness 使用 mini-swe-agent 的 LiteLLM 适配层；mock provider 用于无密钥联调 |
| Agent 编排 | **普通对话 tool loop + 工程题 harness** | 普通对话按服务端工具列表运行；工程题在 Docker 中执行命令，执行前和写回前分别审查 |
| 鉴权 | 复用主站 JWT | 与 Django 共用 `JWT_SECRET`，请求头沿用「原样放 `Authorization`」的约定 |
| 数据访问 | 直接使用 Django ORM | 与主站同库，避免维护两套 schema |
| 样例执行 | 复用判题沙箱（`judge.sandbox.run_sandbox`） | 只传入 `is_sample=True` 的用例；沙箱不可用时把原因返回给模型 |
| 流式传输 | SSE（`text/event-stream`） | 前端用 `fetch` + `ReadableStream` 解析，`EventSource` 无法携带 Authorization 头 |

## 模型接入（DeepSeek）

- 接口地址：`https://api.deepseek.com`（OpenAI 兼容，`/chat/completions`）。
- 默认模型：`deepseek-chat`（支持 function calling，用于 Agent 循环）；
  `deepseek-reasoner` 仅用于不调工具的代码分析，具体能力以官方文档为准。
- 流式请求：`stream=True` + `stream_options={"include_usage": True}`；
  最后一个 chunk 的 `usage` 包含 `prompt_tokens`、`completion_tokens`、
  `prompt_cache_hit_tokens`、`prompt_cache_miss_tokens`，原样落库。
- 上下文缓存：DeepSeek 自动按前缀缓存；系统提示、题面放在最前面并保持稳定。
- 超时：生成、监督和报告分别使用各自配置；具体流程记录调用错误与有限重试。
  `clientMessageId` 尚未实现幂等保护，调用方需避免重复发送。
- 配额：每场考试可为每生设置 `Exam.agent_token_quota`（0 = 不限），超限后拒绝新请求。
- 合规：学生代码属于考试材料。若课程要求数据不出境 / 不用于训练，
  可改用 DeepSeek 开源权重 + vLLM 自部署，接口仍是 OpenAI 兼容，调用层无需改动。

## 架构

```text
浏览器（工作台 Agent 面板 / 提交结果 / 报告）
        │  HTTPS + JWT
        ▼
      Nginx ──/api/v1/──▶ Django（考试、题库、判题、审计）
                                 ├── agent 应用（backend/agent）：会话、SSE、工具
                                 ├──▶ DeepSeek API（流式对话 + 工具调用）
                                 └──▶ 判题沙箱（只跑公开样例）
```

- Django 是权限与数据的唯一权威：考试状态、名单、级别、额度都以主站为准。
- `agent` 应用负责模型编排、工具执行与流式转发；后续若要独立部署，
  可把 provider + 工具循环搬到 FastAPI 服务，接口形状不变。
- 部署时 Nginx 对 SSE 关闭缓冲（`proxy_buffering off; proxy_read_timeout 300s;`），
  gunicorn 的 `--timeout` 同步调到 300s，否则长回复会被 worker 超时杀掉；
  当前每个 SSE 连接会占用一个同步 worker，高并发时再考虑 gevent / 独立 ASGI 服务。

## 数据表

新增在 Django 主站（`judge` / `exam` 应用之外单独建 `agent` 应用更清晰），
迁移文件已随代码入库，部署时直接执行 `python manage.py migrate`。

| 表 | 关键字段 | 用途 |
| --- | --- | --- |
| `AgentSession` | exam / student / problem、level 快照、provider、model、prompt_version、状态、累计 input/output/cache token、开始与结束时间 | 一场考试中某生某题的一个会话，按 `(exam, student, problem)` 唯一 |
| `AgentMessage` | session、seq、role（user/assistant/tool/system）、content、tool_calls、tool_call_id、usage、token、finish_reason | 完整对话记录，只增不改；`(session, seq)` 唯一 |
| `AgentToolCall` | session、call_id、工具名、参数、结果摘要、是否成功、耗时 | 工具调用明细，便于排查与统计 |
| `WorkspaceFile` | exam / student / problem、path、content、revision | 三级模式的服务端工作区；`revision` 做乐观锁 |
| `CodeChange` | session、文件、revision_before/after、before/after 正文、diff、状态 | 每次 AI 修改的记录，支持撤销，可统计 AI 代码占比 |
| `Exam.agent_token_quota` | 每生本场 token 上限 | 额度控制，0 表示不限 |

Token 一律使用模型返回的 `usage`，不做本地估算；会话表用 `F()` 原子累加，
消息表保留原始 `usage` JSON 便于对账。

## 接口草案

学生端（均需登录，且考试进行中 / 在名单内 / 级别允许）：

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/v1/agent/capabilities?examId=&problemId=` | GET | 当前级别、可用工具、剩余额度、模型 |
| `/api/v1/agent/sessions` | POST | 创建或取回会话 |
| `/api/v1/agent/sessions/{id}/messages` | GET | 对话历史（`afterSeq` 增量拉取） |
| `/api/v1/agent/sessions/{id}/messages` | POST | 发消息，返回 SSE 流 |
| `/api/v1/agent/sessions/{id}/changes` | GET | 本题 AI 修改记录 |
| `/api/v1/agent/changes/{id}/revert` | POST | 撤销一次 AI 修改（三级） |
| `/api/v1/agent/workspace?examId=&problemId=` | GET / PUT | 三级工作区读写（乐观锁） |

教师 / 管理员：

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/v1/exams/{id}/agent/sessions` | GET | 本场考试全部会话（每人 token、消息数、修改次数） |
| `/api/v1/exams/{id}/agent/summary` | GET | 按学生汇总 token、消息数、AI 修改次数与行数 |
| `/api/v1/agent/sessions/{id}/transcript` | GET | 完整对话 + 工具调用 + 修改记录（本人或教师） |
| `/api/v1/exams/{id}/agent/export?format=csv` | GET | 导出统计 / 对话 |

### 发消息的 SSE 事件

```text
event: meta        {"userSeq": 5, "assistantSeq": 6}
event: delta       {"text": "先检查一下输入解析……"}
event: tool_call   {"callId": "call_1", "name": "run_sample_tests", "arguments": {...}}
event: tool_result {"callId": "call_1", "ok": true, "summary": "样例 2：期望 3，实际 -1"}
event: change      {"changeId": 9, "path": "p1_a_plus_b.py", "status": "applied", ...}
event: usage       {"promptTokens": 1800, "completionTokens": 420, "cacheHitTokens": 1200}
event: done        {"assistantSeq": 6, "finishReason": "stop"}
event: error       {"code": "provider_timeout", "message": "..."}
```

接口设计目标（并发保护、幂等和 SSE 保活尚未全部实现，见文末进度；不能作为当前保证）：

- 同一会话同时只允许一条在途请求，重复发送返回 409；
- 每 15 秒发送 SSE 注释保活，客户端断开即取消上游请求，已产生的 usage 仍要落库；
- 二级永远不会出现 `change` 事件；
- `clientMessageId` 作为幂等键，重试不会产生重复消息。

## 目录

```text
agent/README.md                本设计说明
backend/agent/
├── models.py                  AgentSession / AgentMessage / AgentToolCall /
│                              WorkspaceFile / CodeChange
├── levels.py                  ai_mode → 级别 → 可用工具（权限的强制点）
├── providers.py               MockProvider + DeepSeekProvider（OpenAI 兼容 / SSE）
├── tools.py                   只读工具与 write_file，工具 schema 与执行
├── service.py                 上下文组装、tool loop、用量累计、教师汇总
├── guard.py / harness_scope.py 回答、命令与实际 diff 的独立审查
├── answer_delivery.py         固定候选的实际后处理、有限形式裁定与交付结果
├── presentation_evidence.py   服务端候选位置、来源配对与裁定证据编号校验
├── harness.py                 工程题执行、最终摘要与事务写回
├── turn_context.py            有界历史、当前轮次与操作来源
├── source_text.py             已观察源码片段与保守引用匹配
├── report.py                  求助过程报告及事实审查
├── views.py                   学生端 / 教师端接口，SSE 输出
├── urls.py                    路由（/api/v1/agent/...）
└── tests.py                   分级、SSE、工具权限、额度、撤销
```

## 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `AGENT_PROVIDER` | `mock` | `mock` 或 `deepseek`；密钥到位后改成 `deepseek` |
| `DEEPSEEK_API_KEY` | 空 | 模型密钥，只放在服务端 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容接口地址 |
| `AGENT_MODEL` | `deepseek-chat` | 普通对话生成模型；需支持 function calling，AI 不负责正式判分 |
| `AGENT_MAX_OUTPUT_TOKENS` | `4096` | 单次回复输出上限；注意网关把思考 token 也计入，过低会截断正文 |
| `AGENT_MAX_TOOL_ROUNDS` | `6` | 单条消息最多几轮工具调用 |
| `AGENT_HISTORY_MESSAGES` | `40` | 发给模型的历史消息条数上限 |
| `AGENT_REQUEST_TIMEOUT` | `180` | 模型请求超时（秒） |
| `AGENT_PROMPT_VERSION` | `v7p3-review-20261203` | 提示词版本，写入新会话记录；已有会话记录保持原值 |
| `AGENT_GUARD_MODEL` | `GLM-5.3` | 回答、命令、diff 的独立监督模型 |
| `AGENT_GUARD_REASONING_EFFORT` | `low` | GLM-5.3 监督使用的思考配置 |
| `AGENT_GUARD_BASE_URL` | 同 `DEEPSEEK_BASE_URL` | 监督和报告使用的接口地址；须支持配置的模型 |
| `AGENT_GUARD_TIMEOUT` | `45` | 单次监督请求超时（秒） |
| `AGENT_REPORT_MODEL` | `GLM-5.3` | 过程报告生成与事实审查模型 |
| `AGENT_REPORT_REASONING_EFFORT` | `low` | GLM-5.3 报告使用的思考配置 |
| `AGENT_PROJECT_HARNESS_ENABLED` | `0` | 工程题 harness 开关，Web 与 worker 都需要传递 |
| `AGENT_HARNESS_MODEL` | 同 `AGENT_MODEL` | 工程题编码模型 |
| `AGENT_HARNESS_MAX_STEPS` | `160` | 主模型查询次数上限，不等于工具操作数 |
| `AGENT_HARNESS_WALL_SECONDS` | `1800` | harness 时间预算；库在下一次查询前检查，非在途调用硬中断 |
| `AGENT_HARNESS_MAX_OUTPUT_TOKENS` | `16384` | harness 单次模型输出上限 |

`Exam.agent_token_quota` 控制每生每场考试的 token 额度（0 = 不限）。

本地配置从 `backend/.env.example` 创建（`.env` 已被 git 忽略，不提交）。主模型、监督模型、报告模型可以独立选择，
接口必须提供相应模型。此次本地联测的编码模型为 `DeepSeek-V4.1-Flash`，监督和报告为 `GLM-5.3 low`；
部署时请检查已有 `.env` 的显式覆盖值，代码默认值不会覆盖它们。
已验证的网关对 GLM-5.3 拒绝关闭思考，所以该模型发送 `reasoning_effort`，不发送
`thinking=disabled` 或 `enable_thinking=false`。其他模型保留原 `AGENT_GUARD_DISABLE_THINKING` /
`AGENT_REPORT_DISABLE_THINKING` 行为。Compose 向 Web 与 worker 传递这些配置。

## 安全与审计要求

1. 工具集按级别服务端生成；写工具只对三级开放，写入校验 `expectedRevision`。
2. 隐藏用例不进上下文：`get_problem` 只返回公开样例，`run_sample_tests` 只跑公开用例。
   二级回复经过独立语义审查和 `agent/policy.py` 检查；已有源码引用和明确请求的必要局部片段
   与完整新实现区分处理，不把所有代码围栏都视为越界。
3. AI 修改全部经过 `WorkspaceFile` + `CodeChange`，前端不直接采用模型输出。
4. 对话、工具调用、修改记录只增不改；考试结束后冻结，供教师端报告与申诉使用。
5. 额度用尽、模型超时、工具失败都要落状态，不能静默失败。
6. 受限模式没有写入或执行权限。开放模式仍须校验本轮授权和实际改动；模型审查可能误杀或漏放，
   需保留原始请求、候选、审查结果和实际写回证据，不能用“审查通过”替代安全保证。

## 实现进度

- [x] `agent` 应用与五张表 + `Exam.agent_token_quota`
- [x] `capabilities` / `sessions` / 消息历史 / SSE 发送（默认 mock provider）
- [x] 二级只读工具：`get_problem`、`read_workspace`、`list_files`、
      `list_submissions`；`run_sample_tests` 仅限开放模式获准运行的轮次
- [x] DeepSeek provider（流式、工具调用、usage 与缓存命中字段）；已通过真实网关联调
- [x] 三级：工作区 API、`write_file`、`CodeChange`、撤销
- [x] 教师端：按考试的用量汇总、会话列表、单会话转录；监考中心「AI 使用」卡片可查看每生
      token、完整对话与 AI 代码修改 diff
- [x] 二级建议模式的完整代码过滤（提示词 + 服务端兜底）
- [x] 工程题 harness、命令/diff/摘要审查与版本校验写回
- [x] 当前轮次与历史操作来源、保存收据、过程报告事实审查
- [ ] `apply_patch`（当前用整文件 `write_file` 代替）
- [ ] `clientMessageId` 幂等与 SSE 保活（当前未使用 / 未发送心跳）
- [ ] 教师端 CSV 导出、考试结束自动冻结会话
- [x] 前端工作台 Agent 面板接入（SSE、工具调用、diff 展示、撤销、token 显示）
- [ ] 节流 / 同会话并发请求保护（当前未限制同会话并发）

## 落地顺序

1. ~~建 `agent` 应用与五张表 + `Exam.agent_token_quota`~~
2. ~~`capabilities` / `sessions` / 消息存储接口，二级只读对话与 token 统计~~
3. 接 DeepSeek：provider 已实现，配置密钥后联调
4. ~~三级：工作区 API、`write_file`、diff 与撤销~~（`apply_patch` 待补）
5. ~~教师端汇总与转录~~；导出与冻结待补
