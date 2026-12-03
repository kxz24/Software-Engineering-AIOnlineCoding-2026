# FTP 工程题验证示例

将本地课程 `For Students.zip` 转成已有 ProjectBundle 协议可上传的题包，用于验证工程 AI 的实现、测试及正式提交链路。原课程材料、题面全文、生成的 zip 和学生答案不随仓库提交；需自行提供原材料及已核对的 Project Guide 文本。

在仓库根目录运行：

```sh
python examples/ftp_bundle/build_package.py \
  --source "/path/to/For Students.zip" \
  --guide-text "/path/to/Project Guide.txt" \
  --output "tmp/ftp-project-demo.zip"
```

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

开放模式可选择“实现并验证”开展一次授权的自主实验。已有验证条件、成绩和门禁已知风险见[集成实验记录](../../docs/harness-integration-study.md)。
