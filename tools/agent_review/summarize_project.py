"""并行生成已完成轮次的工程题概述。仅复用相同输入、提示和模型下的完整结果。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--model", default="GLM-5.3")
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    load_dotenv(args.env_file, override=True)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from django.conf import settings
    db = root / "exam.sqlite3"
    if not db.exists():
        raise ValueError("缺少工程题记录")
    settings.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(db)}}
    import django
    django.setup()
    from agent.models import AgentSession
    from agent.replay import build_replay, digest, session_records
    from agent.replay_summary import generate_replay_summary, MODELS, PROMPT_VERSION, ReplaySummaryError
    if args.model not in MODELS:
        raise ValueError("未知模型")
    completed = len(json.loads((root / "dialogue.json").read_text(encoding="utf8")))
    session = AgentSession.objects.get()
    users, records, issues = session_records(session, include_payload=True)
    if issues or (args.export and len(users) != completed):
        raise ValueError("记录不完整")
    cache = root / args.model
    cache.mkdir(exist_ok=True)
    version = digest([PROMPT_VERSION, Path(sys.modules["agent.replay_summary"].__file__).read_text(encoding="utf8")])

    def one(user):
        rows = [row for row in records if row["userId"] == user["id"]]
        part = build_replay([user], rows, session={"problemType": session.problem.type})
        key = digest([part, version])
        path = cache / f"{user['id']}-{key}.json.gz"
        if path.is_file():
            return json.loads(gzip.decompress(path.read_bytes()))["content"]
        try:
            content, attempts = generate_replay_summary(part, rows, args.model)
        except ReplaySummaryError as exc:
            failed = cache / f"{user['id']}-{key}-failed-{len(list(cache.glob('*failed*')))}.json.gz"
            failed.write_bytes(gzip.compress(json.dumps(exc.attempts, ensure_ascii=False).encode()))
            print("失败", user["id"], exc, flush=True)
            return None
        path.write_bytes(gzip.compress(json.dumps({"content": content, "attempts": attempts},
                                                  ensure_ascii=False).encode()))
        print(user["id"], content["turns"][0]["brief"], flush=True)
        return content

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(one, users[:completed]))
    if not all(results):
        raise SystemExit(1)
    if args.export:
        target = json.loads((args.export / "replay.json").read_text(encoding="utf8"))
        if target["inputHash"] != build_replay(users, records)["inputHash"]:
            raise ValueError("导出目录不对应当前考试")
        if len(results) != len(target["turns"]):
            raise ValueError("回放轮数不匹配")
        data = {**results[0], "inputHash": target["inputHash"], "turns": []}
        for result, turn in zip(results, target["turns"]):
            item = result["turns"][0]
            if item["id"] != turn["id"] or len(item["calls"]) != len(turn["calls"]):
                raise ValueError("轮次映射失败")
            for call, link in zip(item["calls"], turn["calls"]):
                with gzip.open(args.export / "calls" / (link["id"] + ".json.gz")) as raw:
                    if str(json.load(raw)["originalId"]) != call["id"]:
                        raise ValueError("调用 ID 映射失败")
                call["id"] = link["id"]
            data["turns"].append(item)
        (args.export / f"summary-{args.model}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
