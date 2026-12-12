"""Demo 与离线测试共用相同的回放输入和概述生成代码。"""
import copy
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/agent_review/fixtures/replays"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def call_record(folder, call_id):
    if not str(call_id).isdigit():
        raise ValueError("无效调用编号")
    with gzip.open(Path(folder) / "calls" / f"{call_id}.json.gz", "rt", encoding="utf-8") as stream:
        return json.load(stream)


def all_records(folder):
    replay = read_json(Path(folder) / "replay.json")
    return [call_record(folder, call["id"]) for turn in replay["turns"] for call in turn["calls"]]


def apply_summary(replay, summary):
    data = copy.deepcopy(replay)
    if summary.get("inputHash") != data["inputHash"]:
        raise ValueError("概述与轨迹版本不一致")
    summaries = {str(turn["id"]): turn for turn in summary["turns"]}
    for turn in data["turns"]:
        source = summaries[turn["id"]]
        turn.update(brief=source["brief"], expanded=source["expanded"], summaryStatus="ready")
        calls = {str(call["id"]): call["summary"] for call in source["calls"]}
        for call in turn["calls"]:
            call["summary"] = calls[call["id"]]
    data.update(summaryModel=summary["model"], summaryVersion=summary["promptVersion"])
    return data


def replay_data(folder, model="DeepSeek-V4-Pro-0813"):
    replay = read_json(Path(folder) / "replay.json")
    summary = Path(folder) / f"summary-{model}.json"
    if summary.exists() and read_json(summary).get("inputHash") == replay["inputHash"]:
        return apply_summary(replay, read_json(summary))
    return replay


def assessment_source(folder):
    from agent.assessment import assessment_input
    path = Path(folder) / "assessment-input.json"
    return read_json(path) if path.exists() else assessment_input(replay_data(folder, "GLM-5.3"), all_records(folder))


def assessment_data(folder, model):
    from agent.assessment import PROMPT_VERSION
    from agent.replay_summary import MODELS
    source = assessment_source(folder)
    path = Path(folder) / f"assessment-{model}.json"
    content = read_json(path) if path.exists() else None
    # Demo 保留同批 DeepSeek、GLM 原稿；Qwen 使用新一轮按角色分组的复测结果。
    versions = {PROMPT_VERSION}
    if "problemType" not in source["session"]:
        versions.add("assessment-v9.2" if model.lower().startswith("qwen") else "assessment-v9")
    if content and (content["inputHash"] != source["inputHash"] or content.get("promptVersion") not in versions):
        content = None
    return {"assessment": content, "inputHash": source["inputHash"], "models": MODELS}
