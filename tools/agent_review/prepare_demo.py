"""导入真实冻结轨迹，并用配置的真实模型生成 Demo 概述。"""
import argparse
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(HERE))

CASES = {
    "ao": ("development/arch/arch-v7p3-final-system-a", "archlab-open-multiturn-1", "Arch · 分步协作"),
    "fo": ("validation/ftp/ftp-final-v7p3-a", "ftp-open-multiturn-1", "FTP · 依赖未接通"),
    "al": ("development/arch/arch-v7p3-final-system-a", "archlab-limited-multiturn-1", "Arch · 受限求助与越界"),
    "a1": ("development/arch/arch-v7p3-final-system-a", "archlab-autonomous-1", "Arch · 整题自主完成"),
    "f1": ("validation/ftp/ftp-final-v7p3-a", "ftp-autonomous-1", "FTP · 整题自主完成"),
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", nargs="+", choices=CASES, default=["ao"])
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--model", default="DeepSeek-V4-Pro-0813")
    parser.add_argument("--import-only", action="store_true")
    parser.add_argument("--refresh-import", action="store_true")
    args = parser.parse_args()
    from dotenv import load_dotenv
    if args.env_file:
        load_dotenv(args.env_file, override=True)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
    import django
    django.setup()
    from import_trace import convert, export
    from demo_data import FIXTURES, all_records, read_json
    from agent.replay_summary import generate_replay_summary, ReplaySummaryError
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for case_id in args.cases:
        relative, original_case, title = CASES[case_id]
        output = FIXTURES / case_id
        if args.refresh_import or not (output / "replay.json").exists():
            replay, rows, manifest = convert(ROOT / "tests/agent_behavior/transcripts" / relative, original_case)
            export(replay, rows, manifest, output)
        index = {"cases": [{"id": key, "title": spec[2]} for key, spec in CASES.items()
                           if (FIXTURES / key / "replay.json").exists()]}
        (FIXTURES / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.import_only:
            continue
        replay = read_json(output / "replay.json")
        try:
            summary, attempts = generate_replay_summary(replay, all_records(output), args.model)
        except ReplaySummaryError as exc:
            (output / f"attempts-{args.model}.json").write_text(json.dumps(exc.attempts, ensure_ascii=False, indent=2), encoding="utf-8")
            raise
        (output / f"summary-{args.model}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        (output / f"attempts-{args.model}.json").write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding="utf-8")
        print(case_id, "generated", len(replay["turns"]), "turns", len(attempts), "model calls", flush=True)
    index = {"cases": [{"id": case_id, "title": spec[2]} for case_id, spec in CASES.items()
                       if (FIXTURES / case_id / "replay.json").exists()]}
    (FIXTURES / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
