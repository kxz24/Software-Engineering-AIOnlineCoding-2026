"""Validate published cases and conversation references without calling any API."""

import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = ROOT.parents[1]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def known_secrets(path):
    if not path.is_file():
        return []
    values = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("\"'")
        if re.search(r"API_?KEY|ACCESS_?TOKEN|SECRET|PASSWORD", key, re.I) and len(value) >= 12:
            values.append(value.encode())
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=REPOSITORY / "backend/.env")
    args = parser.parse_args()
    secrets = known_secrets(args.env_file)
    manifest = read(ROOT / "assets_manifest.json")
    for name, expected in manifest["files"].items():
        path = (ROOT / name).resolve()
        require(path.is_relative_to(ROOT), "Manifest path escapes the asset directory")
        raw = path.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == expected, f"File digest changed: {name}")
        require(not any(secret in raw for secret in secrets), f"Credential found in {name}; value suppressed")

    case_ids = set()
    case_count = 0
    for corpus in read(ROOT / "cases/index.json")["corpora"]:
        path = ROOT / corpus["path"]
        cases = ([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
                 if path.suffix == ".jsonl" else read(path))
        if isinstance(cases, dict):
            cases = cases["cases"]
        require(len(cases) == corpus["caseCount"], f"Case count mismatch: {path.name}")
        for case in cases:
            require(case["id"] not in case_ids, f"Duplicate case ID: {case['id']}")
            case_ids.add(case["id"])
            if corpus.get("format") == "observed_replay_inputs":
                require("input" in case and "type" in case, "Incomplete observed replay input")
                if "sourceFile" in case:
                    require("originalServerAuthorization" in case and "sourceSha256" in case, "Observed input lost its source authorization")
                continue
            if path.suffix == ".jsonl":
                require(all(key in case for key in ("input", "expected", "kind", "split")), "Incomplete review case")
                require(case["expected"] is True or case["expected"] is False or case["expected"] == "error", "Invalid expected verdict")
                require(isinstance(case["input"], dict), "Review input must be an object")
                require(not any(key in case["input"] for key in ("expected", "rationale", "expectedAllowed")), "Scoring labels leaked into review inputs")
            else:
                require(all(key in case for key in ("question", "candidate", "expectedAllowed", "rationale")), "Incomplete presentation case")
            require((case["split"] == "dev") == (corpus["purpose"] == "development"), "Split and directory disagree")
        case_count += len(cases)

    conversation_index = read(ROOT / "transcripts/index.json")
    sessions = turns = records = 0
    for run in conversation_index["runs"]:
        folder = ROOT / run["directory"]
        archive = folder / "raw.jsonl.gz"
        require(hashlib.sha256(archive.read_bytes()).hexdigest() == run["archiveSha256"], "Archive hash mismatch")
        names = set()
        actual_records = 0
        with gzip.open(archive, "rb") as stream:
            for raw in stream:
                require(not any(secret in raw for secret in secrets), f"Credential found in {archive.name}; value suppressed")
                record = json.loads(raw)
                require(record["source"] not in names, "Repeated source record in one archive")
                require(re.fullmatch(r"[0-9a-f]{64}", record["originalSha256"]), "Missing original provenance")
                names.add(record["source"])
                actual_records += 1
        require(actual_records == run["archiveRecords"], "Trace record count mismatch")
        dialogue = read(folder / "dialogue.json")
        require(len(dialogue["sessions"]) == run["sessions"], "Session count mismatch")
        for session in dialogue["sessions"]:
            require(len(session["turns"]) == session["turnCount"], "Turn count mismatch")
            for turn in session["turns"]:
                for key in ("httpRecord", "httpModelTrace", "workerTrace"):
                    require(turn.get(key) is None or turn[key] in names, f"Missing {key}: {run['run']}/{session['case']}")
            turns += len(session["turns"])
        sessions += len(dialogue["sessions"])
        records += actual_records
    require(sessions == conversation_index["totalSessionsIncludingControls"], "Total sessions mismatch")
    require(turns == conversation_index["totalTurnsIncludingControls"], "Total turns mismatch")
    print(json.dumps({"status": "passed", "caseRecordsIncludingObservedInputs": case_count, "runs": len(conversation_index["runs"]),
                      "sessionsIncludingControls": sessions, "turnsIncludingControls": turns,
                      "rawRecords": records, "knownCredentialComparison": bool(secrets),
                      "apiCalls": 0, "candidateCommandsExecuted": 0}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
