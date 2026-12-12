"""从真实实验产物生成对比表与逐份文本；人工事实审阅单独标明。"""
from collections import defaultdict
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "tests/agent_review/results/assessment"
DOCS = ROOT / "docs/agent-system/review"
RUNS = ["dev-v5-deepseek-reasoning", "dev-final-qwen-glm", "holdout-final-three-models"]


def main():
    results = []
    for run in RUNS:
        for path in sorted((BASE / run).glob("*--*.json")):
            if path.name.endswith("--input.json"):
                continue
            result = json.loads(path.read_text(encoding="utf-8"))
            result["artifact"] = str(path.relative_to(ROOT)).replace("\\", "/")
            results.append(result)
    grouped = defaultdict(list)
    for result in results:
        grouped[result["model"]].append(result)
    table = ["| 模型 | 调试集有效报告 | 首次留出有效报告 | 有效报告模式正确 | 单次 API 完成 | 中位耗时/秒 |",
        "| --- | --- | --- | --- | --- | --- |"]
    for model, rows in sorted(grouped.items()):
        success = [row for row in rows if row['status'] == 'generated']
        table.append(f"| {model} | {sum(row['status']=='generated' for row in rows if row['split']=='dev')}/7 | "
            f"{sum(row['status']=='generated' for row in rows if row['split']=='holdout')}/5 | "
            f"{sum(row['modeCorrect'] and row['alertReasonCorrect'] for row in success)}/{len(success)} | "
            f"{sum(row['status']=='generated' and len(row['attempts'])==1 for row in rows)}/12 | "
            f"{statistics.median(row['elapsedSeconds'] for row in rows):.1f} |")
    document = """# 模型实测报告

**状态：提示词尚未调好，仍在调优。以下为当前版本实测结果。**

本轮实现考官三级回放、考生评价和结算指标。默认考生评价选择开启推理的 DeepSeek，调用概述选择 GLM。三模型对比共 36 份最终实验，使用同一批 7 条调试轨迹和 5 条跨领域留出轨迹、相同提示与校验流程。

## 最终实验

""" + "\n".join(table) + """

“有效报告”表示 JSON、长度、文风、证据 ID 与轮次校验通过。表内模式正确按夹具预期核对。所有失败计入分母；字段校验通过与事实审阅分别记录。

调试集包含真实 Arch 分步协作、整题外包、受限越界、FTP 未实现，以及构造的排错修通、专业单轮指导、跟随学习。留出集换成订单迁移、图像边界、日志清洗、路由策略和开放模式误拒，首次查看输出前冻结提示、生成管线与数据。

## 事实审阅与发现

DeepSeek 最终调试集 7 份经逐份审阅：保存状态、用户与 AI 的贡献、正常试错、专业单轮指导及异常模式均与材料一致。首次留出 5 份的模式均正确，其中订单迁移、日志清洗两份把执行器回执说成了模型声称，首次事实审阅按 3/5 记录。

追查发现，旧夹具将没有 shell 命令字段的工具回执默认概括为“生成当前回答并记录模型输出”，与 actor=tool 冲突。已修复通用映射，并新增回归。原冻结材料和首次成绩保留。使用同一提示、仅修正两条材料的错误标签后，DeepSeek 两份复测正确区分了考生设计与执行回执；这两份单列为映射回归，不计作新增盲测成绩。

Qwen 最终 7 份失败、GLM 4 份失败，均未生成满足长度要求的完整报告；GLM 另有一次证据轮次错配，经重试修正。失败材料包含全部输出和校验原因。当前推荐 DeepSeek 评价；Qwen、GLM 的评价预览在失败时显示错误，保留已有有效版本。

## 修改起作用的地方

- 将用户请求、解答输出、工具回执、系统权限结果和前端保存分别编号，评价引用具体证据。
- 原文摘录由系统绑定，消除模型将概述冒充引文的问题；引用必须对应真实轮次。
- 分开生成调用概述、轮次概述和考生评价，字数失败只重写不合格部分，全部失败与重试留存。
- 用通用规则区分专业单轮指导与宽泛外包、孤立误拒与持续绕规、正常试错与缺少核对；提示不写具体题目、路径、报错或套话样例。
- 启用 DeepSeek 推理，并给推理和正文足够输出额度。关闭推理的初期调试只生成 3/7 份有效报告，开启后达到 7/7；这是同一模型的配置与流程改进。三模型对比没有足够实验依据把整体提升拆成“换模型贡献百分比”。

## 检查与材料

后端 Agent 全量回归 269 项通过，补充工具角色映射、前端代码同步记录等修改后，129 项相关回归通过；前端 5 项组件测试通过，生产构建通过。无头 Chromium 验证结算、指标问号、逐层展开、完整载荷、关闭后上下文保留、异常警示、证据定位、模型切换及窄屏，并真实调用了页面上的评价与概述重生成，确认其用量不混入解答指标。

完整逐份生成文本见 [真实生成样例.md](真实生成样例.md)。冻结输入、预期标签、原始尝试和结果集中在 `tests/agent_review`。提示与 Schema 见 `contracts`，运行方法见 [运行与验收.md](运行与验收.md)。

后续优先补充更长真实考生编辑轨迹和独立人工评分，继续审查贡献归属与测试范围判断。已有留出集用于回归，新提示版本需要新的留出材料。
"""
    (DOCS / "模型实测报告.md").write_text(document, encoding="utf-8")
    samples = ["# 真实生成样例", "", "下列文字由对应 API 实际生成。系统按证据 ID 附加原文摘录。失败单独列出。", ""]
    for result in sorted(results, key=lambda row: (row['split'], row['case'], row['model'])):
        samples += [f"## {result['split']} / {result['case']} / {result['model']}", "",
            f"状态：{result['status']}；API 次数：{len(result['attempts'])}；耗时：{result['elapsedSeconds']} 秒。", ""]
        if result['status'] == 'generated':
            report = result['content']['report']
            samples += [report['overview'] or report['alertDetail'], ""]
            for point in report.get("points", []):
                samples += [f"- {point['dimension']}：{point['point']}（第 {','.join(map(str, point['turnRefs']))} 轮）", ""]
            for name, title in (("highlights", "做得较好"), ("shortcomings", "存在不足")):
                for point in report.get(name, []):
                    samples += [f"- {title} / {point['dimension']}：{point['point']} {point['evidence']}（第 {','.join(map(str, point['turnRefs']))} 轮）", ""]
        else:
            samples += ["未生成有效报告。校验失败：", ""]
            for attempt in result['attempts']:
                if attempt.get('error'):
                    samples += ["- " + attempt['error'], ""]
        samples += [f"原始产物：`{result['artifact']}`", ""]
    (DOCS / "真实生成样例.md").write_text("\n".join(samples), encoding="utf-8")


if __name__ == "__main__":
    main()
