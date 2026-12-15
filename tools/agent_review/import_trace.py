"""从已发布的 JSONL 原始轨迹生成可回放数据，不生成虚构调用或改写用户消息。"""
import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from agent.replay import build_replay, compact_call, digest


def read_records(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        records = {}
        for number, line in enumerate(stream, 1):
            item = json.loads(line)
            if "source" not in item or "data" not in item:
                raise ValueError(f"第 {number} 行缺少 source/data")
            if item["source"] in records:
                raise ValueError("重复轨迹来源：" + item["source"])
            records[item["source"]] = item["data"]
    return records


def trace_calls(trace, user_id, origin, guard_model=""):
    rows = []
    tool_messages = {message["tool_call_id"]: message
        for call in trace.get("providerCalls", []) for message in call.get("messages", [])
        if message.get("role") == "tool" and message.get("tool_call_id")}
    for field, kind in (("harnessApiCalls", "harness"), ("providerCalls", "model"), ("dockerCommands", "tool")):
        for number, call in enumerate(trace.get(field, []), 1):
            actual_kind = kind
            if kind == "model" and guard_model:
                actual_kind = "supervisor" if call.get("model") == guard_model else "answer"
            request = {key: value for key, value in call.items() if key not in ("response", "events", "result")}
            response = call.get("response") or ({"events": call["events"]} if "events" in call else call.get("result", {}))
            issues = []
            if not request:
                issues.append({"code": "missing_request"})
            if not any(key in call and call[key] is not None for key in ("response", "events", "result")):
                issues.append({"code": "missing_response"})
            if response is None:
                response = {}
            started = call.get("started")
            if type(started) not in (int, float):
                issues.append({"code": "missing_call_timestamp"})
                started = 0
            if kind == "model" and not guard_model:
                issues.append({"code": "ambiguous_call_role"})
            row = {"id": f"{user_id}-{origin}-{field}-{number}", "userId": user_id,
                "kind": actual_kind, "model": call.get("model", ""), "request": request,
                "response": response, "error": call.get("error", ""), "issues": issues,
                "source": f"{origin}:{field}[{number - 1}]", "started": started}
            if kind == "model":
                row["toolResults"] = [tool_messages[event["id"]] for event in call.get("events", [])
                    if event.get("type") == "tool_call" and event.get("id") in tool_messages]
            row["payloadHash"] = digest({"request": request, "response": response,
                                        "error": row["error"], "issues": issues})
            row["preview"] = compact_call(row)
            rows.append(row)
    if trace and not any(field in trace for field in ("harnessApiCalls", "providerCalls", "dockerCommands")):
        raise ValueError("无法识别轨迹字段：" + origin)
    return sorted(rows, key=lambda row: row["started"])


def convert(folder, case_id):
    folder = Path(folder)
    records = read_records(folder / "raw.jsonl.gz")
    sessions = json.loads((folder / "dialogue.json").read_text(encoding="utf-8"))["sessions"]
    selected = next((item for item in sessions if item["case"] == case_id), None)
    if selected is None:
        raise ValueError("原档中没有该会话：" + case_id)
    guard_model = records.get("runtime-variant.json", {}).get("configuration", {}).get("guardModel", "")
    users, rows, issues, levels = [], [], [], set()
    for turn in selected["turns"]:
        number = turn["turn"]
        http = records.get(turn.get("httpRecord"), {})
        meta = next((event.get("data", {}) for event in http.get("sseEvents", []) if event.get("event") == "meta"), {})
        users.append({"id": number, "seq": meta.get("userSeq"), "content": turn["request"]["content"],
                      "action": turn["request"]["action"]})
        if turn.get("httpStatus", 200) >= 400:
            row = {"id": f"turn-{number}-http", "userId": number, "kind": "system",
                "source": turn.get("httpRecord"), "request": http.get("request", turn["request"]),
                "response": {"httpStatus": turn["httpStatus"], "body": http}, "issues": []}
            row["payloadHash"] = digest(row)
            row["preview"] = compact_call(row)
            rows.append(row)
        for field in ("httpModelTrace", "workerTrace"):
            path = str(turn.get(field) or "").replace("\\", "/")
            if not path:
                continue
            if "/jobs/" in path:
                path = "jobs/" + path.rsplit("/jobs/", 1)[1]
            if path not in records:
                issues.append({"code": "missing_trace_source", "turn": number, "source": path})
                continue
            trace = records[path]
            for call in trace.get("providerCalls", []):
                for message in call.get("messages", []):
                    if message.get("role") == "system":
                        matched = re.search(r"【当前级别】([^\n]+)", str(message.get("content", "")))
                        if matched:
                            level = {"AI 建议": "advise", "AI 协作": "edit", "无 AI": "none"}.get(matched[1].strip())
                            if level:
                                levels.add(level)
            rows.extend(trace_calls(trace, number, f"turn-{number}/{field}", guard_model))
        users[-1]["visibleReply"] = turn.get("visibleReply", "")
    if len(levels) != 1:
        issues.append({"code": "session_level_unresolved", "observed": sorted(levels)})
    replay = build_replay(users, rows, session={"id": case_id, "student": "模拟考生", "level": next(iter(levels)) if len(levels) == 1 else None,
        "problemTitle": "FTP 工程题" if "ftp" in case_id else "Arch 工程题"}, issues=issues)
    return replay, rows, {"archiveSha256": hashlib.sha256((folder / "raw.jsonl.gz").read_bytes()).hexdigest(),
                          "case": case_id, "folder": folder.name, "userTurns": len(users), "calls": len(rows)}


def export(replay, rows, manifest, output):
    output = Path(output)
    (output / "calls").mkdir(parents=True, exist_ok=True)
    ids = {row["id"]: str(number) for number, row in enumerate(rows, 1)}
    receipts = {(row["userId"], row["preview"].get("toolCallId")): ids[row["id"]]
                for row in rows if row["kind"] == "tool" and row["preview"].get("toolCallId")}
    for turn in replay["turns"]:
        for call in turn["calls"]:
            call["id"] = ids[call["id"]]
    # 原 ID 仅包含来源；磁盘文件使用连续数字，避免路径或厂商 ID 字符影响资源读取。
    for row in rows:
        raw = {**row, "id": ids[row["id"]], "originalId": row["id"]}
        raw["toolResultIds"] = [receipts[(row["userId"], call_id)]
            for call_id in row["preview"].get("toolCallIds", []) if (row["userId"], call_id) in receipts]
        (output / "calls" / f'{raw["id"]}.json.gz').write_bytes(
            gzip.compress(json.dumps(raw, ensure_ascii=False).encode("utf-8"), mtime=0))
    (output / "replay.json").write_text(json.dumps(replay, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "source-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    replay, rows, manifest = convert(args.source, args.case)
    export(replay, rows, manifest, args.output)
    print(json.dumps(manifest, ensure_ascii=False))
