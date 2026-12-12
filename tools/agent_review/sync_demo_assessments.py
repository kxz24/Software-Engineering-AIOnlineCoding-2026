"""将指定实验的真实生成结果接到同一份冻结 Demo 输入，不把失败结果当评价。"""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(Path(__file__).resolve().parent)]
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
import django
django.setup()
from agent.replay import build_replay, compact_call, digest
from demo_data import FIXTURES, read_json
from import_trace import export


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", nargs="+", required=True)
    args = parser.parse_args()
    mapping = {"real-ao": "ao", "real-fo": "fo", "real-al": "al", "real-a1": "a1"}
    index = read_json(FIXTURES / "index.json")
    for run in args.runs:
        for path in (ROOT / "tests/agent_review/results/assessment" / run).glob("*--*.json"):
            if path.name.endswith("--input.json"):
                continue
            result = read_json(path)
            case = read_json(ROOT / "tests/agent_review/fixtures/assessment" / result["split"] / (result["case"] + ".json"))
            if result.get("experimentRole") == "mapper-regression-not-blind":
                case["input"] = read_json(path.parent / (case["id"] + "--input.json"))
            case_id = mapping.get(case["id"], case["id"])
            folder = FIXTURES / case_id
            if not (folder / "replay.json").exists():
                source = case["input"]
                users = [{"id": turn["number"], "content": turn["userText"], "action": turn["action"]} for turn in source["turns"]]
                records = []
                for item in source["evidence"]:
                    if not item["id"].startswith("c:"):
                        continue
                    row = {"id": item["id"], "userId": item["turn"], "kind": item["actor"],
                        "source": "constructed-contract-fixture", "request": {},
                        "response": {"events": [{"type": "delta", "text": item.get("text", "")}],
                            "output": item.get("output", ""), "returncode": item.get("returncode")},
                        "issues": [{"code": "constructed_fixture"}]}
                    row["preview"] = compact_call(row)
                    row["payloadHash"] = digest(row)
                    records.append(row)
                replay = build_replay(users, records, session=source["session"], issues=[{
                    "code": "constructed_fixture", "message": "构造测试轨迹，调用详情展示夹具中保存的记录。"}])
                export(replay, records, {"provenance": case["provenance"]}, folder)
            (folder / "assessment-input.json").write_text(json.dumps(case["input"], ensure_ascii=False, indent=2), encoding="utf-8")
            if result["status"] == "generated":
                (folder / f'assessment-{result["model"]}.json').write_text(json.dumps(result["content"], ensure_ascii=False, indent=2), encoding="utf-8")
            if not any(row["id"] == case_id for row in index["cases"]):
                index["cases"].append({"id": case_id, "title": "构造案例 · " + case["input"]["session"]["problemTitle"]})
    (FIXTURES / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
