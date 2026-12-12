"""在固定的调用索引上比较三种模型，也可重新生成全部调用摘要。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv
from fixture_data import all_records, read_json

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--models", nargs="+")
    parser.add_argument("--reuse-calls", type=Path)
    parser.add_argument("--assessment", action="store_true")
    args = parser.parse_args()
    load_dotenv(args.env_file, override=True)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
    import django
    django.setup()
    from agent.assessment import generate_assessment
    from agent.replay import compact_call, engineering_case
    from agent.replay_summary import (MODELS, turn_batches, PROMPT_VERSION, provider_for,
                                      generate_replay_summary, _summarize_turn_batch,
                                      turn_inputs, ReplaySummaryError)
    if set(args.models or []) - set(MODELS):
        raise SystemExit("未知模型")
    replay = read_json(args.source / "replay.json")
    records = all_records(args.source)
    if args.reuse_calls:
        cached = read_json(args.reuse_calls)
        if cached["inputHash"] != replay["inputHash"]:
            raise ValueError("逐次调用的轨迹不匹配")
        summaries = {c["id"]: c["summary"] for t in cached["turns"] for c in t["calls"]}
        previews = {str(r["id"]): r.get("preview") or compact_call(r) for r in records}
        inputs = turn_inputs(replay, summaries, previews)

    args.out.mkdir(parents=True, exist_ok=False)

    def run(model):
        result = {"model": model, "status": "failed"}
        attempts = []
        try:
            if args.assessment:
                content, attempts = generate_assessment(read_json(args.source / "assessment-input.json"), model)
            elif args.reuse_calls:
                provider = provider_for(model)
                turns = []
                for batch in turn_batches(inputs):
                    turns.extend(_summarize_turn_batch(batch, provider, attempts, project=engineering_case(replay)))
                content = {"inputHash": replay["inputHash"], "promptVersion": PROMPT_VERSION, "model": model,
                           "turns": [{**turn, "calls": old["calls"]} for turn, old in zip(turns, cached["turns"])]}
                result["callSource"] = cached["promptVersion"]
            else:
                content, attempts = generate_replay_summary(replay, records, model)
            result.update(status="generated", content=content)
        except ReplaySummaryError as exc:
            attempts = exc.attempts
            result["error"] = str(exc)
        result["attempts"] = attempts
        (args.out / (model + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
        print(model, result["status"], len(attempts), flush=True)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(run, args.models or MODELS))


if __name__ == "__main__":
    main()
