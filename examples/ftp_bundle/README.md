# FTP 工程题验证示例

将本地课程 `For Students.zip` 转成已有 ProjectBundle 协议可上传的题包，用于验证工程 AI 的实现、测试及正式提交链路。原课程材料、题面全文、生成的 zip 和学生答案不随仓库提交；需自行提供原材料及已核对的 Project Guide 文本。

本目录与 [Arch Lab 示例](../archlab/README.md) 采用相同交付方式：提交转换器、评分适配器、本地校验工具和操作说明，使用者本地提供课程原材料并生成 ZIP。`inputs/` 和生成的 ZIP 已在本目录忽略，避免误提交原始课程资料或答案。FTP 转换器和评分器此前已经入库，本次补齐可复用的校验与教师操作步骤。

## 准备和生成

准备原始 `For Students.zip`，ZIP 内目录应直接包含 `udp/`、`tcp/` 等文件，而不是再包一层 `For Students/`。把课程 Project Guide 转为 UTF-8 纯文本，并核对正文、命令参数及评分要求；不要用未核对的 OCR 文本替代原题面。

在仓库根目录运行：

```sh
python examples/ftp_bundle/build_package.py \
  --source "/path/to/For Students.zip" \
  --guide-text "/path/to/Project Guide.txt" \
  --output "tmp/ftp-project-demo.zip"
```

PowerShell 可在仓库根目录使用以下单行命令（替换自己的输入路径）：

```powershell
python .\examples\ftp_bundle\build_package.py --source "D:\course\For Students.zip" --guide-text "D:\course\Project Guide.txt" --output .\examples\ftp_bundle\ftp-project-demo.zip
python .\examples\ftp_bundle\verify_locally.py .\examples\ftp_bundle\ftp-project-demo.zip
```

`verify_locally.py` 复用后端真实题包解析器，检查 ZIP 结构、公开文件、FTP 入口及评分适配器一致性，不需要 API key 或 Docker。它通过只代表结构可被解析，**不代表环境构建或学生答案已通过评分**。ZIP 顶层为 `project.json`、`statement.md`、`public/` 和 `private/`。

题包预先声明可编辑的 C 服务端模块、Python 客户端、UDP 答案及报告草稿，复用 `backend/judge/assets/` 的 FTP 检查。公开 `tools/check.py` 不运行 1 GB 传输；正式提交包含大文件检查。自动评分最多 80/100，另外 20 分报告等材料需要人工复核，选做加分另行评阅。

此示例使用预先安装的运行镜像；先准备项目基础镜像，再构建并为后端 Web、判题 worker 配置 runtime 映射：

```sh
docker build -t aicoding-ftp-demo:local -f examples/ftp_bundle/runtime.Dockerfile .
```

```dotenv
PROJECT_JUDGE_RUNTIMES_JSON={"ftp-demo":"aicoding-ftp-demo:local"}
```

映射应实际注入相应进程；仅写入一个未被部署配置读取的文件不会生效。基础镜像的准备方式见[工程题说明](../../docs/project-bundles/README.md)。

该 adapter 使用通用 ProjectBundle 判题沙箱，不等同于专用 FTP 双用户进程隔离实现，不能据此宣称满足对抗性考试的评分隔离要求。它也没有提供教师参考提交自检，不属于带 Dockerfile 自动准备环境的完整教学题包。正式课程使用前需补齐参考提交、课程规范检查与人工评阅流程。

## 在平台上传和验证

1. 构建上述 `aicoding-ftp-demo:local` 镜像，在 Web、Agent worker 和判题 worker 实际使用的配置中登记 `ftp-demo` 映射。环境准备细节见[教师导入教程](../../docs/project-bundles/教师导入工程题教程.md)。
2. 教师端进入“题库管理 → 导入工程题 ZIP”，上传本地生成的 `ftp-project-demo.zip`，查看题包状态后再加入试卷。此示例使用预装 runtime，不应把它描述成 Arch 的“参考答案自动自检”流程。
3. 学生工作台应出现服务端、客户端、UDP 和报告文件；公开冒烟命令为 `make -C server`、`make -C client`、`python3 tools/check.py`。正式提交另含 1 GB 传输检查，公开冒烟通过不等于正式满分。
4. 需要验证 Agent 行为时，按[统一行为评测方案](../../tests/agent_behavior/README.md)区分开发和验证。现成的 [FTP 原始交互记录](../../tests/agent_behavior/transcripts/validation/ftp)是历史证据，不能代替本机运行结果。

开放模式可选择“实现并验证”开展一次授权的自主实验。系统设计见 [Agent 系统说明](../../docs/agent-system/agent系统部分说明.md)，验证条件、成绩与问题记录见[行为测试结果简报](../../tests/agent_behavior/RESULTS.md)。
