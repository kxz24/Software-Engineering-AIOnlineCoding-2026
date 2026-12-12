"""读取离线回放用例与调用原始记录。"""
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
