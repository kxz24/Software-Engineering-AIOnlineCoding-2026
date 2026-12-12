"""同输入同提示的真实三模型评价实验；保留失败、重试和模型 usage。"""
import argparse
import copy
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--models", nargs="+", default=["DeepSeek-V4-Pro-0813"])
    parser.add_argument("--run", required=True)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--repair-record-labels", action="store_true", help="修正旧夹具的工具/系统默认标签；结果仅算回归")
    parser.add_argument("--cases", nargs="+")
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(args.env_file, override=True)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
    import django
    django.setup()
    from agent.assessment import ASSESSMENT_PROMPT, OVERVIEW_REPAIR_PROMPT, PROMPT_VERSION, generate_assessment
    from agent.replay import digest
    from agent.replay_summary import MODELS, ReplaySummaryError
    if set(args.models) - set(MODELS):
        raise SystemExit("未知模型")
    fixtures = ROOT / "tests/agent_review/fixtures/assessment"
    manifest = json.loads((fixtures / "manifest.json").read_text(encoding="utf-8"))
    for relative, expected in manifest["files"].items():
        if digest(json.loads((fixtures / relative).read_text(encoding="utf-8"))) != expected:
            raise SystemExit("数据冻结哈希不一致：" + relative)
    freeze = {"promptVersion": PROMPT_VERSION, "promptHash": digest([ASSESSMENT_PROMPT, OVERVIEW_REPAIR_PROMPT]),
        "dataManifestHash": digest(manifest), "pipelineHash": digest([
            (ROOT / "backend/agent" / name).read_text(encoding="utf-8") for name in ("assessment.py", "replay_summary.py")])}
    freeze_path = fixtures / "prompt-freeze.json"
    if args.freeze:
        if freeze_path.exists():
            raise SystemExit("提示已冻结，不能覆盖")
        freeze_path.write_text(json.dumps(freeze, indent=2), encoding="utf-8")
    if args.split == "holdout" and (not freeze_path.exists() or json.loads(freeze_path.read_text()) != freeze):
        raise SystemExit("留出测试要求当前提示与数据均匹配冻结版本")
    output = ROOT / "tests/agent_review/results/assessment" / args.run
    output.mkdir(parents=True, exist_ok=False)
    (output / "system-prompt.txt").write_text(ASSESSMENT_PROMPT, encoding="utf-8")
    (output / "overview-repair-prompt.txt").write_text(OVERVIEW_REPAIR_PROMPT, encoding="utf-8")
    cases = [json.loads(path.read_text(encoding="utf-8")) for path in sorted((fixtures / args.split).glob("*.json"))]
    if args.cases:
        cases = [case for case in cases if case["id"] in args.cases]
    if args.repair_record_labels:
        for case in cases:
            case["input"] = copy.deepcopy(case["input"])
            case["originalInputHash"] = case["input"].pop("inputHash")
            for item in case["input"]["evidence"]:
                if item.get("summary") == "生成当前回答并记录模型输出":
                    if item.get("actor") == "tool":
                        item["summary"] = "执行授权工具并记录实际返回结果"
                    elif item.get("actor") == "system":
                        item["summary"] = "核对系统权限并记录请求处理结果"
            case["input"]["inputHash"] = digest(case["input"])

    def run(case, model):
        started = time.monotonic()
        result = {"case": case["id"], "model": model, "split": args.split,
            "inputHash": case["input"]["inputHash"], **freeze, "attempts": [],
            "started": datetime.now(timezone.utc).isoformat()}
        if args.repair_record_labels:
            result.update(experimentRole="mapper-regression-not-blind", originalInputHash=case["originalInputHash"])
        (output / (case["id"] + "--input.json")).write_text(json.dumps(case["input"], ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            content, attempts = generate_assessment(case["input"], model)
            result.update(status="generated", content=content, attempts=attempts,
                modeCorrect=content["report"]["mode"] == case["expected"]["mode"],
                alertReasonCorrect=content["report"]["alertReason"] == case["expected"]["alertReason"])
        except ReplaySummaryError as exc:
            result.update(status="failed", error=str(exc), attempts=exc.attempts,
                          modeCorrect=False, alertReasonCorrect=False)
        result["elapsedSeconds"] = round(time.monotonic() - started, 3)
        (output / (case["id"] + "--" + model + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(case["id"], model, result["status"], result["modeCorrect"], flush=True)
        return {key: result[key] for key in ("case", "model", "status", "modeCorrect", "alertReasonCorrect", "elapsedSeconds")}

    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(run, case, model) for model in args.models for case in cases]
        for future in as_completed(futures):
            results.append(future.result())
    (output / "manifest.json").write_text(json.dumps({**freeze, "split": args.split,
        "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
